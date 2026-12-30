"""The conversation state machine.

States: ``idle`` (listening), ``collect`` (a record draft is missing fields),
``confirm`` (a complete draft was read back and waits for yes / keypad 1),
``dtmf`` (waiting for keypad digits), ``ended``.

Rules that make the records trustworthy:

* Nothing is written until the caller confirms the read-back (say yes, or press 1).
* A correction after saving never overwrites: it drafts revision n+1, and only
  when that is confirmed is revision n voided (both stay in the database).
* Every date is computed in code from the verified medicine table; the brain
  only labels what was said. Milk is never called "safe": HerdCall gives the
  label date and says to test before the milk goes back in the tank (HPRA).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable

from sqlalchemy.orm import sessionmaker

from .bus import Bus
from .db import Animal, Call, Event, Herd, ScheduledCall, Sms, Treatment
from .nlu import Context, Intent, is_generic_product
from .numbers import ordinal, say_number
from .rules import (
    TZ,
    calf_deadlines,
    compute_withdrawal,
    medicines,
    reminder_day,
    say_date,
    say_milking,
    which_question,
)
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
    "administered_by": "Who gave it?",
    "vet": "Which vet prescribed it?",
}
SEX_WORD = {"M": "bull", "F": "heifer"}
CONFIRM_ASK = "Say yes or press 1 to save, or tell me what to change."
HELP = ("I keep your herd's medicine and calving records. Tell me what you gave a cow and how many mils, "
        "or that a cow calved, or ask when a cow's milk is clear.")
OTHER_PREFIX = "other:"
SLOT_KEYS = set(REQUIRED["calving"] + REQUIRED["treatment"]) | {"calving_ease", "course_days"}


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
    defaulted: set[str] = field(default_factory=set)
    supersedes: int | None = None  # event id this draft will replace when confirmed
    revision: int = 1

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
        self.last_reply = ""
        self.product_options: tuple[str, ...] = ()
        self.unknown_product = ""
        self.go_on_count = 0  # consecutive bare "Go on." replies; capped at 1
        self.guided = False  # once a guided question was needed, no more bare "Go on." this call
        with self.Session() as s:
            herd = s.get(Herd, herd_id)
            if herd is None:
                raise ValueError("unknown herd")
            self.owner = herd.owner_name
            self.vet_name = herd.vet_name
            self.vet_phone = herd.vet_phone
            self.phone = herd.phone
            self.herd_no = herd.herd_no
            self.supplier = herd.supplier
            self.herd_numbers = frozenset(
                a.mgmt_no for a in herd.animals if a.mgmt_no is not None and a.status == "active")

    # ------------------------------------------------------------------ helpers
    def context(self) -> Context:
        confirming = self.state == "confirm" and self.draft is not None
        return Context(pending=["confirm"] if confirming else list(self.pending),
                       draft_kind=self.draft.kind if self.draft else None,
                       last_kind=(self.draft.kind if confirming and self.draft else self.last_kind),
                       focus_animal=self.focus, herd_numbers=self.herd_numbers,
                       owner_name=self.owner, vet_name=self.vet_name,
                       product_options=self.product_options if "product" in self.pending else (),
                       unknown_product=self.unknown_product if "product" in self.pending else "",
                       mode=self.mode)

    def _tool(self, name: str, **data: Any) -> None:
        self.bus.publish("tool", call_id=self.call_id, name=name, data=data)

    def greeting(self) -> str:
        if self.mode == "brief":
            self.last_reply = self.brief_script
            return self.brief_script or "Morning. Nothing due today. Bye now."
        return (f"Hello {self.owner}, HerdCall here. I'm an AI and I'll write it down for you. "
                "Tell me what happened.")

    # ------------------------------------------------------------------ entry points
    async def handle(self, utterance: str) -> Reply:
        if self.state == "ended":
            return Reply("", end=True)
        intents = await self.brain.interpret(utterance, self.context())
        parts: list[str] = []
        brain_name = getattr(self.brain, "last_used", getattr(self.brain, "name", "?"))
        raw = getattr(self.brain, "last_raw", None)
        if raw and brain_name not in ("rules", "?"):
            # what the model actually called, before HerdCall validated it (shown in the protocol log)
            self._tool("llm_tool_calls", brain=brain_name, ms=round(getattr(self.brain, "last_ms", 0.0)),
                       calls=raw)
        for intent in intents:
            self._tool("nlu", intent=intent.name, slots=intent.slots, brain=brain_name)
            reply = self._apply(intent, parts, via="speech")
            if reply is not None:  # terminal (handoff / goodbye / dtmf prompt)
                return self._remember(reply)
        parts.extend(self._advance())
        text = " ".join(p for p in parts if p).strip()
        if not text or text.endswith("Go on."):
            text = self._go_on(text)
        else:
            self.go_on_count = 0
        return self._remember(Reply(text, expect_dtmf=self.state == "dtmf"))

    def _go_on(self, text: str) -> str:
        """At most one bare 'Go on.' per call. Once the caller has needed a guided question, every later
        'Go on.' is replaced by a short question too, so the line never falls back to 'Go on.'."""
        self.go_on_count += 1
        if self.go_on_count <= 1 and not self.guided:
            return text or "Go on."
        head = text[: -len("Go on.")].strip() if text.endswith("Go on.") else text
        if self.focus is not None:
            if self.guided:
                guide = "What did she get, or did she calve?"
            else:
                guide = (f"What happened with {say_number(self.focus)}? Tell me what you gave her and how many "
                         "mils, or say she calved. Or ask me when her milk is clear.")
        else:
            guide = "Tell me what you gave and how many mils, or that a cow calved." if self.guided else HELP
        self.guided = True
        self.go_on_count = 0
        return f"{head} {guide}".strip()

    def _remember(self, reply: Reply) -> Reply:
        if reply.text:
            self.last_reply = reply.text
        return reply

    def handle_dtmf(self, digit: str) -> Reply | None:
        if self.state == "ended":
            return None
        if self.mode == "brief" and self.state not in ("dtmf", "confirm") and not self.dtmf_buffer:
            if digit == "1":
                return self._remember(Reply(self.brief_script))
            if digit == "2":
                self._snooze()
                self.state = "ended"
                return Reply("Grand, I'll ring you again in an hour. Bye now.", end=True)
        if self.state == "confirm" and self.draft and not self.dtmf_buffer:
            if digit == "1":
                return self._remember(Reply(" ".join(self._save(via="dtmf"))))
            if digit == "2":
                return self._remember(self._ask_change())
            return None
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
            return Reply(f"I've no animal {' '.join(say_number(int(d)) for d in digits)} in the herd. "
                         "Key it again and press hash, or say it.", expect_dtmf=True)
        self._tool("dtmf", digits=digits, animal=mgmt)
        self.dtmf_slot = None
        self.focus = mgmt
        if self.draft:
            self.state = "collect"
            self.draft.slots[slot] = mgmt
            self.draft.readback_done = False
            parts = [f"Got it, {say_number(mgmt)}."]
            parts.extend(self._advance())
            return self._remember(Reply(" ".join(parts), expect_dtmf=self.state == "dtmf"))
        self.state = "idle"
        return self._remember(Reply(self._go_on(f"Got it, {say_number(mgmt)}. Go on.")))

    def on_silence(self, stage: int) -> Reply:
        """Caller said nothing. Stage 1 nudge, 2 offer the keypad, 3 end the call politely."""
        what = self.draft.kind if self.draft else None
        if stage == 1:
            if self.state == "confirm" and what:
                return Reply(f"Still there? Say yes or press 1 to save the {what}, or tell me what to change.")
            return Reply("Still there? Take your time.")
        if stage == 2:
            if self.state == "confirm":
                return Reply("If it's noisy where you are, press 1 to save or 2 to change it.", expect_dtmf=True)
            return Reply("If it's noisy where you are, you can key the cow's number and press hash.",
                         expect_dtmf=True)
        self.state = "ended"
        tail = f" I didn't save the {what}, because you didn't confirm it." if what else ""
        kept = " What you confirmed is saved." if self.records else ""
        return Reply(f"I'll let you go.{kept}{tail} Ring back anytime.", end=True)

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
    def _apply(self, intent: Intent, parts: list[str], via: str) -> Reply | None:  # noqa: C901 - decision table
        name, slots = intent.name, dict(intent.slots)
        confirming = self.state == "confirm" and self.draft is not None
        if name in ("log_calving", "log_treatment"):
            kind = "calving" if name == "log_calving" else "treatment"
            if confirming and self.draft and self.draft.kind != kind:
                parts.append(f"I haven't saved the {self.draft.kind} yet. {CONFIRM_ASK}")
                return Reply(" ".join(parts))
            if self.draft and self.draft.kind != kind:
                parts.append(f"I'll drop the unfinished {self.draft.kind}.")
            if not (self.draft and self.draft.kind == kind):
                self.draft = Draft(kind)
            self._merge(slots)
            self.state = "collect"
        elif name in ("provide", "correct"):
            if self.draft:
                before = dict(self.draft.slots)
                self._merge(slots)
                if self.draft.slots != before:
                    self.draft.readback_done = False
                    if confirming or name == "correct":
                        parts.append("Right.")
                elif confirming:
                    parts.append(CONFIRM_ASK)
            elif self.last_event_id and set(slots) - {"animal"} or (name == "correct" and self.last_event_id):
                parts.extend(self._amend_last(slots))
            elif isinstance(slots.get("animal"), int):
                self.focus = slots["animal"]
                parts.append(f"{say_number(slots['animal']).capitalize()}. Go on.")
            elif name == "correct":
                parts.append("Nothing to fix yet.")
        elif name == "confirm":
            if self.mode == "brief" and not self.draft and not confirming:
                self.state = "ended"
                return Reply("Grand. Bye now.", end=True)
            if confirming:
                parts.extend(self._save(via=via))
            elif self.draft and "administered_by" in self.pending:
                self.draft.slots["administered_by"] = self.owner
        elif name == "deny":
            if confirming:
                return self._ask_change()
            if self.draft and "administered_by" in self.pending:
                self.pending = ["administered_by"]
                return Reply("Who gave it, so?")
            if self.draft and "product" in self.pending and (self.unknown_product or self.product_options):
                if self.product_options:
                    return Reply(f"Okay. {which_question(self.product_options)}")
                return Reply("Okay, I won't save it as other. Tell me the product again, or say vet "
                             "and I'll put you through.")
        elif name == "undo":
            parts.append(self._undo())
        elif name == "query_status":
            parts.append(self._status(slots.get("animal")))
        elif name == "list_withdrawals":
            parts.append(self._withdrawals())
        elif name == "list_due":
            parts.append(self._due(int(slots.get("days", 7))))
        elif name == "repeat":
            if self.mode == "brief" and (not self.last_reply or not self.records and not self.draft):
                return Reply(self.last_reply or self.brief_script or "Nothing is due today.")
            return Reply(self.last_reply or "I haven't said anything yet. Tell me what happened.")
        elif name == "handoff":
            return self._handoff(slots.get("to", "vet"))
        elif name == "keypad":
            r = self.handle_dtmf(str(slots.get("digit", "")))
            if r is not None:
                return r
            parts.append("Press it on the keypad, or just say it.")
            return Reply(" ".join(parts))
        elif name == "snooze":
            if self.mode == "brief":
                self._snooze()
                self.state = "ended"
                return Reply("Grand, I'll ring you again in an hour. Bye now.", end=True)
            parts.append("Snooze is for the morning call. " + HELP)
        elif name == "help":
            if confirming:
                parts.append(f"{HELP} Right now I'm waiting on you to check this {self.draft.kind}. {CONFIRM_ASK}")
                return Reply(" ".join(parts))
            if self.mode == "brief":
                parts.append("I'm HerdCall, an AI that keeps your herd records. I rang with today's jobs. "
                             "Say again to hear them, snooze to hear them in an hour, or tell me what happened.")
                return Reply(" ".join(parts))
            parts.append("I'm HerdCall, an AI that writes your herd records down. " + HELP)
        elif name == "goodbye":
            if self.draft:
                missing = self.draft.missing()
                why = (f"it was missing the {', '.join(m.replace('_', ' ') for m in missing)}" if missing
                       else "you didn't confirm it")
                parts.append(f"I didn't save the {self.draft.kind}; {why}.")
                self.draft = None
            parts.append("Your receipt is on its way by text. Bye now." if self.records else "Bye now.")
            self.state = "ended"
            return Reply(" ".join(parts).strip(), end=True)
        else:  # unknown
            if confirming:
                parts.append(f"Sorry, I didn't catch that. {CONFIRM_ASK}")
                return Reply(" ".join(parts))
            if self.pending and self.pending[0] in ("dam", "animal"):
                return self._to_dtmf(self.pending[0], parts)
            if self.pending == ["product"] and self.product_options:
                parts.append(f"Sorry. {which_question(self.product_options)}")
                return Reply(" ".join(parts))
            if self.pending and self.pending[0] in QUESTIONS:
                parts.append(f"Sorry, I didn't get that. {QUESTIONS[self.pending[0]]}")
                return Reply(" ".join(parts))
            if self.mode == "brief":
                parts.append("Sorry, I didn't get that. Say again to hear today's jobs, snooze for an hour, "
                             "or tell me what happened.")
                return Reply(" ".join(parts))
            parts.append(f"Sorry, that's not something I can help with. {HELP}")
        return None

    def _ask_change(self) -> Reply:
        assert self.draft is not None
        self.state = "collect"
        self.draft.readback_done = False
        self.pending = ["change"]
        return Reply("No problem. What should I change?")

    def _merge(self, slots: dict[str, Any]) -> None:
        assert self.draft is not None
        for k, v in slots.items():
            if k in ("animal", "dam"):
                key = "dam" if self.draft.kind == "calving" else "animal"
                if v == "her":
                    v = self.focus
                if v is not None:
                    self.draft.slots[key] = int(v)
            elif k == "course_days":
                try:
                    days = int(v)
                except (TypeError, ValueError):
                    continue
                if 1 <= days <= 14:
                    self.draft.slots[k] = days
            elif k == "product" and isinstance(v, str) and v.startswith("?") and is_generic_product(v[1:]):
                # a bare form word ("Injection") never replaces a product already heard; with none, ask the name
                if not self.draft.slots.get("product"):
                    self.draft.slots[k] = "?"
            elif k in SLOT_KEYS:
                self.draft.slots[k] = v
                self.draft.defaulted.discard(k)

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
            if self.state not in ("dtmf", "ended"):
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
            return [f"I can't find number {say_number(ref)} in your herd. Say the number again, "
                    "or key it in and press hash."]
        if ref is not None:
            self.focus = ref
        prod = d.slots.get("product")
        if isinstance(prod, str) and prod.startswith("#"):
            # a brand that comes in more than one form: ask, never guess (Engemycin injection vs spray)
            d.slots.pop("product")
            self.product_options = tuple(o for o in prod[1:].split("|") if o in medicines())
            self.unknown_product = ""
            self._tool("ask_product_form", options=list(self.product_options))
            self.pending = ["product"]
            self.state = "collect"
            out.append(which_question(self.product_options))
            return out
        if isinstance(prod, str) and prod.startswith("?"):
            d.slots.pop("product")
            spoken = prod[1:].strip()
            if not spoken:
                self.pending = ["product"]
                self.state = "collect"
                out.append("What was the medicine called?")
                return out
            self.unknown_product = spoken
            self.product_options = ()
            self._tool("unknown_product", spoken=spoken)
            self.pending = ["product"]
            self.state = "collect"
            out.append(f"I don't have {spoken} on my label list, so I can't work out its withdrawal and I won't "
                       "guess. Say save it, and I'll log it as other with the withdrawal left for you to fill in "
                       "from the box. Or say vet, and I'll put you through. Or tell me the product again.")
            return out
        if isinstance(prod, str) and (prod in medicines() or prod.startswith(OTHER_PREFIX)):
            self.product_options = ()
            if not prod.startswith(OTHER_PREFIX):
                self.unknown_product = ""
        if d.kind == "treatment" and all(d.slots.get(k) is not None for k in ("animal", "product", "quantity_ml")):
            # sensible defaults, always read back so the caller can correct them
            if not d.slots.get("administered_by"):
                d.slots["administered_by"] = self.owner
                d.defaulted.add("administered_by")
            if not d.slots.get("vet") and self.vet_name:
                d.slots["vet"] = self.vet_name
                d.defaulted.add("vet")
        missing = d.missing()
        if missing:
            nxt = missing[0]
            self.pending = [nxt]
            out.append(QUESTIONS[nxt])
            self.state = "collect"
            return out
        if not d.readback_done:
            out.append(self._readback(d))
            out.append(CONFIRM_ASK)
            d.readback_done = True
        self.state = "confirm"
        self.pending = ["confirm"]
        return out

    def _readback(self, d: Draft) -> str:
        today = self.now().date()
        if d.kind == "calving":
            sex = d.slots["calf_sex"]
            ease = {"assisted": ", assisted", "difficult": ", hard calving", "caesarean": ", section"}.get(
                d.slots.get("calving_ease") or "", "")
            tag_by, _ = calf_deadlines(today)
            pron = "him" if sex == "M" else "her"
            text = (f"{say_number(d.slots['dam']).capitalize()} calved, {SEX_WORD[sex]} calf, "
                    f"{d.slots['sire_breed']} sire{ease}. Tag {pron} by {say_date(tag_by, today)}.")
            self.bus.publish("draft", call_id=self.call_id, kind="calving", slots=dict(d.slots),
                             revision=d.revision, tag_by=tag_by.isoformat(),
                             summary=f"Cow {d.slots['dam']} calved · {SEX_WORD[sex]} calf · "
                                     f"{d.slots['sire_breed']} sire{ease}")
            return text
        if str(d.slots["product"]).startswith(OTHER_PREFIX):
            return self._readback_other(d)
        med = medicines()[d.slots["product"]]
        n = d.slots["animal"]
        course = int(d.slots.get("course_days") or 1)
        w = compute_withdrawal(med, self.now(), course_days=course)
        qty = float(d.slots["quantity_ml"])
        qty_s = say_number(int(qty)) if qty.is_integer() else f"{qty:g}"
        who = "you" if d.slots["administered_by"] == self.owner else d.slots["administered_by"]
        text = f"{qty_s.capitalize()} mils of {med.spoken} for {say_number(n)}"
        if course > 1:
            text += f", once a day for {say_number(course)} days"
        text += f", given by {who}, prescribed by {d.slots['vet']}."
        with self.Session() as s:
            a = find_animal(s, self.herd_id, n)
            in_milk = bool(a and a.dairy and a.lactating)
        if w.milk_status == "withdrawal" and in_milk and w.milk_clear_at:
            which = f"the {ordinal(w.milk_clear_milking_no)} milking, " if w.milk_clear_milking_no else ""
            text += (f" Her milk stays out of the tank until {which}{say_milking(w.milk_clear_at, today)}."
                     " That's the label date, so test her milk before it goes back in.")
        elif w.milk_status == "not_authorised" and in_milk:
            text += (f" Careful: {med.spoken} isn't authorised for cows giving milk for people."
                     " Ring your vet before her milk goes anywhere.")
        elif w.milk_status == "dry_cow" and w.milk_clear_at:
            text += (f" It's a dry cow tube: her milk stays out until {med.milk_hours} hours after she calves, "
                     f"and not before {say_date(w.milk_clear_at.date(), today)} whatever happens."
                     " Test it before it goes in the tank.")
        elif w.milk_status == "zero" and in_milk:
            text += " The label milk withdrawal is zero."
        if med.meat_days == 0:
            text += " The label meat withdrawal is zero days."
        else:
            text += f" No slaughter before {say_date(w.meat_clear_on, today)}."
        if med.caveat and in_milk:
            text += " " + med.caveat
        self._tool("compute_withdrawal", product=med.name, course_days=course,
                   meat_clear_on=w.meat_clear_on.isoformat(),
                   milk_clear_at=w.milk_clear_at.isoformat() if w.milk_clear_at else None, basis=w.basis,
                   spc_url=med.spc_url)
        self.bus.publish("draft", call_id=self.call_id, kind="treatment", slots=dict(d.slots), revision=d.revision,
                         summary=_draft_summary(d, med.name),
                         meat_clear_on=w.meat_clear_on.isoformat(),
                         milk_clear_at=w.milk_clear_at.isoformat() if w.milk_clear_at else None)
        return text

    def _readback_other(self, d: Draft) -> str:
        name = str(d.slots["product"])[len(OTHER_PREFIX):]
        qty = float(d.slots["quantity_ml"])
        qty_s = say_number(int(qty)) if qty.is_integer() else f"{qty:g}"
        who = "you" if d.slots["administered_by"] == self.owner else d.slots["administered_by"]
        text = (f"{qty_s.capitalize()} mils of {name} for {say_number(d.slots['animal'])}, given by {who}, "
                f"prescribed by {d.slots['vet']}. {name} isn't on my label list, so there's no withdrawal date: "
                "the register will say check label. Keep her milk and her meat out of the food chain until "
                "you've read the box.")
        self._tool("compute_withdrawal", product=name, basis="not in the verified table: check label")
        self.bus.publish("draft", call_id=self.call_id, kind="treatment", slots=dict(d.slots), revision=d.revision,
                         summary=_draft_summary(d, f"{name} (other, check label)"),
                         meat_clear_on=None, milk_clear_at=None)
        return text

    # ------------------------------------------------------------------ persistence
    def _save(self, via: str = "speech") -> list[str]:
        d = self.draft
        assert d is not None
        if d.missing():
            return [QUESTIONS[d.missing()[0]]]
        secs = round(time.monotonic() - d.started, 1)
        now = self.now()
        out: list[str] = []
        if d.supersedes:
            self._void(d.supersedes, quiet=True)
        with self.Session() as s:
            if d.kind == "calving":
                dam = find_animal(s, self.herd_id, d.slots["dam"])
                assert dam is not None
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
                           occurred_at=now, data=data, seconds_to_record=secs, revision=d.revision,
                           supersedes_id=d.supersedes, confirmed_via=via)
                s.add(ev)
                s.commit()
                summary = {"kind": "calving", **data, "tag_by": tag_by, "register_by": reg_by, "event_id": ev.id,
                           "revision": d.revision}
                out.append(f"Saved. I'll ring you on {say_date(reminder_day(tag_by), now.date())} "
                           "to remind you about the tag.")
                self.focus = dam.mgmt_no
            elif str(d.slots["product"]).startswith(OTHER_PREFIX):
                name = str(d.slots["product"])[len(OTHER_PREFIX):][:80]
                a = find_animal(s, self.herd_id, d.slots["animal"])
                assert a is not None
                course = int(d.slots.get("course_days") or 1)
                data = {"animal": a.mgmt_no, "product": name, "medicine_id": "other",
                        "quantity_ml": float(d.slots["quantity_ml"]), "administered_by": d.slots["administered_by"],
                        "vet": d.slots["vet"], "course_days": course, "meat_withdrawal_days": None,
                        "meat_clear_on": None, "milk_status": "check_label", "milk_withdrawal_hours": None,
                        "milk_clear_at": None}
                ev = Event(herd_id=self.herd_id, call_id=self.call_id, kind="treatment", animal_id=a.id,
                           occurred_at=now, data=data, seconds_to_record=secs, revision=d.revision,
                           supersedes_id=d.supersedes, confirmed_via=via)
                s.add(ev)
                s.flush()
                s.add(Treatment(event_id=ev.id, herd_id=self.herd_id, animal_id=a.id, medicine_id="other",
                                product_name=name, licence="", quantity_ml=data["quantity_ml"],
                                administered_at=now, course_days=course, last_dose_at=None,
                                administered_by=data["administered_by"], prescribing_vet=data["vet"],
                                prescribing_vet_contact=self.vet_phone if data["vet"] == self.vet_name else "",
                                supplier=self.supplier, meat_withdrawal_days=None, milk_withdrawal_hours=None,
                                meat_clear_on=None, milk_status="check_label", milk_clear_at=None,
                                basis="Not in HerdCall's verified label table: complete the withdrawal from the label",
                                spc_url=""))
                s.commit()
                summary = {"kind": "treatment", **data, "event_id": ev.id, "revision": d.revision}
                out.append("Saved, marked check label.")
                self.focus = a.mgmt_no
                self.unknown_product = ""
            else:
                med = medicines()[d.slots["product"]]
                a = find_animal(s, self.herd_id, d.slots["animal"])
                assert a is not None
                course = int(d.slots.get("course_days") or 1)
                w = compute_withdrawal(med, now, course_days=course)
                data = {"animal": a.mgmt_no, "product": med.name, "medicine_id": med.id,
                        "quantity_ml": float(d.slots["quantity_ml"]), "administered_by": d.slots["administered_by"],
                        "vet": d.slots["vet"], "course_days": course,
                        "meat_withdrawal_days": med.meat_days, "meat_clear_on": w.meat_clear_on.isoformat(),
                        "milk_status": w.milk_status, "milk_withdrawal_hours": med.milk_hours,
                        "milk_clear_at": w.milk_clear_at.isoformat() if w.milk_clear_at else None}
                ev = Event(herd_id=self.herd_id, call_id=self.call_id, kind="treatment", animal_id=a.id,
                           occurred_at=now, data=data, seconds_to_record=secs, revision=d.revision,
                           supersedes_id=d.supersedes, confirmed_via=via)
                s.add(ev)
                s.flush()
                s.add(Treatment(event_id=ev.id, herd_id=self.herd_id, animal_id=a.id, medicine_id=med.id,
                                product_name=med.name, licence=med.licence, quantity_ml=data["quantity_ml"],
                                administered_at=now, course_days=course, last_dose_at=w.last_dose_at,
                                administered_by=data["administered_by"], prescribing_vet=data["vet"],
                                prescribing_vet_contact=self.vet_phone if data["vet"] == self.vet_name else "",
                                supplier=self.supplier, meat_withdrawal_days=med.meat_days,
                                milk_withdrawal_hours=med.milk_hours, meat_clear_on=w.meat_clear_on,
                                milk_status=w.milk_status, milk_clear_at=w.milk_clear_at, basis=w.basis,
                                spc_url=med.spc_url))
                s.commit()
                summary = {"kind": "treatment", **data, "meat_clear_on": w.meat_clear_on,
                           "milk_clear_at": w.milk_clear_at, "event_id": ev.id, "revision": d.revision}
                out.append("Saved." if d.revision == 1 else f"Saved as revision {say_number(d.revision)}.")
                self.focus = a.mgmt_no
        self.records.append(summary)
        self.last_event_id = summary["event_id"]
        self.last_kind = d.kind
        self.draft = None
        self.pending = []
        self.state = "idle"
        self._tool("save_record", kind=d.kind, event_id=summary["event_id"], seconds=secs, revision=d.revision,
                   confirmed_via=via)
        self.bus.publish("record", call_id=self.call_id, record=_jsonable(summary), seconds_to_record=secs)
        out.append("Anything else?")
        return out

    def _amend_last(self, fields: dict[str, Any]) -> list[str]:
        """Correction after save: draft revision n+1; n is voided only when n+1 is confirmed."""
        with self.Session() as s:
            ev = s.get(Event, self.last_event_id)
            if ev is None or ev.voided:
                return ["Nothing to fix."]
            kind, data, rev, ev_id = ev.kind, dict(ev.data), ev.revision, ev.id
        if kind == "calving":
            slots = {"dam": data["dam"], "calf_sex": data["calf_sex"], "sire_breed": data["sire_breed"],
                     "calving_ease": data.get("calving_ease")}
        else:
            prod = data["medicine_id"] if data["medicine_id"] != "other" else OTHER_PREFIX + data["product"]
            slots = {"animal": data["animal"], "product": prod, "quantity_ml": data["quantity_ml"],
                     "administered_by": data["administered_by"], "vet": data["vet"],
                     "course_days": data.get("course_days", 1)}
        self.draft = Draft(kind, slots, supersedes=ev_id, revision=rev + 1)
        self._merge(fields)
        return ["Right, I'll fix that."]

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
            what = f"{ev.kind} for {say_number(ev.data.get('dam') or ev.data.get('animal') or 0)}"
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
                return f"I can't find number {say_number(n)} in your herd."
            in_milk = a.dairy and a.lactating
            rows = [t for t in active_withdrawals(s, self.herd_id, now) if t.animal_id == a.id]
        self.focus = n
        self._tool("animal_status", animal=n, on_withdrawal=bool(rows))
        if not rows:
            return (f"{say_number(n).capitalize()} has no withdrawal running in your records. "
                    "Check the label if she had anything I don't know about.")
        unknown = [t for t in rows if t.milk_status == "check_label" or t.meat_clear_on is None]
        if unknown:
            return (f"{say_number(n).capitalize()} had {unknown[-1].product_name}, which isn't on my label list, "
                    "so I can't give you a date. Check the box before her milk or meat goes anywhere.")
        latest = max(rows, key=lambda t: t.meat_clear_on)
        text = (f"No. {say_number(n).capitalize()} is on withdrawal from {_spoken_product(latest)}. "
                f"No slaughter before {say_date(latest.meat_clear_on, now.date())}.")
        milk = [t for t in rows if t.milk_status in ("withdrawal", "dry_cow") and t.milk_clear_at]
        if milk and in_milk:
            m = max(milk, key=lambda t: t.milk_clear_at)
            if m.milk_status == "dry_cow":
                text += (f" She's on a dry cow tube: milk stays out until four days after she calves, and not "
                         f"before {say_date(m.milk_clear_at.astimezone(TZ).date(), now.date())}. Test it first.")
            elif m.milk_clear_at > now:
                text += (f" Her milk stays out until {say_milking(m.milk_clear_at, now.date())},"
                         " and test it before it goes back in.")
            else:
                text += " Her label milk withdrawal is over; test her milk before it goes in the tank."
        elif in_milk and any(t.milk_status == "not_authorised" for t in rows):
            text += " That product isn't authorised for cows giving milk for people, so ask your vet about her milk."
        return text

    def _withdrawals(self) -> str:
        now = self.now()
        with self.Session() as s:
            rows = active_withdrawals(s, self.herd_id, now)
            labels = []
            for t in rows[:5]:
                a = s.get(Animal, t.animal_id)
                who = say_number(a.mgmt_no) if a and a.mgmt_no is not None else "a calf"
                labels.append(f"{who}, check the label" if t.meat_clear_on is None
                              else f"{who} until {say_date(t.meat_clear_on, now.date())}")
        self._tool("list_withdrawals", count=len(rows))
        if not rows:
            return "Nothing's on withdrawal in your records."
        return f"{say_number(len(rows)).capitalize()} on withdrawal: " + "; ".join(labels) + "."

    def _due(self, days: int) -> str:
        now = self.now()
        with self.Session() as s:
            items = due_items(s, self.herd_id, now, days)
        self._tool("due_list", days=days, count=len(items))
        if not items:
            return "Nothing due."
        verbs = {"tag": "tag", "register": "register", "milk_clear": "milk back, after a test, for",
                 "meat_clear": "meat clear for", "check_label": "fill in the label withdrawal for"}
        bits = [f"{verbs[i.kind]} {_spoken_label(i.label)} by {say_date(i.due, now.date())}" for i in items[:4]]
        return f"{say_number(len(items)).capitalize()} due: " + "; ".join(bits) + "."

    def handoff_summary(self) -> str:
        bits = [_short(r) for r in self.records]
        if self.draft:
            bits.append(f"unconfirmed {self.draft.kind} draft")
        body = "; ".join(bits) if bits else "nothing logged yet"
        return f"HerdCall call from {self.owner}, herd {self.herd_no}. {body}."

    def _handoff(self, to: str) -> Reply:
        unsaved = ""
        if self.draft:
            unsaved = f" I haven't saved the {self.draft.kind}; you didn't confirm it."
        data = {"reason": f"caller asked for the {to}", "to": to,
                "summary": self.handoff_summary(), "call_id": self.call_id}
        self.state = "ended"
        self._tool("handoff", **data)
        name = self.vet_name if to == "vet" and self.vet_name else "a person"
        return Reply(f"Putting you through to {name} now. I'll tell them what we logged.{unsaved}",
                     end=True, handoff=data)

    def _snooze(self) -> None:
        with self.Session() as s:
            s.add(ScheduledCall(herd_id=self.herd_id, run_at=self.now() + timedelta(hours=1), kind="brief"))
            s.commit()


def _draft_summary(d: Draft, product_name: str) -> str:
    """What the dashboard shows for a read-back: product names, never internal ids like 'pen_strep'."""
    qty = float(d.slots["quantity_ml"])
    course = int(d.slots.get("course_days") or 1)
    bits = [f"Cow {d.slots['animal']}", product_name, f"{qty:g} ml" + (f" × {course} days" if course > 1 else ""),
            f"given by {d.slots['administered_by']}", f"vet {d.slots['vet']}"]
    return " · ".join(bits)


def _spoken_product(t: Treatment) -> str:
    """The product as a farmer says it ('Pen and Strep'), never a cut-off label name ('Pen')."""
    med = medicines().get(t.medicine_id or "")
    return med.spoken if med else (t.product_name or "a product")


def _spoken_label(label: str) -> str:
    head, sep, tail = label.partition("'")
    return (say_number(int(head)) + sep + tail) if head.isdigit() else label


def _short(r: dict[str, Any]) -> str:
    rev = f" (revision {r['revision']})" if r.get("revision", 1) > 1 else ""
    if r["kind"] == "calving":
        sex = "bull" if r["calf_sex"] == "M" else "heifer"
        return f"cow {r['dam']} calved a {sex} calf, {r['sire_breed']} sire{rev}"
    if r["kind"] == "treatment":
        return f"{r['product']} {r['quantity_ml']:g} ml to cow {r['animal']}{rev}"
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
