"""The fixed values the code checks. StrEnum: each value also equals its plain text."""
from enum import StrEnum


class Status(StrEnum):
    """Where a CV is in the intake."""
    PROCESSING = "processing"
    READY = "ready"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"
    REJECTED = "rejected"


class Kind(StrEnum):
    """What a question needs."""
    FIRST = "first"
    FOLLOW_UP = "follow_up"
    EXPLAIN = "explain"
    NEW_TOPIC = "new_topic"
    REFINE = "refine"
    ADD = "add"


class CheckStatus(StrEnum):
    """Gemini's check of one requirement."""
    MET = "met"
    PARTLY_MET = "partly met"
    NOT_MET = "not met"


class Fit(StrEnum):
    """The code's verdict on a candidate."""
    FULL = "full"
    PARTIAL = "partial"
    NONE = "none"


class Role(StrEnum):
    ADMIN = "admin"
    RECRUITER = "recruiter"
