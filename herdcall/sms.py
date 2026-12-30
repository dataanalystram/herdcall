"""SMS receipts: formatting (GSM-7 aware) and sending (dry-run unless live)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import httpx

from .rules import TZ, quantity_text

log = logging.getLogger("herdcall.sms")

GSM7 = set(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "ÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
GSM7_EXT = set("^{}\\[~]|€")
MAX_SEGMENTS = 3
SEX = {"M": "bull calf", "F": "heifer calf"}


def is_gsm7(text: str) -> bool:
    return all(c in GSM7 or c in GSM7_EXT for c in text)


def segments(text: str) -> int:
    if is_gsm7(text):
        units = sum(2 if c in GSM7_EXT else 1 for c in text)
        return 1 if units <= 160 else -(-units // 153)
    n = len(text.encode("utf-16-le")) // 2
    return 1 if n <= 70 else -(-n // 67)


def _d(d: date) -> str:
    return d.strftime("%a %d %b").replace(" 0", " ")


def _dt(dt: datetime) -> str:
    return dt.astimezone(TZ).strftime("%a %d %b %H:%M").replace(" 0", " ", 1)


def ascii_safe(text: str) -> str:
    repl = {"\u2014": "-", "\u2013": "-", "\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"', "\u2026": "..."}
    for a, b in repl.items():
        text = text.replace(a, b)
    return "".join(c if (c in GSM7 or c in GSM7_EXT) else "?" for c in text)


def format_receipt(records: list[dict[str, Any]], when: datetime, herd_no: str = "") -> str:
    """One text for every record captured on a call.

    ``records`` are the dicts produced by ``Dialogue.record_summary``.
    """
    head = f"HerdCall {when.astimezone(TZ).strftime('%d %b %H:%M')}" + (f" herd {herd_no}" if herd_no else "")
    lines = [head]
    for r in records:
        if r["kind"] == "calving":
            ease = f", {r['calving_ease']}" if r.get("calving_ease") else ""
            lines.append(
                f"CALVING #{r['dam']}: {SEX.get(r['calf_sex'], 'calf')}, {r['sire_breed']} sire{ease}. "
                f"Tag by {_d(r['tag_by'])}, register by {_d(r['register_by'])}."
            )
        elif r["kind"] == "treatment":
            qty = quantity_text(r.get("quantity_ml"), r.get("unit")).replace(" ml", "ml")
            milk = ""
            if r["milk_status"] == "withdrawal" and r.get("milk_clear_at"):
                milk = f" Milk OUT until {_dt(r['milk_clear_at'])}."
            elif r["milk_status"] == "dry_cow" and r.get("milk_clear_at"):
                milk = f" Dry cow: milk OUT till 96h after calving, not before {_d(r['milk_clear_at'])}."
            elif r["milk_status"] == "not_authorised":
                milk = " Not for cows in milk."
            meat = (f"Meat clear {_d(r['meat_clear_on'])}." if r.get("meat_clear_on")
                    else "CHECK LABEL: not in HerdCall's table, no withdrawal date.")
            lines.append(
                f"REMEDY #{r['animal']}: {r['product']} {qty}, by {r['administered_by']}, vet {r['vet']}.{milk} "
                f"{meat}"
            )
        elif r["kind"] == "voided":
            lines.append(f"VOIDED: {r['what']}")
    lines.append("Ring back to fix. Not filed with AIM.")
    body = ascii_safe("\n".join(lines))
    # keep within MAX_SEGMENTS; drop oldest detail lines first, never the footer
    marker = "(+ earlier records on dashboard)"
    while segments(body) > MAX_SEGMENTS and len(lines) > 3:
        if lines[1] == marker:
            lines.pop(2)
        else:
            lines[1] = marker
        body = ascii_safe("\n".join(lines))
    return body


@dataclass
class SendResult:
    status: str  # dry_run | sent | failed
    sid: str | None = None
    error: str | None = None


class SmsSender:
    """Twilio Messaging over REST. Dry-run unless TWILIO_LIVE=1 and creds exist."""

    def __init__(self, account_sid: str | None = None, auth_token: str | None = None,
                 from_number: str | None = None, live: bool | None = None):
        self.account_sid = account_sid or os.environ.get("TWILIO_ACCOUNT_SID", "")
        self.auth_token = auth_token or os.environ.get("TWILIO_AUTH_TOKEN", "")
        self.from_number = from_number or os.environ.get("TWILIO_FROM_NUMBER", "")
        flag = os.environ.get("TWILIO_LIVE", "0") == "1" if live is None else live
        self.live = bool(flag and self.account_sid and self.auth_token and self.from_number)

    async def send(self, to: str, body: str) -> SendResult:
        if not self.live:
            log.info("dry-run sms to %s (%d chars)", to[-4:], len(body))
            return SendResult("dry_run")
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Messages.json"
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.post(url, data={"To": to, "From": self.from_number, "Body": body},
                                      auth=(self.account_sid, self.auth_token))
            if r.status_code >= 400:
                return SendResult("failed", error=f"http {r.status_code}")
            return SendResult("sent", sid=r.json().get("sid"))
        except httpx.HTTPError as exc:
            return SendResult("failed", error=type(exc).__name__)
