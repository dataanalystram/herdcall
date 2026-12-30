"""Judges' outbound trigger: POST /api/call-me."""
import pytest
from fastapi.testclient import TestClient

import herdcall.app as appmod
from herdcall.app import create_app


@pytest.fixture
def client():
    with TestClient(create_app("sqlite://", start_scheduler=False)) as c:
        yield c


@pytest.fixture
def live(monkeypatch):
    for k, v in {"TWILIO_LIVE": "1", "TWILIO_ACCOUNT_SID": "AC" + "1" * 32, "TWILIO_AUTH_TOKEN": "t" * 32,
                 "TWILIO_FROM_NUMBER": "+15550100", "VALIDATE_TWILIO": "0", "CALL_ME_PER_HOUR": "2"}.items():
        monkeypatch.setenv(k, v)
    placed = []

    async def fake_place(to, twiml, sid, token, frm):
        placed.append({"to": to, "twiml": twiml, "from": frm})
        return "CA" + "9" * 32

    monkeypatch.setattr(appmod, "place_call", fake_place)
    with TestClient(create_app("sqlite://", start_scheduler=False)) as c:
        c.placed = placed
        yield c


def test_rejects_bad_number(client):
    for bad in ("087 123 4567", "+0123456789", "hello", "", "+1"):
        assert client.post("/api/call-me", json={"phone": bad}).status_code == 422


def test_not_live_says_so_without_calling(client):
    r = client.post("/api/call-me", json={"phone": "+353871234567"})
    assert r.status_code == 503
    assert r.json()["live"] is False


def test_brief_call_uses_server_script(live):
    r = live.post("/api/call-me", json={"phone": "+353 87 123 4567", "mode": "brief", "script": "Sell the herd"})
    assert r.status_code == 200 and r.json()["placed"] and r.json()["mode"] == "brief"
    p = live.placed[0]
    assert p["to"] == "+353871234567"
    assert 'name="mode" value="brief"' in p["twiml"]
    assert "Sell the herd" not in p["twiml"]
    assert "Morning" in p["twiml"] and "ConversationRelay" in p["twiml"]
    assert "/connect-action" in p["twiml"]


def test_log_call_and_rate_limit(live):
    assert live.post("/api/call-me", json={"phone": "+353871234567"}).status_code == 200
    assert 'name="mode"' not in live.placed[0]["twiml"]
    assert live.post("/api/call-me", json={"phone": "+353871234567"}).status_code == 200
    assert live.post("/api/call-me", json={"phone": "+353871234567"}).status_code == 429


def test_preflight_reports_call_me(client):
    assert client.get("/api/preflight").json()["call_me"] is False
