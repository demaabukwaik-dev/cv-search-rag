"""One Gemini client for the whole app, and one way to call it."""
import os
import time
from google import genai
from google.genai import errors, types

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"],
                      http_options=types.HttpOptions(timeout=30_000))   # give up after 30 seconds

RETRIES = 3   # tries when Gemini is busy (503)

NOT_RUN = {"sent": None, "received": None, "seconds": None}   # a call that did not run: saved as NULL


def generate(model, prompt, schema):
    """One call that returns JSON in the shape of schema.
    Returns (response, use): use has the call's tokens and time, retries included."""
    start = time.perf_counter()
    for attempt in range(RETRIES):
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json",
                                                   response_schema=schema,
                                                   temperature=0),
            )
            break
        except errors.ServerError:
            if attempt == RETRIES - 1:
                raise                 # still busy after the last try
            time.sleep(2)

    use = {"sent": response.usage_metadata.prompt_token_count or 0,
           "received": response.usage_metadata.candidates_token_count or 0,
           "seconds": round(time.perf_counter() - start, 1)}
    return response, use