"""Conversation Relay protocol tests: exact message shapes from the Twilio docs."""
import asyncio
import json

import pytest

from herdcall.relay import ProtocolError, SessionRegistry, chunk_tokens, validate_outbound
from tests.conftest import prompt, setup_msg


def test_validate_outbound_accepts_documented_shapes():
    validate_outbound({"type": "text", "token": "Hi", "last": True, "interruptible": True, "preemptible": False})
    validate_outbound({"type": "text", "token": "Hi", "lang": "en-IE"})
    validate_outbound({"type": "end"})
    validate_outbound({"type": "end", "handoffData": json.dumps({"reason": "vet"})})


@pytest.mark.parametrize("bad", [
    {"type": "text", "token": "Hi", "foo": 1},  # unknown field -> 64107 in production
    {"type": "text"},
    {"type": "text", "token": None},
    {"type": "text", "token": "x", "interruptible": "any"},  # 64101
    {"type": "end", "handoffData": {"not": "a string"}},
    {"type": "speak", "token": "x"},
])
def test_validate_outbound_rejects(bad):
    with pytest.raises(ProtocolError):
        validate_outbound(bad)


def test_chunk_tokens_keeps_spaces():
    toks = chunk_tokens("one two three four five")
    assert "".join(toks) == "one two three four five" and len(toks) == 2


async def full_call(relay, utterances):
    await relay.on_message(json.dumps(setup_msg()))
    for u in utterances:
        if isinstance(u, dict):
            await relay.on_message(json.dumps(u))
        else:
            await relay.on_message(json.dumps(prompt(u)))
        await asyncio.sleep(0.01)
    if relay.speaking:
        await relay.speaking


async def test_every_outbound_message_is_documented(make_relay, wire):
    relay = make_relay(channel="simulator")
    await full_call(relay, ["fifty-two got twenty mils of pen and strep, no, thirty", "yes",
                            "what's on withdrawal", {"type": "dtmf", "digit": "5"}, "that's all bye"])
    assert wire.out, "nothing sent"
    for m in wire.out:
        validate_outbound(m)
    assert wire.out[-1]["type"] == "end"


async def test_aha_call_spoken_text(make_relay, wire):
    relay = make_relay(channel="simulator")
    await full_call(relay, ["Fifty-two got twenty mils of Pen and Strep, no, thirty", "yeah", "bye"])
    replies = wire.spoken()
    assert replies[0].startswith("Hello Ram, HerdCall here. I'm an AI")
    assert replies[1].startswith("Thirty mils of Pen and Strep for fifty-two")
    assert "Doctor Hayes" in replies[1] and "press one to save" in replies[1]
    assert replies[2].startswith("Saved.")
    assert replies[-1] == "<END>"


async def test_phone_channel_does_not_repeat_welcome_greeting(make_relay, wire):
    relay = make_relay(channel="phone")
    await relay.on_message(json.dumps(setup_msg()))
    assert wire.out == []  # Twilio speaks welcomeGreeting from TwiML


async def test_partial_prompts_do_not_trigger_reply(make_relay, wire):
    relay = make_relay()
    await relay.on_message(json.dumps(setup_msg()))
    await relay.on_message(json.dumps(prompt("fifty-two got", last=False)))
    await relay.on_message(json.dumps(prompt("fifty-two got thirty mils", last=False)))
    assert wire.out == []
    await relay.on_message(json.dumps(prompt("fifty-two got thirty mils of pen and strep", last=True)))
    assert wire.out and wire.out[0]["type"] == "text"


async def test_interrupt_stops_remaining_tokens_and_records_heard(make_relay, wire, Session):
    from herdcall.db import Turn
    relay = make_relay()
    relay.token_delay_s = 0.05
    await relay.on_message(json.dumps(setup_msg()))
    await relay.on_message(json.dumps(prompt("fifty-two got thirty mils of pen and strep")))
    await asyncio.sleep(0.06)
    sent_before = len(wire.out)
    await relay.on_message(json.dumps({"type": "interrupt", "utteranceUntilInterrupt": "Thirty mils of",
                                       "durationUntilInterruptMs": 900}))
    await asyncio.sleep(0.2)
    assert len(wire.out) == sent_before  # nothing more after the interrupt
    assert not any(m.get("last") for m in wire.out if m["type"] == "text")
    with Session() as s:
        t = s.get(Turn, relay.last_agent_turn_id)
        assert t.interrupted and t.heard_text == "Thirty mils of"


async def test_barge_in_correction_after_interrupt(make_relay, wire):
    relay = make_relay()
    relay.token_delay_s = 0.05
    await relay.on_message(json.dumps(setup_msg()))
    await relay.on_message(json.dumps(prompt("fifty-two got thirty mils of pen and strep")))
    await asyncio.sleep(0.06)
    await relay.on_message(json.dumps({"type": "interrupt", "utteranceUntilInterrupt": "Thirty mils",
                                       "durationUntilInterruptMs": 700}))
    await relay.on_message(json.dumps(prompt("no, forty")))
    await asyncio.sleep(0.5)
    assert relay.dialogue.draft.slots["quantity_ml"] == 40


async def test_end_message_not_socket_close(make_relay, wire):
    relay = make_relay()
    await full_call(relay, ["bye"])
    assert wire.out[-1] == {"type": "end"}
    assert relay.ended


async def test_handoff_end_carries_json_string(make_relay, wire):
    relay = make_relay()
    await full_call(relay, ["put me on to the vet"])
    end = wire.out[-1]
    assert end["type"] == "end" and isinstance(end["handoffData"], str)
    data = json.loads(end["handoffData"])
    assert data["to"] == "vet" and "summary" in data


async def test_silence_nudge_then_keypad_then_end(make_relay, wire):
    relay = make_relay(gaps=(0.05, 0.05, 0.05))
    relay.silence_gaps = (0.05, 0.05, 0.05)
    import herdcall.relay as r
    orig = r.speech_seconds
    r.speech_seconds = lambda text: 0.0
    try:
        await relay.on_message(json.dumps(setup_msg()))
        await asyncio.sleep(0.5)
    finally:
        r.speech_seconds = orig
    replies = wire.spoken()
    assert replies[0].startswith("Still there?")
    assert "key the cow's number" in replies[1]
    assert replies[2].startswith("I'll let you go") and replies[3] == "<END>"


async def test_speech_resets_silence_timer(make_relay, wire):
    import herdcall.relay as r
    orig = r.speech_seconds
    r.speech_seconds = lambda text: 0.0
    relay = make_relay(gaps=(0.15, 0.15, 0.15))
    try:
        await relay.on_message(json.dumps(setup_msg()))
        for _ in range(4):
            await asyncio.sleep(0.08)
            await relay.on_message(json.dumps(prompt("fifty", last=False)))  # caller is talking
        assert wire.out == []
    finally:
        r.speech_seconds = orig
        relay._disarm_silence()


async def test_reconnect_resumes_same_dialogue(Session, bus, make_relay, wire):
    from tests.conftest import Wire
    registry = SessionRegistry()
    first = make_relay(registry=registry, grace=5.0)
    await first.on_message(json.dumps(setup_msg("VXr", "CAr")))
    await first.on_message(json.dumps(prompt("fifty-two got thirty mils of pen and strep")))
    await first.on_close()  # socket dropped mid-confirm
    assert first.finalize_task is not None and not first.finalized
    wire2 = Wire()
    second = make_relay(registry=registry, send=wire2)
    owner = await second.on_message(json.dumps(setup_msg("VXr", "CAr", reconnect=True)))
    assert owner is first  # the socket now belongs to the original session
    assert first.dialogue.state == "confirm" and first.reconnects == 1
    if first.speaking:
        await first.speaking
    assert wire2.spoken()[0].startswith("Sorry, the line dropped there.")
    await owner.on_message(json.dumps(prompt("yes")))
    await asyncio.sleep(0.05)
    assert any(s.startswith("Saved.") for s in wire2.spoken())
    first._disarm_silence()


async def test_hangup_without_reconnect_finalizes_and_sends_receipt(Session, make_relay):
    from sqlalchemy import select

    from herdcall.db import Call, Sms
    registry = SessionRegistry()
    relay = make_relay(registry=registry, grace=0.05)
    await relay.on_message(json.dumps(setup_msg("VXh", "CAh")))
    await relay.on_message(json.dumps(prompt("fifty-two got thirty mils of pen and strep")))
    await relay.on_message(json.dumps(prompt("yes")))
    await relay.on_close()
    await asyncio.sleep(0.2)
    assert relay.finalized and len(registry) == 0
    with Session() as s:
        assert s.scalars(select(Sms)).first() is not None
        assert s.get(Call, relay.call_id).outcome == "hung up"


async def test_dtmf_confirm_over_wire(make_relay, wire):
    relay = make_relay()
    await full_call(relay, ["fifty-two got thirty mils of pen and strep", {"type": "dtmf", "digit": "1"}])
    assert any(s.startswith("Saved.") for s in wire.spoken())


async def test_malformed_and_unknown_messages_ignored(make_relay, wire):
    relay = make_relay()
    await relay.on_message("not json")
    await relay.on_message(json.dumps([1, 2]))
    await relay.on_message(json.dumps({"type": "prompt", "voicePrompt": "hi", "last": True}))  # before setup
    await relay.on_message(json.dumps(setup_msg()))
    await relay.on_message(json.dumps({"type": "info", "foo": "bar"}))
    await relay.on_message(json.dumps({"type": "error", "description": "Invalid message received, code: 64107"}))
    await relay.on_message(json.dumps({"type": "dtmf", "digit": "x"}))
    await relay.on_message(json.dumps({"type": "whatever"}))
    assert wire.out == []


async def test_huge_prompt_truncated(make_relay, wire):
    relay = make_relay()
    await relay.on_message(json.dumps(setup_msg()))
    await relay.on_message(json.dumps(prompt("moo " * 5000)))
    assert wire.out  # answered, didn't crash


async def test_turn_cap_ends_call(make_relay, wire):
    import herdcall.relay as r
    relay = make_relay()
    old = r.MAX_TURNS
    r.MAX_TURNS = 3
    try:
        await full_call(relay, ["moo", "moo", "moo", "moo"])
    finally:
        r.MAX_TURNS = old
    assert wire.out[-1]["type"] == "end"


async def test_latency_recorded(make_relay, bus):
    q = bus.subscribe()
    relay = make_relay()
    await full_call(relay, ["fifty-two got thirty mils of pen and strep"])
    events = []
    while not q.empty():
        events.append(q.get_nowait())
    lat = [e for e in events if e["type"] == "latency"]
    assert lat and lat[0]["turn_ms"] >= 0 and lat[0]["brain"] == "rules"
    relay._disarm_silence()
