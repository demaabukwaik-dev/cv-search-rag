from google.genai import types
import time
from google.genai import errors

MAX_RETRIES = 5

from config import settings
from src.services.gemini import client

MODEL_NAME = settings.EMBEDDING_MODEL
DIMENSIONS = settings.EMBEDDING_DIMENSIONS
BATCH_SIZE = 32


def call_gemini(texts):
    for attempt in range(MAX_RETRIES):
        try:
            result = client.models.embed_content(
                model=MODEL_NAME,
                contents=[types.Content(parts=[types.Part.from_text(text=t)]) for t in texts],
                config=types.EmbedContentConfig(output_dimensionality=DIMENSIONS),
            )
            return [e.values for e in result.embeddings]
        except errors.ClientError as e:
            if e.code != 429 or attempt == MAX_RETRIES - 1:
                raise
            print("Gemini limit reached, waiting 60 seconds...")
            time.sleep(60)


def embed(texts, kind="document"):
    """kind="document" for CV chunks, kind="query" for questions."""
    if kind == "document":
        texts = ["title: none | text: " + t for t in texts]
    else:
        texts = ["task: search result | query: " + t for t in texts]

    vectors = []
    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start:start + BATCH_SIZE]
        vectors += call_gemini(batch)

    return vectors