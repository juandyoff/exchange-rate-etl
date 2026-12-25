from datetime import date
from decimal import Decimal

import pytest

from fxetl.sources import Rate
from fxetl.validation import find_problems

TODAY = date(2026, 12, 25)


def rate(day, value, rate_type="close"):
    return Rate(date(2026, 12, day), rate_type, Decimal(value))


def problems(*rates, previous=None, max_jump="0.05"):
    return find_problems(rates, previous or {}, TODAY, Decimal(max_jump))


def test_valid_batch_has_no_problems():
    assert problems(rate(23, "3.48"), rate(24, "3.49"), previous={"close": Decimal("3.47")}) == []


def test_empty_batch_is_a_problem():
    assert problems() == ["the source returned no rates"]


@pytest.mark.parametrize("value", ["0", "-3.4", "0.29", "34.85"])
def test_value_out_of_range(value):
    assert "outside 1 to 10" in problems(rate(24, value))[0]


def test_tomorrow_is_accepted_but_later_dates_are_not():
    assert problems(rate(26, "3.49")) == []
    assert "in the future" in problems(rate(27, "3.49"))[0]


def test_repeated_date():
    assert problems(rate(24, "3.49"), rate(24, "3.50")) == ["2026-12-24 close 3.50: repeated date"]


def test_more_decimals_than_the_table_stores():
    assert "more than 6 decimals" in problems(rate(24, "3.4900001"))[0]


def test_buy_above_sell():
    swapped = rate(24, "3.498", "buy"), rate(24, "3.485", "sell")
    assert problems(*swapped) == ["2026-12-24: buy 3.498 is above sell 3.485"]


def test_jump_against_the_stored_rate():
    found = problems(rate(24, "3.70"), previous={"close": Decimal("3.50")})
    assert found == ["2026-12-24 close 3.70: moved more than 5.0% from 3.50"]


def test_jump_inside_the_batch_does_not_depend_on_row_order():
    assert len(problems(rate(24, "3.90"), rate(23, "3.50"))) == 1


def test_jump_exactly_at_the_limit_is_accepted():
    assert problems(rate(24, "4.20"), previous={"close": Decimal("4.00")}) == []


def test_jumps_compare_the_same_rate_type():
    assert problems(rate(24, "3.80", "sell"), previous={"buy": Decimal("3.40")}) == []


def test_every_problem_is_reported():
    assert len(problems(rate(23, "0.3"), rate(24, "34"), rate(28, "3.4"))) == 3
