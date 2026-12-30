"""Tool-calling language model brain (free tiers only).

Primary: Groq (OpenAI-compatible API, low time-to-first-token).
Fallback: Google AI Studio Gemini through its OpenAI-compatible endpoint.
Last resort: the deterministic ``RuleBrain``.

The model is only asked to *label* the utterance by calling tools. It never
sees withdrawal periods and never writes what HerdCall says; replies are
templated by the dialogue manager from validated data.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from typing import Any

import httpx

from .nlu import INTENTS, Context, Intent, RuleBrain, is_closed_question, is_generic_product
from .numbers import find_numbers
from .rules import medicines, product_slot

log = logging.getLogger("herdcall.llm")

ANIMAL = {"type": "string", "description": "Cow management number as digits (e.g. '52'), or 'her' if the farmer used a pronoun"}
TOOLS: list[dict[str, Any]] = [
    {"name": "log_calving", "description": "Farmer reports a cow calved.", "parameters": {"type": "object", "properties": {
        "dam": ANIMAL,
        "calf_sex": {"type": "string", "enum": ["M", "F"], "description": "M for bull calf, F for heifer"},
        "sire_breed": {"type": "string", "description": "Breed of the sire, e.g. Angus, Hereford, Limousin"},
        "calving_ease": {"type": "string", "enum": ["unassisted", "assisted", "difficult", "caesarean"]},
    }}},
    {"name": "log_treatment", "description": "Farmer gave an animal a medicine. If they corrected themselves mid-sentence ('twenty, no thirty'), use the corrected value.", "parameters": {"type": "object", "properties": {
        "animal": ANIMAL,
        "product": {"type": "string", "description": "Product name exactly as spoken"},
        "quantity_ml": {"type": "number"},
        "unit": {"type": "string", "enum": ["ml", "tube", "bolus", "spray"], "description": "ml for mils; tube/bolus/spray when the farmer counts them ('a tube' = 1 tube)"},
        "administered_by": {"type": "string", "description": "Name of the person who gave it. OMIT this field if the farmer did it themselves; never 'me' or 'I'"},
        "supplier": {"type": "string", "description": "Where the medicine was bought, ONLY if the farmer says it"},
        "vet": {"type": "string", "description": "Prescribing vet's name"},
        "course_days": {"type": "integer", "description": "Days the course runs if the farmer says e.g. 'for three days'"},
    }}},
    {"name": "provide", "description": "Farmer answers the question HerdCall just asked (fills pending fields).", "parameters": {"type": "object", "properties": {
        "animal": ANIMAL, "product": {"type": "string"}, "quantity_ml": {"type": "number"}, "unit": {"type": "string", "enum": ["ml", "tube", "bolus", "spray"], "description": "ml for mils; tube/bolus/spray when the farmer counts them ('a tube' = 1 tube)"},
        "administered_by": {"type": "string", "description": "Omit if the farmer did it; never 'me'"},
        "vet": {"type": "string"}, "course_days": {"type": "integer"}, "supplier": {"type": "string"},
        "calf_sex": {"type": "string", "enum": ["M", "F"]}, "sire_breed": {"type": "string"},
        "calving_ease": {"type": "string", "enum": ["unassisted", "assisted", "difficult", "caesarean"]},
    }}},
    {"name": "correct", "description": "Farmer corrects something HerdCall just read back ('no, fifty-three', 'it was a heifer not a bull'). Only include the corrected fields.", "parameters": {"type": "object", "properties": {
        "animal": ANIMAL, "product": {"type": "string"}, "quantity_ml": {"type": "number"},
        "unit": {"type": "string", "enum": ["ml", "tube", "bolus", "spray"]},
        "calf_sex": {"type": "string", "enum": ["M", "F"]}, "sire_breed": {"type": "string"},
        "calving_ease": {"type": "string"}, "administered_by": {"type": "string"}, "vet": {"type": "string"},
    }}},
    {"name": "undo", "description": "Scratch/delete the last record.", "parameters": {"type": "object", "properties": {}}},
    {"name": "query_status", "description": "Is an animal clear to sell / on withdrawal?", "parameters": {"type": "object", "properties": {"animal": ANIMAL}, "required": ["animal"]}},
    {"name": "list_withdrawals", "description": "Which animals are on withdrawal now.", "parameters": {"type": "object", "properties": {}}},
    {"name": "list_due", "description": "What jobs/deadlines are due.", "parameters": {"type": "object", "properties": {"days": {"type": "integer"}}}},
    {"name": "handoff", "description": "Farmer wants a human: the vet or an advisor.", "parameters": {"type": "object", "properties": {"to": {"type": "string", "enum": ["vet", "advisor"]}}}},
    {"name": "goodbye", "description": "Farmer is finished.", "parameters": {"type": "object", "properties": {}}},
    {"name": "confirm", "description": "Yes / that's right / save it (answer to a read-back).", "parameters": {"type": "object", "properties": {}}},
    {"name": "repeat", "description": "Caller asks HerdCall to say that again.", "parameters": {"type": "object", "properties": {}}},
    {"name": "deny", "description": "No (without a correction).", "parameters": {"type": "object", "properties": {}}},
    {"name": "snooze", "description": "On the morning call: ring back later / snooze it.", "parameters": {"type": "object", "properties": {}}},
    {"name": "keypad", "description": "Caller SAYS a keypad instruction like 'press one' (never a cow number).", "parameters": {"type": "object", "properties": {"digit": {"type": "string", "enum": ["1", "2", "*", "#"]}}, "required": ["digit"]}},
    {"name": "help", "description": "Caller asks who/what HerdCall is or what it can do.", "parameters": {"type": "object", "properties": {}}},
    {"name": "query_product", "description": "Caller asks how long a product keeps milk or meat out, with no animal named ('how long is Ketofen').", "parameters": {"type": "object", "properties": {"product": {"type": "string"}}, "required": ["product"]}},
    {"name": "skip", "description": "Caller doesn't know or wants to skip the question HerdCall just asked ('skip', 'don't know').", "parameters": {"type": "object", "properties": {}}},
]

SYSTEM = (
    "You label what an Irish farmer says on a phone call to HerdCall, a herd-records line. "
    "Call one or more tools that capture it. Never answer in prose. Spoken numbers like 'fifty-two' "
    "are cow management numbers unless followed by mils/ml (a quantity). 'Mils' means millilitres. "
    "'Bit of a pull' means assisted. Use the corrected value when the farmer corrects themselves. "
    "When pending_questions is ['confirm'], HerdCall just read a record back: 'yes'/'grand'/'go on' is confirm, "
    "'no' alone is deny, and 'no, thirty' is correct with only the changed field. "
    "'The brown one', 'that one' are NOT cow numbers: leave animal out. 'Press one' is the keypad tool, not cow 1. "
    "Questions like 'when can I sell 44's milk' are query_status. Off-topic chat (weather, sport): call no tool. "
    "Pass the product name exactly as spoken including any form word (injection, spray, pour-on, tube). "
    "Tubes, boluses and sprays are counted ('a tube of X' is quantity 1, unit tube), never mils. "
    "If the farmer gave it themselves, leave administered_by out (never 'me' or 'I'). "
    "'No it was fifty' after a cow number is a correction of the cow, not a dose. "
    "If nothing fits, call no tool."
)


def _ctx_message(ctx: Context) -> str:
    return json.dumps({
        "pending_questions": ctx.pending, "current_draft": ctx.draft_kind, "last_record": ctx.last_kind,
        "cow_in_focus": ctx.focus_animal, "known_products": sorted(m.spoken for m in medicines().values()),
    })


class LLMBrain:
    def __init__(self, base_url: str, api_key: str, model: str, label: str, timeout_s: float = 2.5,
                 client: httpx.AsyncClient | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.name = label
        self.timeout_s = timeout_s
        self._client = client
        self.last_raw: list[dict[str, Any]] = []

    async def interpret(self, utterance: str, ctx: Context) -> list[Intent]:
        body = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "system", "content": "Conversation state: " + _ctx_message(ctx)},
                {"role": "user", "content": utterance},
            ],
            "tools": [{"type": "function", "function": t} for t in TOOLS],
            "tool_choice": "auto",
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:  # an empty key lets an egress proxy that holds the key add it
            headers["Authorization"] = f"Bearer {self.api_key}"
        client = self._client or httpx.AsyncClient(timeout=self.timeout_s, trust_env=False)
        try:
            r = await client.post(f"{self.base_url}/chat/completions", json=body, headers=headers,
                                  timeout=self.timeout_s)
            r.raise_for_status()
            data = r.json()
        finally:
            if self._client is None:
                await client.aclose()
        msg = (data.get("choices") or [{}])[0].get("message") or {}
        intents: list[Intent] = []
        self.last_raw = []
        for call in msg.get("tool_calls") or []:
            fn = call.get("function") or {}
            name = fn.get("name")
            if name not in INTENTS:
                continue
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            args = args if isinstance(args, dict) else {}
            self.last_raw.append({"tool": name, "args": {k: v for k, v in args.items() if k != "notes"}})
            intents.append(Intent(name, normalise_slots(args, utterance)))
        return intents or [Intent("unknown")]


def normalise_slots(args: dict[str, Any], utterance: str = "") -> dict[str, Any]:
    """Coerce model output into the same shapes the rule parser produces.

    The product the model names is re-resolved in code against the farmer's own words, so a model that
    says "Engemycin" when the farmer said "a shot" still gets the injection, and a brand in several forms
    with no form word becomes a question ("#id1|id2"), never a guess."""
    out: dict[str, Any] = {}
    for k, v in args.items():
        if v in (None, "", "unknown"):
            continue
        if k in ("animal", "dam"):
            s = str(v).strip().lower()
            if s in ("her", "she", "the cow"):
                out[k] = "her"
            else:
                # only a bare number ("52", "fifty-two", "cow 52"); never "the brown one"
                bare = re.sub(r"^(cow|number|no\.?|animal|heifer)\s+", "", s)
                nums = find_numbers(bare)
                if len(nums) == 1 and nums[0].start == 0 and nums[0].end >= len(bare.rstrip(" .")):
                    out[k] = nums[0].as_int
        elif k == "quantity_ml":
            try:
                out[k] = float(v)
            except (TypeError, ValueError):
                nums = find_numbers(str(v))
                if nums:
                    out[k] = nums[0].value
        elif k == "product":
            slot = product_slot(str(v), utterance)
            if slot:
                out[k] = slot
            elif not is_generic_product(str(v)):  # "Injection" alone is a form word, not a product to log
                out[k] = "?" + str(v)[:40]
        elif k == "unit":
            u = str(v).strip().lower().rstrip("s")
            u = {"mil": "ml", "millilitre": "ml", "milliliter": "ml", "boluse": "bolus"}.get(u, u)
            if u in ("ml", "tube", "bolus", "spray"):
                out[k] = u
        elif k == "calf_sex":
            s = str(v).upper()[:1]
            if s in ("M", "F"):
                out[k] = s
        elif k == "vet":
            name = str(v).strip()
            if not name.lower().startswith(("dr", "doctor")):
                name = "Dr. " + name.split()[-1].capitalize()
            out[k] = name[:60]
        elif k == "course_days":
            try:
                n = int(v)
            except (TypeError, ValueError):
                continue
            if 1 <= n <= 14:
                out[k] = n
        elif k == "days":
            try:
                out[k] = max(1, min(int(v), 31))
            except (TypeError, ValueError):
                pass
        else:
            out[k] = str(v)[:60]
    return out


PRODUCT_INTENTS = ("log_treatment", "provide", "correct")
DETERMINISTIC = ("query_product", "skip")


def cross_check(llm: list[Intent], rules: list[Intent]) -> list[Intent]:
    """Safety net: if the model and the deterministic parser name DIFFERENT known products, HerdCall asks
    which one ('#a|b') instead of trusting either. Withdrawal dates depend on getting this right."""
    rule_prod = next((i.slots.get("product") for i in rules if i.name in PRODUCT_INTENTS
                      and isinstance(i.slots.get("product"), str)), None)
    if not rule_prod or rule_prod.startswith(("?", "#")):
        return llm
    out = []
    for i in llm:
        p = i.slots.get("product")
        if i.name in PRODUCT_INTENTS and isinstance(p, str) and p != rule_prod and not p.startswith("#"):
            opts = [rule_prod] if p.startswith("?") else [p, rule_prod]
            i = Intent(i.name, {**i.slots, "product": opts[0] if len(opts) == 1 else "#" + "|".join(opts)})
        out.append(i)
    return out


class HybridBrain:
    """LLM first (Groq, then Gemini), deterministic rules if both fail or time out.

    A provider that answers 429 (free-tier rate limit) or errors is rested for ``cooldown_s`` so a busy
    minute doesn't add a timeout to every turn; the rules brain answers meanwhile."""

    def __init__(self, brains: list[Any], rules: RuleBrain | None = None, cooldown_s: float = 30.0):
        self.brains = brains
        self.rules = rules or RuleBrain()
        self.name = "hybrid"
        self.last_used = "rules"
        self.last_ms = 0.0
        self.last_raw: list[dict[str, Any]] = []
        self.cooldown_s = cooldown_s
        self.resting: dict[str, float] = {}

    async def interpret(self, utterance: str, ctx: Context) -> list[Intent]:
        rules = self.rules.parse(utterance, ctx)
        self.last_raw = []
        if rules and rules[0].name in DETERMINISTIC or (ctx.mode == "brief" and rules and rules[0].name != "unknown"):
            # label questions, skips and every 7am-call follow-up the rules understand are answered by code
            self.last_ms = 0.0
            self.last_used = "rules:route"
            return rules
        if is_closed_question(ctx):
            # closed questions (confirm / which form / save as other) never go to the model
            self.last_ms = 0.0
            self.last_used = "rules:closed"
            return rules
        for brain in self.brains:
            if self.resting.get(brain.name, 0) > time.monotonic():
                continue
            t0 = time.perf_counter()
            try:
                intents = await asyncio.wait_for(brain.interpret(utterance, ctx), timeout=brain.timeout_s + 0.5)
                self.last_ms = (time.perf_counter() - t0) * 1000
                if intents and intents[0].name != "unknown":
                    self.last_used = brain.name
                    self.last_raw = list(getattr(brain, "last_raw", []))
                    return cross_check(intents, rules)
            except Exception as exc:  # network, rate limit, bad JSON: fall through  # noqa: BLE001
                self.resting[brain.name] = time.monotonic() + self.cooldown_s
                log.warning("brain %s failed: %s", brain.name, type(exc).__name__)
        t0 = time.perf_counter()
        intents = rules
        self.last_ms = (time.perf_counter() - t0) * 1000
        self.last_used = "rules"
        return intents


def build_brain(mode: str | None = None):
    """BRAIN=rules | hybrid (default hybrid when a key is configured)."""
    mode = (mode or os.environ.get("BRAIN") or "hybrid").lower()
    if mode == "rules":
        return RuleBrain()
    brains: list[LLMBrain] = []
    if os.environ.get("GROQ_API_KEY"):
        brains.append(LLMBrain("https://api.groq.com/openai/v1", os.environ["GROQ_API_KEY"],
                               os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b"), "groq"))
    if os.environ.get("GEMINI_API_KEY"):
        brains.append(LLMBrain("https://generativelanguage.googleapis.com/v1beta/openai",
                               os.environ["GEMINI_API_KEY"],
                               os.environ.get("GEMINI_MODEL", "gemini-2.5-flash-lite"), "gemini"))
    if not brains:
        return RuleBrain()
    return HybridBrain(brains)
