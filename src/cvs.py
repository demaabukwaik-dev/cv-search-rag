"""The CVs as Gemini reads them: every part numbered [1], [2], ..., without contact details."""

import re
from psycopg.rows import dict_row
from src.services.db import get_connection

# phone numbers, emails and profile links: removed before the CVs are sent to Gemini
PRIVATE = re.compile(r"\S+@\S+|\+?\d(?:[\s-]?\d){8,}|\S*(linkedin|github)\.com\S*", re.IGNORECASE)


def load_chunks(ids):
    """Every part of each CV, in CV order: {document_id: [parts]}."""
    with get_connection() as conn:
        rows = conn.cursor(row_factory=dict_row).execute("""
            SELECT document_id, content, metadata->>'page' AS page, metadata->>'section' AS section
            FROM document_chunks
            WHERE document_id = ANY(%s) AND combination_id = (SELECT id FROM combinations WHERE selected)
            ORDER BY document_id, chunk_index""", (ids,)).fetchall()
    by_cv = {}
    for r in rows:
        by_cv.setdefault(r["document_id"], []).append(r)
    return by_cv


def number_cvs(people):
    """Every part of every CV gets a number. Returns the parts (to show as sources)
    and the text sent to Gemini (without contact details)."""
    by_cv = load_chunks([p["document_id"] for p in people])
    excerpts, cvs = [], ""
    for p in people:
        cvs += f"Candidate: {p['title']}\nField: {p['field']}\n\n"
        for ch in by_cv.get(p["document_id"], []):
            text = PRIVATE.sub('', ch["content"])   # without email, phone and profile links
            excerpts.append({"title": p["title"], "filename": p["filename"],"drive_file_id": p["drive_file_id"], "field": p["field"],
                             "page": ch["page"], "section": ch["section"], "context": text})
            cvs += f"[{len(excerpts)}] {text}\n\n"
    return excerpts, cvs