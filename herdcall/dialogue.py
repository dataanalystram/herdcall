"""The conversation state machine.

States: ``idle`` (listening), ``collect`` (a record draft is missing fields),
``dtmf`` (waiting for keypad digits), ``ended``.

Every reply is built from templates and validated data. The brain labels the
utterance; this module decides what is saved and what is said.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable

from sqlalchemy.orm import sessionmaker

from .bus import Bus
from .db import Animal, Call, Event, Herd, ScheduledCall, Sms, Treatment
from .nlu import Context, Intent
from .numbers import ordinal, say_number
from .rules import TZ, calf_deadlines, compute_withdrawal, medicines, reminder_day, say_date, say_milking
from .service import active_withdrawals, due_items, find_animal, find_by_digits
from .sms import SmsSender, format_receipt, segments

REQUIRED = {
    "calving": ["dam", "calf_sex", "sire_breed"],
    "treatment": ["animal", "product", "quantity_ml", "administered_by", "vet"],
}
QUESTIONS = {
    "dam": "Which cow calved? Say her number, or key it in and press hash.",
    "calf_sex": "Bull or heifer?",
    "sire_breed": "What's the sire breed?",
    "animal": "Which animal got it? Say the number, or key it in and press hash.",
    "product": "What did you give?",
    "quantity_ml": "How many mils?",
    "administered_by": "Who gave it, you?",
    "vet": "And which vet prescribed it?",
}
SEX_WORD = {"M": "bull", "F": "heifer"}


@dataclass
class Reply:
    text: str
    end: bool = False
    handoff: dict[str, Any] | None = None
    expect_dtmf: bool = False


@dataclass
class Draft:
    kind: str
    slots: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.monotonic)
    readback_done: bool = False

    def missing(self) -> list[str]:
        return [k for k in REQUIRED[self.kind] if self.slots.get(k) in (None, "")]


class Dialogue:
    def __init__(self, Session: sessionmaker, herd_id: int, call_id: int, brain: Any,
                 bus: Bus | None = None, sms: SmsSender | None = None,
                 now: Callable[[], datetime] | None = None, mode: str = "log"):
        self.Session = Session
        self.herd_id = herd_id
        self.call_id = call_id
        self.brain = brain
        self.bus = bus or Bus()
        self.sms = sms or SmsSender(live=False)
        self.now = now or (lambda: datetime.now(TZ))
        self.mode = mode  # log | brief
        self.state = "idle"
        self.draft: Draft | None = None
        self.pending: list[str] = []
        self.focus: int | None = None  # mgmt no of the cow "her" refers to
        self.last_event_id: int | None = None
        self.last_kind: str | None = None
        self.records: list[dict[str, Any]] = []
        self.dtmf_buffer = ""
        self.dtmf_slot: str | None = None
        self.receipt_sent = False
        self.brief_script = ""
        with self.Session() as s:
            herd = s.get(Herd, herd_id)
            if herd is None:
                raise ValueError("unknown herd")
            self.owner = herd.owner_name
            self.vet_name = herd.vet_name
            self.vet_phone = herd.vet_phone
            self.phone = herd.phone
            self.herd_no = herd.herd_no
            self.herd_numbers = frozenset(
                a.mgmt_no for a in herd.animals if a.mgmt_no is not None and a.status == "active")

    # ------------------------------------------------------------------ helpers
    def context(self) -> Context:
        return Context(pending=list(self.pending), draft_kind=self.draft.kind if self.draft else None,
                       last_kind=self.last_kind, focus_animal=self.focus, herd_numbers=self.herd_numbers,
                       owner_name=self.owner, vet_name=self.vet_name)

    def _tool(self, name: str, **data: Any) -> None:
        self.bus.publish("tool", call_id=self.call_id, name=name, data=data)

    def greeting(self) -> str:
        if self.mode == "brief":
            return self.brief_script or "Morning. Nothing due today. Bye now."
        return f"Morning {self.owner}, HerdCall here. I'm an AI and I'll write it down. Go on."

    # ------------------------------------------------------------------ entry points
    async def handle(self, utterance: str) -> Reply:
        if self.state == "ended":
            return Reply("", end=True)
        intents = await self.brain.interpret(utterance, self.context())
        parts: list[str] = []
        for intent in intents:
            self._tool("nlu", intent=intent.name, slots=intent.slots,
                       brain=getattr(self.brain, "last_used", getattr(self.brain, "name", "?")))
            reply = self._apply(intent, parts)
            if reply is not None:  # terminal (handoff / goodbye / dtmf prompt)
                return reply
        parts.extend(self._advance())
        text = " ".join(p for p in parts if p).strip() or "Go on."
        return Reply(text, expect_dtmf=self.state == "dtmf")

    def handle_dtmf(self, digit: str) -> Reply | None:
        if self.mode == "brief" and self.state != "dtmf" and not self.dtmf_buffer:
            if digit == "1":
                return Reply(self.brief_script)
            if digit == "2":
                self._snooze()
                self.state = "ended"
                return Reply("Grand, I'll ring you again in an hour. Bye now.", end=True)
        if digit == "*":
            self.dtmf_buffer = ""
            return Reply("Cleared. Key the number again and press hash.", expect_dtmf=True)
        if digit != "#":
            if digit.isdigit() and len(self.dtmf_buffer) < 12:
                self.dtmf_buffer += digit
            return None
        digits, self.dtmf_buffer = self.dtmf_buffer, ""
        if not digits:
            return None
        slot = self.dtmf_slot or ("dam" if self.draft and self.draft.kind == "calving" else "animal")
        with self.Session() as s:
            a = find_by_digits(s, self.herd_id, digits)
            mgmt = a.mgmt_no if a else None
        if mgmt is None:
            return Reply(f"I've no animal {' '.join(digits)} in the herd. Key it again and press hash, or say it.",
                         expect_dtmf=True)
        self._tool("dtmf", digits=digits, animal=mgmt)
        self.dtmf_slot = None
        self.focus = mgmt
        if self.draft:
            self.state = "collect"
            self.draft.slots[slot] = mgmt
            parts = [f"Got it, {say_number(mgmt)}."]
            parts.extend(self._advance())
            return Reply(" ".join(parts), expect_dtmf=self.state == "dtmf")
        self.state = "idle"
        return Reply(f"Got it, {say_number(mgmt)}. Go on.")

    async def finish(self) -> None:
        """Call ended (goodbye or hang-up): send the receipt once."""
        self.state = "ended"
        if self.receipt_sent or not self.records:
            return
        self.receipt_sent = True
        body = format_receipt(self.records, self.now(), self.herd_no)
        result = await self.sms.send(self.phone, body)
        with self.Session() as s:
            row = Sms(herd_id=self.herd_id, call_id=self.call_id, to=self.phone, body=body,
                      segments=segments(body), status=result.status, provider_sid=result.sid)
            s.add(row)
            s.commit()
            self.bus.publish("sms", call_id=self.call_id, id=row.id, body=body, status=row.status,
                             segments=row.segments)

    # ------------------------------------------------------------------ intent handling
    def _apply(self, intent: Intent, parts: list[str]) -> Reply | None:  # noqa: C901 - decision table
        name, slots = intent.name, dict(intent.slots)
        if name in ("log_calving", "log_treatment"):
            kind = "calving" if name == "log_calving" else "treatment"
            if self.draft and self.draft.kind != kind and not self.draft.missing():
                parts.extend(self._save())
            elif self.draft and self.draft.kind != kind:
                parts.append(f"I'll drop the unfinished {self.draft.kind}.")
            if not (self.draft and self.draft.kind == kind):
                self.draft = Draft(kind)
            self._merge(slots)
            self.state = "collect"
        elif name == "provide":
            if self.draft:
                self._merge(slots)
            elif self.last_event_id and set(slots) - {"animal"}:
                parts.extend(self._amend_last(slots))
            elif isinstance(slots.get("animal"), int):
                self.focus = slots["animal"]
                parts.append(f"{say_number(slots['animal']).capitalize()}. Go on.")
        elif name == "correct":
            if self.draft:
                self._merge(slots)
                self.draft.readback_done = False
                parts.append("Right.")
            elif self.last_event_id:
                parts.extend(self._amend_last(slots))
            else:
                parts.append("Nothing to fix yet.")
        elif name == "confirm":
            if self.draft and "administered_by" in self.pending:
                self.draft.slots["administered_by"] = self.owner
        elif name == "deny":
            if self.draft and "administered_by" in self.pending:
                self.pending = ["administered_by"]
                return Reply("Who gave it, so?")
        elif name == "undo":
            parts.append(self._undo())
        elif name == "query_status":
            parts.append(self._status(slots.get("animal")))
        elif name == "list_withdrawals":
            parts.append(self._withdrawals())
        elif name == "list_due":
            parts.append(self._due(int(slots.get("days", 7))))
        elif name == "handoff":
            return self._handoff(slots.get("to", "vet"))
        elif name == "goodbye":
            if self.draft and not self.draft.missing():
                parts.extend(self._save())
            elif self.draft:
                missing = ", ".join(m.replace("_", " ") for m in self.draft.missing())
                parts.append(f"I didn't save the {self.draft.kind}; it was missing the {missing}.")
                self.draft = None
            parts.append("Receipt's on its way by text. Bye now." if self.records else "Bye now.")
            self.state = "ended"
            return Reply(" ".join(parts).strip(), end=True)
        else:  # unknown
            if self.pending and self.pending[0] in ("dam", "animal"):
                return self._to_dtmf(self.pending[0], parts)
            parts.append("Sorry, I didn't catch that. Say it again?")
        return None

    def _merge(self, slots: dict[str, Any]) -> None:
        assert self.draft is not None  # noqa: S101
        for k, v in slots.items():
            if k in ("animal", "dam"):
                key = "dam" if self.draft.kind == "calving" else "animal"
                if v == "her":
                    v = self.focus
                if v is not None:
                    self.draft.slots[key] = int(v)
            elif k in REQUIRED["calving"] + REQUIRED["treatment"] + ["calving_ease"]:
                self.draft.slots[k] = v

    def _to_dtmf(self, slot: str, parts: list[str]) -> Reply:
        self.state = "dtmf"
        self.dtmf_slot = slot
        self.pending = [slot]
        parts.append("Didn't catch the number. Key it in on the keypad and press hash.")
        return Reply(" ".join(parts), expect_dtmf=True)

    # ------------------------------------------------------------------ progress a draft
    def _advance(self) -> list[str]:  # noqa: C901
        if not self.draft:
            self.pending = []
            if self.state != "dtmf":
                self.state = "idle"
            return []
        d = self.draft
        out: list[str] = []
        key = "dam" if d.kind == "calving" else "animal"
        ref = d.slots.get(key)
        if ref is not None and ref not in self.herd_numbers:
            d.slots.pop(key)
            self.state = "dtmf"
            self.dtmf_slot = key
            self.pending = [key]
            return [f"I've no {say_number(ref)} in the herd. Key the number in and press hash."]
        if ref is not None:
            self.focus = ref
        prod = d.slots.get("product")
        if isinstance(prod, str) and prod.startswith("?"):
            d.slots.pop("product")
            spoken = prod[1:].strip() or "that"
            known = ", ".join(m.spoken for m in list(medicines().values())[:4])
            out.append(f"I don't have {spoken} in my medicine list, so I won't guess a withdrawal. "
                       f"Check the label, or tell me the product. I know {known} and a few more.")
        if d.kind == "treatment" and not d.readback_done and \
                all(d.slots.get(k) is not None for k in ("animal", "product", "quantity_ml")):
            out.append(self._treatment_readback(d))
            d.readback_done = True
        missing = d.missing()
        if not missing:
            out.extend(self._save())
            return out
        nxt = missing[0]
        self.pending = ["administered_by", "vet"] if (nxt == "administered_by" and "vet" in missing) else [nxt]
        out.append(QUESTIONS[nxt])
        self.state = "collect"
        return out

    def _treatment_readback(self, d: Draft) -> str:
        med = medicines()[d.slots["product"]]
        n = d.slots["animal"]
        w = compute_withdrawal(med, self.now())
        today = self.now().date()
        qty = float(d.slots["quantity_ml"])
        qty_s = say_number(int(qty)) if qty.is_integer() else f"{qty:g}"
        text = f"{qty_s.capitalize()} mils {med.spoken} for {say_number(n)}."
        with self.Session() as s:
            a = find_animal(s, self.herd_id, n)
            in_milk = bool(a and a.dairy and a.lactating)
        if w.milk_status == "withdrawal" and in_milk and w.milk_clear_at:
            which = f"the {ordinal(w.milk_clear_milking_no)} milking, " if w.milk_clear_milking_no else ""
            text += (f" Her milk stays out of the tank until {which}{say_milking(w.milk_clear_at, today)},"
                     f" and no slaughter before {say_date(w.meat_clear_on, today)}.")
        elif w.milk_status == "not_authorised" and in_milk:
            text += (f" Careful: {med.spoken} isn't authorised for cows giving milk for people. Ring your vet."
                     f" No slaughter before {say_date(w.meat_clear_on, today)}.")
        elif med.meat_days == 0:
            text += " No withdrawal on that one."
        else:
            text += f" No slaughter before {say_date(w.meat_clear_on, today)}."
        self._tool("compute_withdrawal", product=med.name, meat_clear_on=w.meat_clear_on.isoformat(),
                   milk_clear_at=w.milk_clear_at.isoformat() if w.milk_clear_at else None, basis=w.basis,
                   spc_url=med.spc_url)
        self.bus.publish("draft", call_id=self.call_id, kind="treatment", slots=dict(d.slots),
                         meat_clear_on=w.meat_clear_on.isoformat(),
                         milk_clear_at=w.milk_clear_at.isoformat() if w.milk_clear_at else None)
        return text

    # ------------------------------------------------------------------ persistence
    def _save(self) -> list[str]:
        d = self.draft
        assert d is not None  # noqa: S101
        secs = round(time.monotonic() - d.started, 1)
        now = self.now()
        out: list[str] = []
        with self.Session() as s:
            if d.kind == "calving":
                dam = find_animal(s, self.herd_id, d.slots["dam"])
                assert dam is not None  # noqa: S101 - validated in _advance
                dob = now.date()
                tag_by, reg_by = calf_deadlines(dob)
                calf = Animal(herd_id=self.herd_id, sex=d.slots["calf_sex"], breed=f"{d.slots['sire_breed']} x",
                              category="calf", dob=dob, dam_id=dam.id)
                s.add(calf)
                s.flush()
                data = {"dam": dam.mgmt_no, "calf_id": calf.id, "calf_sex": d.slots["calf_sex"],
                        "sire_breed": d.slots["sire_breed"], "calving_ease": d.slots.get("calving_ease"),
                        "tag_by": tag_by.isoformat(), "register_by": reg_by.isoformat()}
                ev = Event(herd_id=self.herd_id, call_id=self.call_id, kind="calving", animal_id=dam.id,
                           occurred_at=now, data=data, seconds_to_record=secs)
                s.add(ev)
                s.commit()
                summary = {"kind": "calving", **data, "tag_by": tag_by, "register_by": reg_by, "event_id": ev.id}
                pron = "him" if d.slots["calf_sex"] == "M" else "her"
                ease = {"assisted": ", assisted", "difficult": ", hard calving", "caesarean": ", section"}.get(
                    d.slots.get("calving_ease") or "", "")
                out.append(
                    f"{say_number(dam.mgmt_no).capitalize()}, {SEX_WORD[d.slots['calf_sex']]} calf, "
                    f"{d.slots['sire_breed']} sire{ease}. Tag {pron} by {say_date(tag_by, now.date())}; "
                    f"I'll ring you on {say_date(reminder_day(tag_by), now.date())}.")
                self.focus = dam.mgmt_no
            else:
                med = medicines()[d.slots["product"]]
                a = find_animal(s, self.herd_id, d.slots["animal"])
                assert a is not None  # noqa: S101
                w = compute_withdrawal(med, now)
                data = {"animal": a.mgmt_no, "product": med.name, "medicine_id": med.id,
                        "quantity_ml": float(d.slots["quantity_ml"]), "administered_by": d.slots["administered_by"],
                        "vet": d.slots["vet"], "meat_clear_on": w.meat_clear_on.isoformat(),
                        "milk_status": w.milk_status,
                        "milk_clear_at": w.milk_clear_at.isoformat() if w.milk_clear_at else None}
                ev = Event(herd_id=self.herd_id, call_id=self.call_id, kind="treatment", animal_id=a.id,
                           occurred_at=now, data=data, seconds_to_record=secs)
                s.add(ev)
                s.flush()
                s.add(Treatment(event_id=ev.id, herd_id=self.herd_id, animal_id=a.id, medicine_id=med.id,
                                product_name=med.name, licence=med.licence, quantity_ml=data["quantity_ml"],
                                administered_at=now, administered_by=data["administered_by"],
                                prescribing_vet=data["vet"], meat_clear_on=w.meat_clear_on,
                                milk_status=w.milk_status, milk_clear_at=w.milk_clear_at, basis=w.basis,
                                spc_url=med.spc_url))
                s.commit()
                summary = {"kind": "treatment", **data, "meat_clear_on": w.meat_clear_on,
                           "milk_clear_at": w.milk_clear_at, "event_id": ev.id}
                if not d.readback_done:
                    out.append(self._treatment_readback(d))
                out.append("Done.")
                self.focus = a.mgmt_no
        self.records.append(summary)
        self.last_event_id = summary["event_id"]
        self.last_kind = d.kind
        self.draft = None
        self.pending = []
        self.state = "idle"
        self._tool("save_record", kind=d.kind, event_id=summary["event_id"], seconds=secs)
        self.bus.publish("record", call_id=self.call_id, record=_jsonable(summary), seconds_to_record=secs)
        return out

    def _amend_last(self, fields: dict[str, Any]) -> list[str]:
        """Correction after save: void the record and redraft it with the fix."""
        with self.Session() as s:
            ev = s.get(Event, self.last_event_id)
            if ev is None or ev.voided:
                return ["Nothing to fix."]
            kind = ev.kind
            data = dict(ev.data)
        if kind == "calving":
            slots = {"dam": data["dam"], "calf_sex": data["calf_sex"], "sire_breed": data["sire_breed"],
                     "calving_ease": data.get("calving_ease")}
        else:
            slots = {"animal": data["animal"], "product": data["medicine_id"], "quantity_ml": data["quantity_ml"],
                     "administered_by": data["administered_by"], "vet": data["vet"]}
        self._void(self.last_event_id, quiet=True)
        self.draft = Draft(kind, slots)
        self._merge(fields)
        return ["Fixed."]

    def _void(self, event_id: int, quiet: bool = False) -> str:
        with self.Session() as s:
            ev = s.get(Event, event_id)
            if ev is None:
                return "Nothing to scratch."
            ev.voided = True
            for t in s.query(Treatment).filter(Treatment.event_id == ev.id):
                t.voided = True
            if ev.kind == "calving" and ev.data.get("calf_id"):
                calf = s.get(Animal, ev.data["calf_id"])
                if calf:
                    calf.status = "voided"
            s.commit()
            what = f"{ev.kind} for {ev.data.get('dam') or ev.data.get('animal')}"
        self.records = [r for r in self.records if r.get("event_id") != event_id]
        if not quiet:
            self.records.append({"kind": "voided", "what": what})
        self.bus.publish("voided", call_id=self.call_id, event_id=event_id)
        self._tool("void_record", event_id=event_id)
        self.last_event_id = None
        self.last_kind = None
        return f"Scratched the {what}."

    def _undo(self) -> str:
        if self.draft:
            kind = self.draft.kind
            self.draft = None
            self.pending = []
            self.state = "idle"
            return f"Dropped that {kind}; nothing saved."
        if self.last_event_id:
            return self._void(self.last_event_id)
        return "There's nothing to scratch."

    # ------------------------------------------------------------------ questions
    def _status(self, ref: Any) -> str:
        n = self.focus if ref == "her" else ref
        if not isinstance(n, int):
            return "Which animal?"
        now = self.now()
        with self.Session() as s:
            a = find_animal(s, self.herd_id, n)
            if a is None:
                return f"I've no {say_number(n)} in the herd."
            in_milk = a.dairy and a.lactating
            rows = [t for t in active_withdrawals(s, self.herd_id, now) if t.animal_id == a.id]
        self.focus = n
        self._tool("animal_status", animal=n, on_withdrawal=bool(rows))
        if not rows:
            return f"{say_number(n).capitalize()} is clear. Nothing on withdrawal."
        latest = max(rows, key=lambda t: t.meat_clear_on)
        text = (f"No. {say_number(n).capitalize()} is on withdrawal from {latest.product_name.split(' ')[0]}. "
                f"She can't go for slaughter before {say_date(latest.meat_clear_on, now.date())}.")
        milk = [t for t in rows if t.milk_status == "withdrawal" and t.milk_clear_at]
        if milk and in_milk:
            m = max(milk, key=lambda t: t.milk_clear_at)
            text += f" Milk stays out until {say_milking(m.milk_clear_at, now.date())}."
        return text

    def _withdrawals(self) -> str:
        now = self.now()
        with self.Session() as s:
            rows = active_withdrawals(s, self.herd_id, now)
            labels = []
            for t in rows[:5]:
                a = s.get(Animal, t.animal_id)
                who = say_number(a.mgmt_no) if a and a.mgmt_no is not None else "a calf"
                labels.append(f"{who} until {say_date(t.meat_clear_on, now.date())}")
        self._tool("list_withdrawals", count=len(rows))
        if not rows:
            return "Nothing's on withdrawal."
        return f"{say_number(len(rows)).capitalize()} on withdrawal: " + "; ".join(labels) + "."

    def _due(self, days: int) -> str:
        now = self.now()
        with self.Session() as s:
            items = due_items(s, self.herd_id, now, days)
        self._tool("due_list", days=days, count=len(items))
        if not items:
            return "Nothing due."
        verbs = {"tag": "tag", "register": "register", "milk_clear": "milk back for", "meat_clear": "meat clear for"}
        bits = [f"{verbs[i.kind]} {i.label} by {say_date(i.due, now.date())}" for i in items[:4]]
        return f"{say_number(len(items)).capitalize()} due: " + "; ".join(bits) + "."

    def _handoff(self, to: str) -> Reply:
        summary = "; ".join(_short(r) for r in self.records) or "no records this call"
        data = {"reason": f"caller asked for the {to}", "to": to, "number": self.vet_phone if to == "vet" else "",
                "summary": summary, "call_id": self.call_id}
        self.state = "ended"
        self._tool("handoff", **data)
        name = self.vet_name if to == "vet" and self.vet_name else "a person"
        return Reply(f"Putting you through to {name} now. I'll text them what we logged.", end=True, handoff=data)

    def _snooze(self) -> None:
        with self.Session() as s:
            s.add(ScheduledCall(herd_id=self.herd_id, run_at=self.now() + timedelta(hours=1), kind="brief"))
            s.commit()


def _short(r: dict[str, Any]) -> str:
    if r["kind"] == "calving":
        return f"calving {r['dam']} {r['calf_sex']} {r['sire_breed']}"
    if r["kind"] == "treatment":
        return f"{r['product']} {r['quantity_ml']:g}ml to {r['animal']}"
    return r.get("what", r["kind"])


def _jsonable(d: dict[str, Any]) -> dict[str, Any]:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in d.items()}


def ensure_call(Session: sessionmaker, call_sid: str, herd_id: int | None, from_number: str,
                direction: str, channel: str) -> int:
    with Session() as s:
        c = Call(call_sid=call_sid[:64], herd_id=herd_id, from_number=from_number[:32],
                 direction=direction, channel=channel)
        s.add(c)
        s.commit()
        return c.id
