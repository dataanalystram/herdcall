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
    # Voice and language (checked against the noun page and "Picking a voice", 30 Dec 2026):
    #  * TTS: Amazon Polly "Niamh-Neural" is Twilio's English (Ireland) en-IE neural voice; for
    #    <ConversationRelay> the voice value has no "Polly." prefix.
    #  * STT: Deepgram nova-3-general. Twilio's default-settings table lists en-GB (not en-IE) for Deepgram,
    #    so transcription runs as en-GB, the closest listed accent model; the hints carry Irish farm words.
    #  * An invalid provider/voice pair ends the session with error 64101, so every value is env-overridable
    #    without a code change (docs/DEPLOY.md lists the fallback: CR_TTS_PROVIDER=ElevenLabs, CR_VOICE="").
    relay = {
        "url": ws_url,
        "welcomeGreeting": greeting,
        "welcomeGreetingInterruptible": "any",
        "language": os.environ.get("CR_LANGUAGE", "en-GB"),
        "ttsLanguage": os.environ.get("CR_TTS_LANGUAGE", "en-IE"),
        "ttsProvider": os.environ.get("CR_TTS_PROVIDER", "Amazon"),
        "voice": os.environ.get("CR_VOICE", "Niamh-Neural"),
        "transcriptionLanguage": os.environ.get("CR_STT_LANGUAGE", "en-GB"),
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


XML_HEAD = '<?xml version="1.0" encoding="UTF-8"?>'


def say(text: str) -> str:
    from .speech import for_tts

    return f"<Say>{_xml_text(for_tts(text))}</Say>"


def handoff_twiml(number: str, whisper_url: str, status_url: str, caller_says: str = "") -> str:
    """Bridge the farmer to the vet. The vet first hears a whisper (``<Number url>``)
    and must press 1 to accept; otherwise ``status_url`` tells the farmer."""
    if not number:
        return (XML_HEAD + "<Response>" + say("Sorry, there's no vet number on file. "
                "I've kept everything you confirmed. Goodbye.") + "<Hangup/></Response>")
    pre = say(caller_says) if caller_says else ""
    return (XML_HEAD + f"<Response>{pre}<Dial {_attrs({'action': status_url, 'timeout': '20', 'answerOnBridge': 'true'})}>"
            f"<Number {_attrs({'url': whisper_url})}>{_xml_text(number)}</Number></Dial></Response>")


def whisper_twiml(summary: str, answer_url: str) -> str:
    """Played to the vet only, before the bridge."""
    return (XML_HEAD + f"<Response><Gather {_attrs({'numDigits': '1', 'action': answer_url, 'timeout': '8'})}>"
            + say(f"{summary} Press 1 to take the call.") + "</Gather>"
            + say("No answer, so I'll text you the summary.") + "<Hangup/></Response>")


def whisper_answer_twiml(digit: str) -> str:
    """Empty response bridges the calls; anything else drops the vet leg."""
    if digit == "1":
        return XML_HEAD + "<Response/>"
    return XML_HEAD + "<Response>" + say("Okay, I'll text you the summary instead.") + "<Hangup/></Response>"


def dial_status_twiml(dial_status: str) -> str:
    """After the vet leg ends: tell the farmer if the vet never took the call."""
    if dial_status == "completed":
        return XML_HEAD + "<Response><Hangup/></Response>"
    return (XML_HEAD + "<Response>" + say("The vet didn't take the call. I've texted them what you logged, "
            "and everything you confirmed is saved. Goodbye.") + "<Hangup/></Response>")


def hangup_twiml() -> str:
    return XML_HEAD + "<Response><Hangup/></Response>"


def compute_signature(url: str, params: dict[str, str], auth_token: str) -> str:
    """Twilio's X-Twilio-Signature: base64(HMAC-SHA1(url + sorted key+value pairs))."""
    payload = url + "".join(k + params[k] for k in sorted(params))
    mac = hmac.new(auth_token.encode(), payload.encode(), hashlib.sha1).digest()
    return base64.b64encode(mac).decode()


def signature_urls(url: str) -> list[str]:
    """The URL forms Twilio may have signed: as configured, with/without a trailing slash on the path, and
    without a default :443 port that a proxy may add. Twilio signs the URL exactly as written in the TwiML or
    console (wss:// for Conversation Relay), and a trailing slash difference is the classic mismatch."""
    base, sep, query = url.partition("?")
    forms = [base, base[:-1] if base.endswith("/") else base + "/"]
    forms += [f.replace(":443/", "/", 1) for f in forms if ":443/" in f]
    out: list[str] = []
    for f in forms:
        u = f + sep + query
        if u not in out:
            out.append(u)
    return out


def valid_signature(url: str, params: dict[str, str], signature: str, auth_token: str) -> bool:
    if not signature or not auth_token:
        return False
    ok = False
    for candidate in signature_urls(url):  # check every form (constant-time each; the forms are public)
        ok |= hmac.compare_digest(compute_signature(candidate, params, auth_token), signature)
    return ok


async def place_call(to: str, twiml: str, account_sid: str, auth_token: str, from_number: str) -> str | None:
    """Twilio REST calls.create with inline TwiML. Returns the Call SID."""
    url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Calls.json"
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(url, data={"To": to, "From": from_number, "Twiml": twiml, "TimeLimit": "300"},
                              auth=(account_sid, auth_token))
    r.raise_for_status()
    return r.json().get("sid")
