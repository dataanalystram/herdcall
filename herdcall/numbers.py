"""Turn spoken numbers into integers.

Speech-to-text hands us a mix of digits and words: "52", "fifty-two",
"fifty two", "one oh four", "a hundred and four", "thirty mils".  This module
finds every number in an utterance with its character span so the parser can
reason about order ("twenty ... no, thirty").
"""

from __future__ import annotations

import re
from dataclasses import dataclass

UNITS = {
    "zero": 0, "oh": 0, "nought": 0, "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
SCALES = {"hundred": 100, "thousand": 1000}
NUMBER_WORDS = set(UNITS) | set(TENS) | set(SCALES) | {"a", "and"}

_TOKEN = re.compile(r"\d+(?:\.\d+)?|[a-z]+", re.I)


@dataclass(frozen=True)
class NumberMatch:
    value: float
    start: int
    end: int
    text: str

    @property
    def as_int(self) -> int:
        return int(round(self.value))


def _words_to_number(words: list[str]) -> int | None:
    """Convert a run of number words to an int. Returns None if not a number."""
    words = [w for w in words if w != "and"]
    if words and words[0] == "a":
        words = ["one"] + words[1:]
    if not words or any(w not in UNITS and w not in TENS and w not in SCALES for w in words):
        return None
    # digit-by-digit style: "one oh four", "five two" -> 104, 52
    if len(words) >= 2 and all(w in UNITS and UNITS[w] < 10 for w in words):
        return int("".join(str(UNITS[w]) for w in words))
    total, current = 0, 0
    for w in words:
        if w in UNITS:
            current += UNITS[w]
        elif w in TENS:
            current += TENS[w]
        elif w in SCALES:
            current = max(current, 1) * SCALES[w]
            if SCALES[w] >= 1000:
                total += current
                current = 0
    return total + current


def find_numbers(text: str) -> list[NumberMatch]:
    """Every number in ``text`` in order, digits or words."""
    norm = text.lower().replace("-", " ")
    out: list[NumberMatch] = []
    tokens = list(_TOKEN.finditer(norm))
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        word = tok.group(0)
        if word[0].isdigit():
            out.append(NumberMatch(float(word), tok.start(), tok.end(), text[tok.start():tok.end()]))
            i += 1
            continue
        if word in UNITS or word in TENS or (word == "a" and i + 1 < len(tokens) and tokens[i + 1].group(0) in SCALES):
            j = i
            run: list[str] = []
            while j < len(tokens) and tokens[j].group(0) in NUMBER_WORDS:
                w = tokens[j].group(0)
                # "a" only counts directly before a scale word
                if w == "a" and not (j + 1 < len(tokens) and tokens[j + 1].group(0) in SCALES):
                    break
                # don't swallow a trailing "and"
                if w == "and" and not (j + 1 < len(tokens) and tokens[j + 1].group(0) in UNITS | TENS):
                    break
                # "fifty two" ok, but "two fifty" is two numbers in speech; keep simple:
                # a tens word may only follow a scale or start a run
                if w in TENS and run and run[-1] not in SCALES and run[-1] != "and":
                    break
                # a unit after a unit-without-tens starts digit mode, allowed
                run.append(w)
                j += 1
            value = _words_to_number(run)
            if value is not None:
                start, end = tokens[i].start(), tokens[j - 1].end()
                out.append(NumberMatch(float(value), start, end, text[start:end]))
                i = j
                continue
        i += 1
    return out


def first_int(text: str) -> int | None:
    nums = find_numbers(text)
    return nums[0].as_int if nums else None


def say_number(n: int) -> str:
    """Spell an int the way a farmer would hear it (0-999)."""
    if n < 0 or n > 999:
        return str(n)
    rev_units = {v: k for k, v in UNITS.items() if k not in ("oh", "nought")}
    rev_tens = {v: k for k, v in TENS.items() if k != "fourty"}
    if n < 20:
        return rev_units[n]
    if n < 100:
        t, u = divmod(n, 10)
        return rev_tens[t * 10] + (f"-{rev_units[u]}" if u else "")
    h, rest = divmod(n, 100)
    return f"{rev_units[h]} hundred" + (f" and {say_number(rest)}" if rest else "")


def ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"
