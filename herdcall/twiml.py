"""TwiML for Conversation Relay, Twilio request signatures, outbound calls."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from xml.sax.saxutils import quoteattr

import httpx

from .numbers import say_number
from .rules import medicines


def _attrs(d: dict[str, str]) -> str:
    return " ".join(f"{k}={quoteattr(str(v))}" for k, v in d.items() if v not in (None, ""))


def build_hints(herd_numbers: list[int], limit: int = 60) -> str:
    words = ["HerdCall", "mils", "heifer", "bull calf", "Angus", "Hereford", "Limousin", "Charolais",
             "Friesian", "bit of a pull", "scratch that"]
    words += [m.spoken for m in medicines().values()]
    words += [say_number(n) for n in sorted(herd_numbers)[:limit]]
    seen: list[str] = []
    for w in words:
        if w not in seen:
            seen.append(w)
    return ",".join(seen)


def conversation_relay_twiml(ws_url: str, greeting: str, hints: str, params: dict[str, str],
                             action_url: str = "") -> str:
    """<Connect><ConversationRelay/></Connect> with the attributes HerdCall relies on.

    Attribute names follow https://www.twilio.com/docs/voice/twiml/connect/conversationrelay
    """
    relay = {
        "url": ws_url,
        "welcomeGreeting": greeting,
        "welcomeGreetingInterruptible": "any",
        "language": os.environ.get("CR_LANGUAGE", "en-US"),
        "ttsProvider": os.environ.get("CR_TTS_PROVIDER", "ElevenLabs"),
        "voice": os.environ.get("CR_VOICE", ""),
        "transcriptionProvider": os.environ.get("CR_STT_PROVIDER", "Deepgram"),
        "speechModel": os.environ.get("CR_SPEECH_MODEL", "nova-3-general"),
        "interruptible": "any",
        "interruptSensitivity": "medium",
        "reportInputDuringAgentSpeech": "dtmf",
        "dtmfDetection": "true",
        "ignoreBackchannel": "true",
        "echoPromptFiltering": "true",
        "applicationReconnect": "true",
        "hints": hints,
    }
    inner = "".join(f"<Parameter {_attrs({'name': k, 'value': v})}/>" for k, v in params.items())
    connect_attrs = _attrs({"action": action_url})
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<Response><Connect{(' ' + connect_attrs) if connect_attrs else ''}>"
        f"<ConversationRelay {_attrs(relay)}>{inner}</ConversationRelay>"
        "</Connect></Response>"
    )


def _xml_text(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def handoff_twiml(number: str, say: str = "") -> str:
    if not number:
        return ('<?xml version="1.0" encoding="UTF-8"?><Response><Say>Sorry, there is no number on file. '
                "Goodbye.</Say><Hangup/></Response>")
    s = f"<Say>{_xml_text(say)}</Say>" if say else ""
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{s}<Dial>{_xml_text(number)}</Dial></Response>'


def compute_signature(url: str, params: dict[str, str], auth_token: str) -> str:
    """Twilio's X-Twilio-Signature: base64(HMAC-SHA1(url + sorted key+value pairs))."""
    payload = url + "".join(k + params[k] for k in sorted(params))
    mac = hmac.new(auth_token.encode(), payload.encode(), hashlib.sha1).digest()
    return base64.b64encode(mac).decode()


def valid_signature(url: str, params: dict[str, str], signature: str, auth_token: str) -> bool:
    if not signature or not auth_token:
        return False
    if hmac.compare_digest(compute_signature(url, params, auth_token), signature):
        return True
    if ":443/" in url:  # behind a proxy the rebuilt URL may carry the default port
        return hmac.compare_digest(compute_signature(url.replace(":443/", "/", 1), params, auth_token), signature)
    return False


async def place_call(to: str, twiml: str, account_sid: str, auth_token: str, from_number: str) -> str | None:
    """Twilio REST calls.create with inline TwiML. Returns the Call SID."""
    url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Calls.json"
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(url, data={"To": to, "From": from_number, "Twiml": twiml, "TimeLimit": "300"},
                              auth=(account_sid, auth_token))
    r.raise_for_status()
    return r.json().get("sid")
