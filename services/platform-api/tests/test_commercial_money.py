"""Deterministic decimal behavior for the Phase 5 workflow."""

from decimal import Decimal

import pytest

from busiimu_platform.workflow import line_amount, money, sum_amounts


@pytest.mark.parametrize(
    ("quantity", "price", "places", "expected"),
    [
        ("1", "1.005", 2, "1.01"),
        ("3", "0.335", 2, "1.01"),
        ("1", "2.5", 0, "3"),
        ("1.000001", "0.000001", 9, "0.000001000"),
        ("99999999.999999", "99999999.999999", 9, "9999999999999800.000000000"),
    ],
)
def test_per_line_rounding(quantity, price, places, expected):
    result = line_amount(Decimal(quantity), Decimal(price), places)
    assert format(result, "f") == expected


def test_total_is_sum_of_rounded_lines():
    lines = [line_amount(Decimal(1), Decimal("0.005"), 2) for _ in range(2)]
    assert sum_amounts(lines) == Decimal("0.02")
    assert money(Decimal("0.005") * 2, 2) == Decimal("0.01")
