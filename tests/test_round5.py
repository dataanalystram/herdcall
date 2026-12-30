"""Judge round 2 defects (work/herdcall-judge-round2.md B-J) and round-5 fixes, as adversarial tests.

B "given by me" in the legal register; C tubes/boluses asked in mils and the Cobactan cow correction read as a
dose; D spoken counts that don't match the spoken list, PDF counting records as animals; E overdue spoken as
future; F verbatim re-asks, "Go on." on the 7am call, product questions; H keypad forgets the product;
J supplier auto-filled; plus the ~20-word read-back.
"""

import re
from datetime import timedelta

import pytest
from sqlalchemy import select

from herdcall.db import Animal, Event, Herd, Treatment
from herdcall.dialogue import Dialogue, ensure_call
from herdcall.llm import HybridBrain, normalise_slots
from herdcall.nlu import Intent, RuleBrain, is_self
from herdcall.rules import describe_withdrawal, medicines, quantity_text, say_quantity, unit_for

from .conftest import NOW


async def say(d, text):
    return await d.handle(text)


def saved(Session):
    with Session() as s:
        return s.scalars(select(Treatment).where(Treatment.event_id.in_(
            select(Event.id).where(Event.call_id.is_not(None)))).order_by(Treatment.id)).all()


class FakeLLM:
    """Stands in for the model: returns exactly the tool calls a model returned on the live site."""

    name = "groq"
    timeout_s = 1.0

    def __init__(self, script):
        self.script = list(script)
        self.last_raw = []

    async def interpret(self, utterance, ctx):
        return self.script.pop(0) if self.script else [Intent("unknown")]


def llm_dialogue(Session, bus, script):
    call_id = ensure_call(Session, "CAllm", 1, "+353000000000", "inbound", "simulator")
    return Dialogue(Session, 1, call_id, HybridBrain([FakeLLM(script)]), bus=bus, now=lambda: NOW)


# ------------------------------------------------------------------ B: "me" is never written to the register
@pytest.mark.parametrize("who", ["me", "Me", "I", "myself", "meself", "I did", "me myself", "the farmer"])
def test_self_words(who):
    assert is_self(who)


@pytest.mark.parametrize("who", ["Sean", "my son Sean", "Dr. Hayes", "Mary"])
def test_not_self_words(who):
    assert not is_self(who)


async def test_llm_me_becomes_the_herd_owner(Session, bus):
    """The live model returned administered_by='me' (llm.py told it to). Read-back and register get the owner."""
    d = llm_dialogue(Session, bus, [[Intent("log_treatment", normalise_slots(
        {"animal": "52", "product": "Pen and Strep", "quantity_ml": 30, "administered_by": "me"},
        "fifty-two got thirty mils of pen and strep, I gave it myself"))]])
    r = await say(d, "fifty-two got thirty mils of pen and strep, I gave it myself")
    assert "by me" not in r.text.lower() and "given by" not in r.text.lower()
    assert d.draft.slots["administered_by"] == "Ram"
    await say(d, "yes")
    rows = saved(Session)
    assert rows[-1].administered_by == "Ram"


async def test_me_in_a_correction_and_in_provide(dialogue, Session):
    await say(dialogue, "fifty-two got thirty mils of pen and strep, my son Sean gave it")
    r = await say(dialogue, "no, given by me")
    assert "Sean" not in r.text
    await say(dialogue, "yes")
    assert saved(Session)[-1].administered_by == "Ram"


async def test_no_register_row_ever_says_me(Session, bus):
    for who in ("me", "I", "myself", "meself"):
        d = llm_dialogue(Session, bus, [[Intent("log_treatment", {"animal": 47, "product": "pen_strep",
                                                                  "quantity_ml": 10.0, "administered_by": who})]])
        await say(d, "forty-seven ten mils pen and strep")
        await say(d, "yes")
    assert all(not is_self(t.administered_by) for t in saved(Session))
    assert {t.administered_by for t in saved(Session)} == {"Ram"}


def test_llm_schema_never_asks_for_me():
    from herdcall.llm import SYSTEM, TOOLS

    desc = next(t for t in TOOLS if t["name"] == "log_treatment")["parameters"]["properties"]["administered_by"]
    assert "OMIT" in desc["description"] and "never 'me'" in desc["description"]
    assert "never 'me'" in SYSTEM


# ------------------------------------------------------------------ C: units by product form
def test_units_by_form():
    m = medicines()
    assert unit_for(m["cobactan_lc"]) == "tube" and unit_for(m["cepravin_dc"]) == "tube"
    assert unit_for(m["synulox_bolus"]) == "bolus"
    assert unit_for(m["pen_strep"]) == "ml" and unit_for(m["noromectin_pour_on"]) == "ml"
    assert say_quantity(1, "tube") == "one tube" and say_quantity(2, "bolus") == "two boluses"
    assert say_quantity(30, "ml") == "thirty mils" and quantity_text(1, "tube") == "1 tube"
    assert quantity_text(3, "tube") == "3 tubes" and quantity_text(12.5, "ml") == "12.5 ml"


async def test_judge_cobactan_tube_and_cow_correction(dialogue, Session):
    """'Put a tube of Cobactan into forty-eight, sorry, forty-nine' ... 'no it was fifty' (judge round 2, C)."""
    r = await say(dialogue, "Put a tube of Cobactan into forty-eight, sorry, forty-nine")
    assert "mils" not in r.text.lower() and "How many" not in r.text
    assert r.text.startswith("Forty-nine, one tube of Cobactan.")
    r = await say(dialogue, "no it was fifty")
    assert r.text.startswith("Right. Fifty, one tube of Cobactan.")
    assert "Fifty mils" not in r.text and "fifty tubes" not in r.text.lower()
    await say(dialogue, "yes")
    t = saved(Session)[-1]
    with Session() as s:
        assert s.get(Animal, t.animal_id).mgmt_no == 50
    assert t.quantity_ml == 1 and t.unit == "tube" and t.medicine_id == "cobactan_lc"


async def test_cow_correction_while_the_dose_is_pending(dialogue):
    """Old path: HerdCall asked for the dose and 'no it was fifty' became fifty mils of a tube."""
    await say(dialogue, "forty-nine got some cobactan tubes")
    assert dialogue.pending == ["quantity_ml"]
    assert dialogue.last_reply.endswith("How many tubes?")
    r = await say(dialogue, "no it was fifty")
    assert dialogue.draft.slots["animal"] == 50 and "quantity_ml" not in dialogue.draft.slots
    assert "how many tubes?" in r.text.lower()
    r = await say(dialogue, "two")
    assert r.text.startswith("Fifty, two tubes of Cobactan.")


async def test_cepravin_tube_never_one_mil(dialogue):
    r = await say(dialogue, "fifty-three got a tube of Cepravin")
    assert "mils" not in r.text.lower()
    assert r.text.startswith("Fifty-three, one tube of Cepravin dry cow.")


async def test_tube_in_mils_is_asked_again_in_tubes(dialogue):
    r = await say(dialogue, "forty-nine got ten mils of cobactan tubes")
    assert "I count tubes, not mils" in r.text and r.text.endswith("How many tubes?")
    r = await say(dialogue, "fifty")  # impossible count of tubes, and not a cow correction
    assert "more tubes than I'd expect" in r.text and "quantity_ml" not in dialogue.draft.slots
    r = await say(dialogue, "four")
    assert r.text.startswith("Forty-nine, four tubes of Cobactan.")


async def test_bolus_is_counted(dialogue, Session):
    r = await say(dialogue, "thirty-three got two synulox boluses")
    assert r.text.startswith("Thirty-three, two boluses of Synulox.")
    await say(dialogue, "yes")
    t = saved(Session)[-1]
    assert t.unit == "bolus" and t.quantity_ml == 2


async def test_pour_on_is_in_mils(dialogue):
    r = await say(dialogue, "thirty-three got some noromectin pour-on")
    assert r.text.endswith("How many mils did you pour on?")
    r = await say(dialogue, "forty")
    assert r.text.startswith("Thirty-three, forty mils of Noromectin pour-on.")


async def test_llm_tube_quantity_without_unit_uses_spoken_words(Session, bus):
    """A model that drops the unit or the count: the caller's own words decide."""
    d = llm_dialogue(Session, bus, [[Intent("log_treatment", {"animal": 49, "product": "cobactan_lc"})]])
    r = await say(d, "a tube of cobactan for forty-nine")
    assert r.text.startswith("Forty-nine, one tube of Cobactan.")


async def test_register_and_sms_show_units(dialogue, Session):
    await say(dialogue, "forty-nine got a tube of cobactan")
    await say(dialogue, "yes")
    await say(dialogue, "bye")
    await dialogue.finish()
    from herdcall.db import Sms
    with Session() as s:
        body = s.scalars(select(Sms)).all()[-1].body
    assert "Cobactan" in body and "1 tube" in body and "1ml" not in body


# ------------------------------------------------------------------ D/E: counts match lists; overdue
def _many_withdrawals(Session, n=8):
    from herdcall.dialogue import Dialogue  # noqa: F401
    from herdcall.rules import compute_withdrawal
    with Session() as s:
        med = medicines()["pen_strep"]
        nos = [41, 42, 43, 45, 46, 48, 49, 50, 51][:n]
        for no in nos:
            a = s.scalars(select(Animal).where(Animal.mgmt_no == no, Animal.herd_id == 1)).first()
            w = compute_withdrawal(med, NOW - timedelta(hours=1))
            ev = Event(herd_id=1, kind="treatment", animal_id=a.id, occurred_at=NOW, data={"animal": no})
            s.add(ev)
            s.flush()
            for _ in range(2 if no == 41 else 1):  # cow 41 has two open rows: counted once
                s.add(Treatment(event_id=ev.id, herd_id=1, animal_id=a.id, medicine_id=med.id, product_name=med.name,
                                licence=med.licence, quantity_ml=10, administered_at=NOW - timedelta(hours=1),
                                administered_by="Ram", prescribing_vet="Dr. Hayes", meat_withdrawal_days=21,
                                meat_clear_on=w.meat_clear_on, milk_status=w.milk_status, milk_clear_at=w.milk_clear_at,
                                basis=w.basis, spc_url=med.spc_url))
        s.commit()


def _spoken_count_matches(text: str) -> None:
    from herdcall.numbers import find_numbers

    head, _, rest = text.partition(":")
    n = find_numbers(head)[0].as_int
    items = [x for x in rest.rstrip(".").split(";") if x.strip()]
    more = re.search(r"and (\w+(?:-\w+)?) more", rest)
    listed = len(items) - (1 if more else 0)
    extra = find_numbers(more.group(1))[0].as_int if more else 0
    assert listed + extra == n, text


async def test_withdrawal_count_is_animals_and_matches_list(dialogue, Session):
    _many_withdrawals(Session)
    r = await say(dialogue, "what's on withdrawal")
    _spoken_count_matches(r.text)
    assert r.text.count("forty-one") == 1  # two rows, one animal
    assert "more on the dashboard" in r.text


async def test_due_count_matches_list(dialogue, Session):
    _many_withdrawals(Session)
    r = await say(dialogue, "what's due this week")
    _spoken_count_matches(r.text)


async def test_overdue_spoken_as_overdue(dialogue, Session):
    with Session() as s:
        calf = s.scalars(select(Animal).where(Animal.category == "calf", Animal.herd_id == 1)).first()
        calf.dob = NOW.date() - timedelta(days=28)
        calf.tagged_on = NOW.date() - timedelta(days=20)
        calf.registered_on = None
        s.commit()
    r = await say(dialogue, "what's due this week")
    assert "overdue since" in r.text
    assert not re.search(r"register [\w' -]+ by the [0-9a-z]+th\b", r.text.split("overdue")[0][-60:])


async def test_brief_count_matches_jobs(Session):
    from herdcall.numbers import find_numbers
    from herdcall.scheduler import build_brief
    with Session() as s:
        herd = s.get(Herd, 1)
        script = build_brief(s, herd, NOW + timedelta(days=12))
    if script:
        n = find_numbers(script.split("with ", 1)[1])[0].as_int
        body = script.split("today: ", 1)[1].split(". Say again")[0]
        items = body.split("; ")
        more = re.search(r"and (\w+) more", body)
        assert len(items) - (1 if more else 0) + (find_numbers(more.group(1))[0].as_int if more else 0) == n


def test_pdf_header_counts(Session):
    from herdcall.auditpack import build_audit_pack
    _many_withdrawals(Session)
    with Session() as s:
        pdf = build_audit_pack(s, 1, NOW)
    assert pdf[:5] == b"%PDF-"
    import zlib
    raw = b""
    for chunk in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", pdf, re.S):
        try:
            raw += zlib.decompress(chunk)
        except zlib.error:
            pass
    assert b"Animals on withdrawal today" in raw and b"Open withdrawal records" in raw


# ------------------------------------------------------------------ F: no verbatim repeats; brief; product Qs
async def test_sire_breed_never_repeated_verbatim(dialogue):
    """Judge: 'What's the sire breed?' x3 after 'heifer calf' and 'yes'."""
    await say(dialogue, "forty-two calved")
    r1 = await say(dialogue, "heifer calf")
    r2 = await say(dialogue, "yes")
    r3 = await say(dialogue, "yes")
    assert r1.text == "What's the sire breed?"
    assert r2.text != r1.text and "like Angus or Friesian" in r2.text and "skip" in r2.text
    assert r3.text not in (r1.text, r2.text) and "skip" in r3.text
    r4 = await say(dialogue, "skip")
    assert "mark that to complete" in r4.text and "sire not recorded" in r4.text.lower()


async def test_confirm_misses_rephrase_then_keypad(dialogue):
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    texts = [(await say(dialogue, "blah blah")).text for _ in range(3)]
    assert len(set(texts)) == 3 and "press 1" in texts[2]


async def test_idle_unknown_not_repeated_verbatim(dialogue):
    a = await say(dialogue, "the weather is fierce")
    b = await say(dialogue, "the match last night")
    assert a.text != b.text


@pytest.fixture
def brief(Session, bus):
    from herdcall.scheduler import build_brief
    call_id = ensure_call(Session, "CAbrief", 1, "+353000000000", "outbound", "simulator")
    d = Dialogue(Session, 1, call_id, RuleBrain(), bus=bus, now=lambda: NOW, mode="brief")
    with Session() as s:
        d.brief_script = build_brief(s, s.get(Herd, 1), NOW)
    return d


async def test_brief_follow_up_about_a_cow_is_answered(brief):
    """Judge: 'what's the calf for thirty-two about' -> 'Thirty-two. Go on.'"""
    r = await say(brief, "what's the calf for thirty-two about")
    assert "Go on" not in r.text
    assert "thirty-two" in r.text.lower()
    assert re.search(r"register|tag|nothing due", r.text, re.I)


async def test_brief_follow_ups_go_to_rules_not_the_model(Session, bus):
    from herdcall.scheduler import build_brief

    class Boom(FakeLLM):
        async def interpret(self, utterance, ctx):
            raise AssertionError("model called on a 7am follow-up the rules understand")

    call_id = ensure_call(Session, "CAb2", 1, "+353000000000", "outbound", "simulator")
    d = Dialogue(Session, 1, call_id, HybridBrain([Boom([])]), bus=bus, now=lambda: NOW, mode="brief")
    with Session() as s:
        d.brief_script = build_brief(s, s.get(Herd, 1), NOW)
    for q in ("what's the calf for thirty-two about", "is forty-four clear to sell", "what's due", "say that again"):
        r = await say(d, q)
        assert r.text and "Go on" not in r.text


@pytest.mark.parametrize("q,expect", [
    ("how long is ketofen", r"Ketofen: milk zero; meat four days"),
    ("what's the withdrawal on metacam", r"Metacam: milk five days; meat fifteen days"),
    ("how long is pen and strep", r"Pen and Strep: milk two days; meat twenty-one days"),
    ("how long is cepravin", r"Cepravin dry cow tubes: milk out till four days after calving"),
    ("how long is engemycin", r"Engemycin spray.*Engemycin injection|Engemycin injection.*Engemycin spray"),
    ("how long is nuflor", r"not for cows giving milk"),
])
async def test_product_withdrawal_questions(dialogue, q, expect):
    r = await say(dialogue, q)
    assert re.search(expect, r.text), r.text
    assert "Which animal" not in r.text and dialogue.draft is None


async def test_unknown_product_question_is_not_guessed(dialogue):
    r = await say(dialogue, "how long is Zorbaflex")
    assert "won't guess" in r.text and dialogue.draft is None


async def test_product_question_routed_to_rules_even_with_a_model(Session, bus):
    d = llm_dialogue(Session, bus, [[Intent("log_treatment", {"product": "ketofen"})]])
    r = await say(d, "how long is ketofen")
    assert r.text.startswith("Ketofen: milk zero") and d.draft is None


def test_every_product_has_a_spoken_withdrawal():
    for m in medicines().values():
        text = describe_withdrawal(m)
        assert text.startswith(m.spoken) and "meat" in text


# ------------------------------------------------------------------ H: keypad keeps the product question
async def test_keypad_cow_keeps_which_synulox(dialogue):
    await say(dialogue, "gave synulox")
    dialogue.handle_dtmf("4")
    r = dialogue.handle_dtmf("7")
    r = dialogue.handle_dtmf("#")
    assert "Synulox" in r.text and "What did you give" not in r.text


# ------------------------------------------------------------------ J: supplier only when stated
async def test_supplier_blank_unless_stated(dialogue, Session):
    await say(dialogue, "forty-seven got ten mils of pen and strep")
    await say(dialogue, "yes")
    await say(dialogue, "forty-four got ten mils of pen and strep, bought it from Ballyhoura Vets")
    await say(dialogue, "yes")
    a, b = saved(Session)[-2:]
    assert a.supplier == "" and b.supplier == "Ballyhoura Vets"


# ------------------------------------------------------------------ read-back length
@pytest.mark.parametrize("line", [
    "Fifty-two got twenty mils of Pen and Strep, no, thirty",
    "forty-seven got twenty mils of metacam",
    "forty-nine got a tube of cobactan",
    "forty-four got ten mils of tetroxy la",
])
async def test_readback_is_short(dialogue, line):
    r = await say(dialogue, line)
    readback = r.text.split(" Say yes")[0]
    med_caveat = max((len(m.caveat.split()) for m in medicines().values() if m.caveat and m.caveat in readback),
                     default=0)
    words = len(readback.split()) - med_caveat
    assert words <= 22, (words, readback)
    assert re.search(r"label date|withdrawal zero|Not for cows|Dry cow", readback)
    assert "Meat clear" in readback or "Meat withdrawal zero" in readback


def test_counted_never_says_and_one_more():
    from herdcall.dialogue import _counted
    assert "more" not in _counted(7, "due", [f"item {i}" for i in range(7)])
    t = _counted(9, "due", [f"item {i}" for i in range(9)])
    assert t.endswith("; and three more on the dashboard.") and t.startswith("Nine due: ")
