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
    milk_status: str  # withdrawal | not_authorised | zero | dry_cow
    milk_hours: int | None
    milk_milkings: int | None
    spc_text: str
    spc_url: str
    aliases: tuple[str, ...]
    brand: str = ""
    form: str = ""  # injection | spray | pour_on | tube | bolus | drench
    caveat: str = ""  # spoken after the read-back when the cow is in milk
    basis_note: str = ""
    milk_min_days: int | None = None  # dry_cow: never before this many days (+ milk_hours) after treatment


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
            brand=p.get("brand", ""), form=p.get("form", ""), caveat=p.get("caveat", ""),
            basis_note=p.get("basis_note", ""), milk_min_days=p["milk"].get("min_days"),
        )
    return out


@lru_cache(maxsize=1)
def _other_forms() -> frozenset[str]:
    """Products whose brand also comes in a form not on the list (json 'other_forms')."""
    raw = json.loads(DATA.read_text(encoding="utf-8"))
    return frozenset(p["id"] for p in raw["products"] if p.get("other_forms"))


@lru_cache(maxsize=1)
def _bare_brands() -> frozenset[str]:
    """Brand names on their own ('cepravin', 'excenel'): a product alias that is just the brand."""
    raw = json.loads(DATA.read_text(encoding="utf-8"))
    return frozenset(_norm(b) for b in raw.get("brands", {})) | frozenset(
        _norm(w) for words in raw.get("brands", {}).values() for w in words)


@lru_cache(maxsize=1)
def _brand_table() -> tuple[dict[str, tuple[str, ...]], dict[str, tuple[str, ...]]]:
    """(brand alias -> product ids of that brand, generic alias -> product ids)."""
    raw = json.loads(DATA.read_text(encoding="utf-8"))
    by_brand: dict[str, list[str]] = {}
    for m in medicines().values():
        by_brand.setdefault(m.brand, []).append(m.id)
    aliases: dict[str, tuple[str, ...]] = {}
    for brand, words in raw.get("brands", {}).items():
        for w in list(words) + [brand]:
            aliases[_norm(w)] = tuple(by_brand.get(brand, ()))
    generic = {_norm(k): tuple(v) for k, v in raw.get("generic_aliases", {}).items()}
    return aliases, generic


FORM_CUES: dict[str, str] = {
    "injection": r"\b(shot|shots|jab|jabbed|jabs|inject(ed|ion|able)?|needle|syringe|into the (muscle|neck)|under the skin|in the neck|bottle)\b",
    "spray": r"\b(spray|sprayed|spraying|aerosol|can of|the can)\b",
    "pour_on": r"\b(pour[ -]?on|poured|pour it|along (her|his|the) back)\b",
    "tube": r"\b(tube|tubes|tubed|intramammary|teat|quarter|dry cow|dried (her )?off|drying off)\b",
    "bolus": r"\b(bolus|boluses|tablet|tablets|pill)\b",
    "drench": r"\b(drench|drenched|by mouth|oral)\b",
}
STRENGTH_CUES: list[tuple[str, str]] = [
    # (what the farmer said, what the product name must contain)
    (r"\b(300|three hundred)\b", r"\b300\b"),
    (r"\b(200|two hundred)\b", r"\b200\b"),
    (r"\b(la|l a|long acting)\b", r"\bLA\b"),
    (r"\b(10|ten) (percent|per cent)\b|\b10\b", r"\b10 ?%"),
    (r"\b(150|one fifty|ordinary|short acting|plain)\b", r"^(?!.*\bLA\b).*\b150\b"),
]


def form_cues(text: str) -> set[str]:
    t = " " + _norm(text) + " "
    return {f for f, pat in FORM_CUES.items() if re.search(pat, t)}


def narrow(options: tuple[str, ...] | list[str], text: str) -> list[str]:
    """Keep the options the farmer's words point at (form first, then strength). Never widens."""
    meds = medicines()
    opts = [o for o in options if o in meds]
    forms = form_cues(text)
    if forms:
        by_form = [o for o in opts if meds[o].form in forms]
        if by_form:
            opts = by_form
    t = " " + _norm(text) + " "
    for pat, name_pat in STRENGTH_CUES:
        if re.search(pat, t):
            hit = [o for o in opts if re.search(name_pat, meds[o].name)]
            if hit and len(hit) < len(opts):
                opts = hit
    return opts


@dataclass(frozen=True)
class MedMatch:
    """What a spoken product name resolves to: one medicine, or a short list to ask about."""

    options: tuple[str, ...]
    brand: str

    @property
    def medicine(self) -> "Medicine | None":
        return medicines()[self.options[0]] if len(self.options) == 1 else None


def match_medicine(spoken: str, context: str = "") -> MedMatch | None:
    """Resolve a product by name. A brand that comes in several forms (Engemycin injection vs spray)
    resolves only when the words say which ('a shot of', 'sprayed', '300'); otherwise the options are
    returned so the dialogue asks. A specific name that contradicts the stated form ('a shot of
    Engemycin spray') is treated as ambiguous rather than trusted."""
    text = f" {_norm(spoken)} "
    cue_text = f"{spoken} {context}"
    meds = medicines()
    best: tuple[int, Medicine, str] | None = None
    for med in meds.values():
        for alias in med.aliases + (med.id.replace("_", " "),):
            a = f" {_norm(alias)} "
            if a in text and (best is None or len(a) > best[0]):
                best = (len(a), med, a)
    brands, generic = _brand_table()
    brand_hit: tuple[int, tuple[str, ...]] | None = None
    for alias, ids in list(brands.items()) + list(generic.items()):
        a = f" {alias} "
        if ids and a in text and (brand_hit is None or len(a) > brand_hit[0]):
            brand_hit = (len(a), ids)
    if best and (brand_hit is None or best[0] >= brand_hit[0]):
        med = best[1]
        siblings = tuple(m.id for m in meds.values() if m.brand == med.brand) if med.brand else (med.id,)
        outside = (text.replace(best[2], " ", 1) + " " + _norm(context))  # words other than the name itself
        forms = form_cues(outside)
        if forms and med.form and med.form not in forms and len(siblings) > 1:
            # 'a shot of Engemycin spray': the words contradict the name, so ask rather than pick
            return MedMatch(siblings, med.brand)
        if forms and med.form and med.form not in forms and best[2].strip() in _bare_brands():
            # 'Noroclav injection' when only the Noroclav TUBE is on the list: not this product, never guessed
            return None
        return MedMatch((med.id,), med.brand)
    if brand_hit:
        ids = brand_hit[1]
        forms = form_cues(cue_text)
        if forms and len(ids) == 1 and meds[ids[0]].form and meds[ids[0]].form not in forms:
            return None  # the only product of this brand on the list is another form: unknown, not a guess
        if not forms and len(ids) == 1 and ids[0] in _other_forms():
            return None  # a bare brand that is also sold in a form HerdCall doesn't carry (Noroclav injection)
        opts = narrow(ids, cue_text) if len(ids) > 1 else list(ids)
        brand = meds[ids[0]].brand if len(ids) and len({meds[i].brand for i in ids}) == 1 else ""
        return MedMatch(tuple(opts), brand)
    return None


def product_slot(spoken: str, context: str = "") -> str | None:
    """Slot value for a product: a medicine id, '#id1|id2' when HerdCall must ask which, or None."""
    m = match_medicine(spoken, context)
    if m is None:
        return None
    return m.options[0] if len(m.options) == 1 else "#" + "|".join(m.options)


def which_question(options: tuple[str, ...] | list[str]) -> str:
    """'Was that the Engemycin injection or the Engemycin spray?'"""
    meds = medicines()
    names = [meds[o].spoken for o in options if o in meds]
    if len(names) == 2:
        return f"Was that the {names[0]} or the {names[1]}?"
    return "Which one was it: " + ", ".join(names[:-1]) + f", or {names[-1]}?"


# ---------------------------------------------------------------- dose units by product form
# Intramammary tubes and boluses are counted, sprays are counted applications; injections, pour-ons and
# drenches are measured in ml. A tube is never "one mil".
COUNT_UNITS: dict[str, tuple[str, str]] = {"tube": ("tube", "tubes"), "bolus": ("bolus", "boluses"),
                                           "spray": ("spray", "sprays")}
MAX_COUNT = {"tube": 4, "bolus": 6, "spray": 10}  # per administration: four quarters, a few boluses
UNIT_WORDS = {"ml": ("mil", "mils")} | COUNT_UNITS


def unit_for(med: "Medicine | None") -> str:
    """The unit a dose of this product is recorded in: 'ml', 'tube', 'bolus' or 'spray'."""
    if med is None:
        return "ml"
    return med.form if med.form in COUNT_UNITS else "ml"


def say_quantity(qty: float, unit: str) -> str:
    """'thirty mils', 'one tube', 'two boluses', '2.5 mils'."""
    from .numbers import say_number

    one, many = UNIT_WORDS.get(unit, ("mil", "mils"))
    if float(qty).is_integer():
        n = int(qty)
        return f"{say_number(n)} {one if n == 1 else many}"
    return f"{qty:g} {many}"


def quantity_text(qty: float | None, unit: str | None) -> str:
    """Written form for the register, PDF and SMS: '30 ml', '1 tube', '2 boluses'."""
    if qty is None:
        return "-"
    unit = unit or "ml"
    if unit == "ml":
        return f"{qty:g} ml"
    one, many = COUNT_UNITS.get(unit, (unit, unit + "s"))
    return f"{qty:g} {one if qty == 1 else many}"


def short_spoken(med: "Medicine") -> str:
    """Product name for 'one tube of ...': the form word goes ('Cobactan tubes' -> 'Cobactan')."""
    return re.sub(r"\s+(tubes?|bolus(es)?|spray|pour-on|injection)$", "", med.spoken, flags=re.I) or med.spoken


def describe_withdrawal(med: "Medicine") -> str:
    """'Ketofen: milk zero, meat four days.' Spoken answer to 'how long is Ketofen', from the label table."""
    from .numbers import ordinal, say_number

    def span(hours: int) -> str:
        if hours % 24 == 0:
            d = hours // 24
            return f"{say_number(d)} day{'s' if d != 1 else ''}"
        return f"{say_number(hours)} hours"

    if med.milk_status == "withdrawal" and med.milk_hours:
        milk = f"milk {span(med.milk_hours)}"
        if med.milk_milkings:
            milk += f", from the {ordinal(med.milk_milkings)} milking"
    elif med.milk_status == "zero":
        milk = "milk zero"
    elif med.milk_status == "dry_cow" and med.milk_hours:
        milk = (f"milk out till {span(med.milk_hours)} after calving, and not before "
                f"{say_number(med.milk_min_days or 0)} days after the tube")
    else:
        milk = "not for cows giving milk for people"
    meat = "meat zero" if med.meat_days == 0 else f"meat {say_number(med.meat_days)} day{'s' if med.meat_days != 1 else ''}"
    return f"{med.spoken}: {milk}; {meat}."


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", s.lower()).strip()


def find_medicine(spoken: str, context: str = "") -> Medicine | None:
    """The one medicine a spoken name means, or None if unknown OR ambiguous (see ``match_medicine``)."""
    m = match_medicine(spoken, context)
    return m.medicine if m else None


@dataclass(frozen=True)
class Withdrawal:
    medicine_id: str
    last_dose_at: datetime  # withdrawal is counted from here
    meat_clear_on: date  # first day the animal may be slaughtered for food
    milk_status: str  # withdrawal | not_authorised | zero | dry_cow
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
    elif med.milk_status == "dry_cow":
        assert med.milk_hours is not None and med.milk_min_days is not None  # noqa: S101 - table invariant
        # earliest possible: min_days + hours after the last tube; the real date is milk_hours after calving
        milk_at, _ = first_milking_at_or_after(at + timedelta(days=med.milk_min_days, hours=med.milk_hours),
                                               milking_times)
        basis = (f"dry cow: milk from {med.milk_hours} h after calving and never before "
                 f"{med.milk_min_days} days + {med.milk_hours} h after treatment; meat {med.meat_days} days")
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
    if d == today - timedelta(days=1):
        return "yesterday"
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
