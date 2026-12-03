"""The small call: decides what a new question needs, and writes the search text."""
from config import settings
from src.prompts.rewrite_prompt import REWRITE_PROMPT
from src.schemas import Rewrite
from src.services.gemini import generate, NOT_RUN

MAX_SEARCH_TEXT = 500   # characters; longer means something went wrong


def rewrite(question, history):
    """Returns (kind, search_text, use). search_text is what to search, or None for follow_up;
    use is the call's tokens and time."""
    try:
        response, use = generate(settings.REWRITE_MODEL,
                                 REWRITE_PROMPT.format(history=history, question=question),
                                 Rewrite)
    except Exception as e:
        print("rewrite failed:", e)
        return "new_topic", question, NOT_RUN    # the call failed: search the question as written

    result = response.parsed
    if result is None:
        return "new_topic", question, use
    
    if result.kind == "explain":
        return "explain", None, use        # no search: the current list

    if result.kind == "follow_up":
        text = (result.search_text or "").strip()
        if not text or len(text) > MAX_SEARCH_TEXT:
            text = question                # the question as written, like before
        return "follow_up", text, use      # no search: the current list, checked on the whole request

    if result.kind == "new_topic":
        return "new_topic", question, use        # searched as written

    # refine and add: use the written text, unless it is empty or too long
    text = (result.search_text or "").strip()
    if not text or len(text) > MAX_SEARCH_TEXT:
        text = question
    return result.kind, text, use