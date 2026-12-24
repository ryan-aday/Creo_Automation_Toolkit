"""End-to-end offline tests; simulated Responses API transport, never a paid request."""
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
import pymupdf as pdf

from app import build_app
from capture_creo import capture
from gpt_review import ask, build_payload
from make_demo import make_demo
from review_case import Case
from stackups import evaluate_chain


class FrameworkTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=make_demo(Path(self.tmp.name)/"demo")
        self.case=Case(self.path)
    def tearDown(self):
        self.tmp.cleanup()
    def test_tolerance_and_protection(self):
        s=self.case.stacks[0]
        self.assertAlmostEqual(s["nominal"],1.5)
        self.assertAlmostEqual(s["worst_case"][0],1.485)
        self.assertAlmostEqual(s["worst_case"][1],1.515)
        self.assertAlmostEqual(s["rss_screening_interval"][0],1.488819660112501)
        self.assertEqual(s["worst_case_comparison"],"within_interval")
        self.assertEqual([c["status"] for c in self.case.candidates],["eligible_for_engineer_review","retain","retain"])
        self.assertIn("Feature participates in an included tolerance chain",self.case.candidates[-1]["reasons"])
        self.assertEqual(len(self.case.findings),1)
    def test_asymmetric_and_no_rss(self):
        chain={"name":"asymmetric","units":"mm","terms":[
            {"id":"a","part":"a.prt","feature":"1","units":"mm","nominal":20,"lower_dev":-1,"upper_dev":2,"coefficient":1},
            {"id":"b","part":"b.prt","feature":"2","units":"mm","nominal":10,"lower_dev":-0.5,"upper_dev":1,"coefficient":-1}]}
        out=evaluate_chain(chain)
        self.assertEqual(out["worst_case"],[8,12.5])
        self.assertIsNone(out["rss_screening_interval"])
        chain["terms"][1]["units"]="in"
        with self.assertRaises(ValueError):evaluate_chain(chain)
    def test_approved_proposal_and_pdf_preview(self):
        eligible=self.case.candidates[0]["span_id"]
        blocked=self.case.candidates[2]["span_id"]
        with self.assertRaises(ValueError): self.case.make_proposal([blocked],"Engineer")
        out=self.case.make_proposal([eligible],"Engineer",True)
        self.assertTrue(out["preview_pdf"])
        with pdf.open(self.case.work/out["preview_pdf"]) as doc:
            text=doc[0].get_text()
            self.assertNotIn("(2.500 REF)",text)
            self.assertIn("2.500 +/- .005",text)
            self.assertIn("NOT FOR MANUFACTURE",text)
        with pdf.open(self.case.drawing) as original:
            self.assertIn("(2.500 REF)",original[0].get_text())
        plan=json.loads((self.case.work/out["plan_json"]).read_text())
        self.assertEqual(plan["actions"][0]["action"],"PROPOSE_ERASE_DISPLAY_ONLY")
    def test_stale_mapping_and_source_pin(self):
        f=self.case.root/"mapping.json"; mapping=json.loads(f.read_text()); mapping["drawing_sha256"]="bad";f.write_text(json.dumps(mapping))
        stale=Case(self.path)
        self.assertFalse(stale.mapping_current)
        self.assertTrue(all(c["status"]=="retain" for c in stale.candidates))
        pol=self.case.root/"policy.json"; data=json.loads(pol.read_text());data["sources"][0]["sha256"]="bad";pol.write_text(json.dumps(data))
        with self.assertRaises(ValueError): Case(self.path)
    def test_api_evidence_and_mock(self):
        b,c=build_payload(self.case,"reference dimension clearance",[1],images=True)
        self.assertFalse(b["store"])
        self.assertTrue(b["text"]["format"]["strict"])
        self.assertTrue(any(x["type"]=="input_image" for x in b["input"][0]["content"]))
        self.assertTrue(c["source_excerpts"])
        self.assertNotIn("OPENAI_API_KEY",json.dumps(b))
        span=c["drawing_spans"][0]["id"]; cite=c["source_excerpts"][0]["citation_id"]
        response={"answer":"Synthetic test answer","findings":[{"category":"potential_standard_issue","severity":"warning",
            "observation":"Test observation","recommendation":"Human review","citation_ids":[cite,"not-valid"],"drawing_span_ids":[span]}],
            "citation_ids":[cite],"limitations":[]}
        def reply(req):
            self.assertEqual(str(req.url),"https://api.openai.com/v1/responses")
            self.assertEqual(req.headers["Authorization"],"Bearer test-key")
            return httpx.Response(200,json={"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(response)}]}],"usage":{"input_tokens":15}})
        with patch.dict(os.environ,{"OPENAI_API_KEY":"test-key"}):
            with self.assertRaises(PermissionError):ask(self.case,"reference",[1])
            out=ask(self.case,"reference",[1],authorized=True,transport=httpx.MockTransport(reply))
        self.assertEqual(out["findings"][0]["citation_ids"],[cite])
        self.assertEqual(out["findings"][0]["verification_status"],"insufficient_or_invalid_evidence")
    def test_local_ui_endpoints(self):
        with TestClient(build_app(self.path),base_url="http://127.0.0.1") as client:
            self.assertEqual(client.get("/").status_code,200)
            self.assertEqual(client.get("/api/page/1").status_code,200)
            self.assertEqual(client.get("/api/overview").json()["case_id"],"Synthetic clearance assembly")
            self.assertEqual(client.get("/api/page/99").status_code,404)
            self.assertEqual(client.get("/",headers={"Host":"evil.example"}).status_code,403)
            self.assertEqual(client.post("/api/ask",json={"question":"a","pages":[1],"authorized":False,"images":False,"mode":"chat","history":[]}).status_code,400)
            sid=self.case.candidates[0]["span_id"]
            out=client.post("/api/proposal",json={"selected":[sid],"reviewer":"Test","preview":False})
            self.assertEqual(out.status_code,200,out.text)
            self.assertEqual(client.get("/api/output/"+out.json()["markup_pdf"]).status_code,200)
    def test_creopyson_read_only_mock(self):
        class Fake:
            def dimension_list(self,**kwargs):return [{"id":1}]
            def parameter_list(self,**kwargs):return []
            def feature_list(self,**kwargs):return [{"id":5}]
        snap=capture(Fake(),["HOUSING.PRT","DEMO.DRW"])
        self.assertEqual(snap["models"][0]["data"]["features"],[{"id":5}])
        self.assertNotIn("features",snap["models"][1]["data"])

if __name__=="__main__":unittest.main()
