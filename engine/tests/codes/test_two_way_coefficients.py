"""Shared two-way coefficient data (spec 19 step 2b): lookups on PLACEHOLDER tables.

The tables are synthetic (tests/fixtures/two_way_placeholder.py), so these tests check the
interpolation and the lookups, never BS 8110 values.
"""

from dataclasses import replace

import pytest

from engine.codes.shared import two_way_coefficients as tw
from engine.design.errors import DesignInputError
from fixtures.two_way_placeholder import PLACEHOLDER_TABLES


def test_production_holds_no_table_values() -> None:
    assert tw.ENTERED_TABLES is None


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
