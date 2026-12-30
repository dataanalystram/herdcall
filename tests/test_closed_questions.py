"""Closed questions (confirm, which form, save as other) are answered by deterministic rules only.

QA on the live site (30 Dec): with the model live, "save it" after "I don't have Zactran on my label
list" was labelled a plain yes by the model, so nothing was saved and the caller got "Go on.".
"""
import json

import httpx
import pytest

from herdcall.dialogue import Dialogue, ensure_call
from herdcall.llm import HybridBrain, LLMBrain
from herdcall.nlu import Context, is_closed_question

from .conftest import NOW


class Spy:
    """A model that labels everything 'confirm' and records whether it was asked."""

    def __init__(self, name="confirm"):
        self.calls = 0
        self.name_ = name

    def handler(self, req):
        self.calls += 1
        if self.name_ is None:  # no tool call: HybridBrain falls back to rules for open turns
            return httpx.Response(200, json={"choices": [{"message": {"content": ""}}]})
        return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [
            {"type": "function", "function": {"name": self.name_, "arguments": json.dumps({})}}]}}]})


def spy_brain(spy):
    client = httpx.AsyncClient(transport=httpx.MockTransport(spy.handler))
    return HybridBrain([LLMBrain("https://llm.invalid/v1", "k", "m", "groq", timeout_s=0.5, client=client)])


@pytest.mark.parametrize("ctx,closed", [
    (Context(pending=["confirm"]), True),
    (Context(pending=["product"], product_options=("engemycin_dd", "engemycin_spray")), True),
    (Context(pending=["product"], unknown_product="Zactran"), True),
    (Context(pending=["product"]), False),
    (Context(pending=["quantity_ml"]), False),
    (Context(), False),
])
def test_is_closed_question(ctx, closed):
    assert is_closed_question(ctx) is closed


@pytest.fixture
def d_spy(Session, bus):
    spy = Spy()
    call_id = ensure_call(Session, "CAspy", 1, "+353000000000", "inbound", "simulator")
    return Dialogue(Session, 1, call_id, spy_brain(spy), bus=bus, now=lambda: NOW), spy


async def test_save_it_after_unknown_product_is_rules_not_model(d_spy, Session):
    d, spy = d_spy
    spy.name_ = None  # opening turn: open question, model asked (labels nothing), rules answer
    await d.handle("Gave 47 some Zactran")
    assert "won't guess" in d.last_reply or "label list" in d.last_reply
    before = spy.calls
    spy.name_ = "confirm"
    r = await d.handle("save it")
    assert spy.calls == before, "closed question must not reach the model"
    assert d.brain.last_used == "rules:closed"
    assert "How many mils" in r.text


async def test_no_after_unknown_product_reasks(d_spy):
    d, spy = d_spy
    spy.name_ = None
    await d.handle("Gave 47 some Zactran")
    r = await d.handle("no")
    assert "won't save it as other" in r.text and "Go on" not in r.text


async def test_which_form_answer_never_reaches_model(d_spy):
    d, spy = d_spy
    spy.name_ = None
    r = await d.handle("47 got ten mils of engemycin")
    assert "injection" in r.text.lower() and "spray" in r.text.lower()
    before = spy.calls
    spy.name_ = "confirm"
    r = await d.handle("the injection")
    assert spy.calls == before
    assert "Engemycin" in r.text


async def test_yes_confirm_never_reaches_model(d_spy, Session):
    d, spy = d_spy
    spy.name_ = None
    r = await d.handle("fifty-two got thirty mils of pen and strep")
    assert "Say yes" in r.text
    before = spy.calls
    spy.name_ = "deny"  # a model that would say no
    r = await d.handle("yes")
    assert spy.calls == before and r.text.startswith("Saved")


# ---------------------------------------------------------------- QA: "Go on." came back after the guide
async def test_go_on_never_returns_after_guided_question(dialogue):
    texts = [(await dialogue.handle(u)).text for u in
             ["Forty-seven", "yes", "forty-seven", "hmm", "forty-seven", "right"]]
    guided_at = next(i for i, t in enumerate(texts) if "What happened with" in t)
    for t in texts[guided_at:]:
        assert not t.endswith("Go on."), texts
    assert any("What did she get" in t for t in texts[guided_at + 1:]), texts


# ---------------------------------------------------------------- QA: "on withdrawal from Pen"
async def test_status_answer_uses_full_spoken_product_name(dialogue):
    await dialogue.handle("fifty-two got thirty mils of pen and strep")
    await dialogue.handle("yes")
    r = await dialogue.handle("is fifty-two clear to sell")
    assert "from Pen and Strep." in r.text, r.text
    assert "from Pen." not in r.text
