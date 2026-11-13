"""Significant-figure formatting for substituted values (engineering notation × 10ⁿ)."""

import math

import pytest

from engine.calc_trace import CalcTraceError, format_number


@pytest.mark.parametrize(
    ("x", "expected"),
    [
        (0, "0"),
        (300, "300"),
        (540, "540"),
        (30, "30"),
        (1.5, "1.5"),
        (0.0705, "0.0705"),
        (0.070492, "0.07049"),
        (12345.6, "12350"),
        (999999, "1000000"),  # below ENG_UPPER, so plain form even after rounding up
        (185.0e6, "185 × 10⁶"),
        (1.0e6, "1 × 10⁶"),
        (2.6244e9, "2.624 × 10⁹"),
        (0.001, "0.001"),
        (0.0004, "400 × 10⁻⁶"),
        (1.23456e-5, "12.35 × 10⁻⁶"),
        (-0.070492, "-0.07049"),
        (-185.0e6, "-185 × 10⁶"),
        (0.99996, "1"),
    ],
)
def test_format_number_default_four_sig_figs(x: float, expected: str) -> None:
    assert format_number(x) == expected


@pytest.mark.parametrize(
    ("x", "expected"),
    [
        (148.75, "148.8"),
        (-148.75, "-148.8"),
        (-148.74999999986647, "-148.8"),  # solver output for an exact -148.75
        (1.1475, "1.148"),
        (-1.1475, "-1.148"),
        (12345.0, "12350"),
        (-12345.0, "-12350"),
        (-148.74, "-148.7"),
    ],
)
def test_ties_round_away_from_zero(x: float, expected: str) -> None:
    assert format_number(x) == expected


def test_mantissa_rounding_carries_into_next_group() -> None:
    assert format_number(999.96e6) == "1 × 10⁹"


def test_custom_sig_figs() -> None:
    assert format_number(0.070492, sig_figs=2) == "0.07"
    assert format_number(185.4e6, sig_figs=3) == "185 × 10⁶"


@pytest.mark.parametrize("x", [math.nan, math.inf, -math.inf])
def test_non_finite_raises(x: float) -> None:
    with pytest.raises(CalcTraceError):
        format_number(x)


def test_sig_figs_below_one_raises() -> None:
    with pytest.raises(CalcTraceError):
        format_number(1.0, sig_figs=0)


def test_whole_numbers_print_without_decimals() -> None:
    assert format_number(300.0) == "300"
    assert format_number(185.0e6) == "185 × 10⁶"


def test_no_e_notation_in_any_output() -> None:
    for x in (185.0e6, 2.6244e9, 0.0004, 1.23456e-5, 1.0e12):
        assert "e" not in format_number(x)
