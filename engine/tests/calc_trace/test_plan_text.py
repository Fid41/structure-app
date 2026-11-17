"""Plan lengths and levels as display text (spec 09 step 2b, founder): lengths whole mm or
3 dp m; levels always 3 dp m."""

import pytest

from engine.calc_trace.display import length_text, level_text_m

MINUS = "\N{MINUS SIGN}"
PLUS_MINUS = "\N{PLUS-MINUS SIGN}"


@pytest.mark.parametrize(
    ("level_m", "text"),
    [
        (0.0, f"{PLUS_MINUS}0.000"),
        (-0.0, f"{PLUS_MINUS}0.000"),
        (0.0004, f"{PLUS_MINUS}0.000"),
        (-0.0004, f"{PLUS_MINUS}0.000"),
        (0.0005, "+0.001"),
        (3.5, "+3.500"),
        (12.25, "+12.250"),
        (-1.2, f"{MINUS}1.200"),
        (-0.15, f"{MINUS}0.150"),
        (2.0005, "+2.001"),  # ties away from zero, as every display number
    ],
)
def test_levels_use_drawing_convention(level_m: float, text: str) -> None:
    assert level_text_m(level_m) == text


@pytest.mark.parametrize(
    ("value_m", "text"),
    [(6.0, "6.000"), (4.5, "4.500"), (0.0, "0.000"), (-0.3, "-0.300"), (10.0005, "10.001")],
)
def test_plan_lengths_in_m_are_plain_3_dp(value_m: float, text: str) -> None:
    assert length_text(value_m, "m") == text


@pytest.mark.parametrize(
    ("value_mm", "text"),
    [(6000.0, "6000"), (4500.25, "4500"), (0.0, "0"), (-300.0, "-300"), (2500.5, "2501")],
)
def test_plan_lengths_in_mm_are_whole_numbers(value_mm: float, text: str) -> None:
    assert length_text(value_mm, "mm") == text
