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
_NUMTOK = re.compile(r"(?<![\w])\d+(?:[.,:]\d+)*(?![\w])")
_WORDS_PER_SECOND = 2.6  # typical conversational TTS rate


def for_tts(text: str) -> str:
    out = text
    for pat, repl in _RULES:
        out = pat.sub(repl, out)
    out = _NUMTOK.sub(_speak_number, out)
    return re.sub(r"\s{2,}", " ", out).strip()


def _speak_number(m: re.Match[str]) -> str:
    tok = m.group(0)
    if tok.isdigit() and len(tok) <= 3:
        return say_number(int(tok))
    return tok  # times, decimals, long ids: leave for the TTS engine


def speech_seconds(text: str) -> float:
    """Rough time the caller needs to hear ``text`` (used by the silence timer)."""
    words = len(text.split())
    return words / _WORDS_PER_SECOND
