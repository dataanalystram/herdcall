"""QA round 3 (live site, 30 Dec): read-back summary shows product names not ids; 7 am panel snooze state."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from herdcall.app import create_app
from herdcall.db import ScheduledCall


def herd_of(client):
    from sqlalchemy import select

    from herdcall.db import Herd
    with client.app.state.Session() as s:
        return s.scalars(select(Herd.id).where(Herd.session_key == client.cookies["hc_demo"])).one()


@pytest.fixture
def client():
    with TestClient(create_app("sqlite://", start_scheduler=False)) as c:
        yield c


async def test_draft_summary_has_product_name_not_id(dialogue, bus):
    await dialogue.handle("fifty-two got thirty mils of pen and strep")
    drafts = [m for m in bus.history if m["type"] == "draft"]
    assert drafts
    summary = drafts[-1]["summary"]
    assert "pen_strep" not in summary and "Pen" in summary and "30 ml" in summary and "Cow 52" in summary


async def test_draft_summary_other_product(dialogue, bus):
    for u in ["Gave 47 some Zactran", "save it", "ten mils"]:
        await dialogue.handle(u)
    summary = [m for m in bus.history if m["type"] == "draft"][-1]["summary"]
    assert "other:" not in summary and "Zactran (other, check label)" in summary


def test_brief_panel_shows_snooze_not_pending_as_last(client):
    S = client.app.state.Session
    client.get("/api/session")
    hid = herd_of(client)
    now = datetime.now(timezone.utc)
    with S() as s:
        s.add(ScheduledCall(herd_id=hid, run_at=now - timedelta(minutes=5), kind="brief", status="placed"))
        s.add(ScheduledCall(herd_id=hid, run_at=now + timedelta(hours=1), kind="brief"))
        s.commit()
    b = client.get("/api/brief").json()
    assert b["last"]["status"] == "placed"
    assert b["snoozed_until"] is not None
    assert b["next_at"][:16] == b["snoozed_until"][:16] or b["next_at"] < b["snoozed_until"]


def test_brief_panel_no_snooze(client):
    b = client.get("/api/brief").json()
    assert b["snoozed_until"] is None
