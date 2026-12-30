"""The 7am morning-brief call.

Every herd gets a call at ``brief_hour`` Europe/Dublin with the day's jobs:
tags and registrations due (or due within two days), withdrawals ending,
overdue items. If there is nothing to say, no call is placed. Outbound calls
use Twilio ``calls.create`` with Conversation Relay TwiML (``mode=brief``)
when live, and are recorded as ``dry_run`` otherwise.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, time, timedelta
from typing import Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .bus import Bus
from .db import Herd, ScheduledCall
from .numbers import say_number
from .rules import TZ, say_date
from .service import due_items

log = logging.getLogger("herdcall.scheduler")

Placer = Callable[[Herd, str], Awaitable[str | None]]  # returns provider sid, or None for dry-run
LATE_LIMIT = timedelta(hours=3)


def next_brief_at(now: datetime, hour: int = 7) -> datetime:
    """Next ``hour``:00 Europe/Dublin strictly after ``now`` (DST-safe)."""
    local = now.astimezone(TZ)
    candidate = datetime.combine(local.date(), time(hour, 0), tzinfo=TZ)
    if candidate <= local:
        candidate = datetime.combine(local.date() + timedelta(days=1), time(hour, 0), tzinfo=TZ)
    return candidate


def _spoken(label: str) -> str:
    head, sep, tail = label.partition("'")
    return (say_number(int(head)) + sep + tail) if head.isdigit() else label


def build_brief(s: Session, herd: Herd, now: datetime) -> str:
    today = now.astimezone(TZ).date()
    jobs: list[str] = []
    overdue = [i for i in due_items(s, herd.id, now, days=0) if i.kind in ("tag", "register") and i.due < today]
    for i in overdue:
        jobs.append(f"{'tag' if i.kind == 'tag' else 'register'} {_spoken(i.label)}: overdue since "
                    f"{say_date(i.due, today)}")
    for i in due_items(s, herd.id, now, days=2):
        if i.due < today:
            continue
        if i.kind == "tag":
            jobs.append(f"tag {_spoken(i.label)} by {say_date(i.due, today)}")
        elif i.kind == "register":
            jobs.append(f"register {_spoken(i.label)} by {say_date(i.due, today)}")
        elif i.kind == "milk_clear" and i.due == today:
            jobs.append(f"{_spoken(i.label)}'s label milk withdrawal ends today; test before her milk goes in the tank")
        elif i.kind == "meat_clear" and i.due <= today + timedelta(days=1):
            jobs.append(f"{_spoken(i.label)} is clear for slaughter {say_date(i.due, today)}")
    if not jobs:
        return ""
    noun = "job" if len(jobs) == 1 else "jobs"
    # the number spoken always matches the jobs read out: past five, the rest are counted, never dropped
    listed = "; ".join(jobs[:5]) + (f"; and {say_number(len(jobs) - 5)} more on the dashboard" if len(jobs) > 5 else "")
    return (f"Morning {herd.owner_name}, HerdCall here with {say_number(len(jobs))} {noun} today: "
            f"{listed}. Say again or press 1 to hear that again, say snooze or press 2 to snooze for an hour, or just talk to me.")


async def run_due(Session: sessionmaker, now: datetime, placer: Placer, bus: Bus | None = None) -> list[int]:
    """Create today's brief rows once the hour arrives, then place every due call."""
    handled: list[int] = []
    with Session() as s:
        local = now.astimezone(TZ)
        for herd in s.scalars(select(Herd)).all():
            slot = datetime.combine(local.date(), time(herd.brief_hour, 0), tzinfo=TZ)
            if local >= slot:
                exists = s.scalars(select(ScheduledCall).where(
                    ScheduledCall.herd_id == herd.id, ScheduledCall.kind == "brief",
                    ScheduledCall.run_at == slot)).first()
                if not exists:
                    s.add(ScheduledCall(herd_id=herd.id, run_at=slot, kind="brief"))
        s.commit()
        for row in s.scalars(select(ScheduledCall).where(ScheduledCall.status == "pending")).all():
            run_at = row.run_at if row.run_at.tzinfo else row.run_at.replace(tzinfo=TZ)
            if run_at > now:
                continue
            handled.append(row.id)
            if now - run_at > LATE_LIMIT:
                row.status = "skipped"  # never ring someone hours late
                continue
            herd = s.get(Herd, row.herd_id)
            row.script = build_brief(s, herd, now)
            if not row.script:
                row.status = "nothing_due"
                continue
            try:
                # visitor demo herds are never rung: their phone number is a placeholder
                sid = await placer(herd, row.script) if herd.session_key is None else None
                row.status = "placed" if sid else "dry_run"
                row.provider_sid = sid
            except Exception as exc:  # noqa: BLE001 - record and carry on with other herds
                log.warning("brief call failed: %s", type(exc).__name__)
                row.status = "failed"
            if bus:
                bus.publish("brief", herd_id=herd.id, status=row.status, script=row.script)
        s.commit()
    return handled


async def dry_run_placer(herd: Herd, script: str) -> str | None:
    return None


def live_placer(public_host: str) -> Placer:
    from .twiml import conversation_relay_twiml, place_call

    async def _place(herd: Herd, script: str) -> str | None:
        twiml = conversation_relay_twiml(f"wss://{public_host}/ws", script, "",
                                         {"mode": "brief", "herd_id": str(herd.id), "script": script})
        return await place_call(herd.phone, twiml, os.environ["TWILIO_ACCOUNT_SID"],
                                os.environ["TWILIO_AUTH_TOKEN"], os.environ["TWILIO_FROM_NUMBER"])

    return _place


async def loop(Session: sessionmaker, placer: Placer, bus: Bus, interval_s: int = 60) -> None:
    while True:
        try:
            await run_due(Session, datetime.now(TZ), placer, bus)
        except Exception:  # noqa: BLE001
            log.exception("scheduler tick failed")
        await asyncio.sleep(interval_s)
