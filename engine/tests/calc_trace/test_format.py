"""Significant-figure formatting for substituted values."""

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
        (185.0e6, "185e6"),
        (1.0e6, "1e6"),
        (2.6244e9, "2.624e9"),
        (0.001, "0.001"),
        (0.0004, "400e-6"),
        (1.23456e-5, "12.35e-6"),
        (-0.070492, "-0.07049"),
        (-185.0e6, "-185e6"),
        (0.99996, "1"),
    ],
)
def test_format_number_default_four_sig_figs(x: float, expected: str) -> None:
    assert format_number(x) == expected


def test_mantissa_rounding_carries_into_next_group() -> None:
    assert format_number(999.96e6) == "1e9"


def test_custom_sig_figs() -> None:
    assert format_number(0.070492, sig_figs=2) == "0.07"
    assert format_number(185.4e6, sig_figs=3) == "185e6"


@pytest.mark.parametrize("x", [math.nan, math.inf, -math.inf])
def test_non_finite_raises(x: float) -> None:
    with pytest.raises(CalcTraceError):
        format_number(x)


def test_sig_figs_below_one_raises() -> None:
    with pytest.raises(CalcTraceError):
        format_number(1.0, sig_figs=0)
