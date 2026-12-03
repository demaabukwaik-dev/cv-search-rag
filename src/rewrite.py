"""The small call: decides what a new question needs, and writes the search text."""
from config import settings
from src.enums import Kind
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
        return Kind.NEW_TOPIC, question, NOT_RUN    # the call failed: search the question as written

    result = response.parsed
    if result is None:
        return Kind.NEW_TOPIC, question, use

    if result.kind == Kind.EXPLAIN:
        return Kind.EXPLAIN, None, use        # no search: the current list

    if result.kind == Kind.FOLLOW_UP:
        text = (result.search_text or "").strip()
        if not text or len(text) > MAX_SEARCH_TEXT:
            text = question                # the question as written, like before
        return Kind.FOLLOW_UP, text, use      # no search: the current list, checked on the whole request

    if result.kind == Kind.NEW_TOPIC:
        return Kind.NEW_TOPIC, question, use        # searched as written

    # refine and add: use the written text, unless it is empty or too long
    text = (result.search_text or "").strip()
    if not text or len(text) > MAX_SEARCH_TEXT:
        text = question
    return Kind(result.kind), text, use