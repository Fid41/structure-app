"""Spans that never sag get nominal bottom bars (founder, Milestone A review 2026-11-15).

The span is designed at M = 0, so As,req = As,min, and bars are selected as usual. Both
codes; hand values in the comments.
"""

from typing import Any

import pytest

from .test_quick_beam import body as bs_body
from .test_quick_beam_ec2 import ec2
from .test_reports import squash
from .test_reports_both_codes import panel, pdf_text

# BS 8110: 6 / 1.5 / 6 m, Gk 25, Qk 10 every span: the short middle span hogs under every
# arrangement. EC2: the founder three-moment reference (6 / 4 / 6 m), middle span Mmax ≤ 0.
CASES: dict[str, dict[str, Any]] = {
    "BS8110": bs_body(spans_m=[6, 1.5, 6]),
    "EC2": ec2(),
}
# As,min hand calcs (b 300, h 600, cover 30, Y10 links, Y12 bars → d 554):
# BS 8110 Table 3.25: 0.13 % × 300 × 600 = 234 mm².
# EC2 Expr. 9.1N: fctm = 0.30 × 30^(2/3) = 2.896; 0.26 × 2.896 / 500 = 0.001506 > 0.0013;
# 0.001506 × 300 × 554 = 250.3 mm².
AS_MIN = {"BS8110": 234.0, "EC2": 250.3}


def _steps(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {s["id"]: s for s in result["design"]["steps"]}


@pytest.mark.parametrize("code", CASES)
def test_span_that_never_sags_gets_a_nominal_bottom_section(code: str) -> None:
    result = panel(CASES[code])
    span2 = next(s for s in result["sections"] if s["location"] == "span2")
    assert span2["kind"] == "sagging"
    assert span2["nominal"] is True
    assert span2["design_value"] == 0.0
    assert span2["reinforcement"] == "3Y12"  # 3 × 113.1 = 339.3 ≥ As,min, Y12 minimum
    assert span2["status"] == "pass"
    steps = _steps(result)
    assert steps["beam.B1.flexure.span2.nominal"]["formula"].endswith("As,req = As,min")
    assert steps["beam.B1.flexure.span2.M"]["value"] == 0.0
    as_min = steps["beam.B1.detailing.span2.as_min"]["value"]
    assert as_min == pytest.approx(AS_MIN[code], rel=0.005)
    assert steps["beam.B1.detailing.span2.as_design"]["value"] == pytest.approx(as_min)
    # Spans that sag are not nominal.
    assert not any(s["nominal"] for s in result["sections"] if s["location"] != "span2")


@pytest.mark.parametrize("code", CASES)
def test_nominal_section_prints_in_the_section_table(code: str) -> None:
    flat = squash(pdf_text(CASES[code], detail="standard"))
    assert "Span2(bottom,nominal)" in flat


def test_bs_reference_span_2_still_sags() -> None:
    # Founder three-moment reference: BS 8110 middle span sags 11.75 kN·m → not nominal.
    span2 = next(s for s in panel(bs_body())["sections"] if s["location"] == "span2")
    assert span2["nominal"] is False
    assert span2["design_value"] == pytest.approx(11.75, rel=0.01)
