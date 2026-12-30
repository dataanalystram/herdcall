import pytest

from herdcall.numbers import find_numbers, first_int, ordinal, say_number


@pytest.mark.parametrize("text,expected", [
    ("fifty-two", 52), ("fifty two", 52), ("52", 52), ("five two", 52), ("one oh four", 104),
    ("a hundred and four", 104), ("one hundred and four", 104), ("one hundred four", 104),
    ("twelve", 12), ("zero", 0), ("ninety nine", 99), ("three hundred", 300), ("forty", 40),
    ("fourty one", 41), ("seven", 7), ("two thousand", 2000),
])
def test_spoken_numbers(text, expected):
    assert first_int(text) == expected


def test_order_and_spans_for_corrections():
    nums = find_numbers("twenty mils no thirty")
    assert [n.as_int for n in nums] == [20, 30]
    assert nums[0].start < nums[1].start


def test_fifty_two_vs_five_two_vs_fifty_then_two():
    assert [n.as_int for n in find_numbers("cow fifty-two")] == [52]
    assert [n.as_int for n in find_numbers("cow five two")] == [52]
    # "two fifty" is two numbers in speech, never 250 or 252
    assert [n.as_int for n in find_numbers("two fifty")] == [2, 50]


def test_a_without_scale_is_not_one():
    assert find_numbers("gave her a shot") == []


def test_decimal_digits():
    assert find_numbers("2.5 mils")[0].value == 2.5


def test_say_number_round_trip():
    for n in list(range(0, 120)) + [204, 555, 999]:
        assert first_int(say_number(n)) == n


def test_ordinals():
    assert [ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 101)] == \
        ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "23rd", "101st"]
