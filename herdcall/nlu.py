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
from .rules import narrow, product_slot

INTENTS = (
    "log_calving", "log_treatment", "provide", "correct", "undo", "query_status",
    "list_withdrawals", "list_due", "handoff", "goodbye", "confirm", "deny", "repeat", "unknown",
    "snooze", "keypad", "help", "query_product", "skip",
)
# "one" is a number only when it is clearly a cow number: "the brown one", "that one", "one of them" are not
ONE_NOT_A_NUMBER = re.compile(
    r"\b(?:the|that|this|a|an|which|other|another|same|each|every|no|any|some|old|young|big|small|little|"
    r"wee|brown|black|red|white|grey|gray|blue|roan|dun|lame|sick|quiet|cross|bould|dry|first|last|new|"
    r"right|wrong|good|bad|heavy|light|her|his|my|our|your)\s+one\b|\bone\s+(?:of|or two|more|day|time|thing)\b",
    re.I)
KEYPAD_RE = re.compile(r"\b(?:press(?:ed|ing)?|push(?:ed)?|hit|key(?:ed)?)\s+(one|two|1|2|star|hash|pound)\b", re.I)
SNOOZE_RE = r"\b(snooze|later|in an hour|ring (me )?back|call (me )?back|not now|busy)\b"
HELP_RE = (r"\b(who are you|what are you|what is this|what('s| is) this|what can you do|what do you do|help|"
           r"how does (this|it) work|is this a (person|robot|machine))\b")
TREAT_VERBS = r"\b(gave|give|given|giving|got|injected|jabbed|dosed|treated|tubed|sprayed|poured|put)\b"
UNKNOWN_PRODUCT_RE = re.compile(
    r"\b(?:some|a shot of|a jab of|a dose of|a bottle of|a tube of|tubes? of|a drop of|with|of)\s+"
    r"([a-z][a-z-]{2,20}(?:\s+[a-z][a-z-]{1,12})?)", re.I)
NOT_PRODUCT_WORDS = {
    "her", "him", "it", "them", "the", "a", "an", "this", "that", "milk", "water", "meal", "nuts", "silage",
    "hay", "calf", "cow", "cows", "heifer", "bull", "morning", "evening", "night", "today", "yesterday",
    "mils", "ml", "mil", "stuff", "thing", "medicine", "antibiotic", "injection", "jab", "shot", "spray",
    "tube", "dose", "bottle", "minerals", "my", "our", "his", "for", "and", "in", "on", "at",
}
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
# a counted dose: "a tube of Cobactan", "two tubes", "one bolus" (never read as a cow number)
COUNT_RE = re.compile(r"(?<![-\w])(?:(\d{1,2})\s+|(a|an|one|two|three|four|five|six)\s+(?:[a-z]+\s+){0,2}?)"
                      r"(tubes?|bolus(?:es)?|sprays?)\b", re.I)
COUNT_WORDS = {"a": 1, "an": 1}
SKIP_RE = (r"\b(skip( it| that)?|don'?t know|do not know|dunno|not sure|no idea|can'?t remember|"
           r"leave it( blank)?|fill it in later|later)\b")
SELF_WORDS = {"me", "i", "myself", "meself", "mise", "self", "the farmer", "farmer", "owner", "the owner",
              "me myself", "i did", "i did it", "i gave it", "it was me", "myself personally", "yours truly"}
PRODUCT_Q_RE = re.compile(
    r"\b(?:how long(?: is| for| on| does)?|what'?s the withdrawal (?:on|for)|withdrawal (?:on|for)|"
    r"how many days (?:is|for|on))\s+(?:the\s+)?([a-z][a-z-]{2,20}(?:\s+[a-z][a-z-]{1,12})?)", re.I)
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
    product_options: tuple[str, ...] = ()  # HerdCall just asked "injection or spray?"
    unknown_product: str = ""  # HerdCall just said it doesn't know this product
    mode: str = "log"  # log | brief (the 7am call)


def is_closed_question(ctx: Context) -> bool:
    """HerdCall just asked a closed question: confirm the read-back (yes / no / a correction), pick a form
    ("injection or spray?"), or "save it as other?". These answers decide what is written to the register,
    so they are parsed by the deterministic rules only, never by a language model ("save it" once came back
    from a model as a plain yes)."""
    return ctx.pending[:1] == ["confirm"] or ("product" in ctx.pending and bool(ctx.product_options
                                                                                or ctx.unknown_product))


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u2014", " - ").replace("\u2013", " - ")).strip()


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.I) is not None


def numbers_in(text: str) -> list[NumberMatch]:
    """Numbers, minus the 'one' in 'the brown one' / 'that one' and the digit in 'press 1'."""
    nums = find_numbers(text)
    blocked: list[tuple[int, int]] = [m.span() for m in ONE_NOT_A_NUMBER.finditer(text)]
    blocked += [m.span() for m in KEYPAD_RE.finditer(text)]
    return [n for n in nums if not any(a <= n.start < b for a, b in blocked)]


def spoken_count(text: str) -> tuple[float, str, tuple[int, int]] | None:
    """'a tube of Cobactan' -> (1, 'tube', span); 'two boluses' -> (2, 'bolus', span)."""
    m = COUNT_RE.search(text)
    if not m:
        return None
    word = (m.group(1) or m.group(2)).lower()
    n: float | None = COUNT_WORDS.get(word)
    if n is None:
        nums = find_numbers(word)
        if not nums:
            return None
        n = nums[0].value
    unit = m.group(3).lower()
    unit = "tube" if unit.startswith("tube") else "bolus" if unit.startswith("bolus") else "spray"
    return float(n), unit, m.span()


def spoken_unit(text: str) -> str | None:
    """The unit the caller used, if any: 'ml' ('twenty mils'), 'tube', 'bolus', 'spray'."""
    if re.search(r"\d" + UNIT_RE + r"|\b\w+" + UNIT_RE, text, re.I):
        return "ml"
    c = spoken_count(text)
    return c[1] if c else None


def is_self(name: str) -> bool:
    """'me', 'I', 'myself', 'meself': the caller did it (never written to the register as 'me')."""
    return re.sub(r"[^a-z' ]", "", str(name).lower()).strip() in SELF_WORDS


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
    sup = re.search(r"\b(?:bought (?:it |them |that )?(?:from|in|at)|got (?:it|them) (?:from|in|at)|supplied by|"
                    r"supplier (?:is|was))\s+(?:the\s+)?([a-z][a-z0-9&' -]{2,40}?)(?=[.,;]|$|\s+(?:and|for|on|yesterday|today)\b)", t)
    if sup:
        out["supplier"] = " ".join(w.capitalize() for w in sup.group(1).split())[:80]
    if re.search(r"(^|[.!,]\s*)(me|myself)\b|\bi did\b|\bi gave (it|her|him)\b|\bmyself\b|^me\b|"
                 r"\b(by|was) (me|myself|meself)\b", t):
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

        key = KEYPAD_RE.search(t)
        if key:
            d = {"one": "1", "two": "2", "star": "*", "hash": "#", "pound": "#"}.get(key.group(1).lower(),
                                                                                 key.group(1))
            return [Intent("keypad", {"digit": d})]
        if _has(r"\b(say (that|it) again|repeat( that| it)?|what did you say|come again|pardon|"
                r"(tell|read) (me|it|that) again|once more)\b", t) or re.fullmatch(r"\s*(again|what)\W*", t):
            return [Intent("repeat")]
        if ctx.mode == "brief" and _has(SNOOZE_RE, t):
            return [Intent("snooze")]
        if _has(r"\bsnooze\b", t):
            return [Intent("snooze")]
        if "confirm" in ctx.pending and _has(YES_RE, t) and not _has(r"\b(no|not|actually|wait|but)\b", t) \
                and not numbers_in(t) and product_slot(t) is None and len(t.split()) <= 8:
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

        # answering "injection or spray?" / "save it as other?"
        if ctx.product_options and "product" in ctx.pending:
            picked = narrow(ctx.product_options, text)
            if len(picked) == 1:
                return [Intent("provide", {"product": picked[0]})]
            if product_slot(text) is None and not numbers_in(text) and not _has(r"\bvet\b", t):
                return [Intent("unknown")]  # the dialogue asks "injection or spray?" again
        if ctx.unknown_product and "product" in ctx.pending and _has(r"\b(vet|doctor)\b", t):
            return [Intent("handoff", {"to": "vet"})]
        if ctx.unknown_product and "product" in ctx.pending and \
                _has(r"\b(other|save it|record it|log it|keep it|write it|yes|yeah|go on|ok(ay)?|grand|do)\b", t) \
                and not _has(r"\bvet\b", t):
            return [Intent("provide", {"product": "other:" + ctx.unknown_product})]
        if is_closed_question(ctx) and "product" in ctx.pending and _has(NO_RE, t) and product_slot(text) is None:
            return [Intent("deny")]

        if ctx.pending and ctx.pending[0] not in ("confirm", "dam", "animal") and _has(SKIP_RE, t) \
                and not numbers_in(text) and product_slot(text) is None:
            return [Intent("skip")]

        count = spoken_count(text)
        nums = numbers_in(text)
        if count:  # "a tube", "two tubes": the number is the dose, not a cow
            nums = [n for n in nums if not (count[2][0] <= n.start < count[2][1])]
        typed = _apply_self_corrections(text, nums)
        prod = product_slot(text)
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
        unit = "ml" if quantity is not None else None
        if quantity is None and count:
            quantity, unit = count[0], count[1]
        course = _course_days(t)
        cue_start = _has(r"^\s*(no|sorry|actually|wait|it was|not|i mean)\b", t)
        if "quantity_ml" in ctx.pending[:1] and cue_start and "quantity" not in typed and not count \
                and "animal" in typed and typed["animal"].as_int in ctx.herd_numbers:
            # "How many mils?" -> "no it was fifty": a correction of the cow number, not a dose
            return [Intent("correct", {"animal": typed["animal"].as_int})]

        # ---- queries
        asks = _has(r"\b(when|can|is|are|will|what about|how long|how many days)\b", t) or t.rstrip().endswith("?")
        if animal is not None and prod is None and quantity is None and (
                _has(r"\b(clear to (sell|go|kill|slaughter|factory|mart)|clear for|ok to sell|okay to sell|can (she|he|it|\d+) go|still on withdrawal|is .* on withdrawal|withdrawal (on|for)|on withdrawal)\b", t)
                or (asks and _has(r"\b(sell|clear|withdrawal|tank|milk (go|back|in)|milk|slaughter|factory|kill|mart|ship)\b", t)
                    and not _has(r"\b(calved|calving|gave|given|injected|jabbed)\b", t))):
            return [Intent("query_status", {"animal": animal})]
        if animal is None and quantity is None and not _has(r"\b(gave|given|injected|jabbed|got|put|tubed)\b", t):
            pq = PRODUCT_Q_RE.search(t)
            if prod and (pq or _has(r"\b(withdrawal|how long|how many days)\b", t)):
                return [Intent("query_product", {"product": prod})]
            if pq and not prod:
                name = " ".join(w for w in pq.group(1).split() if w not in NOT_PRODUCT_WORDS)
                if name and name not in ("it", "that", "her", "the withdrawal"):
                    return [Intent("query_product", {"product": "?" + name.title()})]
        if _has(r"\b(what'?s|what is|who'?s|anything|which (cows?|animals?) (are|is))\b.*\bwithdrawal\b", t):
            return [Intent("list_withdrawals")]
        if _has(r"\b(what'?s due|what is due|jobs|what'?s on|due this week|due today|to do)\b", t):
            days = 7 if "week" in t else 1 if "today" in t else 7
            return [Intent("list_due", {"days": days})]

        intents: list[Intent] = []
        is_calving = _has(r"\b(calved|calving|had (a|her|the) calf|dropped (a|her) calf|gave birth)\b", t)
        unknown = None
        if prod is None and _has(TREAT_VERBS, t):
            unknown = _unknown_product_words(t)
            if unknown:
                prod = "?" + unknown
        is_treat = prod is not None or _has(r"\b(gave (her|him|it)|injected|jabbed|dosed|treated|tubed|poured|shot of)\b", t) \
            or (quantity is not None and _has(r"\b(got|gave|given|give|had)\b", t))
        correction_cue = _has(r"^\s*(no|sorry|actually|it was|not)\b|\bnot an? \w+|\bit was an?\b", t)

        if is_calving:
            intents.append(Intent("log_calving", _drop_none({
                "dam": animal, "calf_sex": sex, "sire_breed": breed, "calving_ease": ease,
            })))
        if is_treat and (prod is not None or quantity is not None):
            tr_animal = animal if not is_calving else "her"
            intents.append(Intent("log_treatment", _drop_none({
                "animal": tr_animal, "product": prod if prod else _guess_product_words(t),
                "quantity_ml": quantity, "unit": unit, "course_days": course, **people,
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
            if prod:
                fields["product"] = prod
            if quantity is not None:
                fields["quantity_ml"] = quantity
                fields["unit"] = unit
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
            provided["unit"] = unit
        elif "quantity_ml" in ctx.pending and "animal" in typed:
            provided.pop("animal", None)
            provided["quantity_ml"] = typed["animal"].value
        if prod:
            provided["product"] = prod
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
        if _has(HELP_RE, t):
            return [Intent("help")]
        if ctx.mode == "brief" and _has(r"\b(ok(ay)?|right|grand|thanks|thank you|sound|will do)\b", t):
            return [Intent("goodbye")]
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


GENERIC_PRODUCT_WORDS = NOT_PRODUCT_WORDS | {
    "injectable", "injections", "jabs", "shots", "sprays", "tubes", "bolus", "boluses", "pour-on", "pour", "drench",
    "tablet", "tablets", "dry", "long-acting", "drug", "drugs", "remedy", "antibiotics", "stuff", "some", "one",
}


def is_generic_product(text: str) -> bool:
    """'Injection', 'the spray', 'a jab', 'antibiotic': a form or a kind, never a product name to log."""
    words = re.findall(r"[a-z][a-z-]*", text.lower())
    return all(w in GENERIC_PRODUCT_WORDS for w in words)


def _unknown_product_words(t: str) -> str | None:
    """'gave 47 some Zactran' -> 'Zactran' (a product name HerdCall doesn't know)."""
    for m in UNKNOWN_PRODUCT_RE.finditer(t):
        words = []
        for w in m.group(1).split():
            if w in NOT_PRODUCT_WORDS or find_numbers(w) or w in ("mils", "ml"):
                break
            words.append(w)
        if words:
            return " ".join(w.capitalize() for w in words)
    return None


def _guess_product_words(t: str) -> str:
    m = re.search(r"\b(?:of|gave (?:her|him|it)|shot of|dose of)\s+([a-z][a-z ]{2,30})", t)
    return ("?" + m.group(1).strip()) if m else "?"


def _drop_none(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}
