"""Shared two-way coefficient data (spec 19 step 2b): lookups on PLACEHOLDER tables.

The tables are synthetic (tests/fixtures/two_way_placeholder.py), so these tests check the
interpolation and the lookups, never BS 8110 values.
"""

from dataclasses import replace

import pytest

from engine.codes.shared import two_way_coefficients as tw
from engine.design.errors import DesignInputError
from fixtures.two_way_placeholder import PLACEHOLDER_TABLES

# Number of discontinuous edges of each Table 3.14 case (for equation 16).
HALF_UNIT = 5e-4 + 1e-9  # values printed to 3 decimal places
_DISCONTINUOUS = dict(zip(tw.PANEL_CASES, (0, 1, 1, 2, 2, 2, 3, 3, 4), strict=True))


def _entered() -> tw.TwoWayTables:
    assert tw.ENTERED_TABLES is not None
    return tw.ENTERED_TABLES


def test_entered_table_3_13_follows_equations_12_and_13() -> None:
    """αsx = r⁴ / (8(1 + r⁴)), αsy = r² / (8(1 + r⁴)) with r = ly/lx, printed to 3 places
    (docs/verification/bs8110-tables.md; the table rounds 1/16 = 0.0625 down to 0.062)."""
    tables = _entered()
    for r, sx, sy in zip(tables.simple_ratios, tables.alpha_sx, tables.alpha_sy, strict=True):
        assert sx == pytest.approx(r**4 / (8 * (1 + r**4)), abs=6e-4)
        assert sy == pytest.approx(r**2 / (8 * (1 + r**4)), abs=6e-4)


def test_entered_table_3_14_long_span_follows_equation_16_and_the_4_3_rule() -> None:
    """βsy (mid-span) = (24 + 2Nd + 1.5Nd²)/1000; support βsy = 4/3 × that (unrounded)."""
    for name, case in _entered().cases.items():
        nd = _DISCONTINUOUS[name]
        equation_16 = (24 + 2 * nd + 1.5 * nd**2) / 1000
        assert case.bsy_positive == pytest.approx(equation_16, abs=HALF_UNIT)
        if case.bsy_negative is not None:
            assert case.bsy_negative == pytest.approx(4 / 3 * equation_16, abs=HALF_UNIT)


def test_entered_values_from_the_transcription() -> None:
    tables, ratios = _entered(), _entered().moment_ratios
    assert ratios == (1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.75, 2.0)
    corner = tables.cases["two adjacent edges discontinuous"]
    assert corner.bsx_positive[3] == 0.051 and corner.bsx_negative == (
        0.047,
        0.056,
        0.063,
        0.069,
        0.074,
        0.078,
        0.087,
        0.093,
    )
    assert tables.cases["four edges discontinuous"].bsx_positive[-1] == 0.111
    assert (tables.alpha_sx[0], tables.alpha_sy[-1]) == (0.062, 0.029)


def test_table_3_15_rows_7_and_8_follow_the_edge_conditions() -> None:
    """The printed labels of rows 7 and 8 are swapped; the engine names the case from the
    edges, so one continuous long edge carries βvx continuous (row 7) and one continuous
    short edge βvy continuous (row 8)."""
    cases = _entered().cases
    long_cont = cases[tw.panel_case_name(2, 1)]
    assert tw.panel_case_name(2, 1) == "three edges discontinuous (one long edge continuous)"
    assert long_cont.bvx_continuous is not None and long_cont.bvx_continuous[0] == 0.45
    assert long_cont.bvy_continuous is None
    short_cont = cases[tw.panel_case_name(1, 2)]
    assert short_cont.bvy_continuous == 0.45 and short_cont.bvx_continuous is None


@pytest.mark.parametrize(
    ("ratio", "expected"),
    [(1.0, 0.04), (1.25, 0.05), (1.5, 0.06), (1.8, 0.072), (2.0, 0.08)],
)
def test_linear_interpolation_between_columns(ratio: float, expected: float) -> None:
    assert tw.interpolate((1.0, 1.5, 2.0), (0.04, 0.06, 0.08), ratio) == pytest.approx(expected)


@pytest.mark.parametrize("ratio", [0.99, 2.01])
def test_no_extrapolation(ratio: float) -> None:
    with pytest.raises(DesignInputError, match="outside the table"):
        tw.interpolate((1.0, 1.5, 2.0), (0.04, 0.06, 0.08), ratio)


def test_single_column_table() -> None:
    assert tw.interpolate((1.0,), (0.3,), 1.0) == 0.3


def test_tables_need_every_case_and_one_value_per_column() -> None:
    cases = dict(PLACEHOLDER_TABLES.cases)
    del cases["interior panel"]
    with pytest.raises(DesignInputError, match="nine panel cases"):
        replace(PLACEHOLDER_TABLES, cases=cases)
    with pytest.raises(DesignInputError, match="one value per ly/lx column"):
        replace(PLACEHOLDER_TABLES, alpha_sx=(0.06,))
    with pytest.raises(DesignInputError, match=r"rise from 1.0"):
        replace(PLACEHOLDER_TABLES, simple_ratios=(1.1, 2.0))


def test_restrained_lookup_interpolates_the_case_rows() -> None:
    c = tw.restrained(PLACEHOLDER_TABLES, "two adjacent edges discontinuous", 1.25)
    assert c.bsx == pytest.approx(0.05)
    assert c.bsx_negative == pytest.approx(0.0625)
    assert (c.bsy, c.bsy_negative) == (0.03, 0.04)
    assert c.bvx_continuous == pytest.approx(0.35)
    assert c.bvx_discontinuous == pytest.approx(0.25)
    assert (c.bvy_continuous, c.bvy_discontinuous) == (0.35, 0.25)
    interior = tw.restrained(PLACEHOLDER_TABLES, "interior panel", 1.0)
    assert interior.bvx_discontinuous is None and interior.bvy_discontinuous is None


def test_simply_supported_uses_table_3_13_and_case_9_shears() -> None:
    c = tw.simply_supported(PLACEHOLDER_TABLES, 1.5)
    assert (c.bsx, c.bsy) == pytest.approx((0.09, 0.04))
    assert c.bsx_negative is None and c.bsy_negative is None
    case_9 = tw.restrained(PLACEHOLDER_TABLES, "four edges discontinuous", 1.5)
    assert c.bvx_discontinuous == case_9.bvx_discontinuous
    assert c.bvy_discontinuous == case_9.bvy_discontinuous
    assert c.bvx_continuous is None and c.bvy_continuous is None


def test_case_names_follow_the_counts() -> None:
    assert tw.panel_case_name(0, 0) == "interior panel"
    assert tw.panel_case_name(1, 2) == "three edges discontinuous (one short edge continuous)"
    assert tw.panel_case_name(2, 2) == "four edges discontinuous"
