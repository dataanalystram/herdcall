import re

from sqlalchemy import select

from herdcall.db import Event, Treatment
from herdcall.speech import for_tts


async def say(d, text):
    return await d.handle(text)


def saved(Session, kind=None):
    with Session() as s:
        q = select(Event).where(Event.call_id.is_not(None))
        if kind:
            q = q.where(Event.kind == kind)
        return s.scalars(q.order_by(Event.id)).all()


async def test_confirm_before_save(dialogue, Session):
    r = await say(dialogue, "Fifty-two got twenty mils of Pen and Strep, no, thirty")
    assert "Say yes or press 1 to save" in r.text
    assert dialogue.state == "confirm"
    assert saved(Session) == []  # nothing written yet
    r = await say(dialogue, "yeah")
    assert r.text.startswith("Saved.")
    rows = saved(Session, "treatment")
    assert len(rows) == 1 and rows[0].data["quantity_ml"] == 30.0 and rows[0].confirmed_via == "speech"


async def test_keypad_1_confirms_and_2_changes(dialogue, Session):
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    r = dialogue.handle_dtmf("2")
    assert "What should I change" in r.text and saved(Session) == []
    r = await say(dialogue, "forty mils")
    assert "forty mils" in r.text and dialogue.state == "confirm"
    r = dialogue.handle_dtmf("1")
    assert r.text.startswith("Saved.")
    assert saved(Session)[0].data["quantity_ml"] == 40 and saved(Session)[0].confirmed_via == "dtmf"


async def test_no_alone_does_not_save(dialogue, Session):
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    r = await say(dialogue, "no")
    assert "change" in r.text.lower() and saved(Session) == []


async def test_correction_in_confirm_rereads(dialogue, Session):
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    r = await say(dialogue, "no, fifty-three")
    assert r.text.startswith("Right. Fifty-three,") and "Say yes" in r.text and saved(Session) == []


async def test_revision_after_save_keeps_history(dialogue, Session):
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    await say(dialogue, "yes")
    r = await say(dialogue, "no, it was fifty-three")
    assert "Fifty-three" in r.text and dialogue.state == "confirm"
    # old record still valid until the revision is confirmed
    assert [e.voided for e in saved(Session)] == [False]
    r = await say(dialogue, "yes")
    assert "revision two" in r.text
    rows = saved(Session)
    assert [(e.revision, e.voided) for e in rows] == [(1, True), (2, False)]
    assert rows[1].supersedes_id == rows[0].id
    with Session() as s:
        ts = s.scalars(select(Treatment).order_by(Treatment.id)).all()[-2:]
        assert [t.voided for t in ts] == [True, False]


async def test_milk_wording_never_safe(dialogue):
    r = await say(dialogue, "fifty-two got thirty mils of pen and strep")
    low = r.text.lower()
    assert "label date" in low and "test" in low
    assert not re.search(r"\b(safe|clear to go|fine to)\b", low)


async def test_not_authorised_in_milk_warns(dialogue):
    r = await say(dialogue, "fifty-two got thirty mils of noromectin pour on")
    assert "Not for cows in milk" in r.text


async def test_dry_cow_no_milk_line(dialogue):
    r = await say(dialogue, "fifty-three got thirty mils of pen and strep")  # 53 is dry in the demo herd
    assert "milk" not in r.text.lower().split("say yes")[0]


async def test_zero_withdrawal_stated(dialogue, Session):
    r = await say(dialogue, "fifty-two got ten mils of engemycin spray")
    assert "zero" in r.text
    await say(dialogue, "yes")
    with Session() as s:
        t = s.scalars(select(Treatment).where(Treatment.event_id.is_not(None)).order_by(Treatment.id.desc())).first()
        assert t.meat_withdrawal_days == 0 and t.meat_clear_on == t.administered_at.date()


async def test_art108_fields_on_save(dialogue, Session):
    await say(dialogue, "fifty-two got thirty mils of pen and strep for three days")
    await say(dialogue, "yes")
    with Session() as s:
        t = s.scalars(select(Treatment).order_by(Treatment.id.desc())).first()
    assert t.administered_at is not None and t.product_name and t.quantity_ml == 30   # (a)(b)(c)
    assert t.supplier == ""  # (d) never guessed on a voice record: blank = "to complete" (judge round 2, J)
    assert t.animal_id  # (f)
    assert t.prescribing_vet == "Dr. Hayes" and t.prescribing_vet_contact  # (g)
    assert t.meat_withdrawal_days == 21 and t.meat_clear_on  # (h) as an END date
    assert t.course_days == 3 and t.last_dose_at > t.administered_at  # (i)
    assert t.administered_by == "Ram"


async def test_defaults_not_spoken_but_shown_and_others_read_back(dialogue):
    """Short read-back: the usual person and vet are on the screen and the receipt; anyone else is spoken."""
    r = await say(dialogue, "fifty-two got thirty mils of pen and strep")
    assert "given by" not in r.text.lower() and "Dr. Hayes" not in r.text
    assert dialogue.draft.slots["administered_by"] == "Ram" and dialogue.draft.slots["vet"] == "Dr. Hayes"
    await say(dialogue, "no, my son Sean gave it")
    r = await say(dialogue, "vet was Dr Walsh")
    assert "Given by Son Sean" in r.text and "Vet Dr. Walsh" in r.text


async def test_unknown_medicine_not_guessed(dialogue, Session):
    r = await say(dialogue, "fifty-two got ten mils of draxxin")
    assert "won't guess" in r.text and "Draxxin" in r.text and dialogue.state == "collect"
    assert saved(Session) == []


async def test_unknown_animal_goes_to_keypad(dialogue):
    r = await say(dialogue, "twenty-nine got ten mils of betamox la")
    assert "can't find number twenty-nine" in r.text and dialogue.state == "dtmf"
    for k in "52":
        assert dialogue.handle_dtmf(k) is None
    r = dialogue.handle_dtmf("#")
    assert "fifty-two" in r.text and dialogue.state == "confirm"


async def test_keypad_tag_suffix(dialogue, Session):
    from herdcall.db import Animal
    with Session() as s:
        tag = s.scalars(select(Animal).where(Animal.mgmt_no == 47)).first().tag
    await say(dialogue, "gave her ten mils of betamox")
    dialogue.state, dialogue.dtmf_slot = "dtmf", "animal"
    for k in tag.replace(" ", "")[-4:]:
        dialogue.handle_dtmf(k)
    r = dialogue.handle_dtmf("#")
    assert "forty-seven" in r.text


async def test_calving_flow(dialogue, Session):
    r = await say(dialogue, "forty-four calved a heifer calf")
    assert r.text == "What's the sire breed?"
    r = await say(dialogue, "Angus")
    assert "Forty-four calved, heifer calf, Angus sire" in r.text and "Tag her by" in r.text
    r = await say(dialogue, "yes")
    assert "remind you about the tag" in r.text
    ev = saved(Session, "calving")[0]
    assert ev.data["tag_by"] == "2027-03-02" and ev.data["register_by"] == "2027-03-09"


async def test_goodbye_with_unconfirmed_draft_not_saved(dialogue, Session):
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    r = await say(dialogue, "that's all, bye")
    assert r.end and "didn't save the treatment" in r.text and saved(Session) == []


async def test_yes_and_bye_saves_then_ends(dialogue, Session):
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    r = await say(dialogue, "yes that's it, bye")
    assert r.end and len(saved(Session)) == 1


async def test_undo_last_record(dialogue, Session):
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    await say(dialogue, "yes")
    r = await say(dialogue, "scratch that")
    assert "Scratched the treatment for fifty-two" in r.text
    assert saved(Session)[0].voided


async def test_status_query_uses_records(dialogue):
    r = await say(dialogue, "is forty-seven clear to sell")
    assert r.text.startswith("No. Forty-seven is on withdrawal")
    r = await say(dialogue, "is forty-one clear to sell")
    assert "no withdrawal running in your records" in r.text


async def test_withdrawals_and_due(dialogue):
    assert "on withdrawal" in (await say(dialogue, "what's on withdrawal")).text
    assert "due" in (await say(dialogue, "what's due this week")).text.lower()


async def test_repeat(dialogue):
    first = await say(dialogue, "fifty-two got thirty mils of pen and strep")
    again = await say(dialogue, "say that again")
    assert again.text == first.text


async def test_handoff_summary(dialogue):
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    await say(dialogue, "yes")
    r = await say(dialogue, "put me on to the vet")
    assert r.end and r.handoff["to"] == "vet"
    assert "Pen & Strep" in r.handoff["summary"] and "cow 52" in r.handoff["summary"]
    assert "Dr. Hayes" in r.text


async def test_handoff_mentions_unsaved_draft(dialogue):
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    r = await say(dialogue, "get me the vet")
    assert "haven't saved the treatment" in r.text and "unconfirmed" in r.handoff["summary"]


def test_silence_stages(dialogue):
    assert dialogue.on_silence(1).text.startswith("Still there?")
    assert "key" in dialogue.on_silence(2).text
    r = dialogue.on_silence(3)
    assert r.end and dialogue.state == "ended"


async def test_silence_in_confirm_mentions_save(dialogue):
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    assert "press 1 to save the treatment" in dialogue.on_silence(1).text
    r = dialogue.on_silence(3)
    assert "didn't save the treatment" in r.text


async def test_tts_normalised_everywhere(dialogue):
    texts = []
    for u in ["fifty-two got thirty mils of pen and strep", "no, 53", "yes", "what's on withdrawal",
              "what's due this week", "is 47 clear to sell", "put me on to the vet"]:
        texts.append(for_tts((await say(dialogue, u)).text))
    for t in texts:
        assert "Dr." not in t and not re.search(r"\b\d{1,3}\b", t) and " ml" not in t, t


async def test_receipt_sent_once(dialogue, Session):
    from herdcall.db import Sms
    await say(dialogue, "fifty-two got thirty mils of pen and strep")
    await say(dialogue, "yes")
    await dialogue.finish()
    await dialogue.finish()
    with Session() as s:
        rows = s.scalars(select(Sms)).all()
    assert len(rows) == 1 and "REMEDY #52" in rows[0].body and rows[0].status == "dry_run"
