"""Years of experience: Gemini lists the jobs, this code counts them."""
from pydantic import BaseModel
from src.enums import Fit
from src.messages import say


class Job(BaseModel):
    title: str
    start: str           # "2023" or "2023-07"
    end: str | None      # empty = still working there
    internship: bool
    part: int            # the CV part it was read from


def month_number(date, today):
    """Turn a date into a number of months, so two dates can be subtracted.
    An empty end, or a word such as "Present", is the current month."""
    date = (date or "").strip()
    if not date or not date[0].isdigit():     # still working there
        return today.year * 12 + today.month
    if "-" in date:                           # "2023-07"
        year, month = date.split("-")[:2]
    else:                                     # "2023": counts from January
        year, month = date, 1
    return int(year) * 12 + int(month)


def count_years(jobs, today):
    """Count the months worked. A month with two jobs is counted once."""
    months_worked = set()
    for job in jobs:
        first = month_number(job.start, today)
        last = month_number(job.end, today)
        months_worked.update(range(first, last))
    return round(len(months_worked) / 12, 1)

def check(jobs, min_years, max_years, today, arabic):
    """Return (fit, reason)."""
    # 1. every job, without internships
    counted = [job for job in jobs if not job.internship]

    # 2. count the years
    try:
        years = count_years(counted, today)
    except ValueError:
        return Fit.PARTIAL, say("unreadable", arabic)

    # 3. compare with the limits
    gap = 0
    note = ""

    if min_years and years < min_years:
        gap = min_years - years
        note = say("below", arabic, n=min_years, gap=f"{gap:g}")

    if max_years and years > max_years:
        gap = years - max_years
        note = say("above", arabic, n=max_years, gap=f"{gap:g}")

    if gap == 0:
        fit = Fit.FULL
    elif gap <= 1:
        fit = Fit.PARTIAL
    else:
        fit = Fit.NONE

    # 4. write the reason: the years, then one line per job
    parts = sorted(set(job.part for job in jobs))          # the CV parts, printed like [12, 13]
    reason = say("years", arabic, y=f"{years:g}") + note + f" {parts}."
    for job in jobs:
        end = job.end or say("now", arabic)
        reason += f"\n{job.title}: {job.start} – {end}"
        if job.internship:
            reason += " (" + say("intern", arabic) + ")"

    return fit, reason