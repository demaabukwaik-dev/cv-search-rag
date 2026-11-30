"""The code decides: the verdict for each candidate, the person the request names,
and what the answer could not cover. Gemini only reads and checks."""

import re

from src.experience import check
from src.schemas import Candidate


# a check's status, as Gemini writes it
NOT_MET = "not met"
PARTLY_MET = "partly met"

# a candidate's verdict
FULL = "full"
PARTIAL = "partial"
NONE = "none"

# the order candidates are shown in: full fits first, then partial, then none
FIT_ORDER = {FULL: 0, PARTIAL: 1, NONE: 2}

# kinds that answer about the current list, with no new search
NO_SEARCH = ("follow_up", "explain")

# a source number Gemini already wrote inside a reason, such as [2] or [2, 3]
CITATION = re.compile(r"\[\d")


def say(arabic, en, ar):
    """The message in the question's language."""
    if arabic:
        return ar
    return en


def format_reason(k):
    """One check's reason, with its part numbers added unless Gemini already wrote them in it."""
    if not k.parts or CITATION.search(k.reason):
        return k.reason
    return f"{k.reason} {k.parts}"


def own_parts(parts, excerpts, name):
    """Part numbers that belong to this candidate's own CV only."""
    own = set()
    for n in parts:
        in_range = 0 < n <= len(excerpts)
        if in_range and excerpts[n - 1]["title"] == name:
            own.add(n)
    return sorted(own)


def judge(one, conditions, excerpts, ask):
    """One candidate: the verdict from Gemini's checks, then the years
    (the worse of the two wins), then only sources from this candidate's own CV."""

    # Gemini's checks: their reasons, statuses and sources
    reasons = []
    statuses = []
    parts = []
    for k in one.checks:
        reasons.append(format_reason(k))
        statuses.append(k.status)
        parts.extend(k.parts)

    # the verdict from the checks
    if NOT_MET in statuses:
        fit = NONE          # a requirement not met: not a fit
    elif PARTLY_MET in statuses:
        fit = PARTIAL       # a degree still in progress
    else:
        fit = FULL

    # the years, counted by the code; 0 is a real limit ("less than a year" is max_years = 0)
    if conditions.min_years is not None or conditions.max_years is not None:
        years_fit, line = check(one.jobs, conditions.min_years, conditions.max_years,
                                ask.today, ask.arabic)
        reasons.append(line)
        fit = max(fit, years_fit, key=FIT_ORDER.get)    # the worse of the two
        for job in one.jobs:
            parts.append(job.part)

    # only sources from this candidate's own CV
    return Candidate(name=one.name, reasons=reasons, fit=fit,
                     citations=own_parts(parts, excerpts, one.name))


def named_missing(arabic):
    """The person the request names is not among the CVs read."""
    return say(arabic,
               en="The person named in the request is not among the candidates.",
               ar="الشخص المذكور في الطلب غير موجود بين المرشحين.")


def limits(candidates, people, kind, ask):
    """What the answer could not cover, to say instead of pretending every CV was checked."""
    fitting = [c for c in candidates if c.fit != NONE]

    # nobody fits: say where we looked
    if not fitting:
        if kind in NO_SEARCH:
            return say(ask.arabic,
                       en="None of the current candidates fits.",
                       ar="لا يوجد مرشح مناسب بين المرشحين الحاليين.")
        if kind == "add":
            return say(ask.arabic,
                       en="None of the new candidates fits.",
                       ar="لا يوجد مرشح مناسب بين المرشحين الجدد.")
        if ask.arabic:
            joined = "، ".join(ask.fields)
        else:
            joined = ", ".join(ask.fields)
        return say(ask.arabic,
                   en=f"No candidate fits within the selected fields: {joined}.",
                   ar=f"لا يوجد مرشح مناسب ضمن المجالات المختارة: {joined}.")

    # every CV read fits after a search: more may fit beyond the closest ones
    if kind not in NO_SEARCH and len(fitting) == len(people):
        return say(ask.arabic,
                   en=f"Only the {len(people)} closest CVs were checked; more candidates may fit.",
                   ar=f"فُحصت أقرب {len(people)} سير فقط، وقد يوجد مرشحون مناسبون آخرون.")

    return None


def decide(ask, kind, result, excerpts, scores, people):
    """Gemini's checks, turned into the candidates to show and the message above them.
    Gemini's conditions are copied when something changes, never changed in place."""
    conditions = result.conditions

    # a written answer only when the small call asked for one
    if kind != "explain":
        conditions = conditions.model_copy(update={"reply": None})

    # a written answer, or a message from Gemini (a refusal or a question back): nothing to rank
    if conditions.reply or conditions.message:
        return conditions, []

    # each candidate's verdict; a match needs a source, "not a fit" must be one of the CVs read
    candidates = []
    for one in result.candidates:
        c = judge(one, conditions, excerpts, ask)
        if c.citations or (c.fit == NONE and c.name in scores):
            candidates.append(c)
    candidates.sort(key=lambda c: FIT_ORDER[c.fit])

    # a person named in the request: only them, or nobody if they are not among the CVs read
    if conditions.named_person:
        if conditions.named_candidate not in scores:
            message = named_missing(ask.arabic)
            return conditions.model_copy(update={"message": message}), []
        candidates = [c for c in candidates if c.name == conditions.named_candidate]
        return conditions, candidates

    # what the answer could not cover
    message = limits(candidates, people, kind, ask)
    return conditions.model_copy(update={"message": message}), candidates