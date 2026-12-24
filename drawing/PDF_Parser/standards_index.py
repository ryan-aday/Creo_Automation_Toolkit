"""Page-grounded, local ASME-style standards ingestion and keyword retrieval.

No standard text is bundled. This tool makes a local search index, not a trained model.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sqlite3

from pdf_common import extract_textpage, file_sha256, open_pdf


SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    title TEXT NOT NULL,
    edition TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    pages INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS page_log (
    source_id TEXT NOT NULL,
    pdf_page INTEGER NOT NULL,
    page_label TEXT,
    extraction TEXT NOT NULL,
    warnings TEXT NOT NULL,
    chunk_count INTEGER NOT NULL,
    PRIMARY KEY (source_id, pdf_page)
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
    source_id UNINDEXED, pdf_page UNINDEXED, page_label UNINDEXED,
    chunk_no UNINDEXED, extraction UNINDEXED, body,
    tokenize='unicode61'
);
"""


def connect(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def page_chunks(text: str, max_words: int = 220, overlap: int = 35):
    """Page-local windows, preserving word sequence; never span PDF pages."""
    if max_words <= 0 or not 0 <= overlap < max_words:
        raise ValueError("Require max_words > 0 and 0 <= overlap < max_words")
    words = text.split()
    start = 0
    while start < len(words):
        end = min(len(words), start + max_words)
        yield " ".join(words[start:end])
        if end == len(words):
            break
        start = end - overlap


def index_pdf(args):
    path = Path(args.pdf)
    sha = file_sha256(path)
    # Metadata is user-declared; do not infer a standard's edition from OCR.
    source_id = args.source_id or sha[:16]
    con = connect(Path(args.db))
    pages, all_warnings = [], []
    try:
        with open_pdf(path) as doc, con:
            existing = con.execute("SELECT sha256 FROM sources WHERE source_id = ?", (source_id,)).fetchone()
            if existing and existing["sha256"] != sha and not args.replace:
                raise ValueError("Source ID already belongs to a different file. Use a new ID or --replace explicitly.")
            con.execute("DELETE FROM chunks WHERE source_id = ?", (source_id,))
            con.execute("DELETE FROM page_log WHERE source_id = ?", (source_id,))
            con.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?,?)",
                        (source_id, path.name, args.title, args.edition, sha, len(doc)))
            for page in doc:
                tp, extraction, warnings = extract_textpage(page, args.ocr, args.language, args.tessdata)
                body = page.get_text("text", textpage=tp, sort=True)
                pdf_page = page.number + 1
                label = page.get_label() or None
                parts = list(page_chunks(body, args.max_words, args.overlap))
                if not parts:
                    warnings.append("No text indexed; inspect the original page visually.")
                con.executemany("INSERT INTO chunks VALUES (?,?,?,?,?,?)",
                                [(source_id, pdf_page, label, i, extraction, chunk)
                                 for i, chunk in enumerate(parts, 1)])
                con.execute("INSERT INTO page_log VALUES (?,?,?,?,?,?)",
                            (source_id, pdf_page, label, extraction, json.dumps(warnings), len(parts)))
                pages.append({"pdf_page": pdf_page, "chunks": len(parts), "extraction": extraction})
                all_warnings.extend({"pdf_page": pdf_page, "warning": w} for w in warnings)
    finally:
        con.close()
    return {"source_id": source_id, "title": args.title, "edition": args.edition,
            "sha256": sha, "pages": len(pages), "chunks": sum(p["chunks"] for p in pages),
            "page_log": pages, "warnings": all_warnings}


def fts_query(query):
    # Escape user text as literal words; do not interpret arbitrary FTS syntax.
    tokens = re.findall(r"[^\W_]+", query, flags=re.UNICODE)
    if not tokens:
        raise ValueError("Enter at least one searchable word.")
    return " OR ".join('"' + token + '"' for token in dict.fromkeys(tokens))


def search(args):
    db = Path(args.db)
    if not db.exists():
        raise FileNotFoundError(f"Index does not exist: {db}")
    if not 1 <= args.limit <= 100:
        raise ValueError("--limit must be between 1 and 100.")
    with connect(db) as con:
        sql = """SELECT c.source_id, s.title, s.edition, s.filename, s.sha256,
                        c.pdf_page, c.page_label, c.chunk_no, c.extraction,
                        c.body, bm25(chunks) AS rank
                 FROM chunks c JOIN sources s ON c.source_id = s.source_id
                 WHERE chunks MATCH ?"""
        params = [fts_query(args.query)]
        if args.source_id:
            sql += " AND s.source_id = ?"; params.append(args.source_id)
        if args.edition:
            sql += " AND s.edition = ?"; params.append(args.edition)
        sql += " ORDER BY rank, c.source_id, c.pdf_page, c.chunk_no LIMIT ?"
        params.append(args.limit)
        rows = con.execute(sql, params).fetchall()
    return [{"citation_id": f"{r['source_id']}:p{r['pdf_page']}:c{r['chunk_no']}",
             **dict(r), "citation_note": "PDF file page, not necessarily printed standard page or clause number"}
            for r in rows]


def list_sources(args):
    db = Path(args.db)
    if not db.exists():
        raise FileNotFoundError(f"Index does not exist: {db}")
    with connect(db) as con:
        return [dict(r) for r in con.execute("SELECT * FROM sources ORDER BY title, edition, source_id")]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="standards.sqlite", help="Local SQLite database")
    sub = p.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("index")
    ingest.add_argument("pdf")
    ingest.add_argument("--title", required=True)
    ingest.add_argument("--edition", required=True)
    ingest.add_argument("--source-id", help="Unique ID, e.g. y145-2018")
    ingest.add_argument("--replace", action="store_true")
    ingest.add_argument("--max-words", type=int, default=220)
    ingest.add_argument("--overlap", type=int, default=35)
    ingest.add_argument("--ocr", choices=["off", "auto", "always"], default="auto")
    ingest.add_argument("--language", default="eng")
    ingest.add_argument("--tessdata", help="Optional Tesseract language-data directory")
    ingest.set_defaults(func=index_pdf)
    lookup = sub.add_parser("search")
    lookup.add_argument("query")
    lookup.add_argument("--source-id")
    lookup.add_argument("--edition")
    lookup.add_argument("--limit", type=int, default=5)
    lookup.set_defaults(func=search)
    sub.add_parser("list").set_defaults(func=list_sources)
    args = p.parse_args(argv)
    print(json.dumps(args.func(args), indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
