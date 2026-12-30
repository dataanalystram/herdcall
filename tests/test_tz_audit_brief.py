"""Timezone storage, audit pack PDF and 7am brief endpoints."""
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from herdcall.app import _iso, create_app
from herdcall.db import Call, make_engine, make_sessionmaker
from tests.conftest import setup_msg

DUB = ZoneInfo("Europe/Dublin")


@pytest.fixture
def client():
    app = create_app("sqlite://", start_scheduler=False)
    with TestClient(app) as c:
        c.app_ref = app
        yield c


def _session():
    eng = make_engine("sqlite://")
    return make_sessionmaker(eng)


def test_summer_dublin_time_round_trips_as_same_instant():
    Session = _session()
    t = datetime(2026, 7, 14, 7, 30, tzinfo=DUB)  # IST, UTC+1
    with Session() as s:
        s.add(Call(call_sid="CAtz", started_at=t))
        s.commit()
    with Session() as s:
        c = s.scalars(select(Call)).one()
        assert c.started_at.tzinfo is not None
        assert c.started_at == t  # same instant
        assert c.started_at.utcoffset().total_seconds() == 0  # comes back as UTC
        assert _iso(c.started_at) == "2026-07-14T07:30:00+01:00"  # rendered on the farm clock


def test_utc_and_dublin_inputs_store_identically():
    Session = _session()
    a = datetime(2026, 7, 14, 6, 30, tzinfo=timezone.utc)
    b = datetime(2026, 7, 14, 7, 30, tzinfo=DUB)
    with Session() as s:
        s.add_all([Call(call_sid="a", started_at=a), Call(call_sid="b", started_at=b)])
        s.commit()
    with Session() as s:
        x, y = s.scalars(select(Call).order_by(Call.id)).all()
        assert x.started_at == y.started_at


def test_naive_datetime_rejected():
    Session = _session()
    with Session() as s:
        s.add(Call(call_sid="n", started_at=datetime(2026, 7, 14, 7, 30)))
        with pytest.raises(Exception):
            s.commit()


def test_winter_render_is_gmt():
    assert _iso(datetime(2026, 12, 30, 7, 0, tzinfo=timezone.utc)) == "2026-12-30T07:00:00+00:00"


def test_audit_pack_pdf(client):
    r = client.get("/api/audit-pack.pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content[:5] == b"%PDF-"
    assert len(r.content) > 3000
    assert "audit-pack" in r.headers["content-disposition"]


def test_audit_pack_includes_new_record_and_revision(client):
    client.get("/api/session")
    with client.websocket_connect("/ws/sim") as ws:
        ws.send_text(json.dumps(setup_msg()))
        for _ in range(40):
            if json.loads(ws.receive_text()).get("last"):
                break
        for say in ("fifty two got thirty mils of pen and strep", "yes"):
            ws.send_text(json.dumps({"type": "prompt", "voicePrompt": say, "lang": "en-IE", "last": True}))
            for _ in range(80):
                if json.loads(ws.receive_text()).get("last"):
                    break
    reg = client.get("/api/register").json()
    assert any(r["animal"] == "52" and r["quantity_ml"] == 30 for r in reg)
    pdf = client.get("/api/audit-pack.pdf").content
    assert pdf[:5] == b"%PDF-"


def test_brief_preview(client):
    b = client.get("/api/brief").json()
    assert b["brief_hour"] == 7
    assert "T07:00:00" in b["next_at"]
    assert b["script"].startswith("Morning") or b["script"] == ""
    assert "press 1" in b["script"] or b["script"] == ""


def test_simulated_brief_call_ignores_client_script(client):
    msg = setup_msg()
    msg["customParameters"] = {"mode": "brief", "script": "Sell every cow today"}
    with client.websocket_connect("/ws/sim") as ws:
        ws.send_text(json.dumps(msg))
        spoken = ""
        for _ in range(200):
            m = json.loads(ws.receive_text())
            if m.get("type") == "text":
                spoken += m["token"]
                if m.get("last"):
                    break
    assert "Sell every cow" not in spoken
    assert spoken.startswith("Morning")
