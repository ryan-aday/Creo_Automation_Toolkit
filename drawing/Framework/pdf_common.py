"""Shared extraction helpers; no networking or external AI services."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re

import pymupdf as pdf


def file_sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def open_pdf(path: Path) -> pdf.Document:
    doc = pdf.open(path)
    if not doc.is_pdf:
        doc.close()
        raise ValueError(f"Not a PDF: {path}")
    if doc.needs_pass:
        doc.close()
        raise ValueError("Password-protected PDF. Use an authorized, readable export.")
    if not doc.permissions & pdf.PDF_PERM_COPY:
        doc.close()
        raise ValueError("PDF text extraction is restricted. Obtain an authorized extractable copy.")
    return doc


def extract_textpage(page: pdf.Page, mode: str, language: str = "eng", tessdata=None):
    """Return a text page, provenance and warnings; OCR is never silently substituted."""
    flags = pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES
    native = page.get_textpage(flags=flags)
    plain = page.get_text("text", textpage=native)
    native_chars = len(re.sub(r"\s", "", plain))
    use_ocr = mode == "always" or (mode == "auto" and native_chars < 20)
    warnings = []
    if use_ocr:
        try:
            kwargs = {"flags": flags, "language": language, "dpi": 300, "full": True}
            if tessdata:
                kwargs["tessdata"] = tessdata
            native = page.get_textpage_ocr(**kwargs)
            warnings.append("OCR output may misread GD&T symbols, small text or numbers; verify against the page image.")
            return native, "ocr", warnings
        except (RuntimeError, ValueError, OSError) as exc:
            if mode == "always":
                raise RuntimeError(f"OCR requested but unavailable on page {page.number + 1}: {exc}") from exc
            warnings.append(f"OCR unavailable; native text retained: {exc}")
    if native_chars < 20:
        warnings.append("Little native text detected. This page may be scanned, blank, or primarily vector geometry.")
    if "\ufffd" in plain:
        warnings.append("Text contains replacement characters; verify custom fonts and symbols visually.")
    return native, "native", warnings
