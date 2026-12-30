"""Every transcript the round-1 judge used, replayed as a test, plus the dead ends it found.

Judge report: work/herdcall-judge-round1.md (B: Engemycin shot, C: status question, D: off-script,
E: the 7 am call's spoken controls).
"""

import re

import pytest
from sqlalchemy import select

from herdcall.db import Event, ScheduledCall, Treatment
from herdcall.dialogue import Dialogue, ensure_call
from herdcall.nlu import RuleBrain

from .conftest import NOW


async def say(d, text):
    return await d.handle(text)


def treatments(Session):
    with Session() as s:
        return s.scalars(select(Treatment).where(Treatment.event_id.in_(
            select(Event.id).where(Event.call_id.is_not(None))))).all()


@pytest.fixture
def brief(Session, bus):
    call_id = ensure_call(Session, "CAbrief", 1, "+353000000000", "outbound", "simulator")
    d = Dialogue(Session, 1, call_id, RuleBrain(), bus=bus, now=lambda: NOW, mode="brief")
    d.brief_script = ("Morning Ram, HerdCall here with two jobs today: tag fifty's calf by Friday; "
                      "forty-four's label milk withdrawal ends today. Say again or press 1 to hear that again, "
                      "say snooze or press 2 to snooze for an hour, or just talk to me.")
    return d


# ---------------------------------------------------------------- B. Engemycin shot (was CRITICAL)
async def test_B_brown_one_shot_of_engemycin(dialogue, Session):
    r = await say(dialogue, "Gave the brown one a shot of Engemycin this morning")
    assert "no one" not in r.text.lower() and "can't find number one" not in r.text
    assert "Which animal" in r.text  # "the brown one" is not cow 1
    r = await say(dialogue, "Forty-one")
    assert "How many mils" in r.text
    r = await say(dialogue, "Ten mils")
    assert "Engemycin injection" in r.text and "spray" not in r.text.lower()
    assert "zero" not in r.text.lower()
    assert "long-acting" in r.text  # 41 is a dairy cow in milk: the prolonged-action caveat is spoken
    await say(dialogue, "yes")
    t = treatments(Session)[-1]
    assert t.medicine_id == "engemycin_dd" and t.meat_withdrawal_days == 35 and t.milk_withdrawal_hours == 96


async def test_B_bare_engemycin_asks_injection_or_spray(dialogue, Session):
    r = await say(dialogue, "forty-one got ten mils of engemycin")
    assert re.search(r"Engemycin injection or the Engemycin spray|Engemycin spray or the Engemycin injection",
                     r.text)
    assert dialogue.state == "collect" and treatments(Session) == []
    r = await say(dialogue, "the injection")
    assert "Engemycin injection" in r.text and "Say yes or press 1" in r.text


@pytest.mark.parametrize("answer,expected", [
    ("a jab", "engemycin_dd"), ("it was a shot", "engemycin_dd"), ("the needle one", "engemycin_dd"),
    ("the spray", "engemycin_spray"), ("I sprayed it on", "engemycin_spray"),
])
async def test_B_answer_to_which_form(dialogue, Session, answer, expected):
    await say(dialogue, "forty-one got ten mils of engemycin")
    await say(dialogue, answer)
    assert dialogue.draft.slots["product"] == expected


async def test_B_which_form_unclear_answer_asks_again(dialogue):
    await say(dialogue, "forty-one got ten mils of engemycin")
    r = await say(dialogue, "the usual stuff")
    assert "injection" in r.text.lower() and "spray" in r.text.lower()
    assert dialogue.draft and "product" not in dialogue.draft.slots


@pytest.mark.parametrize("utterance", [
    "forty-one got ten mils of alamycin", "forty-one got a jab of alamycin, ten mils",
    "forty-one got ten mils of synulox", "forty-one got ten mils of noromectin",
    "forty-one got ten mils of ivomec", "forty-one got ten mils of closamectin",
    "forty-one got ten mils of betamox", "forty-one got ten mils of tetroxy",
    "forty-one got ten mils of cobactan", "forty-one got ten mils of dectomax",
])
async def test_B_every_multi_form_brand_asks_in_dialogue(dialogue, Session, utterance):
    r = await say(dialogue, utterance)
    assert r.text.startswith(("Was that the", "Which one was it")), r.text
    assert treatments(Session) == []


# ---------------------------------------------------------------- C. status questions
@pytest.mark.parametrize("q", [
    "When can I sell cow 44 milk?", "when can I sell 44's milk", "is forty-four clear",
    "can forty-four's milk go back in the tank", "is 44 still on withdrawal", "can I sell 44",
])
async def test_C_status_question_answered_from_rules(dialogue, q):
    r = await say(dialogue, q)
    assert "Forty-four" in r.text and "Go on" not in r.text
    assert "safe" not in r.text.lower()
    assert "milk" in r.text.lower() or "slaughter" in r.text.lower()


async def test_C_unknown_cow_has_a_way_out(dialogue):
    r = await say(dialogue, "Thirty calved last night")
    assert "can't find number thirty" in r.text and "Say the number again" in r.text


# ---------------------------------------------------------------- D. off-script
async def test_D_off_topic_explains_the_line(dialogue):
    r = await say(dialogue, "What is the weather like in Limerick")
    assert "medicine and calving records" in r.text and "didn't catch" not in r.text


async def test_D_who_are_you(dialogue):
    r = await say(dialogue, "who are you")
    assert "HerdCall" in r.text and "AI" in r.text


async def test_D_metacam_is_known_now(dialogue):
    r = await say(dialogue, "Gave 47 some Metacam")
    assert "How many mils" in r.text
    r = await say(dialogue, "twenty mils")
    assert "Metacam" in r.text and "Say yes" in r.text


async def test_D_unknown_medicine_offers_other_or_vet(dialogue, Session):
    r = await say(dialogue, "Gave 47 some Zactran")
    assert "Zactran" in r.text and "won't guess" in r.text and "vet" in r.text and "other" in r.text
    assert "Go on" not in r.text
    r = await say(dialogue, "save it")
    assert "How many mils" in r.text
    r = await say(dialogue, "ten mils")
    assert "check label" in r.text and "Say yes" in r.text
    r = await say(dialogue, "yes")
    assert r.text.startswith("Saved, marked check label")
    t = treatments(Session)[-1]
    assert t.medicine_id == "other" and t.product_name == "Zactran" and t.meat_clear_on is None
    assert t.milk_status == "check_label"
    r = await say(dialogue, "is forty-seven clear to sell")
    assert "Zactran" in r.text and "check the box" in r.text.lower()


async def test_D_unknown_medicine_vet(dialogue):
    await say(dialogue, "Gave 47 some Zactran")
    r = await say(dialogue, "get the vet")
    assert r.handoff and r.end


async def test_D_go_on_loop_is_capped(dialogue):
    r1 = await say(dialogue, "Forty-seven")
    assert r1.text.endswith("Go on.")
    r2 = await say(dialogue, "yes")
    assert "Go on" not in r2.text and "What happened with forty-seven" in r2.text
    r3 = await say(dialogue, "hmm")
    assert "Go on" not in r3.text or r3.text.count("Go on") <= 1


async def test_D_never_two_go_ons_in_a_row(dialogue):
    replies = [await say(dialogue, u) for u in ["Forty-seven", "yes", "yes", "forty-seven", "right"]]
    for a, b in zip(replies, replies[1:]):
        assert not (a.text.endswith("Go on.") and b.text.endswith("Go on.")), (a.text, b.text)


async def test_D_correction_after_unknown_metacam(dialogue):
    await say(dialogue, "Gave 47 some Metacam")
    r = await say(dialogue, "no wait it was 20 mils")
    assert "twenty mils of Metacam" in r.text


# ---------------------------------------------------------------- E. the 7 am call's spoken controls
async def test_E_spoken_press_one_repeats_not_cow_one(brief):
    r = await say(brief, "Press 1")
    assert "One. Go on" not in r.text and "two jobs" in r.text


async def test_E_spoken_press_two_snoozes(brief, Session):
    r = await say(brief, "press two")
    assert r.end and "an hour" in r.text
    with Session() as s:
        assert s.scalars(select(ScheduledCall)).first() is not None


async def test_E_snooze_it(brief, Session):
    r = await say(brief, "OK snooze it")
    assert r.end and "an hour" in r.text


async def test_E_repeat(brief):
    r = await say(brief, "say that again")
    assert "two jobs" in r.text


async def test_E_who_are_you_on_the_brief(brief):
    r = await say(brief, "who are you")
    assert "HerdCall" in r.text and "snooze" in r.text


async def test_E_ok_thanks_ends(brief):
    r = await say(brief, "ok thanks")
    assert r.end


async def test_press_one_in_confirm_saves(dialogue, Session):
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    r = await say(dialogue, "press one")
    assert r.text.startswith("Saved.") and len(treatments(Session)) == 1


async def test_press_one_never_cow_one(dialogue):
    r = await say(dialogue, "press 1")
    assert "can't find number one" not in r.text and "One. Go on" not in r.text


async def test_brief_script_mentions_spoken_controls(Session):
    from herdcall.db import Herd
    from herdcall.scheduler import build_brief
    with Session() as s:
        text = build_brief(s, s.get(Herd, 1), NOW)
    assert "say snooze" in text.lower() and "again" in text.lower()
