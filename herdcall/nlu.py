"""Understanding what the farmer said.

Two brains produce the same structured output (a list of ``Intent``):

* ``RuleBrain``: deterministic regex/keyword parser. Zero cost, zero latency,
  used in tests, in the public in-browser simulator, and as the fallback.
* ``LLMBrain`` (``llm.py``): a tool-calling model on Groq (primary) or Gemini
  (fallback) that maps messy speech to the same tools.

Either way the *dialogue manager* validates every slot and computes every
date itself; the brain only labels what was said.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .numbers import NumberMatch, find_numbers
from .rules import find_medicine

INTENTS = (
    "log_calving", "log_treatment", "provide", "correct", "undo", "query_status",
    "list_withdrawals", "list_due", "handoff", "goodbye", "confirm", "deny", "repeat", "unknown",
)
YES_RE = (r"^\s*(yes|yeah|yea|yep|yup|aye|correct|right|grand|sound|perfect|go on|save( it)?|ok(ay)?|"
          r"that's right|thats right|that's correct|that is right|spot on|it is|confirm(ed)?)\b")
NO_RE = r"^\s*(no|nope|nah|wrong|not right|change( it)?|that's wrong)\b"
COURSE_RE = re.compile(r"\b(?:for|over)\s+(\w+(?:[ -]\w+)?)\s+days?\b|\b(\w+)\s+days?\s+(?:running|in a row)\b", re.I)

BREEDS = {
    "aberdeen angus": "Angus", "angus": "Angus", "aa": "Angus", "hereford": "Hereford",
    "charolais": "Charolais", "charolaise": "Charolais", "sharolay": "Charolais",
    "limousin": "Limousin", "limo": "Limousin", "simmental": "Simmental",
    "belgian blue": "Belgian Blue", "blue": "Belgian Blue", "friesian": "Friesian",
    "holstein": "Holstein", "jersey": "Jersey", "shorthorn": "Shorthorn",
    "salers": "Salers", "saler": "Salers", "parthenaise": "Parthenaise", "aubrac": "Aubrac",
    "kerry": "Kerry", "montbeliarde": "Montbeliarde", "norwegian red": "Norwegian Red",
}
SEX_WORDS = {
    "bull calf": "M", "bull": "M", "male": "M", "bullock": "M", "a boy": "M",
    "heifer calf": "F", "heifer": "F", "female": "F", "a girl": "F",
}
EASE_WORDS = [
    (r"\b(caesarean|c section|section|cesarean)\b", "caesarean"),
    (r"\b(hard calving|tough calving|difficult|jack|calving jack|big pull|hard pull)\b", "difficult"),
    (r"\b(bit of a pull|pulled|assisted|helped|gave her a hand|small pull|a pull)\b", "assisted"),
    (r"\b(on her own|no bother|unassisted|no help|easy|herself)\b", "unassisted"),
]
UNIT_RE = r"\s*(?:ml|mls|mils|mil|millilit(?:er|re)s?|cc|cc's|ccs)\b"
CUE_RE = re.compile(r"\b(?:no|sorry|actually|i mean|correction|wait)\b[,.!\s-]*", re.I)
PRONOUNS_F = re.compile(r"\b(her|she|the cow|that cow|same cow|the same one)\b", re.I)
PRONOUNS_CALF = re.compile(r"\b(the calf|him|the bull calf|the heifer calf)\b", re.I)


@dataclass
class Intent:
    name: str
    slots: dict[str, Any] = field(default_factory=dict)


@dataclass
class Context:
    """What the dialogue manager tells the brain about the conversation so far."""

    pending: list[str] = field(default_factory=list)  # slots we just asked for
    draft_kind: str | None = None
    last_kind: str | None = None  # kind of the last saved/drafted record
    focus_animal: int | None = None  # management number "her" refers to
    herd_numbers: frozenset[int] = frozenset()
    owner_name: str = "you"
    vet_name: str = ""


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u2014", " - ").replace("\u2013", " - ")).strip()


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.I) is not None


def _quantities(text: str, nums: list[NumberMatch]) -> list[NumberMatch]:
    return [n for n in nums if re.match(UNIT_RE, text[n.end:], re.I)]


def _apply_self_corrections(text: str, nums: list[NumberMatch]) -> dict[str, NumberMatch]:
    """Resolve 'twenty mils ... no, thirty' -> quantity 30, '52 no 53' -> animal 53."""
    typed: list[tuple[str, NumberMatch]] = []
    for n in nums:
        after = text[n.end:]
        before = text[:n.start]
        if re.match(UNIT_RE, after, re.I):
            typed.append(("quantity", n))
            continue
        if re.match(r"\s*(?:days?|hours?|weeks?|kilos?|kg)\b", after, re.I):
            continue
        cue = CUE_RE.search(before[-14:]) if before else None
        if cue and typed:
            prev_type = typed[-1][0]
            typed.append((prev_type, n))
            continue
        typed.append(("animal", n))
    out: dict[str, NumberMatch] = {}
    for kind, n in typed:
        out[kind] = n  # last one wins = the corrected value
    return out


def extract_people(text: str, ctx: Context) -> dict[str, str]:
    t = text.lower()
    out: dict[str, str] = {}
    vet = re.search(r"\bvet(?:'s| is| was|:| -)?\s+(?:dr\.?\s*|doctor\s+)?([a-z][a-z'-]+)", t)
    doc = re.search(r"\b(?:dr\.?|doctor)\s*([a-z][a-z'-]+)", t)
    if re.search(r"\b(usual vet|our vet|the vet|my vet|same vet)\b", t) and ctx.vet_name and not (vet or doc):
        out["vet"] = ctx.vet_name
    name = (doc or vet).group(1) if (doc or vet) else None
    if name and name not in {"the", "a", "is", "was", "our", "my", "usual"}:
        out["vet"] = f"Dr. {name.capitalize()}"
    if re.search(r"(^|[.!,]\s*)(me|myself)\b|\bi did\b|\bi gave (it|her|him)\b|\bmyself\b|^me\b", t):
        out["administered_by"] = ctx.owner_name
    else:
        m = re.search(r"\b(?:my )?(son|daughter|brother|wife|husband|father|dad|lad)\s+([a-z]+)?", t)
        if m:
            out["administered_by"] = " ".join(w.capitalize() for w in m.groups() if w)
    return out


class RuleBrain:
    name = "rules"

    async def interpret(self, utterance: str, ctx: Context) -> list[Intent]:
        return self.parse(utterance, ctx)

    def parse(self, utterance: str, ctx: Context) -> list[Intent]:  # noqa: C901 - one decision table
        text = _clean(utterance)
        t = text.lower()
        if not t:
            return [Intent("unknown")]

        if _has(r"\b(say (that|it) again|repeat( that)?|what did you say|come again|pardon)\b", t):
            return [Intent("repeat")]
        if "confirm" in ctx.pending and _has(YES_RE, t) and not _has(r"\b(no|not|actually|wait|but)\b", t) \
                and not find_numbers(t) and find_medicine(t) is None and len(t.split()) <= 8:
            out = [Intent("confirm")]
            if _has(r"\b(bye|goodbye|that's all|thats all|that's it|that is all|all done)\b", t):
                out.append(Intent("goodbye"))
            return out
        if _has(r"\b(scratch that|undo|delete (that|the last)|cancel (that|the last)|forget that|strike that)\b", t):
            return [Intent("undo")]
        if _has(r"\b(put me (on|through) to|talk to|speak to|get me|connect me|ring) (the |my |our )?vet\b", t) \
                or _has(r"\b(human|real person|a person)\b", t):
            return [Intent("handoff", {"to": "vet" if "vet" in t else "advisor"})]
        if _has(r"\b(bye|goodbye|that's all|thats all|that's it|that is all|nothing else|no that's grand|all done)\b", t):
            return [Intent("goodbye")]

        nums = find_numbers(text)
        typed = _apply_self_corrections(text, nums)
        med = find_medicine(text)
        sex = next((v for k, v in SEX_WORDS.items() if re.search(rf"\b{k}\b", t)), None)
        # "heifer, not a bull" -> first sex mentioned is the right one
        if re.search(r"\bnot an? (bull|heifer)\b", t):
            m = re.search(r"\b(bull|heifer)\b", t)
            sex = SEX_WORDS[m.group(1)] if m else sex
        breed = next((v for k, v in sorted(BREEDS.items(), key=lambda kv: -len(kv[0]))
                      if re.search(rf"\b{re.escape(k)}\b", t)), None)
        if breed == "Belgian Blue" and "belgian" not in t and not _has(r"\b(blue (bull|heifer|calf|sire)|a blue)\b", t):
            breed = None
        ease = next((v for p, v in EASE_WORDS if re.search(p, t)), None)
        people = extract_people(text, ctx)

        animal: int | str | None = None
        if "animal" in typed:
            animal = typed["animal"].as_int
        elif PRONOUNS_F.search(t):
            animal = "her"
        quantity = typed["quantity"].value if "quantity" in typed else None
        course = _course_days(t)

        # ---- queries
        if _has(r"\b(clear to (sell|go|kill|slaughter|factory|mart)|clear for|ok to sell|okay to sell|can (she|he|it|\d+) go|still on withdrawal|is .* on withdrawal|withdrawal (on|for))\b", t) and animal is not None:
            return [Intent("query_status", {"animal": animal})]
        if _has(r"\b(what'?s|what is|who'?s|anything|which (cows?|animals?) (are|is))\b.*\bwithdrawal\b", t):
            return [Intent("list_withdrawals")]
        if _has(r"\b(what'?s due|what is due|jobs|what'?s on|due this week|due today|to do)\b", t):
            days = 7 if "week" in t else 1 if "today" in t else 7
            return [Intent("list_due", {"days": days})]

        intents: list[Intent] = []
        is_calving = _has(r"\b(calved|calving|had (a|her|the) calf|dropped (a|her) calf|gave birth)\b", t)
        is_treat = med is not None or _has(r"\b(gave (her|him|it)|injected|jabbed|dosed|treated|tubed|poured|shot of)\b", t) \
            or (quantity is not None and _has(r"\b(got|gave|given|give|had)\b", t))
        correction_cue = _has(r"^\s*(no|sorry|actually|it was|not)\b|\bnot an? \w+|\bit was an?\b", t)

        if is_calving:
            intents.append(Intent("log_calving", _drop_none({
                "dam": animal, "calf_sex": sex, "sire_breed": breed, "calving_ease": ease,
            })))
        if is_treat and (med is not None or quantity is not None):
            tr_animal = animal if not is_calving else "her"
            intents.append(Intent("log_treatment", _drop_none({
                "animal": tr_animal, "product": med.id if med else _guess_product_words(t),
                "quantity_ml": quantity, "course_days": course, **people,
            })))
        if intents:
            return intents

        # ---- corrections to what was just read back
        if correction_cue and ctx.last_kind:
            fields: dict[str, Any] = {}
            if sex:
                fields["calf_sex"] = sex
            if breed:
                fields["sire_breed"] = breed
            if ease:
                fields["calving_ease"] = ease
            if med:
                fields["product"] = med.id
            if quantity is not None:
                fields["quantity_ml"] = quantity
            if course:
                fields["course_days"] = course
            if "animal" in typed:
                n = typed["animal"].as_int
                if ctx.last_kind == "treatment" and n not in ctx.herd_numbers:
                    fields["quantity_ml"] = float(n)
                else:
                    fields["animal"] = n
            fields.update(people)
            if fields:
                return [Intent("correct", fields)]

        # ---- answers to the question we just asked
        provided: dict[str, Any] = {}
        if animal is not None and "quantity_ml" not in ctx.pending[:1]:
            provided["animal"] = animal
        if quantity is not None:
            provided["quantity_ml"] = quantity
        elif "quantity_ml" in ctx.pending and "animal" in typed:
            provided.pop("animal", None)
            provided["quantity_ml"] = typed["animal"].value
        if med:
            provided["product"] = med.id
        if course:
            provided["course_days"] = course
        if sex:
            provided["calf_sex"] = sex
        if breed:
            provided["sire_breed"] = breed
        if ease:
            provided["calving_ease"] = ease
        provided.update(people)
        if ctx.pending and not provided:
            bare = re.sub(r"[^a-z' ]", "", t).strip()
            if "vet" in ctx.pending and bare and len(bare.split()) <= 3:
                provided["vet"] = "Dr. " + bare.split()[-1].capitalize()
            elif "administered_by" in ctx.pending and bare and len(bare.split()) <= 3:
                provided["administered_by"] = " ".join(w.capitalize() for w in bare.split())
            elif "product" in ctx.pending and bare:
                provided["product"] = _guess_product_words(t)
        if provided:
            return [Intent("provide", provided)]
        if _has(YES_RE, t):
            return [Intent("confirm")]
        if _has(NO_RE, t):
            return [Intent("deny")]
        return [Intent("unknown")]


def _course_days(t: str) -> int | None:
    m = COURSE_RE.search(t)
    if not m:
        return None
    nums = find_numbers(m.group(1) or m.group(2) or "")
    if not nums:
        return None
    n = nums[0].as_int
    return n if 1 <= n <= 14 else None


def _guess_product_words(t: str) -> str:
    m = re.search(r"\b(?:of|gave (?:her|him|it)|shot of|dose of)\s+([a-z][a-z ]{2,30})", t)
    return ("?" + m.group(1).strip()) if m else "?"


def _drop_none(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}
