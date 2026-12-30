"""Per-visitor demo herds: two judges testing at once never see or reset each other's records."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from herdcall.app import create_app
from herdcall.db import Herd
from tests.conftest import setup_msg


@pytest.fixture
def app():
    return create_app("sqlite://", start_scheduler=False)


def visitor(app):
    c = TestClient(app)
    c.__enter__()
    c.get("/api/session")
    return c


def log_treatment(c, n="fifty two"):
    with c.websocket_connect("/ws/sim") as ws:
        ws.send_text(json.dumps(setup_msg()))
        for _ in range(80):
            if json.loads(ws.receive_text()).get("last"):
                break
        for say in (f"{n} got thirty mils of pen and strep", "yes"):
            ws.send_text(json.dumps({"type": "prompt", "voicePrompt": say, "lang": "en-IE", "last": True}))
            for _ in range(120):
                if json.loads(ws.receive_text()).get("last"):
                    break


def test_session_sets_httponly_cookie(app):
    with TestClient(app) as c:
        r = c.get("/api/session")
        assert r.status_code == 200 and r.json()["per_visitor"] is True
        cookie = r.headers["set-cookie"]
        assert "hc_demo=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie.replace("Lax", "lax")
        # second request: same herd, no new cookie
        assert "set-cookie" not in c.get("/api/session").headers


def test_two_visitors_are_isolated(app):
    a, b = visitor(app), visitor(app)
    n_before = len(b.get("/api/register").json())
    log_treatment(a)
    assert len(a.get("/api/register").json()) == n_before + 1
    assert len(b.get("/api/register").json()) == n_before  # b never sees a's record
    assert a.get("/api/state").json()["calls"] and not b.get("/api/state").json()["calls"]
    call_id = a.get("/api/state").json()["calls"][0]["id"]
    assert b.get(f"/api/calls/{call_id}").status_code == 404  # nor a's call log
    assert a.get(f"/api/calls/{call_id}").status_code == 200


def test_reset_only_resets_own_herd(app):
    a, b = visitor(app), visitor(app)
    base = len(a.get("/api/register").json())
    log_treatment(a)
    log_treatment(b)
    assert b.post("/api/demo/reset").json()["herd"] == "yours"
    assert len(b.get("/api/register").json()) == base
    assert len(a.get("/api/register").json()) == base + 1
    assert b.cookies["hc_demo"]  # same cookie keeps working after reset
    assert b.get("/api/state").status_code == 200


def test_forged_cookie_gets_a_fresh_herd(app):
    with TestClient(app) as c:
        c.cookies.set("hc_demo", "not-a-real-key")
        r = c.get("/api/session")
        assert "set-cookie" in r.headers and "not-a-real-key" not in r.headers["set-cookie"]


def test_simulator_ignores_client_herd_id(app):
    a, b = visitor(app), visitor(app)
    with b.app.state.Session() as s:
        a_hid = s.scalars(select(Herd.id).where(Herd.session_key == a.cookies["hc_demo"])).one()
    base = len(a.get("/api/register").json())
    msg = setup_msg()
    msg["customParameters"] = {"herd_id": str(a_hid)}  # b tries to write into a's herd
    with b.websocket_connect("/ws/sim") as ws:
        ws.send_text(json.dumps(msg))
        for _ in range(80):
            if json.loads(ws.receive_text()).get("last"):
                break
        for say in ("fifty two got thirty mils of pen and strep", "yes"):
            ws.send_text(json.dumps({"type": "prompt", "voicePrompt": say, "lang": "en-IE", "last": True}))
            for _ in range(120):
                if json.loads(ws.receive_text()).get("last"):
                    break
    assert len(a.get("/api/register").json()) == base


def test_cap_and_eviction(monkeypatch):
    monkeypatch.setenv("DEMO_MAX_HERDS", "3")
    app = create_app("sqlite://", start_scheduler=False)
    S = app.state.Session
    clients = [visitor(app) for _ in range(3)]
    with S() as s:  # make the first two look idle for a while (not idle_after, just older)
        for i, c in enumerate(clients[:2]):
            h = s.scalars(select(Herd).where(Herd.session_key == c.cookies["hc_demo"])).one()
            h.last_seen = datetime.now(timezone.utc) - timedelta(hours=2 - i)
        s.commit()
    visitor(app)  # 4th visitor evicts the least recently seen
    with S() as s:
        n = s.scalar(select(func.count(Herd.id)).where(Herd.session_key.is_not(None)))
        keys = set(s.scalars(select(Herd.session_key).where(Herd.session_key.is_not(None))).all())
    assert n == 3
    assert clients[0].cookies["hc_demo"] not in keys and clients[2].cookies["hc_demo"] in keys


def test_cap_refuses_when_everyone_is_active(monkeypatch):
    monkeypatch.setenv("DEMO_MAX_HERDS", "2")
    app = create_app("sqlite://", start_scheduler=False)
    visitor(app), visitor(app)
    with TestClient(app) as c:
        assert c.get("/api/session").status_code == 503


def test_idle_herds_are_dropped(monkeypatch):
    app = create_app("sqlite://", start_scheduler=False)
    S = app.state.Session
    old = visitor(app)
    with S() as s:
        h = s.scalars(select(Herd).where(Herd.session_key == old.cookies["hc_demo"])).one()
        h.last_seen = datetime.now(timezone.utc) - timedelta(days=3)
        s.commit()
    visitor(app)
    with S() as s:
        assert s.scalars(select(Herd).where(Herd.session_key == old.cookies["hc_demo"])).first() is None


def test_event_stream_is_per_herd(app):
    a, b = visitor(app), visitor(app)
    with a.app.state.Session() as s:
        ha = s.scalars(select(Herd.id).where(Herd.session_key == a.cookies["hc_demo"])).one()
        hb = s.scalars(select(Herd.id).where(Herd.session_key == b.cookies["hc_demo"])).one()
    log_treatment(a)
    of = app.state.herd_of_msg  # the filter the SSE endpoint applies to every event
    events = [m for m in app.state.bus.history if m["type"] in ("record", "turn", "call_started", "draft")]
    assert events and all(of(m) == ha for m in events)
    assert of({"type": "reset", "herd_id": hb}) == hb
    assert of({"type": "call_me"}) is None  # unscoped events reach nobody


def test_phone_line_herd_is_separate(app):
    with TestClient(app) as c:
        with c.app.state.Session() as s:
            base = s.scalars(select(Herd).where(Herd.session_key.is_(None))).all()
        assert len(base) == 1


def test_per_visitor_off_uses_shared_herd(monkeypatch):
    monkeypatch.setenv("DEMO_PER_VISITOR", "0")
    app = create_app("sqlite://", start_scheduler=False)
    with TestClient(app) as c:
        r = c.get("/api/session")
        assert r.json()["per_visitor"] is False and "set-cookie" not in r.headers
