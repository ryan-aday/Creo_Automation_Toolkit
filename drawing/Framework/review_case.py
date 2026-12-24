"""Local case loader, evidence retrieval, reports and review-only PDF markups."""
from argparse import Namespace
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

import pymupdf as pdf

from drawing_digest import digest
from pdf_common import file_sha256, open_pdf
from standards_index import search
from stackups import evaluate_chain
from governance import pin_sources, deterministic_findings, reduction_candidates, citation_from_index


def load_json(path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def inside(root, name):
    if not isinstance(name,str) or not name:
        raise ValueError("Case file path must be a nonempty relative string.")
    p = (root / name).resolve()
    if not p.is_relative_to(root) or Path(name).is_absolute():
        raise ValueError("Case paths must remain within the case directory.")
    return p


class Case:
    def __init__(self, case_file):
        self.file = Path(case_file).resolve()
        self.root = self.file.parent
        self.config = load_json(self.file)
        self.drawing = inside(self.root,self.config["drawing_pdf"])
        self.db = inside(self.root,self.config["standards_db"])
        self.policy = load_json(inside(self.root,self.config["policy"]))
        self.cad = self.optional("cad_metadata", {"models":[]})
        self.mapping = self.optional("annotation_mapping", {"annotations":[]})
        self.stack_specs = self.optional("stackups", {"chains":[]})
        self.sha = file_sha256(self.drawing)
        self.pins = pin_sources(self.db,self.policy)
        self.models = {m["name"].casefold():m for m in self.cad.get("models",[])}
        if len(self.models) != len(self.cad.get("models",[])):
            raise ValueError("Multiple snapshots with the same session model name are not supported; resolve revisions first.")
        self.work = inside(self.root, "review_output")
        self.work.mkdir(exist_ok=True)
        self.digest_dir = self.work / f"digest_{self.sha[:16]}"
        # Rebuild every run, no trusting potentially stale editable cached extraction.
        manifest = digest(Namespace(pdf=str(self.drawing),out=str(self.digest_dir),dpi=144,crop_dpi=350,
                            max_pixels=16_000_000,ocr=self.config.get("ocr","off"),language="eng",tessdata=None,
                            crop=[],no_vectors=False))
        self.pages = {x["pdf_page"]:load_json(self.digest_dir/x["json"]) for x in manifest["pages"]}
        self.spans = {s["id"]:{**s, "pdf_page":n} for n,page in self.pages.items() for s in page["spans"]}
        self.mapping_current = self.mapping.get("drawing_sha256")==self.sha and bool(self.mapping.get("reviewed_by"))
        self.mappings = self.mapping.get("annotations",[])
        self.stacks = [evaluate_chain(c, self.models.keys()) for c in self.stack_specs.get("chains",[])]
        if len({s["name"] for s in self.stacks}) != len(self.stacks):
            raise ValueError("Duplicate tolerance chain name.")
        self.findings = deterministic_findings(self.mappings,self.spans,self.mapping_current)
        self.candidates = reduction_candidates(mappings=self.mappings,spans=self.spans,policy=self.policy,
                            db=self.db,pins=self.pins,mapping_current=self.mapping_current,
                            model_records=self.models,stack_results=self.stacks)
        self.warnings = list(self.cad.get("warnings",[]))
        if self.mappings and not self.mapping_current: self.warnings.append("Stale/unreviewed annotation mapping: no reduction eligibility.")
        if not self.mappings: self.warnings.append("No reviewed native annotation mapping supplied. No omission is authorized.")
        if not self.models: self.warnings.append("No native Creo snapshot provided; 3D associations unavailable.")
        if not self.pins: self.warnings.append("No pinned governing sources; AI cannot ground standards findings.")
        self.warnings.extend(f"Sheet {n}: {w}" for n,p in self.pages.items() for w in p["warnings"])
        if self.config.get("demo"): self.warnings.append("SYNTHETIC DEMO: not an actual Creo model or ASME standard.")

    def optional(self,key,fallback):
        return load_json(inside(self.root,self.config[key])) if self.config.get(key) else fallback

    def overview(self):
        return {"case_id":self.config["case_id"], "drawing":self.drawing.name, "drawing_sha256":self.sha,
                "demo":bool(self.config.get("demo")), "policy_id":self.policy["policy_id"], "policy_revision":self.policy["revision"],
                "authority":self.policy.get("authority","drawing_only"), "sources":list(self.pins.values()),
                "pages":[{"page":n,"text_spans":len(p["spans"]),"preview":p["preview"]["file"]} for n,p in self.pages.items()],
                "models":[{"name":m["name"],"kind":m.get("kind"),"fingerprint":m.get("fingerprint"),"errors":m.get("errors",{})}
                          for m in self.models.values()],
                "mapping_current":bool(self.mapping_current),"metadata_findings":self.findings,
                "reduction_candidates":self.candidates,"tolerance_stacks":self.stacks,"warnings":self.warnings,
                "release_status":"NOT RELEASED — ENGINEERING REVIEW REQUIRED"}

    def retrieve(self, query, limit=2):
        # Each approved source is searched independently so one long standard cannot starve others.
        hits = {}
        for ident in self.pins:
            for h in search(Namespace(db=str(self.db),query=query,source_id=ident,edition=None,limit=limit)):
                if h["sha256"] == self.pins[ident]["sha256"]:
                    hits[h["citation_id"]] = {k:h[k] for k in ("citation_id","source_id","title","edition","sha256","pdf_page","chunk_no","extraction","body")}
        return list(hits.values())

    def context(self, question, page_numbers, mode):
        if not page_numbers or len(page_numbers)>4 or len(set(page_numbers))!=len(page_numbers):
            raise ValueError("Select one to four distinct pages per API request.")
        if any(n not in self.pages for n in page_numbers): raise ValueError("Unknown page.")
        if not question.strip() or len(question)>4000: raise ValueError("Enter a question/focus under 4000 characters.")
        # Retrieval is keyword-based. Several focused queries add diversity.
        queries = [question,"dimension datum tolerance profile position reference",
                   "reduced dimension drawing model authority inspection" if mode=="reduction" else "drawing annotation requirements exceptions"]
        hits = {}
        for q in queries:
            for h in self.retrieve(q):
                hits[h["citation_id"]] = h
        # Include exact candidate rule evidence only if pinned, and if relevant to selected pages.
        for c in self.candidates:
            if c.get("span") and c["span"]["pdf_page"] in page_numbers and c.get("citation_id"):
                item = citation_from_index(self.db,c["citation_id"],self.pins)
                if item:
                    hits[item["citation_id"]] = {**item,"body":item["text"]}
        # No arbitrary local paths, binary CAD, or raw whole standards sent to GPT.
        # Limit per API call and flag truncation rather than claiming complete review.
        chosen = list(hits.values())[:18]
        source_context = [{k:(h[k][:2200] if k=="body" else h[k]) for k in
                          ("citation_id","source_id","title","edition","pdf_page","extraction","body")} for h in chosen]
        selected = [s for s in self.spans.values() if s["pdf_page"] in page_numbers]
        span_context = [{"id":s["id"],"page":s["pdf_page"],"text":s["text"][:300],"bbox_pt":s["bbox_pt"]}
                        for s in selected[:700]]
        # Native snapshot can contain arbitrary strings; size-bound each aggregate instead of uncontrolled transmission.
        cad_raw = json.dumps(list(self.models.values()),ensure_ascii=True,default=str)
        stack_raw = json.dumps(self.stacks,ensure_ascii=True)
        context = {"case_id":self.config["case_id"],"analysis_mode":mode,"selected_pdf_pages":page_numbers,
                   "source_excerpts":source_context,"drawing_spans":span_context,
                   "cad_snapshot_excerpt":cad_raw[:18000],"tolerance_results_excerpt":stack_raw[:18000],
                   "local_observations":self.findings[:100],
                   "reduction_eligibility":[{k:v for k,v in c.items() if k!="span"} for c in self.candidates
                                            if c.get("span_id") in {s["id"] for s in span_context}][:100],
                   "policy_summary":{"id":self.policy["policy_id"],"revision":self.policy["revision"],
                                     "authority":self.policy.get("authority"),"retain_roles":self.policy.get("retain_roles",[]),
                                     "governing_sources":list(self.pins.values())},
                   "bounds":{"total_matching_chunks":len(hits),"provided_chunks":len(chosen),
                             "spans_on_selected_pages":len(selected),"provided_spans":len(span_context),
                             "cad_truncated":len(cad_raw)>18000,"stack_results_truncated":len(stack_raw)>18000},
                   "warnings":self.warnings[:50]}
        return context

    def page_png(self,n):
        return self.digest_dir/self.pages[n]["preview"]["file"]

    def make_proposal(self, approved, reviewer, generate_preview=False):
        """Create marked PDF and native change *manifest*. No source drawing is edited."""
        if not reviewer.strip() or len(reviewer)>120: raise ValueError("Reviewer name required.")
        if not approved or len(set(approved))!=len(approved): raise ValueError("Select distinct eligible span IDs.")
        if file_sha256(self.drawing)!=self.sha: raise ValueError("Drawing changed; reload the case.")
        # Policy or mapping may have changed since load. Reconstruct evidence before export.
        fresh = Case(self.file)
        approval_ids = {c["span_id"]:c for c in fresh.candidates if c["status"]=="eligible_for_engineer_review"}
        if self.sha!=fresh.sha or self.policy!=fresh.policy or self.mapping!=fresh.mapping or self.cad!=fresh.cad or self.stack_specs!=fresh.stack_specs:
            raise ValueError("Case evidence changed. Reload and re-review before exporting.")
        if any(i not in approval_ids for i in approved): raise ValueError("Selection includes noneligible or stale annotation.")
        # Timestamp unique per request. Output is unmistakably a review MARKUP, not a release drawing.
        slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        outpdf = self.work/f"reduction_markup_{slug}.pdf"
        with open_pdf(self.drawing) as doc:
            for page in doc:
                page.set_rotation(0)
                # Render a compact warning banner.
                rect = pdf.Rect(12,8,page.rect.width-12,26)
                if rect.width > 40:
                    page.draw_rect(rect,color=(0.75,0.05,0.05),fill=(1,1,0.92),overlay=True)
                    page.insert_text((16,20),"REVIEW ONLY - PROPOSED DIMENSION OMISSIONS - NOT FOR MANUFACTURE",fontsize=min(9,rect.width/400*9),color=(0.7,0,0),overlay=True)
            for sid in approved:
                s = fresh.spans[sid]
                page = doc[s["pdf_page"]-1]
                rect = pdf.Rect(s["bbox_pt"])
                a = page.add_rect_annot(rect)
                a.set_colors(stroke=(0.85,0.1,0.1),fill=(1,0.85,0.6))
                a.set_opacity(0.35)
                a.set_info(content=f"Proposed omission; {approval_ids[sid]['native_id']}; reviewer {reviewer}; not released.")
                a.update()
                # Draw strike-through as visible markup only: no text or vector deletion.
                page.draw_line((rect.x0,(rect.y0+rect.y1)/2),(rect.x1,(rect.y0+rect.y1)/2),color=(0.85,0.1,0.1),width=1.4,overlay=True)
            doc.save(outpdf,garbage=4,deflate=True)
        plan = {"case_id":self.config["case_id"],"source_pdf_sha256":self.sha,
                "policy":self.policy["policy_id"],"policy_revision":self.policy["revision"],
                "reviewer":reviewer,"status":"APPROVED_FOR_PROPOSAL_ONLY_NOT_RELEASED",
                "actions":[{"action":"PROPOSE_ERASE_DISPLAY_ONLY",**approval_ids[sid]} for sid in approved],
                "warning":"No native Creo operation performed. Model dimensions, datum features, annotations and geometry must not be deleted."}
        planfile = self.work/f"reduction_plan_{slug}.json"
        planfile.write_text(json.dumps(plan,indent=2,ensure_ascii=True),encoding="utf-8")
        preview = None
        preview_warning = None
        if generate_preview:
            # PDF-only visual mock-up. Require native text and an isolated span; otherwise do not hide anything.
            overlaps = []
            for sid in approved:
                s = fresh.spans[sid]
                r = pdf.Rect(s["bbox_pt"])
                if fresh.pages[s["pdf_page"]]["text_extraction"] != "native":
                    overlaps.append(f"{sid}: OCR-only source")
                if any(other_id not in approved and other["pdf_page"]==s["pdf_page"] and
                       r.intersects(pdf.Rect(other["bbox_pt"]))
                       for other_id,other in fresh.spans.items()):
                    overlaps.append(f"{sid}: overlaps another text span")
            if overlaps:
                preview_warning = "Draft suppression preview withheld: " + "; ".join(overlaps)
            else:
                preview = self.work/f"reduction_preview_{slug}.pdf"
                with open_pdf(self.drawing) as doc:
                    for page in doc: page.set_rotation(0)
                    affected = set()
                    for sid in approved:
                        s = fresh.spans[sid]
                        page = doc[s["pdf_page"]-1]
                        page.add_redact_annot(pdf.Rect(s["bbox_pt"]),fill=False,cross_out=False)
                        affected.add(s["pdf_page"]-1)
                    for idx in affected:
                        # Suppress only text; do not alter graphics or images.
                        doc[idx].apply_redactions(images=0, graphics=0, text=0)
                    for page in doc:
                        rect=pdf.Rect(12,8,page.rect.width-12,26)
                        if rect.width>40:
                            page.draw_rect(rect, color=(0.75,0.05,0.05), fill=(1,1,0.92),overlay=True)
                            page.insert_text((16,20),"DRAFT VISUAL PREVIEW - TEXT ONLY - NOT FOR MANUFACTURE",
                                             fontsize=min(9,rect.width/400*9),color=(0.7,0,0),overlay=True)
                    doc.save(preview,garbage=4,deflate=True)
                preview_warning = "Visual preview suppresses selected text only; dimension/leader graphics remain. Never use as a released drawing."
        return {"markup_pdf":outpdf.name,"plan_json":planfile.name,"selected":len(approved),
                "preview_pdf":preview.name if preview else None,"preview_warning":preview_warning}
