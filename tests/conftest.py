import os

os.environ["HERDCALL_NO_APP"] = "1"
os.environ.setdefault("SCHEDULER", "0")
os.environ.setdefault("BRAIN", "rules")
os.environ.pop("TWILIO_AUTH_TOKEN", None)
os.environ.setdefault("VALIDATE_TWILIO", "0")  # unsigned webhooks in tests; signature tests set it to 1
os.environ.pop("GROQ_API_KEY", None)
os.environ.pop("GEMINI_API_KEY", None)

import json  # noqa: E402
from datetime import datetime  # noqa: E402

import pytest  # noqa: E402

from herdcall.bus import Bus  # noqa: E402
from herdcall.db import make_engine, make_sessionmaker  # noqa: E402
from herdcall.dialogue import Dialogue, ensure_call  # noqa: E402
from herdcall.nlu import RuleBrain  # noqa: E402
from herdcall.relay import RelaySession, SessionRegistry  # noqa: E402
from herdcall.rules import TZ  # noqa: E402
from herdcall.seed import reset_demo  # noqa: E402

# A fixed spring morning: Wednesday 10 February 2027, 10:00 Dublin
NOW = datetime(2027, 2, 10, 10, 0, tzinfo=TZ)


@pytest.fixture
def Session():
    S = make_sessionmaker(make_engine("sqlite://"))
    with S() as s:
        reset_demo(s, today=NOW.date())
    return S


@pytest.fixture
def bus():
    return Bus()


@pytest.fixture
def dialogue(Session, bus):
    call_id = ensure_call(Session, "CAtest", 1, "+353000000000", "inbound", "simulator")
    return Dialogue(Session, 1, call_id, RuleBrain(), bus=bus, now=lambda: NOW)


class Wire:
    """Collects what the app sends to 'Twilio'."""

    def __init__(self):
        self.out = []

    async def __call__(self, msg):
        json.dumps(msg)  # must be serialisable
        self.out.append(msg)

    def spoken(self):
        """Concatenate text tokens into replies split on last=true."""
        replies, cur = [], ""
        for m in self.out:
            if m["type"] == "text":
                cur += m["token"]
                if m.get("last"):
                    replies.append(cur)
                    cur = ""
            elif m["type"] == "end":
                if cur:
                    replies.append(cur)
                    cur = ""
                replies.append("<END>")
        if cur:
            replies.append(cur)
        return replies


@pytest.fixture
def wire():
    return Wire()


@pytest.fixture
def make_relay(Session, bus, wire):
    def _make(channel="phone", registry=None, gaps=(30, 30, 30), grace=0.0, send=None):
        return RelaySession(Session, RuleBrain(), send or wire, bus, channel=channel, now=lambda: NOW,
                            registry=registry, reconnect_grace_s=grace, silence_gaps=gaps)
    return _make


def setup_msg(session_id="VX1", call_sid="CA1", reconnect=False, **params):
    m = {"type": "setup", "sessionId": session_id, "accountSid": "AC" + "0" * 32, "parentCallSid": "",
         "callSid": call_sid, "from": "+353000000000", "to": "+15550100", "forwardedFrom": "",
         "callType": "PSTN", "callerName": "", "direction": "inbound", "callStatus": "RINGING",
         "customParameters": params}
    if reconnect:
        m["connectionType"] = "reconnect"
        m["reconnectAttempt"] = 1
    else:
        m["connectionType"] = "initial"
    return m


def prompt(text, last=True):
    return {"type": "prompt", "voicePrompt": text, "lang": "en-US", "last": last}


__all__ = ["NOW", "SessionRegistry", "setup_msg", "prompt"]
