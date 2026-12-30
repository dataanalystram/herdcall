"""Conversation Relay WebSocket protocol.

Inbound (Twilio -> us): setup, prompt (voicePrompt, lang, last), interrupt
(utteranceUntilInterrupt, durationUntilInterruptMs), dtmf (digit), info, error.
Outbound (us -> Twilio): text (token, last, lang, interruptible, preemptible)
and end (handoffData). Docs fetched 30 Dec 2026:
https://www.twilio.com/docs/voice/conversationrelay/websocket-messages

Behaviour the docs require and this module implements:

* Only documented fields are ever sent (unknown fields -> error 64107). Every
  outbound message goes through ``validate_outbound``.
* Twilio sends no prompt when the caller is silent, so the app runs its own
  silence timer (nudge, keypad offer, polite end).
* A call is ended with an ``end`` message, never by closing the socket.
* With ``applicationReconnect`` the setup message carries ``connectionType``
  ``reconnect``; the session is found again by ``sessionId`` (or ``callSid``
  when the Connect action re-opens the relay) and the dialogue continues.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import datetime
from typing import Any, Awaitable, Callable

from sqlalchemy.orm import sessionmaker

from .bus import Bus
from .db import Call, Herd, Turn, utcnow
from .dialogue import Dialogue, Reply, ensure_call
from .rules import TZ
from .sms import SmsSender
from .speech import for_tts, speech_seconds

log = logging.getLogger("herdcall.relay")

Send = Callable[[dict[str, Any]], Awaitable[None]]
MAX_PROMPT_CHARS = 1000
MAX_TURNS = 80
OUTBOUND_FIELDS = {
    "text": ({"type", "token"}, {"last", "lang", "interruptible", "preemptible"}),
    "end": ({"type"}, {"handoffData"}),
}


class ProtocolError(ValueError):
    pass


def validate_outbound(msg: dict[str, Any]) -> dict[str, Any]:
    """Raise ProtocolError unless ``msg`` matches the documented outbound schema."""
    kind = msg.get("type")
    if kind not in OUTBOUND_FIELDS:
        raise ProtocolError(f"unsupported outbound type {kind!r}")
    required, optional = OUTBOUND_FIELDS[kind]
    keys = set(msg)
    if not required <= keys:
        raise ProtocolError(f"{kind}: missing {sorted(required - keys)}")
    extra = keys - required - optional
    if extra:
        raise ProtocolError(f"{kind}: unknown fields {sorted(extra)}")
    if kind == "text":
        if not isinstance(msg["token"], str):
            raise ProtocolError("text.token must be a string")
        for b in ("last", "interruptible", "preemptible"):
            if b in msg and not isinstance(msg[b], bool):
                raise ProtocolError(f"text.{b} must be a boolean")
    if kind == "end" and "handoffData" in msg and not isinstance(msg["handoffData"], str):
        raise ProtocolError("end.handoffData must be a JSON string")
    return msg


def chunk_tokens(text: str, words_per_token: int = 3) -> list[str]:
    """Split a reply into small text tokens the way an LLM stream would arrive."""
    words = re.findall(r"\S+\s*", text)
    return ["".join(words[i:i + words_per_token]) for i in range(0, len(words), words_per_token)] or [""]


def _silence_gaps() -> tuple[float, float, float]:
    raw = os.environ.get("SILENCE_GAPS_S", "6,6,8")
    try:
        a, b, c = (float(x) for x in raw.split(","))
        return a, b, c
    except ValueError:
        return 6.0, 6.0, 8.0


class SessionRegistry:
    """Live relay sessions by Conversation Relay sessionId and by callSid."""

    def __init__(self) -> None:
        self.by_session: dict[str, RelaySession] = {}
        self.by_call: dict[str, RelaySession] = {}

    def find(self, session_id: str, call_sid: str) -> RelaySession | None:
        s = self.by_session.get(session_id) if session_id else None
        if s is None and call_sid:
            s = self.by_call.get(call_sid)
        return s if s and not s.finalized else None

    def add(self, sess: RelaySession) -> None:
        if sess.session_id:
            self.by_session[sess.session_id] = sess
        if sess.call_sid:
            self.by_call[sess.call_sid] = sess

    def drop(self, sess: RelaySession) -> None:
        if self.by_session.get(sess.session_id) is sess:
            del self.by_session[sess.session_id]
        if self.by_call.get(sess.call_sid) is sess:
            del self.by_call[sess.call_sid]

    def __len__(self) -> int:
        return len(set(map(id, self.by_session.values())) | set(map(id, self.by_call.values())))


class RelaySession:
    def __init__(self, Session: sessionmaker, brain: Any, send: Send, bus: Bus,
                 sms: SmsSender | None = None, channel: str = "phone", default_herd_id: int | None = None,
                 now: Callable | None = None, token_delay_s: float = 0.0, registry: SessionRegistry | None = None,
                 reconnect_grace_s: float | None = None, silence_gaps: tuple[float, float, float] | None = None):
        self.Session = Session
        self.brain = brain
        self.send_raw = send
        self.bus = bus
        self.sms = sms or SmsSender(live=False)
        self.channel = channel
        self.default_herd_id = default_herd_id
        self.now = now
        self.token_delay_s = token_delay_s
        self.registry = registry
        self.reconnect_grace_s = (float(os.environ.get("RECONNECT_GRACE_S", "10"))
                                  if reconnect_grace_s is None else reconnect_grace_s)
        self.silence_gaps = silence_gaps or _silence_gaps()
        self.dialogue: Dialogue | None = None
        self.call_id: int | None = None
        self.call_sid = ""
        self.session_id = ""
        self.speaking: asyncio.Task | None = None
        self.silence_task: asyncio.Task | None = None
        self.finalize_task: asyncio.Task | None = None
        self.last_agent_turn_id: int | None = None
        self.partial = ""
        self.lock = asyncio.Lock()
        self.turns = 0
        self.ended = False
        self.finalized = False
        self.reconnects = 0
        self.latencies: list[float] = []
        self.speech_ends_at = 0.0  # monotonic time the caller is estimated to finish hearing HerdCall
        self.sent: list[dict[str, Any]] = []  # outbound log, for tests and the protocol inspector

    async def send(self, msg: dict[str, Any]) -> None:
        validate_outbound(msg)
        self.sent.append(msg)
        self.bus.publish("wire", call_id=self.call_id, dir="out", msg=msg)
        await self.send_raw(msg)

    # ------------------------------------------------------------------ dispatch
    async def on_message(self, raw: str | dict[str, Any]) -> RelaySession:
        """Handle one inbound message. Returns the session that now owns the socket
        (a reconnect hands the socket to the original session)."""
        try:
            msg = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError:
            return self
        if not isinstance(msg, dict):
            return self
        kind = msg.get("type")
        if kind != "setup":
            self.bus.publish("wire", call_id=self.call_id, dir="in", msg=_redact(msg))
        if kind == "setup":
            if self.dialogue is None:
                return await self.on_setup(msg)
        elif self.dialogue is None or self.ended:
            return self
        elif kind == "prompt":
            await self.on_prompt(msg)
        elif kind == "interrupt":
            await self.on_interrupt(msg)
        elif kind == "dtmf":
            await self.on_dtmf(msg)
        elif kind == "error":
            self._turn("system", f"relay error: {str(msg.get('description', ''))[:200]}")
        # "info" and unknown types are ignored on purpose
        return self

    async def on_setup(self, msg: dict[str, Any]) -> RelaySession:
        session_id = str(msg.get("sessionId") or "")[:64]
        call_sid = str(msg.get("callSid") or "")[:64]
        if self.registry is not None:
            prior = self.registry.find(session_id, call_sid)
            if prior is not None and prior is not self:
                await prior.resume(self.send_raw, msg)
                return prior
        self.session_id, self.call_sid = session_id, call_sid
        params = msg.get("customParameters") or {}
        if not isinstance(params, dict):
            params = {}
        from_number = str(msg.get("from") or "")[:32]
        herd_id = self._herd_for(from_number, params)
        brief = params.get("mode") == "brief"
        direction = "outbound" if brief else "inbound"
        self.call_id = ensure_call(self.Session, self.call_sid or self.session_id, herd_id, from_number,
                                   direction, self.channel)
        self.dialogue = Dialogue(self.Session, herd_id, self.call_id, self.brain, bus=self.bus, sms=self.sms,
                                 now=self.now, mode="brief" if brief else "log")
        if brief:
            if self.channel == "simulator":
                # never speak a script the browser supplied: build today's brief from the records
                self.dialogue.brief_script = self._server_brief(herd_id)
            else:
                self.dialogue.brief_script = str(params.get("script", ""))[:900]
        if self.registry is not None:
            self.registry.add(self)
        greeting = self.dialogue.greeting()
        self.dialogue.last_reply = greeting
        self.bus.publish("call_started", call_id=self.call_id, channel=self.channel, direction=direction,
                         call_sid=self.call_sid[-6:])
        self.bus.publish("wire", call_id=self.call_id, dir="in", msg=_redact(msg))
        self.last_agent_turn_id = self._turn("agent", greeting)
        if self.channel == "simulator":
            # on a real call Twilio speaks welcomeGreeting from the TwiML; the simulator has no TwiML
            toks = chunk_tokens(for_tts(greeting))
            for i, tok in enumerate(toks):
                await self.send({"type": "text", "token": tok, "last": i == len(toks) - 1})
        self._arm_silence(greeting)
        return self

    async def resume(self, send: Send, msg: dict[str, Any]) -> None:
        """A dropped socket came back (applicationReconnect or Connect action)."""
        if self.finalize_task and not self.finalize_task.done():
            self.finalize_task.cancel()
        self.finalize_task = None
        self.send_raw = send
        self.reconnects += 1
        self.bus.publish("reconnected", call_id=self.call_id, attempt=msg.get("reconnectAttempt", self.reconnects),
                         connection_type=msg.get("connectionType", "reconnect"))
        self._turn("system", f"socket reconnected (attempt {msg.get('reconnectAttempt', self.reconnects)})")
        assert self.dialogue is not None
        again = self.dialogue.last_reply or "Go on."
        await self._speak(Reply(f"Sorry, the line dropped there. {again}"), time.perf_counter())

    def _server_brief(self, herd_id: int) -> str:
        from .scheduler import build_brief

        with self.Session() as s:
            herd = s.get(Herd, herd_id)
            now = self.now() if self.now else datetime.now(TZ)
            return build_brief(s, herd, now) if herd else ""

    def _herd_for(self, from_number: str, params: dict[str, Any]) -> int:
        if self.channel == "simulator" and self.default_herd_id:
            return self.default_herd_id  # browser calls: the visitor's own herd, never a client-sent id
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
        self._disarm_silence()  # the caller is talking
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
            assert self.dialogue is not None
            reply = await self.dialogue.handle(text)
            await self._speak(reply, t0)

    async def on_dtmf(self, msg: dict[str, Any]) -> None:
        digit = str(msg.get("digit") or "")[:1]
        if not digit or digit not in "0123456789*#":
            return
        self._disarm_silence()
        t0 = time.perf_counter()
        async with self.lock:
            assert self.dialogue is not None
            self.bus.publish("dtmf", call_id=self.call_id, digit=digit)
            reply = self.dialogue.handle_dtmf(digit)
            if reply is not None:
                self._turn("caller", f"[keypad] {digit}", via="dtmf")
                await self._cancel_speaking()
                await self._speak(reply, t0)
            elif self.dialogue.state != "ended":
                self._arm_silence("")

    async def on_interrupt(self, msg: dict[str, Any]) -> None:
        heard = str(msg.get("utteranceUntilInterrupt") or "")[:MAX_PROMPT_CHARS]
        await self._cancel_speaking()
        self._disarm_silence()
        self.speech_ends_at = time.monotonic()  # the caller talked over it: TTS stopped
        if self.last_agent_turn_id:
            with self.Session() as s:
                t = s.get(Turn, self.last_agent_turn_id)
                if t:
                    t.interrupted = True
                    t.heard_text = heard
                    s.commit()
        after = msg.get("durationUntilInterruptMs")
        self.bus.publish("interrupted", call_id=self.call_id, turn_id=self.last_agent_turn_id, heard=heard,
                         after_ms=after if isinstance(after, (int, float)) else None)

    async def on_close(self) -> None:
        """Socket closed. If the call ended properly, wrap up now; otherwise wait
        briefly for a reconnect before treating it as a hang-up."""
        await self._cancel_speaking()
        self._disarm_silence()
        if self.dialogue is None:
            return
        if self.ended or self.reconnect_grace_s <= 0 or self.registry is None:
            await self.finalize()
            return
        self.finalize_task = asyncio.create_task(self._finalize_later())

    async def _finalize_later(self) -> None:
        try:
            await asyncio.sleep(self.reconnect_grace_s)
        except asyncio.CancelledError:
            return
        await self.finalize()

    async def finalize(self) -> None:
        if self.finalized:
            return
        self.finalized = True
        if self.registry is not None:
            self.registry.drop(self)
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
                self.bus.publish("call_ended", call_id=self.call_id, outcome="hung up")

    # ------------------------------------------------------------------ silence
    def _arm_silence(self, just_said: str, stage: int = 1) -> None:
        self._disarm_silence()
        if self.ended or stage > 3:
            return
        # the gap starts when the caller has *heard* the reply (estimated TTS end), never at the first token,
        # and a keypad press mid read-back does not restart the clock from zero
        now = time.monotonic()
        if just_said:
            self.speech_ends_at = max(self.speech_ends_at, now) + speech_seconds(just_said) \
                + self.token_delay_s * max(0, len(chunk_tokens(just_said)) - 1)
        wait = max(0.0, self.speech_ends_at - now) + self.silence_gaps[stage - 1]
        self.silence_task = asyncio.create_task(self._silence_after(wait, stage))

    def _disarm_silence(self) -> None:
        task = self.silence_task
        self.silence_task = None
        if task and not task.done() and task is not asyncio.current_task():
            task.cancel()

    async def _silence_after(self, wait: float, stage: int) -> None:
        try:
            await asyncio.sleep(wait)
        except asyncio.CancelledError:
            return
        if self.ended or self.dialogue is None:
            return
        async with self.lock:
            self.bus.publish("silence", call_id=self.call_id, stage=stage, waited_s=round(wait, 1))
            reply = self.dialogue.on_silence(stage)
            self.silence_task = None
            await self._speak(reply, time.perf_counter(), silence_stage=stage)

    # ------------------------------------------------------------------ speaking
    async def _speak(self, reply: Reply, t0: float, silence_stage: int = 0) -> None:
        if reply.text:
            self.speech_ends_at = time.monotonic()  # a new reply replaces whatever was playing
            spoken = for_tts(reply.text)
            tokens = chunk_tokens(spoken)
            await self.send({"type": "text", "token": tokens[0], "last": len(tokens) == 1,
                             "interruptible": True, "preemptible": True})
            latency = (time.perf_counter() - t0) * 1000
            if not silence_stage:
                self.latencies.append(latency)
            brain = getattr(self.brain, "last_used", getattr(self.brain, "name", None))
            nlu_ms = getattr(self.brain, "last_ms", None)
            # silence nudges are not replies to the caller: they never count in latency stats
            self.last_agent_turn_id = self._turn(
                "agent", spoken, latency_ms=None if silence_stage else round(latency, 2),
                nlu_ms=None if silence_stage else nlu_ms, brain="silence" if silence_stage else brain,
                via="silence" if silence_stage else "speech")
            if not silence_stage:
                self.bus.publish("latency", call_id=self.call_id, turn_ms=round(latency, 1),
                                 nlu_ms=round(nlu_ms, 1) if isinstance(nlu_ms, (int, float)) else None, brain=brain)
            if len(tokens) > 1:
                self.speaking = asyncio.create_task(self._stream_rest(tokens[1:]))
                if reply.end:
                    await self.speaking
        if reply.end:
            await self._end(reply)
        elif reply.text:
            self._arm_silence(spoken, stage=silence_stage + 1 if silence_stage else 1)

    async def _stream_rest(self, tokens: list[str]) -> None:
        for i, tok in enumerate(tokens):
            await asyncio.sleep(self.token_delay_s)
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
        self._disarm_silence()
        assert self.dialogue is not None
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
        self.bus.publish("call_ended", call_id=self.call_id, handoff=reply.handoff,
                         outcome="handoff" if reply.handoff else "completed")

    def _turn(self, role: str, text: str, **kw: Any) -> int:
        with self.Session() as s:
            t = Turn(call_id=self.call_id, role=role, text=text, **kw)
            s.add(t)
            s.commit()
            tid = t.id
        self.bus.publish("turn", call_id=self.call_id, turn_id=tid, role=role, text=text,
                         latency_ms=kw.get("latency_ms"), brain=kw.get("brain"), via=kw.get("via", "speech"))
        return tid


def _redact(msg: dict[str, Any]) -> dict[str, Any]:
    """Wire log for the dashboard: mask phone numbers and account ids."""
    out = dict(msg)
    for k in ("from", "to", "forwardedFrom"):
        if isinstance(out.get(k), str) and len(out[k]) > 4:
            out[k] = "***" + out[k][-3:]
    for k in ("accountSid", "callSid", "sessionId", "parentCallSid"):
        if isinstance(out.get(k), str) and len(out[k]) > 6:
            out[k] = out[k][:2] + "…" + out[k][-4:]
    return out
