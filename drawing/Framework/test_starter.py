"""End-to-end tests with entirely fictional reference text and drawing geometry."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

import pymupdf as pdf

HERE = Path(__file__).resolve().parent


def make_fixtures(folder):
    folder.mkdir(parents=True, exist_ok=True)
    ref = folder / "fictional_reference.pdf"
    drawing = folder / "demo_drawing.pdf"
    with pdf.open() as doc:
        p = doc.new_page()
        p.insert_text((72, 70), "SYNTHETIC TEST REFERENCE - NOT ASME")
        p.insert_text((72, 100), "Example topic: datum reference identification and verification.")
        p = doc.new_page()
        p.insert_text((72, 70), "SYNTHETIC TEST REFERENCE - NOT ASME")
        p.insert_text((72, 100), "Example topic: inspection evidence and surface finish.")
        doc.save(ref)
    with pdf.open() as doc:
        p = doc.new_page(width=612, height=792)
        p.insert_text((30, 35), "DEMO BRACKET - NOT FOR MANUFACTURE")
        p.draw_rect(pdf.Rect(100, 140, 400, 380), color=(0, 0, 0))
        p.draw_circle(pdf.Point(250, 260), 35, color=(0, 0, 0))
        p.draw_line(pdf.Point(100, 125), pdf.Point(400, 125))
        p.insert_text((200, 115), "3.00 +/- 0.01")
        p.insert_text((275, 295), "HOLE 0.50")
        p.set_rotation(90)
        doc.save(drawing)
    return ref, drawing


def run(script, *args, expect_ok=True):
    proc = subprocess.run([sys.executable, str(HERE / script), *map(str, args)],
                          cwd=HERE, capture_output=True, text=True)
    if not expect_ok:
        return proc
    if proc.returncode:
        raise RuntimeError(proc.stderr)
    return json.loads(proc.stdout)


if len(sys.argv) > 1 and sys.argv[1] == "--make-fixtures":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python test_starter.py --make-fixtures FOLDER")
    print(*make_fixtures(Path(sys.argv[2])), sep="\n")
    raise SystemExit


class StarterTests(unittest.TestCase):
    def test_standard_ingest_retrieve_and_reindex(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref, _ = make_fixtures(root)
            db = root / "standards.sqlite"
            opts = ["--db", db, "index", ref, "--title", "Fictional reference",
                    "--edition", "demo", "--source-id", "fictional", "--ocr", "off"]
            result = run("standards_index.py", *opts)
            self.assertEqual(result["pages"], 2)
            self.assertEqual(result["chunks"], 2)
            hit = run("standards_index.py", "--db", db, "search", "datum",
                      "--source-id", "fictional")
            self.assertEqual(len(hit), 1)
            self.assertEqual(hit[0]["pdf_page"], 1)
            self.assertEqual(hit[0]["citation_id"], "fictional:p1:c1")
            self.assertEqual(len(hit[0]["sha256"]), 64)
            run("standards_index.py", *opts)
            self.assertEqual(len(run("standards_index.py", "--db", db,
                                     "search", "datum")), 1)

            # New content with the same declared ID is rejected by default.
            with pdf.open() as doc:
                doc.new_page().insert_text((50, 50), "new source")
                doc.save(root / "other.pdf")
            replaced = run("standards_index.py", "--db", db, "index", root / "other.pdf",
                           "--title", "Other", "--edition", "demo", "--source-id",
                           "fictional", "--ocr", "off", expect_ok=False)
            self.assertNotEqual(replaced.returncode, 0)
            self.assertEqual(len(run("standards_index.py", "--db", db,
                                     "search", "datum")), 1)

    def test_drawing_spans_vectors_crop_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, drawing = make_fixtures(root)
            out = root / "out"
            result = run("drawing_digest.py", drawing, "--out", out, "--ocr", "off",
                         "--dpi", 72, "--crop-dpi", 144, "--crop", 1, 190, 95, 305, 120)
            self.assertEqual(len(result["pages"]), 1)
            page = json.loads((out / "page_001.json").read_text(encoding="utf-8"))
            self.assertEqual(page["original_rotation_deg"], 90)
            self.assertEqual(page["preview"]["width_px"], 612)
            self.assertEqual(page["preview"]["height_px"], 792)
            self.assertTrue(len(page["vector_paths"]) >= 3)
            span = next(s for s in page["spans"] if "3.00" in s["text"])
            self.assertTrue(span["numeric_candidate"])
            self.assertTrue(190 <= span["bbox_pt"][0] < span["bbox_pt"][2] <= 305)
            self.assertEqual(page["crops"][0]["width_px"], 230)
            self.assertEqual(page["crops"][0]["height_px"], 50)
            self.assertTrue((out / "page_001_crop_01.png").is_file())
            with pdf.open(drawing) as doc:
                self.assertEqual(doc[0].rotation, 90)

    def test_chunk_windows(self):
        from standards_index import page_chunks
        chunks = list(page_chunks("one two three four five six", 3, 1))
        self.assertEqual(chunks, ["one two three", "three four five", "five six"])
        with self.assertRaises(ValueError):
            list(page_chunks("one", 3, 3))


if __name__ == "__main__":
    unittest.main()
