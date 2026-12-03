"""Search: the request is searched by meaning and by its keywords, and one SQL query merges the two."""

from psycopg.rows import dict_row
from src.services.db import get_connection
from src.services.embedding import embed
from config import settings

RRF_K = 60   # the usual value; it makes being found by both searches count more than the place in one of them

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

# each candidate is ranked twice: by meaning (closest chunk) and by words (best matching chunk);
# the two places are merged with reciprocal rank fusion
SEARCH = f"""
    WITH allowed AS (
        SELECT c.document_id, c.embedding, c.content_words
        FROM document_chunks c
        JOIN documents d ON d.id = c.document_id
        JOIN fields f ON f.id = d.field_id
        WHERE {ALLOWED}
          AND NOT (d.id = ANY(%(exclude)s))
    ),

    by_meaning AS (
        SELECT document_id,
               MIN(embedding <=> %(vector)s::vector) AS distance
        FROM allowed
        GROUP BY document_id
    ),

    by_words AS (
        SELECT document_id,
               MAX(ts_rank(content_words, websearch_to_tsquery('english', %(words)s))) AS words_score
        FROM allowed
        WHERE content_words @@ websearch_to_tsquery('english', %(words)s)
        GROUP BY document_id
    ),

    meaning_places AS (
        SELECT document_id, distance, RANK() OVER (ORDER BY distance) AS place
        FROM by_meaning
    ),

    words_places AS (
        SELECT document_id, RANK() OVER (ORDER BY words_score DESC) AS place
        FROM by_words
    )

    SELECT d.id AS document_id,
           d.title,
           d.filename,
           d.drive_file_id,
           f.field_name AS field,
           m.distance

    FROM meaning_places m
    LEFT JOIN words_places w ON w.document_id = m.document_id
    JOIN documents d ON d.id = m.document_id
    JOIN fields f ON f.id = d.field_id

    ORDER BY 1.0 / (%(rrf_k)s + m.place) + COALESCE(1.0 / (%(rrf_k)s + w.place), 0) DESC,
             m.distance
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

def words_query(keywords):
    """The keywords as one search by words: each one as a phrase, and any of them may match."""
    return " OR ".join(f'"{word}"' for word in keywords)


def search(question, keywords, user_id, fields, limit=settings.SEARCH_LIMIT, on_step=lambda text: None, exclude=(), since=None):
    """The closest candidates to the request, by meaning and by words, without the ones in exclude"""
    on_step("Searching the CVs by meaning and by words...")
    vector = embed([question], kind="query")[0]
    params = {"vector": str(vector), "words": words_query(keywords), "rrf_k": RRF_K,
              "user_id": user_id, "fields": list(fields),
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