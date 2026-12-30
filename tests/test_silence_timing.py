"""QA (30 Dec, live site): a silence nudge fired ~7 s into a read-back. The silence gap must start when the
caller has heard the reply (estimated TTS end), a keypad press during a read-back must not restart the
clock from zero, and nudges never count as reply latency."""
import asyncio
import json

from sqlalchemy import select

from herdcall.db import Turn
from herdcall.speech import speech_seconds
from tests.conftest import prompt, setup_msg

READBACK = ("Thirty mils of Pen and Strep for fifty-two, given by Ram, prescribed by Doctor Hayes. Her milk "
            "stays out of the tank until Friday evening. That's the label date, so test her milk before it "
            "goes back in. No slaughter before the twentieth of January. Say yes or press 1 to save, or tell "
            "me what to change.")


def test_readback_estimate_is_realistic():
    # ~60 words of Irish neural TTS is well over 20 s; the old estimate let a 6 s gap fire mid-sentence
    assert speech_seconds(READBACK) > 22
    assert speech_seconds("") == 0.0
    assert 1.0 < speech_seconds("Bull or heifer?") < 3.0


async def test_silence_waits_for_estimated_speech_end(make_relay, wire):
    relay = make_relay(gaps=(0.2, 0.2, 0.2))
    relay.silence_gaps = (0.2, 0.2, 0.2)
    await relay.on_message(json.dumps(setup_msg()))
    relay._disarm_silence()
    relay.speech_ends_at = 0.0
    relay._arm_silence("x " * 3)  # ~2 s of speech
    await asyncio.sleep(0.5)
    assert not any(m.get("token", "").startswith("Still there") for m in wire.out)
    relay._disarm_silence()


async def test_keypad_during_readback_keeps_speech_end(make_relay, wire):
    relay = make_relay(gaps=(0.2, 0.2, 0.2))
    relay.silence_gaps = (0.2, 0.2, 0.2)
    await relay.on_message(json.dumps(setup_msg()))
    await relay.on_message(json.dumps(prompt("fifty-two got thirty mils of pen and strep")))
    end_before = relay.speech_ends_at
    import time
    assert end_before - time.monotonic() > 15  # read-back still playing
    await relay.on_message(json.dumps({"type": "dtmf", "digit": "5"}))  # stray key mid read-back
    assert relay.speech_ends_at >= end_before - 0.01
    await asyncio.sleep(0.4)
    assert not any(m.get("token", "").startswith("Still there") for m in wire.out)
    relay._disarm_silence()


async def test_interrupt_ends_speech_estimate(make_relay, wire):
    relay = make_relay()
    await relay.on_message(json.dumps(setup_msg()))
    await relay.on_message(json.dumps(prompt("fifty-two got thirty mils of pen and strep")))
    await relay.on_message(json.dumps({"type": "interrupt", "utteranceUntilInterrupt": "Thirty mils",
                                       "durationUntilInterruptMs": 900}))
    import time
    assert relay.speech_ends_at <= time.monotonic() + 0.01
    relay._disarm_silence()


async def test_nudges_excluded_from_latency(make_relay, wire, Session):
    import herdcall.relay as r
    orig = r.speech_seconds
    r.speech_seconds = lambda text: 0.0
    relay = make_relay(gaps=(0.05, 0.05, 0.05))
    relay.silence_gaps = (0.05, 0.05, 0.05)
    try:
        await relay.on_message(json.dumps(setup_msg()))
        await asyncio.sleep(0.5)
    finally:
        r.speech_seconds = orig
    with Session() as s:
        nudges = s.scalars(select(Turn).where(Turn.via == "silence")).all()
    assert len(nudges) >= 2
    assert all(t.latency_ms is None for t in nudges)
    assert relay.latencies == []
