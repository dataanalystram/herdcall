"""Food-safety tests for the medicine table and the 'which form?' logic.

Round-1 judge bug: "a shot of Engemycin" was mapped to Engemycin SPRAY (zero withdrawal) instead of
Engemycin DD injection (milk 96 h, meat 35 days IM). These tests pin every verified value and make sure a
brand sold in more than one form is never guessed.
"""

import json
from datetime import datetime

import pytest

from herdcall.llm import normalise_slots
from herdcall.rules import DATA, TZ, compute_withdrawal, match_medicine, medicines, product_slot

# Values read by hand from section 3.12 (4.11 for Tetroxy 10 %'s older-format SPC) on 30 Dec 2026.
# (meat days, milk status, milk hours). Where the SPC gives several cattle periods the LONGEST is stored.
VERIFIED = {
    "engemycin_dd": (35, "withdrawal", 96),          # HPRA VPA10996/071/001: IM 35 d (IV 9 d); milk 96 h
    "engemycin_spray": (0, "zero", 0),
    "alamycin_aerosol": (0, "zero", 0),              # VPA22664/014/001
    "alamycin_la_300": (35, "withdrawal", 240),
    "alamycin_la_200": (35, "withdrawal", 192),
    "tetroxy_la": (28, "withdrawal", 168),
    "tetroxy_10": (28, "withdrawal", 96),            # VPA22033/032/001 (4.11): 96 h = 9th milking
    "betamox_la": (39, "withdrawal", 108),
    "betamox_150": (18, "withdrawal", 48),           # VPA22664/004/001
    "pen_strep": (21, "withdrawal", 48),
    "pro_penstrep": (21, "withdrawal", 72),
    "synulox_lc": (7, "withdrawal", 84),
    "synulox_rtu": (42, "withdrawal", 80),           # VPA10387/075/001
    "synulox_bolus": (7, "not_authorised", None),    # calves; no milk period in the SPC
    "noromectin_pour_on": (28, "not_authorised", None),
    "noromectin_injection": (49, "not_authorised", None),   # VPA22664/051/001
    "ivomec_classic_pour_on": (15, "not_authorised", None),
    "ivomec_classic_injection": (49, "not_authorised", None),  # VPA10454/064/001
    "closamectin_pour_on": (58, "not_authorised", None),
    "closamectin_injection": (49, "not_authorised", None),  # VPA22664/083/001
    "cobactan_25": (5, "withdrawal", 24),            # VPA10996/104/001 (calves 4 d)
    "cobactan_lc": (4, "withdrawal", 120),           # VPA10996/105/001
    "ketofen": (4, "zero", 0),                       # VPA10815/051/001: IM 4 d (IV 1 d), milk zero
    "metacam_20": (15, "withdrawal", 120),           # EU Annex I (central authorisation): 15 d / 5 days
    "orbenin_extra_dc": (28, "dry_cow", 96),         # VPA10387/046/001: 96 h after calving; >= 42 d + 96 h
    "cepravin_dc": (21, "dry_cow", 96),              # VPA10996/224/001: 96 h after calving; >= 54 d + 96 h
    "nuflor_300": (44, "not_authorised", None),      # VPA10996/268/001: SC 44 d (IM 30 d)
    "dectomax_pour_on": (35, "not_authorised", None),  # VPA10387/020/001
    "dectomax_injection": (70, "not_authorised", None),  # VPA10387/019/001
    # round 5 (30 Dec 2026), each read from the HPRA SPC section 3.12 (URL in medicines.json):
    "excenel_flow": (6, "zero", 0),                  # VPA10387/033/001: cattle meat 6 d; milk zero hours
    "ubrolexin_lc": (10, "withdrawal", 120),         # VPA10454/016/001: meat 10 d; milk 5 days
    "mastiplan_lc": (4, "withdrawal", 132),          # VPA10996/205/001: meat 4 d (96 h); milk 5.5 d (132 h)
    "noroclav_lc": (7, "withdrawal", 84),            # VPA22664/090/001: meat 7 d; milk 84 h
    "bovaclox_dc": (28, "dry_cow", 120),             # VPA22664/005/001: meat 28 d; 120 h; >= 45 d + 120 h
}


def test_every_product_is_pinned():
    assert set(VERIFIED) == set(medicines()), "a product was added or removed without pinning its SPC values"
    assert len(medicines()) >= 25


@pytest.mark.parametrize("mid", sorted(VERIFIED))
def test_verified_values(mid):
    m = medicines()[mid]
    meat, status, hours = VERIFIED[mid]
    assert (m.meat_days, m.milk_status, m.milk_hours) == (meat, status, hours)
    assert m.spc_url.startswith("https://") and m.spc_text and m.licence


def test_engemycin_dd_exact():
    m = medicines()["engemycin_dd"]
    assert m.licence == "VPA10996/071/001" and m.form == "injection" and m.brand == "Engemycin"
    assert "96 hours" in m.spc_text and "35 days" in m.spc_text
    assert "long-acting" in m.caveat  # prolonged-action regime is not authorised for milk


def test_dry_cow_dates_never_before_minimum():
    at = datetime(2027, 1, 1, 18, 0, tzinfo=TZ)
    w = compute_withdrawal(medicines()["cepravin_dc"], at)
    assert w.milk_status == "dry_cow" and (w.milk_clear_at - at).days >= 54 + 4
    w = compute_withdrawal(medicines()["orbenin_extra_dc"], at)
    assert (w.milk_clear_at - at).days >= 42 + 4 and w.meat_clear_on.isoformat() == "2027-01-29"


# ---- multi-form brands: never guess
def _brands():
    out = {}
    for m in medicines().values():
        out.setdefault(m.brand, []).append(m)
    return {b: ms for b, ms in out.items() if len(ms) > 1}


def test_multi_form_brands_exist():
    assert {"Engemycin", "Alamycin", "Synulox", "Noromectin", "Ivomec", "Closamectin", "Betamox", "Tetroxy",
            "Cobactan", "Dectomax"} <= set(_brands())


@pytest.mark.parametrize("brand", sorted(_brands()))
def test_bare_brand_asks(brand):
    slot = product_slot(f"I gave her some {brand} this morning")
    assert slot is not None and slot.startswith("#"), f"{brand} alone must ask which form, got {slot}"
    assert len(slot[1:].split("|")) >= 2


FORM_PHRASES = {
    "injection": ["a shot of {b}", "a jab of {b}", "injected her with {b}", "{b} in the neck"],
    "spray": ["sprayed her with {b}", "{b} spray on the foot"],
    "pour_on": ["poured {b} on her back", "{b} pour on"],
    "tube": ["tubed her with {b}", "{b} tubes"],
    "bolus": ["a {b} bolus"],
}


@pytest.mark.parametrize("brand", sorted(_brands()))
def test_form_words_pick_the_right_form(brand):
    meds = _brands()[brand]
    for m in meds:
        same_form = [x.id for x in meds if x.form == m.form]
        for phrase in FORM_PHRASES.get(m.form, []):
            slot = product_slot(phrase.format(b=brand.lower()))
            got = [slot] if slot and not slot.startswith("#") else (slot or "#").lstrip("#").split("|")
            assert m.id in got, (phrase, brand, slot)
            assert set(got) <= set(same_form), f"{phrase!r} must not offer another form: {slot}"


def test_engemycin_shot_is_the_injection():
    assert product_slot("gave the brown one a shot of Engemycin this morning") == "engemycin_dd"
    assert product_slot("engemycin", "gave forty one a jab") == "engemycin_dd"
    assert product_slot("sprayed her foot with engemycin") == "engemycin_spray"
    assert product_slot("engemycin") == "#engemycin_spray|engemycin_dd" or \
        set(product_slot("engemycin")[1:].split("|")) == {"engemycin_spray", "engemycin_dd"}


def test_contradiction_asks():
    slot = product_slot("a shot of engemycin spray")
    assert slot.startswith("#") and "engemycin_dd" in slot and "engemycin_spray" in slot


def test_strength_words():
    assert product_slot("a jab of alamycin three hundred") == "alamycin_la_300"
    assert product_slot("alamycin la two hundred") == "alamycin_la_200"
    assert set(product_slot("a jab of alamycin")[1:].split("|")) == {"alamycin_la_300", "alamycin_la_200"}
    assert product_slot("ordinary betamox") == "betamox_150"
    assert product_slot("tetroxy ten percent") == "tetroxy_10"


def test_blue_spray_is_ambiguous():
    assert set(product_slot("the blue spray")[1:].split("|")) == {"engemycin_spray", "alamycin_aerosol"}


def test_unknown_stays_unknown():
    assert match_medicine("some zactran") is None and product_slot("penicillin") is None


def test_llm_product_rechecked_against_the_words():
    # the model says "Engemycin"; the farmer said "a shot": the injection, never the spray
    assert normalise_slots({"product": "Engemycin"}, "gave 41 a shot of engemycin")["product"] == "engemycin_dd"
    assert normalise_slots({"product": "Engemycin spray"}, "gave 41 a shot of engemycin")["product"].startswith("#")
    assert normalise_slots({"product": "Engemycin"}, "")["product"].startswith("#")


def test_json_has_no_bare_brand_aliases_on_multi_form_products():
    raw = json.loads(DATA.read_text())
    brands = {b.lower() for b in _brands()}
    for p in raw["products"]:
        for a in p["aliases"]:
            assert a.lower() not in brands, f"{p['id']} alias {a!r} is a bare multi-form brand"


# ---- round 5: Excenel and the main Irish lactating / dry cow tubes
ROUND5_LICENCES = {"excenel_flow": "VPA10387/033/001", "ubrolexin_lc": "VPA10454/016/001",
                   "mastiplan_lc": "VPA10996/205/001", "noroclav_lc": "VPA22664/090/001",
                   "bovaclox_dc": "VPA22664/005/001"}


@pytest.mark.parametrize("mid", sorted(ROUND5_LICENCES))
def test_round5_products_cited(mid):
    m = medicines()[mid]
    assert m.licence == ROUND5_LICENCES[mid]
    assert m.spc_url.startswith("https://assets.hpra.ie/products/Animal/")
    assert m.licence.replace("/", "").lower()[:8] in m.spc_url.replace("-", "").replace("_", "").lower() or \
        mid in ("ubrolexin_lc", "noroclav_lc", "mastiplan_lc")  # newer HPRA file names carry the procedure no.


def test_bovaclox_dry_cow_minimum():
    at = datetime(2027, 1, 1, 18, 0, tzinfo=TZ)
    w = compute_withdrawal(medicines()["bovaclox_dc"], at)
    assert w.milk_status == "dry_cow" and (w.milk_clear_at - at).total_seconds() >= (45 * 24 + 120) * 3600


@pytest.mark.parametrize("said,mid", [
    ("excenel", "excenel_flow"), ("a jab of Excenel", "excenel_flow"), ("ubrolexin tubes", "ubrolexin_lc"),
    ("two mastiplan tubes", "mastiplan_lc"), ("a tube of noroclav", "noroclav_lc"), ("bovaclox dry cow", "bovaclox_dc"),
])
def test_round5_products_resolve(said, mid):
    assert product_slot(said) == mid


@pytest.mark.parametrize("said", ["noroclav", "a shot of noroclav", "noroclav injection", "a shot of cepravin"])
def test_form_not_on_the_list_is_never_guessed(said):
    """Noroclav injection (42 d meat) must never be logged as the Noroclav tube (7 d)."""
    assert product_slot(said) is None
