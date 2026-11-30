"""Answer a recruiter's request:
1. memory: the earlier questions of this conversation, and what the new question needs
2. the CVs: the current list for a follow-up, only the new people for add, else a search
3. Gemini reads the request and checks each CV
4. the code decides the verdicts (src/verdict.py), and the answer is saved
"""
import os
import re
import time
from dataclasses import dataclass
from datetime import date
from typing import Callable

from src.cvs import number_cvs
from src.rewrite import rewrite
from src.memory.short_memory import save_conversation, save_message, load_messages, history_text
from src.prompts.answer_prompt import PROMPT
from src.schemas import Conditions, Result
from src.search import search, load_people
from src.services.gemini import generate, NOT_RUN
from src.verdict import decide


# read by the evaluation; changed only in record_last_call
last_usage = None   # tokens of the last Gemini call
last_raw = None     # Gemini's answer before the code changes it

MAX_LIST = 10       # the most candidates a conversation keeps after adding people
SEARCH_PAGE = 5     # the most new people one add brings, like a normal search


@dataclass
class Ask:
    """One question, and what every step of the answer needs to know about it."""
    question: str
    user_id: int
    fields: tuple
    earlier: list                 # the latest messages of this conversation, oldest first
    history: str                  # the same messages as text for Gemini
    today: date
    arabic: bool                  # the question is in Arabic: messages and reasons are written in Arabic
    on_step: Callable             # reports progress to the UI
    start: float                  # when the question arrived, for the total time
    conversation_id: int | None   # None until the first answer of a conversation is saved
    since: object                 # only CVs received since this time; None: any time

    @classmethod
    def new(cls, question, user_id, fields, conversation_id, on_step, since):
        """Build the context of a question: load its conversation, or start a new one."""
        start = time.perf_counter()
        earlier = load_messages(conversation_id, user_id) if conversation_id else []

        return cls(
            question=question,
            user_id=user_id,
            fields=fields,
            earlier=earlier,
            history=history_text(earlier),
            today=date.today(),
            arabic=bool(re.search(r"[؀-ۿ]", question)),
            on_step=on_step,
            start=start,
            # no messages, or the conversation is not this user's: start a new one
            conversation_id=conversation_id if earlier else None,
            since=since,
        )


@dataclass
class Reply:
    """The answer to one question: what the UI shows and the database keeps."""
    conditions: Conditions
    candidates: list
    excerpts: list
    scores: dict
    use: dict                     # the answer call's tokens and time; NOT_RUN when it did not run


def pick_cvs(ask, kind, search_text):
    """Which CVs Gemini reads, and which list is saved for the next question.
    Returns (to_read, the_list)."""

    # a new search: Gemini reads the results, and they become the list
    if kind in ("first", "new_topic", "refine"):
        found = search(search_text, ask.user_id, ask.fields, on_step=ask.on_step, since=ask.since)
        return found, found

    # the current list, from the last answer
    current = load_people(ask.earlier[-1]["document_ids"], ask.user_id, ask.fields, since=ask.since)

    # a follow-up or an explanation: Gemini reads the current list, and it stays the same
    if kind in ("follow_up", "explain"):
        return current, current

    # add, with the list full: nobody new to read
    if len(current) >= MAX_LIST:
        return [], current

    # add: search for new people only, and put them after the current ones
    room = min(SEARCH_PAGE, MAX_LIST - len(current))
    current_ids = [p["document_id"] for p in current]
    new = search(search_text, ask.user_id, ask.fields,
                 limit=room, on_step=ask.on_step, exclude=current_ids, since=ask.since)
    return new, current + new


def make_scores(people, earlier):
    """How close each person was: from this search, or kept from an earlier answer."""

    # the scores of every earlier answer, by name
    earlier_scores = {}
    for m in earlier:
        earlier_scores.update(m["answer"]["scores"])

    # found by this search: its own score; from the current list: the score it had before
    scores = {}
    for p in people:
        if "distance" in p:
            scores[p["title"]] = round(1 - p["distance"], 2)
        else:
            scores[p["title"]] = earlier_scores.get(p["title"])
    return scores


def list_message(arabic, full):
    """add with nobody new to read: the list is full, or the search found no more people."""
    if full:
        if arabic:
            return f"القائمة فيها {MAX_LIST} مرشحين، وهو الحد. ابدأ محادثة جديدة للبحث عن غيرهم."
        return f"The list already has {MAX_LIST} candidates, the limit. Start a new conversation to look for others."

    if arabic:
        return "لا يوجد مرشحون آخرون لهذا الطلب."
    return "There are no other candidates for this request."


def nothing_new(ask, the_list):
    """add with nobody new to read: no call to Gemini, only a message."""
    full = len(the_list) >= MAX_LIST
    conditions = Conditions(min_years=None, max_years=None,
                            named_person=None, named_candidate=None,
                            message=list_message(ask.arabic, full))
    return Reply(conditions, candidates=[], excerpts=[], scores={}, use=NOT_RUN)


def check_cvs(ask, request, kind, people):
    """Gemini reads the request and checks each CV, then the code decides."""
    excerpts, cvs = number_cvs(people)
    scores = make_scores(people, ask.earlier)

    ask.on_step("Reading the request and checking each CV...")
    response, use = ask_gemini(ask, request, kind, cvs)

    conditions, candidates = decide(ask, kind, response.parsed, excerpts, scores, people)
    return Reply(conditions, candidates, excerpts, scores, use)


def record_last_call(response):
    """Keep the last call's tokens, and Gemini's answer before the code changes it, for the evaluation."""
    global last_usage, last_raw
    last_usage = response.usage_metadata
    if response.parsed:
        last_raw = response.parsed.model_copy(deep=True)


# what the answer call does: the small call decided it, so Gemini never chooses between the two

CHECK_TASK = """Check the candidates. reply is null.
In Arabic, use short noun phrases, with no verb or pronoun for the candidate."""

EXPLAIN_TASK = ("Do not check the candidates: answer the request in reply and return no candidates. "
                "Take the requirements an earlier verdict was based on from the earlier conversation, "
                "and every fact from the CVs.")


def ask_gemini(ask, request, kind, cvs):
    """One call: Gemini reads the request, then checks every CV, or writes a reply for explain.
    Returns (response, the call's tokens and time)."""
    prompt = PROMPT.format(today=ask.today,
                           question=request,
                           history=ask.history,
                           cvs=cvs,
                           task=EXPLAIN_TASK if kind == "explain" else CHECK_TASK,
                           language="Arabic" if ask.arabic else "English")

    response, use = generate(os.environ["GENERATION_MODEL"], prompt, Result)
    record_last_call(response)
    return response, use


def save_answer(ask, kind, search_text, the_list, reply, rewrite_use):
    """Save the question with its answer, opening a conversation if needed.
    document_ids is the current list from now on. Returns the conversation id."""
    conversation_id = ask.conversation_id or save_conversation(ask.user_id)

    saved = {"conditions": reply.conditions.model_dump(),
             "candidates": [c.model_dump() for c in reply.candidates],
             "excerpts": reply.excerpts,
             "scores": reply.scores}

    save_message(conversation_id, {
        "question": ask.question,
        "kind": kind,
        "search_text": search_text,
        "document_ids": [p["document_id"] for p in the_list],
        "answer": saved,
        "input_tokens": reply.use["sent"],             # the answer call
        "output_tokens": reply.use["received"],
        "answer_seconds": reply.use["seconds"],
        "rewrite_input_tokens": rewrite_use["sent"],   # the small call
        "rewrite_output_tokens": rewrite_use["received"],
        "rewrite_seconds": rewrite_use["seconds"],
        "seconds": round(time.perf_counter() - ask.start, 1),   # the whole answer
    })
    return conversation_id


def answer(question, user_id, fields, on_step=lambda text: None, conversation_id=None, since=None):
    """The answer to one question: memory, retrieve, augment, generate, then the code decides.
    since: only CVs received since this time; None: any time."""
    ask = Ask.new(question, user_id, fields, conversation_id, on_step, since)

    # what the question needs: the first is searched as it is, after it the small call decides
    rewrite_use = NOT_RUN
    if ask.earlier:
        on_step("Reading the conversation...")
        kind, search_text, rewrite_use = rewrite(question, ask.history)
    else:
        kind, search_text = "first", question

    # the CVs Gemini reads, and the list kept for the next question
    to_read, the_list = pick_cvs(ask, kind, search_text)

    # the answer: Gemini checks the CVs, or only a message when add finds nobody new
    if kind == "add" and not to_read:
        reply = nothing_new(ask, the_list)
    else:
        reply = check_cvs(ask, search_text or question, kind, to_read)

    # save, and return what the UI shows
    conversation_id = save_answer(ask, kind, search_text, the_list, reply, rewrite_use)
    return reply.conditions, reply.candidates, reply.excerpts, reply.scores, conversation_id