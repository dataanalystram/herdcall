"""Deterministic rules: the medicine table, withdrawal dates and legal deadlines.

Nothing here is decided by a language model.  The medicine table is a
hand-checked copy of section 3.12 of each product's HPRA SPC (see
``data/medicines.json``).

Calf deadlines follow S.I. No. 254/2023 (which revoked S.I. No. 77/2009 on
13 May 2023) and Implementing Regulation (EU) 2021/520: tag within 20 days of
birth, or before the calf leaves its holding of birth if that is sooner; send the
birth registration within 7 days of tagging.  DAFM also states a calf "must be
registered within 27 days of its birth".  HerdCall uses the earlier of the two
registration dates (conservative reading, see research/facts.md L2-L3).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Dublin")
TAG_DAYS = 20
REGISTER_DAYS = 27
REGISTER_AFTER_TAG_DAYS = 7
DEFAULT_MILKINGS = (time(7, 0), time(17, 0))

DATA = Path(__file__).parent / "data" / "medicines.json"


@dataclass(frozen=True)
class Medicine:
    id: str
    name: str
    spoken: str
    licence: str
    active: str
    kind: str
    pom: bool
    meat_days: int
    milk_status: str  # withdrawal | not_authorised | zero
    milk_hours: int | None
    milk_milkings: int | None
    spc_text: str
    spc_url: str
    aliases: tuple[str, ...]


@lru_cache(maxsize=1)
def medicines() -> dict[str, Medicine]:
    raw = json.loads(DATA.read_text(encoding="utf-8"))
    out: dict[str, Medicine] = {}
    for p in raw["products"]:
        out[p["id"]] = Medicine(
            id=p["id"], name=p["name"], spoken=p["spoken"], licence=p["licence"],
            active=p["active"], kind=p["kind"], pom=bool(p["pom"]),
            meat_days=int(p["meat_days"]), milk_status=p["milk"]["status"],
            milk_hours=p["milk"]["hours"], milk_milkings=p["milk"]["milkings"],
            spc_text=p["spc_text"], spc_url=p["spc_url"], aliases=tuple(p["aliases"]),
        )
    return out


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", s.lower()).strip()


def find_medicine(spoken: str) -> Medicine | None:
    """Match a spoken product name against the table (longest alias wins)."""
    text = f" {_norm(spoken)} "
    best: tuple[int, Medicine] | None = None
    for med in medicines().values():
        for alias in med.aliases + (med.id.replace("_", " "),):
            a = f" {_norm(alias)} "
            if a in text and (best is None or len(a) > best[0]):
                best = (len(a), med)
    return best[1] if best else None


@dataclass(frozen=True)
class Withdrawal:
    medicine_id: str
    last_dose_at: datetime  # withdrawal is counted from here
    meat_clear_on: date  # first day the animal may be slaughtered for food
    milk_status: str  # withdrawal | not_authorised | zero
    milk_clear_at: datetime | None  # first milking that may go in the tank
    milk_clear_milking_no: int | None
    basis: str  # human readable: which SPC rule was applied


def milkings_after(start: datetime, n: int, times: tuple[time, ...] = DEFAULT_MILKINGS) -> datetime:
    """The n-th milking strictly after ``start`` (1-based)."""
    if n < 1:
        raise ValueError("n must be >= 1")
    start = start.astimezone(TZ)
    day = start.date()
    count = 0
    while True:
        for t in sorted(times):
            slot = datetime.combine(day, t, tzinfo=TZ)
            if slot > start:
                count += 1
                if count == n:
                    return slot
        day += timedelta(days=1)


def first_milking_at_or_after(moment: datetime, times: tuple[time, ...] = DEFAULT_MILKINGS) -> tuple[datetime, int]:
    """First milking at/after ``moment``; also its index counted from ``moment``'s day."""
    moment = moment.astimezone(TZ)
    day = moment.date()
    while True:
        for t in sorted(times):
            slot = datetime.combine(day, t, tzinfo=TZ)
            if slot >= moment:
                return slot, 0
        day += timedelta(days=1)


def compute_withdrawal(med: Medicine, administered_at: datetime,
                       milking_times: tuple[time, ...] = DEFAULT_MILKINGS, course_days: int = 1) -> Withdrawal:
    """Withdrawal end dates, counted from the LAST administration of the course.

    ``administered_at`` is the first administration; a course of ``course_days``
    daily doses ends ``course_days - 1`` days later at the same time of day.
    """
    if administered_at.tzinfo is None:
        raise ValueError("administered_at must be timezone-aware")
    if course_days < 1 or course_days > 14:
        raise ValueError("course_days must be 1..14")
    at = administered_at.astimezone(TZ) + timedelta(days=course_days - 1)
    meat_clear = at.date() + timedelta(days=med.meat_days)
    milk_at: datetime | None = None
    milk_no: int | None = None
    if med.milk_status == "withdrawal":
        assert med.milk_hours is not None  # noqa: S101 - table invariant
        if med.milk_milkings and len(milking_times) == 2:
            # SPC names the milking explicitly for twice-daily herds
            milk_no = med.milk_milkings
            milk_at = milkings_after(at, milk_no, milking_times)
            # never earlier than the hour-based period
            floor, _ = first_milking_at_or_after(at + timedelta(hours=med.milk_hours), milking_times)
            if floor > milk_at:
                milk_at = floor
            basis = f"milk from the {milk_no}th milking (twice-daily) per SPC; meat {med.meat_days} days"
        else:
            milk_at, _ = first_milking_at_or_after(at + timedelta(hours=med.milk_hours), milking_times)
            basis = f"milk {med.milk_hours} h then next milking; meat {med.meat_days} days"
    elif med.milk_status == "zero":
        milk_at = at
        basis = "zero milk withdrawal; meat %d days" % med.meat_days
    else:
        basis = f"not authorised for cows producing milk for human consumption; meat {med.meat_days} days"
    return Withdrawal(med.id, at, meat_clear, med.milk_status, milk_at, milk_no, basis)


def calf_deadlines(dob: date, tagged_on: date | None = None,
                   leaves_on: date | None = None) -> tuple[date, date]:
    """(tag_by, register_by) for a calf born on ``dob``.

    tag_by = dob + 20 days, or the day it leaves the holding of birth if earlier.
    register_by = the earlier of dob + 27 days and tagged_on + 7 days.
    """
    tag_by = dob + timedelta(days=TAG_DAYS)
    if leaves_on is not None and leaves_on < tag_by:
        tag_by = leaves_on
    register_by = dob + timedelta(days=REGISTER_DAYS)
    if tagged_on is not None:
        register_by = min(register_by, tagged_on + timedelta(days=REGISTER_AFTER_TAG_DAYS))
    return tag_by, register_by


def reminder_day(deadline: date, lead_days: int = 2) -> date:
    return deadline - timedelta(days=lead_days)


WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def say_date(d: date, today: date | None = None) -> str:
    """'the 19th', 'Friday the 8th', 'the 2nd of February' depending on distance."""
    from .numbers import ordinal

    today = today or datetime.now(TZ).date()
    if d == today:
        return "today"
    if d == today + timedelta(days=1):
        return "tomorrow"
    if 0 < (d - today).days < 7:
        return f"{WEEKDAYS[d.weekday()]} the {ordinal(d.day)}"
    if d.month == today.month and d.year == today.year:
        return f"the {ordinal(d.day)}"
    return f"the {ordinal(d.day)} of {MONTHS[d.month - 1]}"


def say_milking(dt: datetime, today: date | None = None) -> str:
    """'tomorrow morning', 'Friday evening', 'the 9th of January, morning'."""
    local = dt.astimezone(TZ) if dt.tzinfo else dt.replace(tzinfo=TZ)
    today = today or datetime.now(TZ).date()
    part = "morning" if local.hour < 12 else "evening"
    d = local.date()
    if d == today:
        return "this morning" if part == "morning" else "this evening"
    if d == today + timedelta(days=1):
        return f"tomorrow {part}"
    if 0 < (d - today).days < 7:
        return f"{WEEKDAYS[d.weekday()]} {part}"
    return f"{say_date(d, today)}, {part}"
