"""Make text safe for text-to-speech.

Conversation Relay speaks exactly what we send. Abbreviations and digits are
read unpredictably ("Dr." can come out as "drive"), so every reply passes
through ``for_tts`` before it is sent: titles are spelled out, units are
words, and any stray digits are spoken as numbers.
"""

from __future__ import annotations

import re

from .numbers import say_number

_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bDr\.?\s+", re.I), "Doctor "),
    (re.compile(r"(\d)\s*(?:ml|mls)\b", re.I), r"\1 mils"),
    (re.compile(r"\bml\b", re.I), "mils"),
    (re.compile(r"\s*&\s*"), " and "),
    (re.compile(r"\bAIM\b"), "aim"),
    (re.compile(r"\bSMS\b"), "text"),
]
_DIGITS = re.compile(r"(?<![\w.])(\d{1,3})(?!\.\d|[\w:,]\d|\w)")
_WORDS_PER_SECOND = 2.6  # typical conversational TTS rate


def for_tts(text: str) -> str:
    out = text
    for pat, repl in _RULES:
        out = pat.sub(repl, out)
    out = _DIGITS.sub(lambda m: say_number(int(m.group(1))), out)
    return re.sub(r"\s{2,}", " ", out).strip()


def speech_seconds(text: str) -> float:
    """Rough time the caller needs to hear ``text`` (used by the silence timer)."""
    words = len(text.split())
    return words / _WORDS_PER_SECOND
