"""Herd queries shared by the dialogue, the dashboard API and the scheduler."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Animal, Event, Treatment
from .rules import TZ, calf_deadlines


def find_animal(s: Session, herd_id: int, mgmt_no: int) -> Animal | None:
    return s.scalars(
        select(Animal).where(Animal.herd_id == herd_id, Animal.mgmt_no == mgmt_no, Animal.status == "active")
    ).first()


def find_by_digits(s: Session, herd_id: int, digits: str) -> Animal | None:
    """DTMF: a management number, or the last 4 digits of the tag."""
    if not digits.isdigit() or len(digits) > 12:
        return None
    a = find_animal(s, herd_id, int(digits))
    if a:
        return a
    if len(digits) >= 4:
        for cand in s.scalars(select(Animal).where(Animal.herd_id == herd_id, Animal.status == "active")):
            if cand.tag and cand.tag.replace(" ", "").endswith(digits):
                return cand
    return None


def animal_label(a: Animal) -> str:
    if a.mgmt_no is not None:
        return str(a.mgmt_no)
    if a.dam_id:
        return f"calf {a.id}"
    return a.tag or f"#{a.id}"


@dataclass
class Due:
    kind: str  # tag | register | milk_clear | meat_clear
    due: date
    animal_id: int
    label: str
    detail: str

    def as_dict(self) -> dict:
        return {"kind": self.kind, "due": self.due.isoformat(), "animal_id": self.animal_id,
                "label": self.label, "detail": self.detail}


def active_withdrawals(s: Session, herd_id: int, now: datetime) -> list[Treatment]:
    today = now.astimezone(TZ).date()
    rows = s.scalars(select(Treatment).where(Treatment.herd_id == herd_id, Treatment.voided.is_(False))).all()
    out = []
    for t in rows:
        if t.meat_clear_on is None or t.milk_status == "check_label":
            out.append(t)  # product not in the verified table: open until the farmer completes it from the label
            continue
        milk_open = t.milk_status in ("withdrawal", "dry_cow") and t.milk_clear_at and _aware(t.milk_clear_at) > now
        if t.meat_clear_on > today or milk_open:
            out.append(t)
    return sorted(out, key=lambda t: t.meat_clear_on or date.max)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=TZ)


def due_items(s: Session, herd_id: int, now: datetime, days: int = 14) -> list[Due]:
    today = now.astimezone(TZ).date()
    horizon = today + timedelta(days=days)
    out: list[Due] = []
    calves = s.scalars(select(Animal).where(Animal.herd_id == herd_id, Animal.category == "calf",
                                            Animal.status == "active")).all()
    dams = {a.id: a for a in s.scalars(select(Animal).where(Animal.herd_id == herd_id)).all()}
    for c in calves:
        tag_by, reg_by = calf_deadlines(c.dob, tagged_on=c.tagged_on)
        dam = dams.get(c.dam_id) if c.dam_id else None
        label = f"{dam.mgmt_no}'s calf" if dam and dam.mgmt_no is not None else animal_label(c)
        if c.tagged_on is None and tag_by <= horizon:
            out.append(Due("tag", tag_by, c.id, label, "Tag within 20 days of birth"))
        if c.registered_on is None and reg_by <= horizon:
            out.append(Due("register", reg_by, c.id, label, "Register within 27 days of birth (or 7 days after tagging)"))
    for t in active_withdrawals(s, herd_id, now):
        a = dams.get(t.animal_id)
        label = animal_label(a) if a else str(t.animal_id)
        if t.milk_status in ("withdrawal", "dry_cow") and t.milk_clear_at and _aware(t.milk_clear_at).date() <= horizon \
                and _aware(t.milk_clear_at) > now:
            out.append(Due("milk_clear", _aware(t.milk_clear_at).astimezone(TZ).date(), t.animal_id, label,
                           f"Label milk withdrawal ends {_aware(t.milk_clear_at).astimezone(TZ):%a %H:%M}; test before tank ({t.product_name})"))
        if t.meat_clear_on is None:
            out.append(Due("check_label", today, t.animal_id, label,
                           f"{t.product_name}: not in HerdCall's label table; fill in the withdrawal from the box"))
            continue
        if today < t.meat_clear_on <= horizon:
            out.append(Due("meat_clear", t.meat_clear_on, t.animal_id, label,
                           f"Clear for slaughter ({t.product_name})"))
    return sorted(out, key=lambda d: (d.due, d.kind))


def events_for_call(s: Session, call_id: int) -> list[Event]:
    return s.scalars(select(Event).where(Event.call_id == call_id).order_by(Event.id)).all()
