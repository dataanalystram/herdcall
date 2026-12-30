"""A bare form word from the model ("Injection") must never replace the product the farmer named.

Found on the deployed site 30 Dec: 'a shot of Engemycin' -> 'Forty-one' -> 'Injection' (to "How many mils?")
logged a product called "Injection" with no withdrawal."""
from herdcall.llm import normalise_slots
from herdcall.nlu import Intent, RuleBrain, is_generic_product


class ScriptedBrain:
    """Rules, except it answers like the LLM did on the live site for one line."""

    def __init__(self):
        self.rules = RuleBrain()

    async def interpret(self, utterance, ctx):
        if utterance.lower().strip(" .") == "injection":
            return [Intent("provide", normalise_slots({"product": "Injection"}, utterance))]
        return self.rules.parse(utterance, ctx)


def test_generic_words():
    for w in ("Injection", "the spray", "a jab", "antibiotic", "Long-acting injection", "tubes"):
        assert is_generic_product(w), w
    for w in ("Engemycin", "Zactran", "Pen and Strep"):
        assert not is_generic_product(w), w


def test_normalise_drops_bare_form_word():
    assert "product" not in normalise_slots({"product": "Injection"}, "Injection")
    assert normalise_slots({"product": "Zactran"}, "some Zactran")["product"] == "?Zactran"


async def test_form_word_does_not_replace_engemycin(dialogue):
    dialogue.brain = ScriptedBrain()
    await dialogue.handle("Gave the brown one a shot of Engemycin")
    await dialogue.handle("Forty-one")
    r = await dialogue.handle("Injection")
    assert "label list" not in r.text
    r = await dialogue.handle("Ten mils")
    assert "Engemycin injection" in r.text and "isn't on my label list" not in r.text


async def test_merge_generic_product_with_none_asks_name(dialogue):
    await dialogue.handle("Forty-one got ten mils")
    dialogue._merge({"product": "?injection"})
    assert dialogue.draft.slots.get("product") == "?"
