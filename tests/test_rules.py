import json
from datetime import date, datetime, time, timedelta

import pytest

from herdcall.rules import (
    DATA,
    TZ,
    calf_deadlines,
    compute_withdrawal,
    find_medicine,
    medicines,
    milkings_after,
    say_date,
    say_milking,
)


def at(y, m, d, hh=10, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=TZ)


# ---- calf deadlines (S.I. 254/2023 + Reg 2021/520 + DAFM 27 days)
def test_tag_20_days_register_27_days():
    assert calf_deadlines(date(2027, 2, 1)) == (date(2027, 2, 21), date(2027, 2, 28))


def test_register_within_7_days_of_tagging_if_sooner():
    tag_by, reg_by = calf_deadlines(date(2027, 2, 1), tagged_on=date(2027, 2, 3))
    assert tag_by == date(2027, 2, 21)
    assert reg_by == date(2027, 2, 10)


def test_late_tagging_keeps_27_day_cap():
    _, reg_by = calf_deadlines(date(2027, 2, 1), tagged_on=date(2027, 2, 25))
    assert reg_by == date(2027, 2, 28)


def test_leaving_holding_brings_tag_deadline_forward():
    tag_by, _ = calf_deadlines(date(2027, 2, 1), leaves_on=date(2027, 2, 12))
    assert tag_by == date(2027, 2, 12)
    tag_by, _ = calf_deadlines(date(2027, 2, 1), leaves_on=date(2027, 3, 30))
    assert tag_by == date(2027, 2, 21)


def test_leap_year_and_month_end():
    assert calf_deadlines(date(2028, 2, 10))[0] == date(2028, 3, 1)
    assert calf_deadlines(date(2027, 12, 20)) == (date(2028, 1, 9), date(2028, 1, 16))


# ---- medicine table integrity (hand-checked against HPRA SPC 3.12)
def test_table_has_spc_source_for_every_product():
    raw = json.loads(DATA.read_text())
    assert len(raw["products"]) == len(medicines()) >= 25
    for p in raw["products"]:
        assert p["spc_url"].startswith("https://"), p["id"]
        assert p["spc_text"], p["id"]
        assert p["licence"], p["id"]
        assert p["milk"]["status"] in ("withdrawal", "not_authorised", "zero", "dry_cow")
        assert p["brand"] and p["form"] in ("injection", "spray", "pour_on", "tube", "bolus", "drench"), p["id"]
        if p["milk"]["status"] == "withdrawal":
            assert p["milk"]["hours"] and p["milk"]["hours"] > 0


@pytest.mark.parametrize("spoken,expected", [
    ("pen and strep", "pen_strep"), ("Pen & Strep", "pen_strep"), ("pro pen strep", "pro_penstrep"),
    ("alamycin three hundred", "alamycin_la_300"), ("alamycin 200", "alamycin_la_200"),
    ("a synulox tube", "synulox_lc"), ("the engemycin spray", "engemycin_spray"), ("tetroxy la", "tetroxy_la"),
    ("closamectin pour on", "closamectin_pour_on"), ("betamox la", "betamox_la"),
    ("noromectin pour on", "noromectin_pour_on"), ("a shot of engemycin", "engemycin_dd"),
])
def test_medicine_matching(spoken, expected):
    assert find_medicine(f"I gave her {spoken} this morning").id == expected


def test_unknown_medicine_is_not_guessed():
    assert find_medicine("I gave her some draxxin") is None
    assert find_medicine("penicillin") is None


# ---- withdrawal computation: every product, dates from the table
@pytest.mark.parametrize("med_id", sorted(medicines()))
def test_meat_withdrawal_end_date_matches_table(med_id):
    med = medicines()[med_id]
    w = compute_withdrawal(med, at(2027, 2, 10, 9, 30))
    assert w.meat_clear_on == date(2027, 2, 10) + timedelta(days=med.meat_days)
    assert w.milk_status == med.milk_status
    if med.milk_status == "withdrawal":
        assert w.milk_clear_at is not None
        # never earlier than the SPC hours
        assert w.milk_clear_at >= at(2027, 2, 10, 9, 30) + timedelta(hours=med.milk_hours)
        assert w.milk_clear_at.time() in (time(7, 0), time(17, 0))
    elif med.milk_status == "not_authorised":
        assert w.milk_clear_at is None


def test_pen_strep_48h_rounds_to_next_milking():
    w = compute_withdrawal(medicines()["pen_strep"], at(2027, 2, 10, 13, 19))
    assert w.milk_clear_at == at(2027, 2, 12, 17, 0)
    assert w.meat_clear_on == date(2027, 3, 3)


def test_synulox_named_milking_rule():
    # SPC: milk from the 7th milking after the last treatment (twice daily), >= 84 h
    w = compute_withdrawal(medicines()["synulox_lc"], at(2027, 2, 10, 7, 30))
    assert w.milk_clear_milking_no == 7
    assert w.milk_clear_at >= at(2027, 2, 10, 7, 30) + timedelta(hours=84)


def test_zero_withdrawal_is_explicit():
    med = medicines()["engemycin_spray"]
    w = compute_withdrawal(med, at(2027, 2, 10))
    assert med.meat_days == 0 and w.meat_clear_on == date(2027, 2, 10)
    assert w.milk_status == "zero"


def test_course_counts_from_last_dose():
    med = medicines()["pen_strep"]
    one = compute_withdrawal(med, at(2027, 2, 10), course_days=1)
    three = compute_withdrawal(med, at(2027, 2, 10), course_days=3)
    assert three.meat_clear_on - one.meat_clear_on == timedelta(days=2)
    assert three.last_dose_at == at(2027, 2, 12)


def test_course_days_bounds():
    with pytest.raises(ValueError):
        compute_withdrawal(medicines()["pen_strep"], at(2027, 2, 10), course_days=0)
    with pytest.raises(ValueError):
        compute_withdrawal(medicines()["pen_strep"], at(2027, 2, 10), course_days=30)


def test_naive_datetime_rejected():
    with pytest.raises(ValueError):
        compute_withdrawal(medicines()["pen_strep"], datetime(2027, 2, 10, 10))


def test_dst_spring_forward_milking_is_local_7am():
    # clocks go forward Sun 28 Mar 2027 in Ireland
    slot = milkings_after(at(2027, 3, 27, 18, 0), 1)
    assert slot == at(2027, 3, 28, 7, 0)
    assert slot.utcoffset() == timedelta(hours=1)


def test_spoken_dates():
    today = date(2027, 2, 10)  # Wednesday
    assert say_date(today, today) == "today"
    assert say_date(date(2027, 2, 11), today) == "tomorrow"
    assert say_date(date(2027, 2, 12), today) == "Friday the 12th"
    assert say_date(date(2027, 2, 21), today) == "the 21st"
    assert say_date(date(2027, 3, 3), today) == "the 3rd of March"
    assert say_milking(at(2027, 2, 12, 17), today) == "Friday evening"
    assert say_milking(at(2027, 2, 11, 7), today) == "tomorrow morning"
    assert say_milking(at(2027, 2, 20, 7), today) == "the 20th, morning"
