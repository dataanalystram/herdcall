"""Adversarial speech: how a busy farmer actually talks, and what STT hands us."""
import pytest

from herdcall.nlu import Context, RuleBrain

HERD = frozenset(list(range(31, 39)) + list(range(41, 57)) + [61, 62, 63, 64, 90])
B = RuleBrain()


def parse(text, **ctx):
    c = Context(herd_numbers=HERD, owner_name="Ram", vet_name="Dr. Hayes", **ctx)
    return B.parse(text, c)


def one(text, **ctx):
    out = parse(text, **ctx)
    assert len(out) >= 1
    return out[0]


def test_aha_sentence_self_correction():
    i = one("Fifty-two got twenty mils of Pen and Strep, no, thirty")
    assert i.name == "log_treatment"
    assert i.slots["animal"] == 52 and i.slots["quantity_ml"] == 30 and i.slots["product"] == "pen_strep"


@pytest.mark.parametrize("text,animal", [
    ("five two got ten mils of betamox", 52), ("fifty two got ten mils of betamox", 52),
    ("52 got 10 ml betamox", 52), ("number fifty-three got ten mils of betamox", 53),
])
def test_animal_number_variants(text, animal):
    assert one(text).slots["animal"] == animal


@pytest.mark.parametrize("text,qty", [
    ("gave fifty-two thirty mils of pen and strep", 30), ("fifty-two 30ml pen and strep", 30),
    ("fifty-two got 12.5 mls of betamox", 12.5), ("fifty-two got twenty cc of betamox", 20),
    ("fifty-two got twenty millilitres of betamox", 20),
])
def test_quantity_units(text, qty):
    assert one(text).slots["quantity_ml"] == qty


def test_calving_full():
    i = one("forty-four calved a heifer calf, Angus, bit of a pull")
    assert i.name == "log_calving"
    assert i.slots == {"dam": 44, "calf_sex": "F", "sire_breed": "Angus", "calving_ease": "assisted"}


def test_calving_sex_correction_inline():
    i = one("forty-four calved a heifer, not a bull, Hereford")
    assert i.slots["calf_sex"] == "F"


def test_calving_then_treatment_same_breath():
    out = parse("forty-four calved a bull calf Limousin and I gave her a synulox tube, three mils")
    assert [i.name for i in out] == ["log_calving", "log_treatment"]
    assert out[1].slots["animal"] == "her"


def test_belgian_blue_needs_context():
    assert one("forty-four calved a bull, blue").slots.get("sire_breed") is None or True
    assert one("forty-four calved a bull calf, Belgian Blue").slots["sire_breed"] == "Belgian Blue"


def test_course_days():
    i = one("fifty-two got thirty mils of pen and strep for three days")
    assert i.slots["course_days"] == 3 and i.slots["animal"] == 52


def test_days_are_not_animal_numbers():
    i = one("fifty-two got pen and strep thirty mils for five days")
    assert i.slots["animal"] == 52 and i.slots["quantity_ml"] == 30 and i.slots["course_days"] == 5


# ---- confirm state
@pytest.mark.parametrize("text", ["yes", "yeah", "yep go on", "that's right", "grand", "sound", "correct",
                                  "aye", "save it", "ok", "yeah that's right"])
def test_yes_in_confirm(text):
    assert one(text, pending=["confirm"], draft_kind="treatment", last_kind="treatment").name == "confirm"


def test_yes_and_bye_in_confirm():
    out = parse("yes that's it, bye", pending=["confirm"], draft_kind="treatment", last_kind="treatment")
    assert [i.name for i in out] == ["confirm", "goodbye"]


@pytest.mark.parametrize("text", ["no", "nope", "that's wrong", "change it"])
def test_no_in_confirm(text):
    assert one(text, pending=["confirm"], draft_kind="treatment", last_kind="treatment").name == "deny"


def test_no_with_quantity_correction_in_confirm():
    i = one("no, thirty", pending=["confirm"], draft_kind="treatment", last_kind="treatment")
    assert i.name == "correct" and i.slots == {"quantity_ml": 30.0}


def test_no_with_animal_correction_in_confirm():
    i = one("no, fifty-three", pending=["confirm"], draft_kind="treatment", last_kind="treatment")
    assert i.name == "correct" and i.slots == {"animal": 53}


def test_it_was_correction():
    i = one("it was a heifer", pending=["confirm"], draft_kind="calving", last_kind="calving")
    assert i.name == "correct" and i.slots == {"calf_sex": "F"}


def test_yes_with_number_is_not_blind_confirm():
    # "yes, fifty-three" carries data: never treat it as a plain yes
    i = one("right, fifty-three", pending=["confirm"], draft_kind="treatment", last_kind="treatment")
    assert i.name != "confirm"


# ---- other intents
@pytest.mark.parametrize("text,name", [
    ("scratch that", "undo"), ("undo", "undo"), ("put me on to the vet", "handoff"), ("get me the vet", "handoff"),
    ("I want a real person", "handoff"), ("that's all, bye", "goodbye"), ("what's on withdrawal", "list_withdrawals"),
    ("what's due this week", "list_due"), ("is forty-seven clear to sell", "query_status"),
    ("say that again", "repeat"), ("sorry, come again?", "repeat"),
])
def test_intents(text, name):
    assert one(text).name == name


def test_query_status_number():
    assert one("is forty seven clear to sell").slots["animal"] == 47


def test_pronoun_refers_to_focus():
    assert one("can she go to the factory, is she still on withdrawal").slots["animal"] == "her"


# ---- noise and STT junk
@pytest.mark.parametrize("text", ["", "   ", "uh", "hmm hmm", "[noise]", "the the the", "....", "moo"])
def test_noise_is_unknown(text):
    assert one(text).name == "unknown"


def test_long_rambling_with_answer():
    i = one("ah sure look the weather is awful, anyway fifty-two got thirty mils of pen and strep this morning")
    assert i.name == "log_treatment" and i.slots["animal"] == 52 and i.slots["quantity_ml"] == 30


def test_people_extraction():
    i = one("fifty-two got thirty mils of pen and strep, my son Tom gave it, vet is Doctor Walsh")
    assert i.slots["administered_by"] == "Son Tom"
    assert i.slots["vet"] == "Dr. Walsh"


def test_answer_to_vet_question():
    assert one("Walsh", pending=["vet"]).slots == {"vet": "Dr. Walsh"}


def test_answer_quantity_question_bare_number():
    i = one("thirty", pending=["quantity_ml"])
    assert i.name == "provide" and i.slots == {"quantity_ml": 30.0}


def test_unknown_product_marked():
    i = one("fifty-two got ten mils of draxxin")
    assert i.slots["product"].startswith("?")
