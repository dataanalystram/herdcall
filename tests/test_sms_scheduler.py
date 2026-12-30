from datetime import date, datetime, timedelta

from sqlalchemy import select

from herdcall.db import ScheduledCall
from herdcall.rules import TZ
from herdcall.scheduler import build_brief, next_brief_at, run_due
from herdcall.sms import format_receipt, is_gsm7, segments
from tests.conftest import NOW


def test_receipt_gsm7_and_bounded():
    recs = [{"kind": "treatment", "animal": 52, "product": "Pen & Strep Suspension for Injection", "quantity_ml": 30.0,
             "administered_by": "Ram", "vet": "Dr. Hayes", "milk_status": "withdrawal",
             "milk_clear_at": datetime(2027, 2, 12, 17, tzinfo=TZ), "meat_clear_on": date(2027, 3, 3)}] * 12
    body = format_receipt(recs, NOW, "R1550017")
    assert is_gsm7(body) and segments(body) <= 3
    assert body.endswith("Ring back to fix. Not filed with AIM.")


def test_receipt_content():
    body = format_receipt([{"kind": "calving", "dam": 44, "calf_sex": "F", "sire_breed": "Angus",
                            "calving_ease": "assisted", "tag_by": date(2027, 3, 2), "register_by": date(2027, 3, 9)}],
                          NOW)
    assert "CALVING #44: heifer calf, Angus sire, assisted. Tag by Tue 2 Mar, register by Tue 9 Mar." in body


def test_unicode_segments():
    assert segments("a" * 160) == 1 and segments("a" * 161) == 2 and segments("é" * 10) == 1
    assert segments("\u2603" * 71) == 2


def test_next_brief_dst_safe():
    before = datetime(2027, 3, 27, 22, 0, tzinfo=TZ)
    nxt = next_brief_at(before, 7)
    assert nxt.hour == 7 and nxt.date() == date(2027, 3, 28) and nxt.utcoffset() == timedelta(hours=1)


def test_brief_script(Session):
    from herdcall.db import Herd
    with Session() as s:
        herd = s.get(Herd, 1)
        text = build_brief(s, herd, NOW)
    assert text.startswith("Morning Ram, HerdCall here with")
    assert "press 1 to hear that again" in text and "say snooze" in text
    assert "safe" not in text.lower()


async def test_run_due_places_once_and_skips_late(Session):
    placed = []

    async def placer(herd, script):
        placed.append(script)
        return None
    at7 = datetime.combine(NOW.date(), datetime.min.time(), tzinfo=TZ).replace(hour=7, minute=1)
    await run_due(Session, at7, placer)
    await run_due(Session, at7 + timedelta(minutes=1), placer)
    assert len(placed) == 1
    with Session() as s:
        s.add(ScheduledCall(herd_id=1, run_at=at7 - timedelta(hours=5)))
        s.commit()
    await run_due(Session, at7 + timedelta(minutes=2), placer)
    with Session() as s:
        statuses = {r.status for r in s.scalars(select(ScheduledCall)).all()}
    assert "skipped" in statuses and len(placed) == 1


async def test_placer_failure_recorded(Session):
    async def boom(herd, script):
        raise RuntimeError("twilio down")
    at7 = datetime.combine(NOW.date(), datetime.min.time(), tzinfo=TZ).replace(hour=7, minute=5)
    await run_due(Session, at7, boom)
    with Session() as s:
        assert s.scalars(select(ScheduledCall)).first().status == "failed"
