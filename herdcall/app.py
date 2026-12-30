"""HerdCall web app: Twilio webhooks, the Conversation Relay socket, the
browser simulator socket, the dashboard API (JSON + SSE) and the static site.

Run: ``uvicorn herdcall.app:app``. Everything works with no keys: the brain
falls back to deterministic rules, SMS and outbound calls are dry runs.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from sqlalchemy import func, select, text

from . import __version__
from .auditpack import build_audit_pack
from .bus import Bus
from .db import Animal, Call, Event, Herd, ScheduledCall, Sms, Treatment, Turn, make_engine, make_sessionmaker
from .llm import build_brain
from .nlu import RuleBrain
from .relay import RelaySession, SessionRegistry
from .rules import TZ, calf_deadlines, medicines, quantity_text
from .scheduler import build_brief, dry_run_placer, live_placer, next_brief_at
from .scheduler import loop as scheduler_loop
from .seed import delete_herd, reset_demo, seed_herd
from .service import active_withdrawals, due_items
from .sms import SmsSender
from .speech import for_tts
from .twiml import (
    build_hints,
    conversation_relay_twiml,
    dial_status_twiml,
    handoff_twiml,
    hangup_twiml,
    place_call,
    valid_signature,
    whisper_answer_twiml,
    whisper_twiml,
)

log = logging.getLogger("herdcall.app")
WEB_DIST = Path(os.environ.get("WEB_DIST", Path(__file__).resolve().parent.parent / "web" / "dist"))
STARTED = time.time()


class RateLimiter:
    """Sliding-window limit per key (client IP)."""

    def __init__(self, limit: int, window_s: float):
        self.limit, self.window_s = limit, window_s
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window_s:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        if len(self.hits) > 5000:  # bound memory
            self.hits.pop(next(iter(self.hits)))
        return True


def _client_ip(scope_headers: dict[str, str], fallback: str) -> str:
    fwd = scope_headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() if fwd else fallback


HERO_SCRIPT = ("Fifty-two got twenty mils of Pen and Strep, no, thirty.", "Yes.")


def _jsonable_record(r: dict[str, Any]) -> dict[str, Any]:
    keep = ("animal", "product", "quantity_ml", "unit", "revision")
    return {k: r.get(k) for k in keep}


def create_app(database_url: str | None = None, brain: Any = None, sim_brain: Any = None,
               start_scheduler: bool | None = None) -> FastAPI:
    engine = make_engine(database_url)
    Session = make_sessionmaker(engine)
    bus = Bus()
    registry = SessionRegistry()
    phone_brain = brain or build_brain()
    simulator_brain = sim_brain or (phone_brain if os.environ.get("SIM_BRAIN", "same") == "same" else RuleBrain())
    sms = SmsSender()
    auth_token = os.environ.get("TWILIO_AUTH_TOKEN", "")
    # Twilio webhooks and the /ws socket are signed. Without an auth token they are refused, never left open;
    # VALIDATE_TWILIO=0 is for local development only and also switches live calling off.
    dev_unsigned = os.environ.get("VALIDATE_TWILIO", "1") == "0"
    validate = not dev_unsigned
    sim_limiter = RateLimiter(int(os.environ.get("SIM_SESSIONS_PER_HOUR", "30")), 3600)
    reset_limiter = RateLimiter(6, 3600)
    call_me_ip = RateLimiter(int(os.environ.get("CALL_ME_PER_HOUR", "3")), 3600)
    call_me_all = RateLimiter(int(os.environ.get("CALL_ME_PER_DAY", "25")), 86400)
    call_me_number = RateLimiter(int(os.environ.get("CALL_ME_PER_NUMBER_DAY", "3")), 86400)
    judge_passcode = os.environ.get("JUDGE_PASSCODE", "")
    handoffs: dict[str, dict[str, Any]] = {}
    max_sim = int(os.environ.get("SIM_MAX_CONCURRENT", "20"))
    live_sims: set[int] = set()
    if start_scheduler is None:
        start_scheduler = os.environ.get("SCHEDULER", "1") == "1"
    per_visitor = os.environ.get("DEMO_PER_VISITOR", "1") == "1"
    max_herds = int(os.environ.get("DEMO_MAX_HERDS", "150"))
    idle_after = timedelta(hours=float(os.environ.get("DEMO_IDLE_HOURS", "24")))
    seen_at: dict[int, float] = {}
    call_herd: dict[int, int | None] = {}

    with Session() as s:
        if s.scalar(select(func.count(Herd.id))) == 0:
            reset_demo(s)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        tasks = []
        if start_scheduler:
            host = os.environ.get("PUBLIC_HOST", "")
            placer = live_placer(host) if twilio_live() and host else dry_run_placer
            tasks.append(asyncio.create_task(scheduler_loop(Session, placer, bus)))
        yield
        for t in tasks:
            t.cancel()

    app = FastAPI(title="HerdCall", version=__version__, lifespan=lifespan, docs_url="/api/docs",
                  redoc_url=None, openapi_url="/api/openapi.json")
    app.state.Session = Session
    app.state.bus = bus
    app.state.registry = registry
    app.state.handoffs = handoffs

    # ------------------------------------------------------------------ helpers
    def base_herd_id() -> int:
        """The phone line's own demo herd (not a visitor's copy)."""
        with Session() as s:
            h = s.scalars(select(Herd).where(Herd.session_key.is_(None)).order_by(Herd.id)).first()
            if h is None:
                return seed_herd(s)
            return h.id

    def _evict(s: Any) -> None:
        """Keep at most ``max_herds`` visitor herds: drop idle ones, then the least recently seen."""
        now = datetime.now(timezone.utc)
        rows = s.execute(select(Herd.id, Herd.last_seen).where(Herd.session_key.is_not(None))
                         .order_by(Herd.last_seen)).all()
        doomed = [hid for hid, seen in rows if seen is None or now - seen > idle_after]
        keep = [r for r in rows if r[0] not in doomed]
        while len(keep) >= max_herds:
            hid, seen = keep.pop(0)
            if seen and now - seen < timedelta(minutes=2):
                raise HTTPException(503, "the demo is busy right now; try again in a few minutes")
            doomed.append(hid)
        for hid in doomed:
            delete_herd(s, hid)
            seen_at.pop(hid, None)

    def visitor_herd(key: str | None) -> tuple[int, str | None]:
        """(herd id, new cookie key or None). Each browser gets its own copy of the demo herd."""
        if not per_visitor:
            return base_herd_id(), None
        with Session() as s:
            if key and len(key) <= 48:
                h = s.scalars(select(Herd).where(Herd.session_key == key)).first()
                if h is not None:
                    if time.monotonic() - seen_at.get(h.id, 0) > 60:
                        h.last_seen = datetime.now(timezone.utc)
                        s.commit()
                        seen_at[h.id] = time.monotonic()
                    return h.id, None
            _evict(s)
            new_key = secrets.token_urlsafe(24)
            hid = seed_herd(s, session_key=new_key)
            seen_at[hid] = time.monotonic()
            return hid, new_key

    def herd_id(request: Request) -> int:
        if not hasattr(request.state, "herd_id"):
            hid, new_key = visitor_herd(request.cookies.get(COOKIE))
            request.state.herd_id = hid
            request.state.new_key = new_key
        return request.state.herd_id

    def herd_of_msg(msg: dict[str, Any]) -> int | None:
        if "herd_id" in msg:
            return msg["herd_id"]
        cid = msg.get("call_id")
        if not isinstance(cid, int):
            return None
        if cid not in call_herd:
            with Session() as s:
                c = s.get(Call, cid)
                call_herd[cid] = c.herd_id if c else None
            if len(call_herd) > 5000:
                call_herd.pop(next(iter(call_herd)))
        return call_herd[cid]

    app.state.herd_of_msg = herd_of_msg

    def public_base(request: Request) -> str:
        host = os.environ.get("PUBLIC_HOST") or request.headers.get("host", "localhost")
        scheme = "http" if host.startswith(("localhost", "127.0.0.1", "testserver")) else "https"
        return f"{scheme}://{host}"

    async def twilio_form(request: Request) -> dict[str, str]:
        form = await request.form()
        params = {k: str(v) for k, v in form.items()}
        if validate:
            if not auth_token:
                raise HTTPException(503, "phone line not configured (no Twilio auth token)")
            url = public_base(request) + request.url.path + (f"?{request.url.query}" if request.url.query else "")
            if not valid_signature(url, params, request.headers.get("x-twilio-signature", ""), auth_token):
                raise HTTPException(403, "bad signature")
        return params

    def xml(body: str) -> Response:
        return Response(body, media_type="application/xml")

    # ------------------------------------------------------------------ health
    @app.get("/healthz")
    def healthz():
        db_ok = True
        try:
            with Session() as s:
                s.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001
            db_ok = False
        return JSONResponse({"ok": db_ok, "db": db_ok, "version": __version__,
                             "brain": getattr(phone_brain, "name", "rules"),
                             "uptime_s": round(time.time() - STARTED)}, status_code=200 if db_ok else 503)

    @app.get("/api/preflight")
    def preflight():
        brains = [b.name for b in getattr(phone_brain, "brains", [])]
        return {
            "version": __version__,
            "brain": getattr(phone_brain, "name", "rules"),
            "llm_providers": brains,
            "fallback": "rules",
            "twilio_signature_validation": validate,
            "twilio_live": twilio_live(),
            "call_me": twilio_live() and bool(judge_passcode),
            "call_me_passcode_required": True,
            "call_me_countries": ["IE +353", "UK +44", "US/Canada +1"],
            "phone_number": os.environ.get("PUBLIC_PHONE_NUMBER", ""),
            "sms": "live" if sms.live else "dry_run",
            "medicines": len(medicines()),
            "live_sessions": len(registry),
        }

    # ------------------------------------------------------------------ Twilio voice webhooks
    @app.post("/voice")
    async def voice(request: Request):
        params = await twilio_form(request)
        base = public_base(request)
        ws = base.replace("https://", "wss://").replace("http://", "ws://") + "/ws"
        with Session() as s:
            h = s.scalars(select(Herd).where(Herd.phone == params.get("From", ""),
                                             Herd.session_key.is_(None))).first() or s.get(Herd, base_herd_id())
            nums = [a.mgmt_no for a in h.animals if a.mgmt_no is not None] if h else []
            owner = h.owner_name if h else "there"
        greeting = (f"Hello {owner}, HerdCall here. I'm an AI and I'll write it down for you. "
                    "Tell me what happened.")
        return xml(conversation_relay_twiml(ws, greeting, build_hints(nums), {"herd_id": str(h.id) if h else ""},
                                            action_url=base + "/connect-action"))

    @app.post("/connect-action")
    async def connect_action(request: Request):
        """Conversation Relay session ended: hand off, re-open after a drop, or hang up."""
        params = await twilio_form(request)
        base = public_base(request)
        raw = params.get("HandoffData", "")
        if raw:
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                data = {}
            hid = secrets.token_urlsafe(8)
            handoffs[hid] = {**data, "created": time.time(), "call_sid": params.get("CallSid", "")}
            bus.publish("handoff", call_id=data.get("call_id"), stage="dialing", handoff_id=hid)
            with Session() as s:
                herd = s.get(Herd, base_herd_id())
                number = herd.vet_phone if herd and data.get("to", "vet") == "vet" else ""
            await sms.send(number, data.get("summary", "")[:300]) if number else None
            return xml(handoff_twiml(number, f"{base}/whisper?h={hid}", f"{base}/dial-status?h={hid}"))
        call_sid = params.get("CallSid", "")
        sess = registry.find("", call_sid)
        if sess and not sess.ended and params.get("CallStatus", "in-progress") == "in-progress":
            ws = base.replace("https://", "wss://").replace("http://", "ws://") + "/ws"
            return xml(conversation_relay_twiml(ws, "", "", {"resume": "1"}, action_url=base + "/connect-action"))
        return xml(hangup_twiml())

    @app.post("/whisper")
    async def whisper(request: Request, h: str = ""):
        await twilio_form(request)
        data = handoffs.get(h, {})
        bus.publish("handoff", call_id=data.get("call_id"), stage="whisper", handoff_id=h)
        summary = data.get("summary", "A farmer is calling through HerdCall.")
        return xml(whisper_twiml(summary, f"{public_base(request)}/whisper/answer?h={quote(h)}"))

    @app.post("/whisper/answer")
    async def whisper_answer(request: Request, h: str = ""):
        params = await twilio_form(request)
        digit = params.get("Digits", "")[:1]
        data = handoffs.get(h, {})
        bus.publish("handoff", call_id=data.get("call_id"), stage="accepted" if digit == "1" else "declined",
                    handoff_id=h)
        return xml(whisper_answer_twiml(digit))

    @app.post("/dial-status")
    async def dial_status(request: Request, h: str = ""):
        params = await twilio_form(request)
        status = params.get("DialCallStatus", "")
        data = handoffs.pop(h, {})
        bus.publish("handoff", call_id=data.get("call_id"), stage=f"dial_{status or 'unknown'}", handoff_id=h)
        return xml(dial_status_twiml(status))

    # ------------------------------------------------------------------ websockets
    async def run_socket(websocket: WebSocket, channel: str, brain_obj: Any, max_messages: int,
                         herd: int | None = None) -> None:
        async def send(msg: dict[str, Any]) -> None:
            await websocket.send_text(json.dumps(msg))

        sess = RelaySession(Session, brain_obj, send, bus, sms=sms, channel=channel,
                            registry=registry if channel == "phone" else None,
                            token_delay_s=0.04 if channel == "simulator" else 0.0,
                            reconnect_grace_s=None if channel == "phone" else 0, default_herd_id=herd)
        count = 0
        try:
            while True:
                raw = await websocket.receive_text()
                count += 1
                if count > max_messages or len(raw) > 8000:
                    await sess.send({"type": "end"}) if sess.dialogue and not sess.ended else None
                    break
                sess = await sess.on_message(raw)
        except WebSocketDisconnect:
            pass
        finally:
            await sess.on_close()

    @app.websocket("/ws")
    async def ws_phone(websocket: WebSocket):
        if validate:
            url = public_base_ws(websocket)
            if not auth_token or not valid_signature(url, {}, websocket.headers.get("x-twilio-signature", ""),
                                                     auth_token):
                await websocket.close(code=1008)
                return
        await websocket.accept()
        await run_socket(websocket, "phone", phone_brain, 2000)

    def public_base_ws(websocket: WebSocket) -> str:
        host = os.environ.get("PUBLIC_HOST") or websocket.headers.get("host", "localhost")
        query = websocket.url.query
        return f"wss://{host}{websocket.url.path}" + (f"?{query}" if query else "")

    @app.websocket("/ws/sim")
    async def ws_sim(websocket: WebSocket):
        ip = _client_ip(dict(websocket.headers), websocket.client.host if websocket.client else "?")
        if len(live_sims) >= max_sim or not sim_limiter.allow(ip):
            await websocket.close(code=1013)
            return
        try:  # the browser's own demo herd, from its cookie (never from the client's message)
            hid, _ = visitor_herd(websocket.cookies.get(COOKIE))
        except HTTPException:
            await websocket.close(code=1013)
            return
        await websocket.accept()
        key = id(websocket)
        live_sims.add(key)
        try:
            await run_socket(websocket, "simulator", simulator_brain, 400, herd=hid)
        finally:
            live_sims.discard(key)

    # ------------------------------------------------------------------ dashboard API
    @app.get("/api/state")
    def state(request: Request):
        hid = herd_id(request)
        now = datetime.now(TZ)
        with Session() as s:
            herd = s.get(Herd, hid)
            animals = s.scalars(select(Animal).where(Animal.herd_id == hid, Animal.status == "active")).all()
            events = s.scalars(select(Event).where(Event.herd_id == hid).order_by(Event.id.desc()).limit(60)).all()
            calls = s.scalars(select(Call).where(Call.herd_id == hid).order_by(Call.id.desc()).limit(12)).all()
            withdrawals = active_withdrawals(s, hid, now)
            due = [d.as_dict() for d in due_items(s, hid, now, 14)]
            by_id = {a.id: a for a in s.scalars(select(Animal).where(Animal.herd_id == hid)).all()}
            lat = [t.latency_ms for t in s.scalars(select(Turn).where(
                Turn.latency_ms.is_not(None), Turn.call_id.in_(select(Call.id).where(Call.herd_id == hid)))
                .order_by(Turn.id.desc()).limit(200)).all()]
            lat_sorted = sorted(lat)

            def pct(p: float) -> float | None:
                return round(lat_sorted[min(len(lat_sorted) - 1, int(p * len(lat_sorted)))], 1) if lat_sorted else None

            return {
                "herd": {"name": herd.name, "herd_no": herd.herd_no, "owner": herd.owner_name, "county": herd.county,
                         "vet": herd.vet_name, "demo": herd.demo,
                         "counts": {c: sum(1 for a in animals if a.category == c)
                                    for c in ("cow", "heifer", "calf", "bull")}},
                "events": [_event_json(e, by_id) for e in events],
                "withdrawals": [{"animal": _label(by_id.get(t.animal_id)), "product": t.product_name,
                                 "meat_clear_on": t.meat_clear_on.isoformat() if t.meat_clear_on else None,
                                 "milk_status": t.milk_status,
                                 "milk_clear_at": _iso(t.milk_clear_at)}
                                for t in withdrawals],
                "due": due,
                "calls": [{"id": c.id, "channel": c.channel, "direction": c.direction, "outcome": c.outcome,
                           "started_at": _iso(c.started_at),
                           "ended_at": _iso(c.ended_at)} for c in calls],
                "latency": {"p50_ms": pct(0.5), "p95_ms": pct(0.95), "n": len(lat_sorted)},
                "now": now.isoformat(),
            }

    @app.get("/api/register")
    def register(request: Request):
        """Animal remedies register (EU 2019/6 Art 108 fields), newest first, including voided revisions."""
        hid = herd_id(request)
        with Session() as s:
            by_id = {a.id: a for a in s.scalars(select(Animal).where(Animal.herd_id == hid)).all()}
            rows = s.scalars(select(Treatment).where(Treatment.herd_id == hid).order_by(Treatment.id.desc())).all()
            evs = {e.id: e for e in s.scalars(select(Event).where(Event.id.in_([r.event_id for r in rows]))).all()}
            return [{
                "id": t.id, "event_id": t.event_id, "revision": evs[t.event_id].revision if t.event_id in evs else 1,
                "supersedes_event_id": evs[t.event_id].supersedes_id if t.event_id in evs else None,
                "voided": t.voided, "animal": _label(by_id.get(t.animal_id)),
                "animal_tag": (by_id.get(t.animal_id).tag if by_id.get(t.animal_id) else None),
                "first_administered": _iso(t.administered_at), "course_days": t.course_days,
                "product": t.product_name, "licence": t.licence, "quantity_ml": t.quantity_ml, "unit": t.unit or "ml",
                "quantity_text": quantity_text(t.quantity_ml, t.unit) if t.quantity_ml is not None else "dose to complete",
                "administered_by": t.administered_by, "prescribing_vet": t.prescribing_vet,
                "prescribing_vet_contact": t.prescribing_vet_contact,
                "supplier": t.supplier or None, "evidence_of_acquisition": t.evidence_of_acquisition or None,
                "meat_withdrawal_days": t.meat_withdrawal_days, "meat_withdrawal_ends": t.meat_clear_on.isoformat() if t.meat_clear_on else None,
                "milk_status": t.milk_status, "milk_withdrawal_hours": t.milk_withdrawal_hours,
                "milk_withdrawal_ends": _iso(t.milk_clear_at),
                "basis": t.basis, "spc_url": t.spc_url,
                "to_complete": [f for f, v in (("quantity", t.quantity_ml is not None),
                                               ("prescribing_vet", t.prescribing_vet not in ("", "not recorded")),
                                               ("supplier", t.supplier), ("evidence_of_acquisition",
                                                                           t.evidence_of_acquisition)) if not v],
            } for t in rows]

    @app.get("/api/calls/{call_id}")
    def call_detail(call_id: int, request: Request):
        hid = herd_id(request)
        with Session() as s:
            c = s.get(Call, call_id)
            if c is None or c.herd_id != hid:
                raise HTTPException(404, "no such call")
            turns = s.scalars(select(Turn).where(Turn.call_id == call_id).order_by(Turn.id)).all()
            texts = s.scalars(select(Sms).where(Sms.call_id == call_id)).all()
            return {"id": c.id, "channel": c.channel, "outcome": c.outcome, "handoff": c.handoff,
                    "turns": [{"role": t.role, "text": t.text, "interrupted": t.interrupted, "heard": t.heard_text,
                               "via": t.via, "latency_ms": t.latency_ms, "brain": t.brain} for t in turns],
                    "sms": [{"body": m.body, "status": m.status, "segments": m.segments} for m in texts]}

    @app.get("/api/medicines")
    def medicine_table():
        return [{"id": m.id, "name": m.name, "spoken": m.spoken, "licence": m.licence, "kind": m.kind,
                 "meat_days": m.meat_days, "milk_status": m.milk_status, "milk_hours": m.milk_hours,
                 "milk_milkings": m.milk_milkings, "milk_min_days": m.milk_min_days, "brand": m.brand,
                 "form": m.form, "basis_note": m.basis_note, "caveat": m.caveat,
                 "spc_text": m.spc_text, "spc_url": m.spc_url}
                for m in medicines().values()]

    @app.get("/api/rules/calf")
    def calf_rule(dob: str, tagged_on: str | None = None):
        try:
            d = datetime.fromisoformat(dob).date()
            tg = datetime.fromisoformat(tagged_on).date() if tagged_on else None
        except ValueError as exc:
            raise HTTPException(422, "dates must be YYYY-MM-DD") from exc
        tag_by, reg_by = calf_deadlines(d, tagged_on=tg)
        return {"tag_by": tag_by.isoformat(), "register_by": reg_by.isoformat(),
                "basis": "S.I. No. 254/2023 + Reg. (EU) 2021/520 (tag ≤20 days); DAFM register ≤27 days; "
                         "register ≤7 days after tagging if sooner"}

    @app.get("/api/audit-pack.pdf")
    def audit_pack(request: Request):
        """Inspection-ready PDF: remedies register, withdrawal calendar, calf timeliness, revisions, sources."""
        hid = herd_id(request)
        now = datetime.now(TZ)
        with Session() as s:
            pdf = build_audit_pack(s, hid, now)
        name = f"herdcall-audit-pack-{now:%Y-%m-%d}.pdf"
        return Response(pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="{name}"', "Cache-Control": "no-store"})

    hero_cache: dict[str, dict[str, Any]] = {}

    @app.get("/api/hero-call")
    async def hero_call():
        """The landing page's example call, produced by the real dialogue code at this hour on a fresh demo herd,
        so the page always shows exactly what the agent says now ('function as depicted')."""
        now = datetime.now(TZ)
        key = now.strftime("%Y-%m-%dT%H")
        if key not in hero_cache:
            from .dialogue import Dialogue, ensure_call

            S = make_sessionmaker(make_engine("sqlite://"))
            with S() as s:
                hid = seed_herd(s, today=now.date())
            cid = ensure_call(S, "CAhero", hid, "+353000000000", "inbound", "simulator")
            d = Dialogue(S, hid, cid, RuleBrain(), now=lambda: now)
            turns = []
            for line in HERO_SCRIPT:
                reply = await d.handle(line)
                turns += [{"who": "farmer", "text": line}, {"who": "herdcall", "text": for_tts(reply.text)}]
            hero_cache.clear()
            hero_cache[key] = {"turns": turns, "as_of": now.isoformat(), "record": _jsonable_record(d.records[-1])
                               if d.records else None}
        return hero_cache[key]

    @app.get("/api/brief")
    def brief_preview(request: Request):
        """What the 7am call will say today, and when the next one rings (Europe/Dublin)."""
        hid = herd_id(request)
        now = datetime.now(TZ)
        with Session() as s:
            herd = s.get(Herd, hid)
            script = build_brief(s, herd, now)
            # a snoozed call is a pending row in the future: show it as "snoozed until", not as the last call
            last = s.scalars(select(ScheduledCall).where(ScheduledCall.herd_id == hid,
                                                         ScheduledCall.status != "pending")
                             .order_by(ScheduledCall.run_at.desc())).first()
            snoozed = s.scalars(select(ScheduledCall).where(ScheduledCall.herd_id == hid,
                                                            ScheduledCall.status == "pending",
                                                            ScheduledCall.run_at > now)
                                .order_by(ScheduledCall.run_at)).first()
            nxt = next_brief_at(now, herd.brief_hour)
            if snoozed and snoozed.run_at.astimezone(TZ) < nxt:
                nxt = snoozed.run_at.astimezone(TZ)
            return {"script": script, "brief_hour": herd.brief_hour,
                    "next_at": nxt.isoformat(),
                    "snoozed_until": _iso(snoozed.run_at) if snoozed else None,
                    "last": ({"run_at": _iso(last.run_at), "status": last.status} if last else None),
                    "now": now.isoformat()}

    def twilio_live() -> bool:
        return not dev_unsigned and os.environ.get("TWILIO_LIVE") == "1" and all(
            os.environ.get(k) for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"))

    @app.post("/api/call-me")
    async def call_me(request: Request):
        """Judges' outbound trigger: HerdCall rings the number given, either with this morning's 7 am brief
        (mode=brief) or as the normal records line (mode=log). Rate limited; only when Twilio is live."""
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        if not isinstance(body, dict):
            body = {}
        phone = re.sub(r"[\s()-]", "", str(body.get("phone", "")))[:20]
        mode = "brief" if body.get("mode") == "brief" else "log"
        if not E164.match(phone):
            raise HTTPException(422, "give the number in international format, like +353 87 123 4567")
        why = callable_number(phone)
        if why:
            raise HTTPException(422, why)
        if not twilio_live():
            return JSONResponse({"placed": False, "live": False,
                                 "message": "The phone line is not live on this deployment yet. Use the in-browser "
                                            "call instead; it runs the same dialogue code."}, status_code=503)
        if not judge_passcode:  # toll-fraud guard: a live line never rings strangers without the judges' code
            return JSONResponse({"placed": False, "live": True,
                                 "message": "Call-me is switched off: no judge passcode is configured."},
                                status_code=503)
        given = str(body.get("passcode", ""))[:64]
        if not secrets.compare_digest(given.encode(), judge_passcode.encode()):
            raise HTTPException(403, "wrong passcode; it is in the submission's testing instructions")
        ip = _client_ip(dict(request.headers), request.client.host if request.client else "?")
        number_key = hashlib.sha256(phone.encode()).hexdigest()[:16]  # never keep the number itself
        if not call_me_ip.allow(ip) or not call_me_all.allow("all"):
            raise HTTPException(429, "too many call requests; try again later")
        if not call_me_number.allow(number_key):
            raise HTTPException(429, "that number has had today's calls; try again tomorrow")
        base = public_base(request)
        ws = base.replace("https://", "wss://").replace("http://", "ws://") + "/ws"
        hid = herd_id(request)
        with Session() as s:
            herd = s.get(Herd, hid)
            owner = herd.owner_name
            if mode == "brief":
                script = build_brief(s, herd, datetime.now(TZ)) or \
                    f"Morning {owner}, HerdCall here. Nothing is due today. Talk to me if you need anything."
                greeting, params = script, {"mode": "brief", "herd_id": str(hid), "script": script}
            else:
                greeting = (f"Hello {owner}, HerdCall here. I'm an AI and I'll write it down for you. "
                            "Tell me what happened.")
                params = {"herd_id": str(hid)}
            nums = [a.mgmt_no for a in herd.animals if a.mgmt_no is not None]
        twiml = conversation_relay_twiml(ws, greeting, build_hints(nums), params, action_url=base + "/connect-action")
        try:
            sid = await place_call(phone, twiml, os.environ["TWILIO_ACCOUNT_SID"], os.environ["TWILIO_AUTH_TOKEN"],
                                   os.environ["TWILIO_FROM_NUMBER"])
        except Exception as exc:  # noqa: BLE001
            log.warning("call-me failed: %s", type(exc).__name__)
            raise HTTPException(502, "Twilio did not accept the call; check the number can receive calls") from exc
        bus.publish("call_me", herd_id=hid, mode=mode, to_tail=phone[-3:])
        return {"placed": True, "live": True, "mode": mode, "sid_tail": (sid or "")[-6:]}

    @app.post("/api/demo/reset")
    def demo_reset(request: Request):
        ip = _client_ip(dict(request.headers), request.client.host if request.client else "?")
        if not reset_limiter.allow(ip):
            raise HTTPException(429, "too many resets; try again later")
        hid = herd_id(request)
        with Session() as s:
            herd = s.get(Herd, hid)
            key = herd.session_key if herd else None
            if key is None:  # the phone line's herd (per-visitor demo off): rebuild it in place
                delete_herd(s, hid)
                new = seed_herd(s)
            else:
                delete_herd(s, hid)
                new = seed_herd(s, session_key=key)
        request.state.herd_id = new
        bus.publish("reset", herd_id=hid)
        bus.publish("reset", herd_id=new)
        return {"ok": True, "herd": "yours" if key else "shared"}

    @app.get("/api/session")
    def session_info(request: Request):
        """Who am I: this browser's own demo herd (created on first visit, reset only by its owner)."""
        hid = herd_id(request)
        with Session() as s:
            h = s.get(Herd, hid)
            visitors = s.scalar(select(func.count(Herd.id)).where(Herd.session_key.is_not(None))) or 0
            return {"per_visitor": per_visitor and h.session_key is not None, "herd_name": h.name,
                    "herd_no": h.herd_no, "idle_hours": idle_after.total_seconds() / 3600,
                    "visitor_herds": visitors, "max_visitor_herds": max_herds}

    @app.get("/api/events")
    async def events(request: Request):
        hid = herd_id(request)
        try:
            q = bus.subscribe()
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc

        async def stream():
            try:
                yield "retry: 3000\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        msg = await asyncio.wait_for(q.get(), timeout=15)
                        if herd_of_msg(msg) == hid:  # each visitor sees only their own herd's calls
                            yield bus.sse(msg)
                    except asyncio.TimeoutError:
                        yield ": keep-alive\n\n"
            finally:
                bus.unsubscribe(q)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ------------------------------------------------------------------ security headers + static site
    @app.middleware("http")
    async def headers(request: Request, call_next):
        resp = await call_next(request)
        new_key = getattr(request.state, "new_key", None)
        if new_key:
            resp.set_cookie(COOKIE, new_key, max_age=int(idle_after.total_seconds()), httponly=True,
                            samesite="lax", secure=request.url.scheme == "https"
                            or request.headers.get("x-forwarded-proto") == "https", path="/")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Permissions-Policy", "camera=(), geolocation=(), microphone=(self)")
        if request.url.path.startswith("/assets/"):
            resp.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
        return resp

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith(("api/", "ws")):
            raise HTTPException(404)
        candidate = (WEB_DIST / path).resolve()
        if path and candidate.is_file() and WEB_DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
        index = WEB_DIST / "index.html"
        if index.is_file():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return JSONResponse({"name": "HerdCall", "hint": "build the web app: cd web && npm ci && npm run build"})

    return app


E164 = re.compile(r"^\+[1-9]\d{7,14}$")
# Call-me rings only Ireland, the UK and the US/Canada, never premium or Caribbean NANP numbers (toll fraud:
# Twilio's hackathon resources warn about exactly this). Twilio Geo Permissions should match (docs/DEPLOY.md).
ALLOWED_PREFIXES = ("+353", "+44", "+1")
BLOCKED_PREFIXES = (
    "+3531", "+44871", "+44872", "+44873", "+4484", "+4487", "+449", "+4470", "+4476",  # IE/UK premium, pagers
    "+1900", "+1976",  # US premium
)
NANP_NOT_US_CA = {  # +1 area codes that are other countries (Caribbean, Pacific)
    "242", "246", "264", "268", "284", "340", "345", "441", "473", "649", "658", "664", "670", "671", "684",
    "721", "758", "767", "784", "787", "809", "829", "849", "868", "869", "876", "939",
}
COOKIE = "hc_demo"


def callable_number(phone: str) -> str:
    """Empty string if call-me may ring ``phone`` (E.164), else why not."""
    if not phone.startswith(ALLOWED_PREFIXES):
        return "call-me rings Irish (+353), UK (+44) and US/Canadian (+1) numbers only"
    if phone.startswith(BLOCKED_PREFIXES) or (phone.startswith("+1") and phone[2:5] in NANP_NOT_US_CA):
        return "that kind of number can't be rung from the demo"
    if phone.startswith("+1") and len(phone) != 12:
        return "a US/Canadian number has 10 digits after +1"
    return ""


def _iso(dt: datetime | None) -> str | None:
    """Stored values come back UTC-aware (db.UTCDateTime); render on the farm's clock, Europe/Dublin."""
    if dt is None:
        return None
    if dt.tzinfo is None:  # pragma: no cover - UTCDateTime never returns naive
        raise ValueError("naive datetime from the database")
    return dt.astimezone(TZ).isoformat()


def _label(a: Animal | None) -> str:
    if a is None:
        return "?"
    if a.mgmt_no is not None:
        return str(a.mgmt_no)
    return a.tag or f"calf #{a.id}"


def _event_json(e: Event, by_id: dict[int, Animal]) -> dict[str, Any]:
    return {"id": e.id, "kind": e.kind, "animal": _label(by_id.get(e.animal_id)) if e.animal_id else None,
            "occurred_at": _iso(e.occurred_at), "data": e.data, "voided": e.voided, "revision": e.revision,
            "supersedes_id": e.supersedes_id, "confirmed_via": e.confirmed_via, "call_id": e.call_id,
            "seconds_to_record": e.seconds_to_record}


app = create_app() if os.environ.get("HERDCALL_NO_APP") != "1" else None
