"""Source pinning, deterministic findings, fail-closed drawing reduction eligibility."""
import sqlite3

ALLOWED_ROLES = frozenset(("reference", "duplicate_information", "model_defined_noncritical"))
PROTECTED_ROLES = frozenset(("gdt","datum","basic","feature_size","critical","inspection","note","unknown"))
FALSE_FIELDS = ("critical","inspection_required","functional_requirement","stackup_contributor","overridden")
TRUE_FIELDS = ("association_verified","model_coverage_verified","revision_verified","associative","regenerates")


def pin_sources(db, policy):
    if not policy.get("policy_id") or not policy.get("revision"):
        raise ValueError("Policy ID and revision are required.")
    pins = {}
    if not policy.get("sources"):
        return pins
    if not db.is_file():
        raise ValueError("Policy references standards but no index is present.")
    with sqlite3.connect(db) as con:
        for p in policy["sources"]:
            ident = p["source_id"]
            if ident in pins:
                raise ValueError("Duplicate pinned source")
            row = con.execute("SELECT title,edition,sha256 FROM sources WHERE source_id=?", (ident,)).fetchone()
            if not row or row[2] != p["sha256"]:
                raise ValueError(f"Missing or changed pinned source: {ident}")
            pins[ident] = {"source_id": ident, "title": row[0], "edition": row[1], "sha256": row[2], "authority_type":p.get("authority_type","unspecified"), "scope":p.get("scope","review required")}
    return pins


def citation_from_index(db, citation_id, pins):
    try:
        source, p, c = citation_id.rsplit(":", 2)
        if source not in pins or not p.startswith("p") or not c.startswith("c"):
            return None
        num, chunk = int(p[1:]), int(c[1:])
    except (ValueError, AttributeError):
        return None
    if citation_id != f"{source}:p{num}:c{chunk}":
        return None
    with sqlite3.connect(db) as con:
        row = con.execute("SELECT body,extraction,page_label FROM chunks WHERE source_id=? AND pdf_page=? AND chunk_no=?",
                         (source,num,chunk)).fetchone()
    if row:
        return {**pins[source], "citation_id": citation_id, "pdf_page": num, "chunk_no": chunk,
                "text": row[0], "extraction": row[1], "page_label": row[2]}
    return None


def deterministic_findings(mappings, spans, mapping_current):
    result = []
    if not mapping_current:
        return result
    for m in mappings:
        if m.get("span_id") not in spans:
            continue
        for field, value, observation in [
            ("overridden", True, "Mapped drawing annotation is reported as overridden."),
            ("associative", False, "Mapped drawing annotation is reported as non-associative."),
            ("regenerates", False, "Mapped drawing annotation is reported as failing regeneration.")
        ]:
            if m.get(field) is value:
                result.append({"id": f"D-{len(result)+1}", "category":"metadata_observation",
                               "severity":"review", "span_id":m["span_id"], "native_id":m.get("native_id"),
                               "description":observation, "status":"requires_engineer_confirmation"})
    return result


def reduction_candidates(*, mappings, spans, policy, db, pins, mapping_current, model_records, stack_results):
    result = []
    rules = {r["id"]:r for r in policy.get("reduction_rules", [])}
    if len(rules) != len(policy.get("reduction_rules", [])):
        raise ValueError("Duplicate reduction rule ID.")
    protected_features = {(t.get("part","").casefold(), str(t.get("feature","")))
                          for s in stack_results for t in s["contributors"]}
    counts = {}
    native_counts = {}
    for m in mappings:
        ident = m.get("span_id")
        counts[ident] = counts.get(ident,0)+1
        native = m.get("native_id")
        native_counts[native] = native_counts.get(native,0)+1
    for m in mappings:
        reasons = []
        sid = m.get("span_id")
        model = model_records.get(str(m.get("model","")).casefold(), {})
        fp = model.get("fingerprint") or {}
        rule = rules.get(m.get("rule_id"), {})
        role = m.get("role")
        if not mapping_current: reasons.append("Drawing fingerprint or reviewer missing/mismatched")
        if sid not in spans or counts[sid] != 1: reasons.append("Missing or duplicated PDF span")
        if not m.get("native_id") or native_counts.get(m.get("native_id"),0) != 1:
            reasons.append("Missing or duplicated native annotation identifier")
        if not m.get("feature_id"): reasons.append("Missing associated native feature")
        if not m.get("model_sha256") or m["model_sha256"] != fp.get("sha256"):
            reasons.append("Model fingerprint not present or mismatch")
        if model.get("kind") not in ("PRT","ASM"):
            reasons.append("Associated part/assembly snapshot not available")
        if model.get("errors"): reasons.append("Associated model capture has extraction errors")
        if policy.get("reduction_enabled") is not True:
            reasons.append("Reduction disabled by governing policy")
        if policy.get("authority") != "model_authoritative":
            reasons.append("Model is not declared authoritative by policy")
        if role not in ALLOWED_ROLES or role in PROTECTED_ROLES or role in policy.get("retain_roles", []):
            reasons.append("Role is protected or unsupported")
        if role not in rule.get("allow_roles", []) or not rule.get("approved_by") or not rule.get("clause"):
            reasons.append("No approved role-specific reduction rule with clause and approver")
        citation = citation_from_index(db, rule.get("citation_id"), pins)
        if not citation: reasons.append("Rule lacks a pinned, resolvable source citation")
        for key in TRUE_FIELDS:
            if m.get(key) is not True: reasons.append(f"{key} not explicitly true")
        for key in FALSE_FIELDS:
            if m.get(key) is not False: reasons.append(f"{key} not explicitly false")
        if (str(m.get("model","")).casefold(),str(m.get("feature_id",""))) in protected_features:
            reasons.append("Feature participates in an included tolerance chain")
        # A designation is only an eligible proposal, never released or deleted by this logic.
        result.append({"span_id":sid, "native_id":m.get("native_id"), "role":role, "model":m.get("model"),
                       "feature_id":m.get("feature_id"), "rule_id":m.get("rule_id"),
                       "citation_id":citation["citation_id"] if citation else None,
                       "clause_claim":rule.get("clause"), "status":"eligible_for_engineer_review" if not reasons else "retain",
                       "reasons":reasons, "span":spans.get(sid)})
    return result
