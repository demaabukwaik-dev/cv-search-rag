"""What Gemini returns, and what the app shows."""

from typing import Literal
from pydantic import BaseModel
from src.enums import CheckStatus, Fit
from src.experience import Job


# ---------- what Gemini returns ----------

class Check(BaseModel):
    """One requirement, checked on one CV."""
    reason: str
    status: CheckStatus
    parts: list[int]     # the CV parts it rests on; empty when the claim is that something is missing


class Checked(BaseModel):
    """One candidate: the checks only, no verdict."""
    name: str
    jobs: list[Job]
    checks: list[Check]


class Conditions(BaseModel):
    """The years asked for (the code counts them), the person the request names,
    and a message when there is nothing to rank."""
    min_years: int | None
    max_years: int | None
    named_person: str | None      # a person the request names, as written there
    named_candidate: str | None   # that person's name copied from the candidates, if they are one of them
    reply: str | None = None      # a written answer when the request compares, explains or asks for details
    message: str | None = None


class Result(BaseModel):
    conditions: Conditions       # read first, so the checks below can use them
    candidates: list[Checked]


class Rewrite(BaseModel):
    kind: Literal["follow_up", "explain", "new_topic", "refine", "add"]   # the Kind values without FIRST
    search_text: str | None
    keywords: list[str]



# ---------- what the app shows ----------


class Candidate(BaseModel):
    name: str
    reasons: list[str]
    fit: Fit
    citations: list[int]