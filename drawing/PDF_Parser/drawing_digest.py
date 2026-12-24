"""Extract engineering drawing PDF text spans, coordinates, vectors and page images."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re

import pymupdf as pdf

from pdf_common import extract_textpage, file_sha256, open_pdf


def jsonable(obj):
    if isinstance(obj, (pdf.Rect, pdf.IRect, pdf.Point, pdf.Quad)):
        return [jsonable(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(x) for x in obj]
    if obj is None or isinstance(obj, (int, float, str, bool)):
        return obj
    raise TypeError(f"Unsupported drawing value: {type(obj).__name__}")


def span_records(page, textpage):
    """Native or OCR text with page-coordinate bounding boxes and line direction."""
    raw = page.get_text("dict", textpage=textpage, sort=False)
    spans = []
    for bi, block in enumerate(raw["blocks"]):
        for li, line in enumerate(block.get("lines", [])):
            for si, span in enumerate(line["spans"]):
                text = span.get("text", "").strip()
                if not text:
                    continue
                spans.append({
                    "id": f"p{page.number+1}-b{bi}-l{li}-s{si}",
                    "text": text,
                    "bbox_pt": list(span["bbox"]),
                    "font": span["font"],
                    "size_pt": span["size"],
                    "direction": list(line["dir"]),
                    # A deliberately broad candidate flag; not a recognized dimension.
                    "numeric_candidate": bool(re.search(r"\d", text))
                })
    return spans


def render(page, target, requested_dpi, max_pixels, clip=None):
    clip = pdf.Rect(clip) if clip is not None else page.rect
    # Render high enough for inspection, without allocating an enormous full sheet.
    allowed_dpi = math.floor(72 * math.sqrt(max_pixels / (clip.width * clip.height)))
    dpi = min(requested_dpi, allowed_dpi)
    if dpi < 1:
        raise ValueError("Pixel budget too small for the selected page/region.")
    pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
    pix.save(target)
    return {"file": target.name, "dpi": dpi, "requested_dpi": requested_dpi,
            "width_px": pix.width, "height_px": pix.height,
            "clip_bbox_pt": list(clip), "pixmap_origin_px": [pix.x, pix.y],
            "render_note": "image_xy_px = page_xy_pt * dpi/72 - pixmap_origin_px"}
    # Original PDF page rotations are normalized in memory before extraction and rendering.


def checked_crop(page, bounds):
    r = pdf.Rect(bounds)
    if not r.is_valid or r.is_empty or not page.rect.contains(r):
        raise ValueError(f"Crop must be a nonempty rectangle within the unrotated page: {page.rect}")
    return r


def digest(args):
    input_path = Path(args.pdf)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.dpi <= 0 or args.crop_dpi <= 0 or args.max_pixels <= 0:
        raise ValueError("DPI and max-pixels must be positive.")
    summary = {
        "schema_version": 1, "filename": input_path.name, "sha256": file_sha256(input_path),
        "coordinate_system": "Unrotated visible page; origin upper-left, x right, y down; 72 pt = 1 PDF inch, NOT part size.",
        "pages": [], "warnings": [
            "PDF extraction cannot verify CAD associativity, 3D geometry or standards compliance.",
            "Numeric candidates include dates, drawing numbers and notes; they are not verified dimensions."
        ]
    }
    with open_pdf(input_path) as doc:
        requests = {}
        for values in args.crop or []:
            page_no = int(values[0])
            if page_no != values[0] or not 1 <= page_no <= len(doc):
                raise ValueError("Crop page number must be an integer within the PDF.")
            requests.setdefault(page_no, []).append(values[1:])
        for page in doc:
            number = page.number + 1
            original_rotation = page.rotation
            # Only the in-memory document is modified. Original file is not written.
            if original_rotation:
                page.set_rotation(0)
            tp, mode, warnings = extract_textpage(page, args.ocr, args.language, args.tessdata)
            spans = span_records(page, tp)
            if not spans:
                warnings.append("No text spans extracted; inspect the rendered image.")
            vectors = [] if args.no_vectors else jsonable(page.get_drawings())
            preview = render(page, out / f"page_{number:03}.png", args.dpi, args.max_pixels)
            crops = [
                render(page, out / f"page_{number:03}_crop_{i:02}.png",
                       args.crop_dpi, args.max_pixels, checked_crop(page, bounds))
                for i, bounds in enumerate(requests.get(number, []), 1)
            ]
            info = {
                "pdf_page": number, "page_label": page.get_label() or None,
                "original_rotation_deg": original_rotation, "bbox_pt": list(page.rect),
                "text_extraction": mode, "warnings": warnings, "preview": preview, "crops": crops,
                "plain_text": page.get_text("text", textpage=tp, sort=True),
                "spans": spans, "vector_paths_extracted": not args.no_vectors,
                "vector_paths": vectors
            }
            (out / f"page_{number:03}.json").write_text(json.dumps(info, indent=2, ensure_ascii=False),
                                                       encoding="utf-8")
            summary["pages"].append({"pdf_page": number, "json": f"page_{number:03}.json",
                                     "text_spans": len(spans), "vector_paths": len(vectors),
                                     "preview": preview["file"], "warnings": warnings})
    (out / "manifest.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", help="Engineering drawing PDF")
    parser.add_argument("--out", required=True, help="New or dedicated output directory")
    parser.add_argument("--dpi", type=int, default=180, help="Full page preview DPI")
    parser.add_argument("--crop", type=float, nargs=5, action="append",
                        metavar=("PAGE", "X0", "Y0", "X1", "Y1"),
                        help="Repeatable crop in unrotated PDF point coordinates")
    parser.add_argument("--crop-dpi", type=int, default=400)
    parser.add_argument("--max-pixels", type=int, default=30_000_000)
    parser.add_argument("--ocr", choices=["off", "auto", "always"], default="auto")
    parser.add_argument("--language", default="eng")
    parser.add_argument("--tessdata")
    parser.add_argument("--no-vectors", action="store_true")
    args = parser.parse_args(argv)
    print(json.dumps(digest(args), indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
