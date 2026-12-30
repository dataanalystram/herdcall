"""Twilio request signatures on /voice and on the Conversation Relay socket /ws."""
import pytest
from fastapi.testclient import TestClient

from herdcall.app import create_app
from herdcall.twiml import compute_signature, signature_urls, valid_signature

TOKEN = "test-token-123"


@pytest.fixture
def signed(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("VALIDATE_TWILIO", "1")
    monkeypatch.delenv("PUBLIC_HOST", raising=False)
    with TestClient(create_app("sqlite://", start_scheduler=False)) as c:
        yield c


def test_signature_url_forms():
    assert signature_urls("wss://h.example/ws") == ["wss://h.example/ws", "wss://h.example/ws/"]
    assert signature_urls("wss://h.example/ws/") == ["wss://h.example/ws/", "wss://h.example/ws"]
    assert "https://h.example/voice?x=1" in signature_urls("https://h.example:443/voice?x=1")
    assert "https://h.example/voice/?x=1" in signature_urls("https://h.example/voice?x=1")


def test_trailing_slash_fallback_accepts_and_wrong_token_rejects():
    sig = compute_signature("wss://h.example/ws/", {}, TOKEN)
    assert valid_signature("wss://h.example/ws", {}, sig, TOKEN)
    assert not valid_signature("wss://h.example/ws", {}, sig, "other-token")
    assert not valid_signature("wss://h.example/ws", {}, "", TOKEN)
    # https-signed is not wss-signed: the socket must be signed for the wss URL Twilio was given
    assert not valid_signature("wss://h.example/ws", {}, compute_signature("https://h.example/ws", {}, TOKEN), TOKEN)


def test_ws_accepts_valid_wss_signature(signed):
    sig = compute_signature("wss://testserver/ws", {}, TOKEN)
    with signed.websocket_connect("/ws", headers={"X-Twilio-Signature": sig}) as ws:
        ws.send_text('{"type": "setup", "sessionId": "VX1", "callSid": "CA1", "from": "+1", "to": "+2", '
                     '"direction": "inbound", "customParameters": {}}')
        assert "token" in ws.receive_text()


def test_ws_accepts_trailing_slash_signature(signed):
    sig = compute_signature("wss://testserver/ws/", {}, TOKEN)
    with signed.websocket_connect("/ws", headers={"X-Twilio-Signature": sig}) as ws:
        ws.send_text('{"type": "setup", "sessionId": "VX2", "callSid": "CA2", "from": "+1", "to": "+2", '
                     '"direction": "inbound", "customParameters": {}}')
        assert "token" in ws.receive_text()


def test_ws_refuses_bad_or_missing_signature(signed):
    for headers in ({}, {"X-Twilio-Signature": "bogus"},
                    {"X-Twilio-Signature": compute_signature("wss://evil/ws", {}, TOKEN)}):
        with pytest.raises(Exception):
            with signed.websocket_connect("/ws", headers=headers) as ws:
                ws.receive_text()


def test_voice_trailing_slash_signature(signed):
    params = {"From": "+353871234567", "CallSid": "CA9"}
    sig = compute_signature("http://testserver/voice/", params, TOKEN)
    assert signed.post("/voice", data=params, headers={"X-Twilio-Signature": sig}).status_code == 200


def test_no_auth_token_refuses_phone_endpoints(monkeypatch):
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("VALIDATE_TWILIO", "1")
    with TestClient(create_app("sqlite://", start_scheduler=False)) as c:
        assert c.post("/voice", data={"From": "+1", "CallSid": "CA1"}).status_code == 503
        assert c.post("/connect-action", data={"CallSid": "CA1"}).status_code == 503
        with pytest.raises(Exception):
            with c.websocket_connect("/ws") as ws:
                ws.receive_text()
        assert c.get("/api/preflight").json()["twilio_signature_validation"] is True


def test_live_mode_refused_without_token_or_with_validation_off(monkeypatch):
    for k, v in {"TWILIO_LIVE": "1", "TWILIO_ACCOUNT_SID": "AC" + "1" * 32, "TWILIO_FROM_NUMBER": "+15550100",
                 "JUDGE_PASSCODE": "x"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("VALIDATE_TWILIO", "1")
    with TestClient(create_app("sqlite://", start_scheduler=False)) as c:
        assert c.get("/api/preflight").json()["twilio_live"] is False
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("VALIDATE_TWILIO", "0")  # dev mode never rings anyone
    with TestClient(create_app("sqlite://", start_scheduler=False)) as c:
        assert c.get("/api/preflight").json()["twilio_live"] is False


def test_simulator_socket_needs_no_signature(signed):
    signed.get("/api/session")
    with signed.websocket_connect("/ws/sim") as ws:
        ws.send_text('{"type": "setup", "sessionId": "VX3", "callSid": "SIM", "from": "+1", "to": "+2", '
                     '"direction": "inbound", "customParameters": {}}')
        assert "token" in ws.receive_text()
