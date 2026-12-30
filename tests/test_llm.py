"""LLM provider failure, timeouts and output normalisation (no network)."""
import asyncio
import json

import httpx
import pytest

from herdcall.llm import HybridBrain, LLMBrain, build_brain, normalise_slots
from herdcall.nlu import Context, RuleBrain

CTX = Context(herd_numbers=frozenset({52, 53}), owner_name="Ram", vet_name="Dr. Hayes")


def brain_with(handler, timeout_s=0.5, label="groq"):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return LLMBrain("https://llm.invalid/v1", "k", "m", label, timeout_s=timeout_s, client=client)


def tool_response(name, args):
    return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [
        {"type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}}]})


async def test_llm_tool_call_parsed_and_normalised():
    b = brain_with(lambda req: tool_response("log_treatment", {"animal": "fifty-two", "product": "pen and strep",
                                                               "quantity_ml": "30", "vet": "Walsh"}))
    out = await b.interpret("x", CTX)
    assert out[0].name == "log_treatment"
    assert out[0].slots == {"animal": 52, "product": "pen_strep", "quantity_ml": 30.0, "vet": "Dr. Walsh"}


async def test_llm_request_never_contains_withdrawal_numbers():
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return tool_response("confirm", {})
    await brain_with(handler).interpret("yes", CTX)
    body = json.dumps(seen["body"])
    assert "meat_days" not in body and "milk_hours" not in body and "withdrawal period" not in body.lower()


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_hybrid_falls_back_to_rules_on_http_error(status):
    h = HybridBrain([brain_with(lambda req: httpx.Response(status))])
    out = await h.interpret("fifty-two got thirty mils of pen and strep", CTX)
    assert h.last_used == "rules" and out[0].name == "log_treatment"


async def test_hybrid_falls_back_on_timeout():
    async def slow(req):
        await asyncio.sleep(2)
        return tool_response("confirm", {})
    h = HybridBrain([brain_with(slow, timeout_s=0.1)])
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    out = await h.interpret("yes", Context(pending=["confirm"], herd_numbers=frozenset({52})))
    assert loop.time() - t0 < 1.0  # latency budget: timeout + 0.5 s guard
    assert h.last_used == "rules" and out[0].name == "confirm"


async def test_hybrid_second_provider_used_when_first_fails():
    first = brain_with(lambda req: httpx.Response(500), label="groq")
    second = brain_with(lambda req: tool_response("list_withdrawals", {}), label="gemini")
    h = HybridBrain([first, second])
    out = await h.interpret("what's on withdrawal", CTX)
    assert h.last_used == "gemini" and out[0].name == "list_withdrawals"


async def test_bad_json_from_model_falls_back():
    h = HybridBrain([brain_with(lambda req: httpx.Response(200, text="not json"))])
    out = await h.interpret("bye", CTX)
    assert h.last_used == "rules" and out[0].name == "goodbye"


async def test_model_inventing_tool_is_ignored():
    h = HybridBrain([brain_with(lambda req: tool_response("delete_herd", {}))])
    out = await h.interpret("bye", CTX)
    assert h.last_used == "rules" and out[0].name == "goodbye"


def test_normalise_slots_rejects_junk():
    assert normalise_slots({"animal": "the brown one", "quantity_ml": "lots", "calf_sex": "X",
                            "course_days": 99, "days": "x"}) == {}
    assert normalise_slots({"product": "magic potion"})["product"].startswith("?")


def test_build_brain_without_keys_is_rules(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert isinstance(build_brain("hybrid"), RuleBrain)


# ---- round 2: safety cross-check, rate-limit cooldown, tool calls visible in the protocol log
async def test_cross_check_disagreement_asks():
    # model says Pen & Strep, farmer's words say Pro Penstrep: ask, never trust either silently
    h = HybridBrain([brain_with(lambda req: tool_response("log_treatment", {"animal": "52", "product": "pen and strep",
                                                                            "quantity_ml": 10}))])
    out = await h.interpret("fifty-two got ten mils of pro pen strep", CTX)
    assert out[0].slots["product"].startswith("#") and "pro_penstrep" in out[0].slots["product"]


async def test_model_engemycin_resolved_against_words():
    h = HybridBrain([brain_with(lambda req: tool_response("log_treatment", {"product": "Engemycin"}))])
    out = await h.interpret("gave the brown one a shot of engemycin", CTX)
    assert out[0].slots["product"] == "engemycin_dd" and "animal" not in out[0].slots


async def test_rate_limited_provider_rests():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(429)
    h = HybridBrain([brain_with(handler)], cooldown_s=60)
    await h.interpret("yes", CTX)
    await h.interpret("yes", CTX)
    assert calls["n"] == 1 and h.last_used == "rules"


async def test_tool_calls_published(Session, bus):
    from herdcall.dialogue import Dialogue, ensure_call
    from tests.conftest import NOW
    q = bus.subscribe()
    h = HybridBrain([brain_with(lambda req: tool_response("query_status", {"animal": "44"}))])
    d = Dialogue(Session, 1, ensure_call(Session, "CAx", 1, "+353000000000", "inbound", "simulator"), h,
                 bus=bus, now=lambda: NOW)
    r = await d.handle("when can I sell 44's milk")
    assert "Forty-four" in r.text
    msgs = []
    while not q.empty():
        msgs.append(q.get_nowait())
    tools = [m for m in msgs if m.get("kind") == "tool" or m.get("type") == "tool"]
    names = [json.dumps(m) for m in tools]
    assert any("llm_tool_calls" in n and "query_status" in n for n in names), names
