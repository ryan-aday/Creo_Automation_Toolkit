"""Create synthetic end-to-end case; no genuine ASME or native Creo files."""
import argparse
from argparse import Namespace
import json
from pathlib import Path
import hashlib

import pymupdf as pdf

from pdf_common import file_sha256
from drawing_digest import digest
from standards_index import index_pdf


def write(path,obj):
    path.write_text(json.dumps(obj,indent=2),encoding="utf-8")


def make_demo(root):
    root=Path(root).resolve()
    root.mkdir(parents=True,exist_ok=True)
    if (root/"case.json").exists(): raise ValueError("Demo already exists; choose a fresh directory.")
    drawing=root/"demo_drawing.pdf"
    guideline=root/"fictional_guideline.pdf"
    with pdf.open() as doc:
        page=doc.new_page(width=612,height=432)
        page.insert_text((36,55),"SYNTHETIC ASSEMBLY - NOT FOR MANUFACTURE",fontsize=12)
        page.draw_rect(pdf.Rect(125,130,485,310))
        page.draw_rect(pdf.Rect(190,175,420,265))
        page.draw_line((125,110),(485,110))
        page.insert_text((258,101),"4.000 +/- .010",fontsize=12)
        page.draw_line((190,280),(420,280))
        page.insert_text((269,295),"(2.500 REF)",fontsize=12)
        page.draw_line((190,161),(420,161))
        page.insert_text((268,151),"2.500 +/- .005",fontsize=12)
        doc.save(drawing)
    with pdf.open() as doc:
        page=doc.new_page()
        page.insert_text((55,65),"FICTIONAL INTERNAL POLICY - DEMO ONLY",fontsize=14)
        page.insert_textbox(pdf.Rect(55,100,550,250),
            "Demo clause DEMO-1. A verified redundant reference dimension may be proposed for omission only when the model is authoritative, all inspection and functional requirements remain, and the associated part geometry is verified. This invented rule is not ASME guidance.",
            fontsize=11)
        doc.save(guideline)
    index_pdf(Namespace(pdf=str(guideline),db=str(root/"standards.sqlite"),title="Fictional internal guideline",
                        edition="demo",source_id="demo-guide",replace=False,max_words=220,overlap=35,
                        ocr="off",language="eng",tessdata=None))
    output=root/"initial_extract"
    digest(Namespace(pdf=str(drawing),out=str(output),dpi=100,crop_dpi=300,max_pixels=10_000_000,
                     ocr="off",language="eng",tessdata=None,crop=[],no_vectors=False))
    page=json.loads((output/"page_001.json").read_text())
    ref=next(s for s in page["spans"] if "(2.500 REF)" in s["text"])
    size=next(s for s in page["spans"] if "2.500 +/- .005" in s["text"])
    outer=next(s for s in page["spans"] if "4.000 +/- .010" in s["text"])
    hashes={n:hashlib.sha256(("SYNTHETIC RECORD:"+n).encode()).hexdigest() for n in ["HOUSING.PRT","INSERT.PRT","DEMO.ASM","DEMO.DRW"]}
    models=[{"name":n,"kind":n.rsplit(".",1)[1],"fingerprint":{"filename":n,"sha256":h,"synthetic":True},
             "data":{"dimensions": [{"id":"d1","value":4.0}] if n=="HOUSING.PRT" else [{"id":"d2","value":2.5}]},
             "errors":{}} for n,h in hashes.items()]
    write(root/"cad.json",{"snapshot_source":"synthetic_not_Creo","models":models,
                          "warnings":["Fictional snapshot; no physical CAD files were used."]})
    write(root/"policy.json",{"policy_id":"FICTIONAL-RDD","revision":"demo","authority":"model_authoritative",
                              "reduction_enabled":True,"sources":[{"source_id":"demo-guide","sha256":file_sha256(guideline)}],
                              "retain_roles":["feature_size","datum","gdt","basic","critical","inspection","unknown","note"],
                              "reduction_rules":[{"id":"DEMO-1","approved_by":"Synthetic example",
                              "citation_id":"demo-guide:p1:c1","clause":"DEMO-1 (fictional)","allow_roles":["reference"]}]})
    def annotation(span,native,feature,model,role):
        return {"span_id":span["id"],"native_id":native,"feature_id":feature,"model":model,"model_sha256":hashes[model],
                "role":role,"rule_id":"DEMO-1","association_verified":True,"model_coverage_verified":True,
                "revision_verified":True,"associative":True,"regenerates":True,"critical":False,
                "inspection_required":False,"functional_requirement":False,"stackup_contributor":False,"overridden":False}
    mapped=[annotation(ref,"demo-ann-1","reference_length","INSERT.PRT","reference"),
            annotation(size,"demo-ann-2","width","INSERT.PRT","feature_size"),
            annotation(outer,"demo-ann-3","width","HOUSING.PRT","reference")]
    mapped[1]["overridden"]=True
    write(root/"mapping.json",{"drawing_sha256":file_sha256(drawing),"reviewed_by":"Synthetic example","annotations":mapped})
    write(root/"stackups.json",{"chains":[{"name":"Housing-to-insert total width clearance","units":"in","offset":0,
          "required_interval":[1.48,1.52],"assume_independent_equal_coverage":True,
          "terms":[{"id":"housing-width","part":"HOUSING.PRT","feature":"width","units":"in","nominal":4.0,"lower_dev":-0.010,"upper_dev":0.010,"coefficient":1,"critical":True},
                   {"id":"insert-width","part":"INSERT.PRT","feature":"width","units":"in","nominal":2.5,"lower_dev":-0.005,"upper_dev":0.005,"coefficient":-1,"critical":True}]}]})
    write(root/"case.json",{"case_id":"Synthetic clearance assembly","demo":True,"drawing_pdf":drawing.name,"standards_db":"standards.sqlite",
                            "policy":"policy.json","cad_metadata":"cad.json","annotation_mapping":"mapping.json","stackups":"stackups.json","ocr":"off"})
    return root/"case.json"


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("directory",nargs="?",default="demo_case")
    print(make_demo(a.parse_args().directory))
