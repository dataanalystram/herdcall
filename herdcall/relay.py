"""Conversation Relay WebSocket protocol.

Inbound (Twilio -> us): setup, prompt (voicePrompt, last), interrupt
(utteranceUntilInterrupt, durationUntilInterruptMs), dtmf (digit), info, error.
Outbound (us -> Twilio): text (token, last, interruptible, preemptible), end
(handoffData). Docs: https://www.twilio.com/docs/voice/conversationrelay/websocket-messages
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any, Awaitable, Callable

from sqlalchemy.orm import sessionmaker

from .bus import Bus
from .db import Call, Herd, Turn, utcnow
from .dialogue import Dialogue, Reply, ensure_call
from .sms import SmsSender

log = logging.getLogger("herdcall.relay")

Send = Callable[[dict[str, Any]], Awaitable[None]]
MAX_PROMPT_CHARS = 1000
MAX_TURNS = 80


def chunk_tokens(text: str, words_per_token: int = 3) -> list[str]:
    """Split a reply into small text tokens the way an LLM stream would arrive."""
    words = re.findall(r"\S+\s*", text)
    return ["".join(words[i:i + words_per_token]) for i in range(0, len(words), words_per_token)] or [""]


class RelaySession:
    def __init__(self, Session: sessionmaker, brain: Any, send: Send, bus: Bus,
                 sms: SmsSender | None = None, channel: str = "phone", default_herd_id: int | None = None,
                 now: Callable | None = None, token_delay_s: float = 0.0):
        self.Session = Session
        self.brain = brain
        self.send = send
        self.bus = bus
        self.sms = sms or SmsSender(live=False)
        self.channel = channel
        self.default_herd_id = default_herd_id
        self.now = now
        self.token_delay_s = token_delay_s
        self.dialogue: Dialogue | None = None
        self.call_id: int | None = None
        self.call_sid = ""
        self.speaking: asyncio.Task | None = None
        self.last_agent_turn_id: int | None = None
        self.partial = ""
        self.lock = asyncio.Lock()
        self.turns = 0
        self.ended = False
        self.latencies: list[float] = []

    # ------------------------------------------------------------------ dispatch
    async def on_message(self, raw: str | dict[str, Any]) -> None:
        msg = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(msg, dict):
            return
        kind = msg.get("type")
        if kind == "setup":
            if self.dialogue is None:
                await self.on_setup(msg)
        elif self.dialogue is None or self.ended:
            return
        elif kind == "prompt":
            await self.on_prompt(msg)
        elif kind == "interrupt":
            await self.on_interrupt(msg)
        elif kind == "dtmf":
            await self.on_dtmf(msg)
        elif kind == "error":
            self._turn("system", f"relay error: {str(msg.get('description', ''))[:200]}")
        # "info" and unknown types are ignored on purpose

    async def on_setup(self, msg: dict[str, Any]) -> None:
        params = msg.get("customParameters") or {}
        if not isinstance(params, dict):
            params = {}
        self.call_sid = str(msg.get("callSid") or "")[:64]
        from_number = str(msg.get("from") or "")[:32]
        herd_id = self._herd_for(from_number, params)
        brief = params.get("mode") == "brief"
        direction = "outbound" if brief else "inbound"
        self.call_id = ensure_call(self.Session, self.call_sid, herd_id, from_number, direction, self.channel)
        self.dialogue = Dialogue(self.Session, herd_id, self.call_id, self.brain, bus=self.bus, sms=self.sms,
                                 now=self.now, mode="brief" if brief else "log")
        if brief:
            self.dialogue.brief_script = str(params.get("script", ""))[:900]
        greeting = self.dialogue.greeting()
        self.bus.publish("call_started", call_id=self.call_id, channel=self.channel, direction=direction,
                         call_sid=self.call_sid[-6:])
        self.last_agent_turn_id = self._turn("agent", greeting)
        if self.channel == "simulator":
            # on a real call Twilio speaks welcomeGreeting from the TwiML; the simulator has no TwiML
            toks = chunk_tokens(greeting)
            for i, tok in enumerate(toks):
                await self.send({"type": "text", "token": tok, "last": i == len(toks) - 1})

    def _herd_for(self, from_number: str, params: dict[str, Any]) -> int:
        with self.Session() as s:
            if from_number:
                h = s.query(Herd).filter(Herd.phone == from_number).first()
                if h:
                    return h.id
            hid = params.get("herd_id")
            if hid and str(hid).isdigit() and s.get(Herd, int(hid)):
                return int(hid)
            if self.default_herd_id:
                return self.default_herd_id
            h = s.query(Herd).order_by(Herd.id).first()
            if not h:
                raise RuntimeError("no herd configured")
            return h.id

    async def on_prompt(self, msg: dict[str, Any]) -> None:
        text = str(msg.get("voicePrompt") or "")[:MAX_PROMPT_CHARS]
        if not msg.get("last", True):
            self.partial = text  # partial prompts: keep the latest, act only on last=true
            self.bus.publish("partial", call_id=self.call_id, text=text)
            return
        text = text or self.partial
        self.partial = ""
        if not text.strip():
            return
        t0 = time.perf_counter()
        async with self.lock:
            self.turns += 1
            await self._cancel_speaking()
            if self.turns > MAX_TURNS:
                await self._speak(Reply("That's a long call. I'll stop here; ring back anytime.", end=True), t0)
                return
            self._turn("caller", text)
            assert self.dialogue is not None  # noqa: S101
            reply = await self.dialogue.handle(text)
            await self._speak(reply, t0)

    async def on_dtmf(self, msg: dict[str, Any]) -> None:
        digit = str(msg.get("digit") or "")[:1]
        if not digit or digit not in "0123456789*#":
            return
        t0 = time.perf_counter()
        async with self.lock:
            assert self.dialogue is not None  # noqa: S101
            self.bus.publish("dtmf", call_id=self.call_id, digit=digit)
            reply = self.dialogue.handle_dtmf(digit)
            if reply is not None:
                self._turn("caller", f"[keypad] {digit}", via="dtmf")
                await self._cancel_speaking()
                await self._speak(reply, t0)

    async def on_interrupt(self, msg: dict[str, Any]) -> None:
        heard = str(msg.get("utteranceUntilInterrupt") or "")[:MAX_PROMPT_CHARS]
        await self._cancel_speaking()
        if self.last_agent_turn_id:
            with self.Session() as s:
                t = s.get(Turn, self.last_agent_turn_id)
                if t:
                    t.interrupted = True
                    t.heard_text = heard
                    s.commit()
        self.bus.publish("interrupted", call_id=self.call_id, turn_id=self.last_agent_turn_id, heard=heard,
                         after_ms=msg.get("durationUntilInterruptMs"))

    async def on_close(self) -> None:
        """WebSocket closed (hang-up). Send the receipt and close the call row."""
        await self._cancel_speaking()
        if self.dialogue:
            await self.dialogue.finish()
        if self.call_id:
            with self.Session() as s:
                c = s.get(Call, self.call_id)
                if c and c.ended_at is None:
                    c.ended_at = utcnow()
                    c.outcome = c.outcome or "hung up"
                    s.commit()
            if not self.ended:
                self.bus.publish("call_ended", call_id=self.call_id)

    # ------------------------------------------------------------------ speaking
    async def _speak(self, reply: Reply, t0: float) -> None:
        if reply.text:
            tokens = chunk_tokens(reply.text)
            await self.send({"type": "text", "token": tokens[0], "last": len(tokens) == 1,
                             "interruptible": True, "preemptible": True})
            latency = (time.perf_counter() - t0) * 1000
            self.latencies.append(latency)
            self.last_agent_turn_id = self._turn(
                "agent", reply.text, latency_ms=round(latency, 2), nlu_ms=getattr(self.brain, "last_ms", None),
                brain=getattr(self.brain, "last_used", getattr(self.brain, "name", None)))
            if len(tokens) > 1:
                self.speaking = asyncio.create_task(self._stream_rest(tokens[1:]))
                if reply.end:
                    await self.speaking
        if reply.end:
            await self._end(reply)

    async def _stream_rest(self, tokens: list[str]) -> None:
        for i, tok in enumerate(tokens):
            if self.token_delay_s:
                await asyncio.sleep(self.token_delay_s)
            else:
                await asyncio.sleep(0)
            await self.send({"type": "text", "token": tok, "last": i == len(tokens) - 1,
                             "interruptible": True, "preemptible": True})

    async def _cancel_speaking(self) -> None:
        if self.speaking and not self.speaking.done():
            self.speaking.cancel()
            try:
                await self.speaking
            except asyncio.CancelledError:
                pass
        self.speaking = None

    async def _end(self, reply: Reply) -> None:
        if self.ended:
            return
        self.ended = True
        assert self.dialogue is not None  # noqa: S101
        await self.dialogue.finish()
        msg: dict[str, Any] = {"type": "end"}
        if reply.handoff:
            msg["handoffData"] = json.dumps(reply.handoff)
        with self.Session() as s:
            c = s.get(Call, self.call_id)
            if c:
                c.ended_at = utcnow()
                c.outcome = "handoff" if reply.handoff else "completed"
                c.handoff = reply.handoff
                s.commit()
        await self.send(msg)
        self.bus.publish("call_ended", call_id=self.call_id, handoff=reply.handoff)

    def _turn(self, role: str, text: str, **kw: Any) -> int:
        with self.Session() as s:
            t = Turn(call_id=self.call_id, role=role, text=text, **kw)
            s.add(t)
            s.commit()
            tid = t.id
        self.bus.publish("turn", call_id=self.call_id, turn_id=tid, role=role, text=text,
                         latency_ms=kw.get("latency_ms"), brain=kw.get("brain"), via=kw.get("via", "speech"))
        return tid
