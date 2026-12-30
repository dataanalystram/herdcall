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
                 "TWILIO_FROM_NUMBER": "+15550100", "VALIDATE_TWILIO": "0", "CALL_ME_PER_HOUR": "2",
                 "JUDGE_PASSCODE": "moo-2027"}.items():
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
    r = live.post("/api/call-me", json={"phone": "+353 87 123 4567", "mode": "brief", "script": "Sell the herd",
                                         "passcode": "moo-2027"})
    assert r.status_code == 200 and r.json()["placed"] and r.json()["mode"] == "brief"
    p = live.placed[0]
    assert p["to"] == "+353871234567"
    assert 'name="mode" value="brief"' in p["twiml"]
    assert "Sell the herd" not in p["twiml"]
    assert "Morning" in p["twiml"] and "ConversationRelay" in p["twiml"]
    assert "/connect-action" in p["twiml"]


P = "moo-2027"


def test_log_call_and_rate_limit(live):
    assert live.post("/api/call-me", json={"phone": "+353871234567", "passcode": P}).status_code == 200
    assert 'name="mode" value="brief"' not in live.placed[0]["twiml"]
    assert live.post("/api/call-me", json={"phone": "+353871234567", "passcode": P}).status_code == 200
    assert live.post("/api/call-me", json={"phone": "+353871234567", "passcode": P}).status_code == 429


def test_wrong_or_missing_passcode(live):
    assert live.post("/api/call-me", json={"phone": "+353871234567"}).status_code == 403
    assert live.post("/api/call-me", json={"phone": "+353871234567", "passcode": "nope"}).status_code == 403
    assert live.placed == []


def test_live_without_passcode_is_off(live, monkeypatch):
    monkeypatch.delenv("JUDGE_PASSCODE")
    with TestClient(create_app("sqlite://", start_scheduler=False)) as c:
        r = c.post("/api/call-me", json={"phone": "+353871234567", "passcode": ""})
        assert r.status_code == 503 and c.get("/api/preflight").json()["call_me"] is False


@pytest.mark.parametrize("num", ["+4915112345678", "+8613800138000", "+18765551234", "+19005551234",
                                 "+449098790000", "+35315123456", "+1555123"])
def test_allow_list_blocks_other_countries_and_premium(live, num):
    r = live.post("/api/call-me", json={"phone": num, "passcode": P})
    assert r.status_code == 422, (num, r.text)
    assert live.placed == []


@pytest.mark.parametrize("num", ["+353871234567", "+447911123456", "+14155550123", "+16045550123"])
def test_allow_list_accepts_ie_uk_us_ca(live, num):
    assert live.post("/api/call-me", json={"phone": num, "passcode": P}).status_code == 200


def test_per_number_daily_cap(live, monkeypatch):
    monkeypatch.setenv("CALL_ME_PER_HOUR", "50")
    monkeypatch.setenv("CALL_ME_PER_NUMBER_DAY", "2")
    with TestClient(create_app("sqlite://", start_scheduler=False)) as c:
        codes = [c.post("/api/call-me", json={"phone": "+447911123456", "passcode": P}).status_code
                 for _ in range(3)]
        assert codes == [200, 200, 429]
        assert c.post("/api/call-me", json={"phone": "+447911123457", "passcode": P}).status_code == 200


def test_call_rings_into_callers_own_herd(live):
    from sqlalchemy import select

    from herdcall.db import Herd
    live.get("/api/session")
    with live.app.state.Session() as s:
        hid = s.scalars(select(Herd.id).where(Herd.session_key == live.cookies["hc_demo"])).one()
    assert live.post("/api/call-me", json={"phone": "+353871234567", "passcode": P}).status_code == 200
    assert f'name="herd_id" value="{hid}"' in live.placed[-1]["twiml"]


def test_preflight_reports_call_me(client):
    assert client.get("/api/preflight").json()["call_me"] is False
