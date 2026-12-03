"""Search: the request as it is becomes a vector, and one SQL query finds the closest candidates."""

from psycopg.rows import dict_row
from src.services.db import get_connection
from src.services.embedding import embed
from config import settings

# the CVs this user may see, in the fields they chose, received since the date they chose (None: any time)
ALLOWED = """
      c.combination_id = (SELECT id FROM combinations WHERE selected)
      AND c.embedding IS NOT NULL
      AND d.status = 'ready'

      AND ((SELECT role FROM users WHERE id = %(user_id)s) = 'admin'
           OR d.field_id IN (SELECT field_id FROM user_fields WHERE user_id = %(user_id)s))

      AND f.field_name = ANY(%(fields)s)

      AND (%(since)s::timestamptz IS NULL OR d.received_at >= %(since)s)
"""

# each candidate scored by their closest chunk
SEARCH = f"""
    SELECT d.id AS document_id,
           d.title,
           d.filename,
           d.drive_file_id,
           f.field_name AS field,
           MIN(c.embedding <=> %(vector)s::vector) AS distance

    FROM document_chunks c
    JOIN documents d ON d.id = c.document_id
    JOIN fields f ON f.id = d.field_id

    WHERE {ALLOWED}
      AND NOT (d.id = ANY(%(exclude)s))

    GROUP BY d.id, d.title, d.filename, d.drive_file_id, f.field_name
    ORDER BY distance
    LIMIT %(limit)s
"""

# the current list, by id, with the same permissions as the search
LOAD = f"""
    SELECT DISTINCT d.id AS document_id,
           d.title,
           d.filename,
           d.drive_file_id,
           f.field_name AS field

    FROM document_chunks c
    JOIN documents d ON d.id = c.document_id
    JOIN fields f ON f.id = d.field_id

    WHERE {ALLOWED}
      AND d.id = ANY(%(ids)s)
"""


def search(question, user_id, fields, limit=settings.SEARCH_LIMIT, on_step=lambda text: None, exclude=(), since=None):
    """The closest candidates to the request, without the ones in exclude"""
    on_step("Searching the CVs by meaning...")
    vector = embed([question], kind="query")[0]
    params = {"vector": str(vector), "user_id": user_id, "fields": list(fields),
              "limit": limit, "exclude": list(exclude), "since": since}
    with get_connection() as conn:
        cursor = conn.cursor(row_factory=dict_row)
        cursor.execute(SEARCH, params)
        return cursor.fetchall()


def load_people(document_ids, user_id, fields, since=None):
    """The current list for a follow-up, in its saved order. No search, so no distance."""
    params = {"ids": document_ids, "user_id": user_id, "fields": list(fields), "since": since}
    with get_connection() as conn:
        rows = conn.cursor(row_factory=dict_row).execute(LOAD, params).fetchall()
    rows.sort(key=lambda r: document_ids.index(r["document_id"]))
    return rows