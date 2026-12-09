"""BS 8110 one-way slab strip (spec 19 step 1, unit 5.2).

Founder-style hand check (worked here from the code formulas, not by an engineer; the
founder's Excel slab sheet is to be the second source): three 4.0 m spans, h 175, cover 25,
C30, fy 460 (Amd 3: fy/γms = 400), SDL 1.5 and qk 2.5 kN/m², 24 kN/m³, bay 40 m².
  gk = 0.175 × 24 + 1.5 = 5.7; n = 1.4 × 5.7 + 1.6 × 2.5 = 11.98 kN/m²
  F = 11.98 × 4 = 47.92 kN; F l = 191.68 kN·m
  end span and first interior supports M = 0.086 F l = 16.484 kN·m; middle span
  0.063 F l = 12.076; shear 0.4 F = 19.168 (outer), 0.6 F = 28.752 kN (first interior)
  Y10: d = 175 - 25 - 5 = 145; K = 16.484e6 / (1000 × 145² × 30) = 0.02613;
  z = 0.95d = 137.75 (cap); As = 16.484e6 / (400 × 137.75) = 299.2 mm²/m → Y10 @ 250 (314.2)
  As,min = 0.13 % × 1000 × 175 = 227.5 governs the middle span → Y10 @ 300 (261.8)
All values VERIFY (BS 8110 factors); tolerance 0.1 % (hand formulas, no rounding).
"""

import math
from dataclasses import replace

import pytest

from engine.calc_trace import CalcStep
from engine.codes.base import CodeSettings
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.edition import BS8110Edition
from engine.codes.bs8110.slab import BS8110SlabRules
from engine.design.errors import DesignInputError
from engine.design.slab_strip import SlabStrip, SlabStripDesign, design_strip
from engine.detailing.slab_bars import BarSpacing

REL = 1e-3
RULES = BS8110SlabRules(BS8110(), BeamMaterials(fcu_MPa=30.0, fy_MPa=460.0))


def _strip(**changes: object) -> SlabStrip:
    base = SlabStrip(
        element_id="S1",
        spans_mm=(4000.0, 4000.0, 4000.0),
        start="discontinuous",
        end="discontinuous",
        thickness_mm=175.0,
        gk_N_per_mm2=1.5e-3,
        qk_N_per_mm2=2.5e-3,
        concrete_unit_weight_kN_per_m3=24.0,
        bay_area_mm2=40e6,
        cover_mm=25.0,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def _steps(design: SlabStripDesign) -> dict[str, CalcStep]:
    return {s.id: s for s in design.result.steps}


def _value(design: SlabStripDesign, step_id: str) -> float:
    value = _steps(design)[step_id].value
    assert isinstance(value, float)
    return float(value)


def _failing(design: SlabStripDesign) -> set[str]:
    return {s.id for s in design.result.steps if s.check and s.check.status == "fail"}


def _vc(as_mm2: float, d_mm: float, fcu: float = 30.0) -> float:
    rho = min(100 * as_mm2 / (1000 * d_mm), 3.0)
    return float(
        0.79
        * rho ** (1 / 3)
        * max((400 / d_mm) ** 0.25, 0.67)
        * (min(fcu, 40) / 25) ** (1 / 3)
        / 1.25
    )


# --- hand check: three spans by Table 3.12 ------------------------------------------


def test_three_spans_use_the_coefficients_with_every_condition_met() -> None:
    steps = _steps(design_strip(_strip(), RULES))
    for key in ("ends", "spans", "equal", "area", "qk_gk", "qk", "K"):
        assert steps[f"slab.S1.analysis.coefficients.{key}"].value == "met"
    assert steps["slab.S1.analysis.method"].value == "Table 3.12 moment and shear coefficients"
    assert steps["slab.S1.analysis.n"].value == pytest.approx(11.98, rel=REL)
    assert not any(".analysis.assumption" in i for i in steps)  # no solver


def test_three_span_moments_and_shears_hand_calc() -> None:
    design = design_strip(_strip(), RULES)
    fl = 11.98 * 4 * 4
    for loc, c in (
        ("span1", 0.086),
        ("span2", 0.063),
        ("span3", 0.086),
        ("supportB", 0.086),
        ("supportC", 0.086),
    ):
        assert _value(design, f"slab.S1.analysis.{loc}.M") == pytest.approx(c * fl, rel=REL)
    assert _value(design, "slab.S1.analysis.span1-left.V") == pytest.approx(0.4 * 47.92, rel=REL)
    assert _value(design, "slab.S1.analysis.span1-right.V") == pytest.approx(0.6 * 47.92, rel=REL)
    assert _value(design, "slab.S1.analysis.span2-left.V") == pytest.approx(0.6 * 47.92, rel=REL)


def test_three_span_flexure_and_bars_hand_calc() -> None:
    design = design_strip(_strip(), RULES)
    sections = {s.action.location: s for s in design.sections}
    span1 = sections["span1"]
    assert span1.d_mm == pytest.approx(145.0)
    assert _value(design, "slab.S1.flexure.span1.K") == pytest.approx(
        0.086 * 191.68e6 / (1000 * 145**2 * 30), rel=REL
    )
    assert span1.as_req_mm2 == pytest.approx(
        0.086 * 191.68e6 / (400 * 0.95 * 145), rel=REL
    )  # 299.2
    assert span1.bars == BarSpacing(10.0, 250.0)
    assert _value(design, "slab.S1.detailing.span2.as_min") == pytest.approx(227.5, rel=REL)
    assert _value(design, "slab.S1.detailing.span2.as_req") == pytest.approx(227.5, rel=REL)
    assert sections["span2"].bars == BarSpacing(10.0, 300.0)
    assert design.result.reinforcement == {
        "span1": "Y10 @ 250",
        "span2": "Y10 @ 300",
        "span3": "Y10 @ 250",
        "supportB": "Y10 @ 250",
        "supportC": "Y10 @ 250",
    }
    assert design.result.status == "pass"


def test_three_span_shear_hand_calc() -> None:
    design = design_strip(_strip(), RULES)
    v = 0.6 * 47.92e3 / (1000 * 145)  # at B, top bars Y10 @ 250
    assert _value(design, "slab.S1.shear.span1-right.v") == pytest.approx(v, rel=REL)
    assert _value(design, "slab.S1.shear.span1-right.vc") == pytest.approx(
        _vc(314.159, 145), rel=REL
    )
    check = _steps(design)["slab.S1.shear.span1-right.v_vc"].check
    assert check is not None and check.status == "pass" and check.strength


def test_three_span_deflection_hand_calc() -> None:
    design = design_strip(_strip(), RULES)
    m, d, as_req, as_prov = 16.4845e6, 145.0, 0.086 * 191.68e6 / (400 * 0.95 * 145), 314.159
    fs = 5 / 8 * 460 * as_req / as_prov
    mft = min(0.55 + (477 - fs) / (120 * (0.9 + m / (1000 * d**2))), 2.0)
    assert _value(design, "slab.S1.deflection.span1.basic") == pytest.approx(26.0)
    assert _value(design, "slab.S1.deflection.span1.allowable") == pytest.approx(26 * mft, rel=REL)
    assert _value(design, "slab.S1.deflection.span1.actual") == pytest.approx(4000 / 145, rel=REL)


def test_nominal_top_and_distribution_steel() -> None:
    design = design_strip(_strip(), RULES)
    # 0.5 × 314.2 = 157.1 < As,min 227.5 → 227.5 → Y10 @ 300; extent max(0.15 × 4000, 45 × 10)
    # = max(600, 450) = 600 (cl. 3.12.10.3.2, founder's hand check; was 0.1 l → 450)
    assert _value(design, "slab.S1.detailing.supportA_top.as_req") == pytest.approx(227.5, rel=REL)
    assert _steps(design)["slab.S1.detailing.supportA_top.bars"].value == "Y10 @ 300"
    assert _value(design, "slab.S1.detailing.supportA_top.extent") == pytest.approx(600.0)
    assert "slab.S1.detailing.supportD_top.as_req" in _steps(design)
    assert _steps(design)["slab.S1.detailing.distribution.bars"].value == "Y10 @ 300"


def test_two_spans_use_the_solver() -> None:
    design = design_strip(_strip(spans_mm=(4000.0, 4000.0)), RULES)
    steps = _steps(design)
    assert steps["slab.S1.analysis.coefficients.spans"].value == "not met"
    assert "conditions not met" in str(steps["slab.S1.analysis.method"].value)
    support = next(s for s in design.sections if s.action.location == "supportB")
    assert support.action.moment_Nmm == pytest.approx(11.98 * 16 / 8 * 1e6, rel=REL)  # wL²/8


@pytest.mark.parametrize(
    ("condition", "changes"),
    [
        ("ends", {"start": "continuous"}),
        ("equal", {"spans_mm": (4000.0, 4000.0, 3000.0)}),
        ("area", {"bay_area_mm2": 30e6}),
        ("qk_gk", {"thickness_mm": 100.0, "gk_N_per_mm2": 0.0, "qk_N_per_mm2": 4.0e-3}),
        ("qk", {"gk_N_per_mm2": 4.0e-3, "qk_N_per_mm2": 6.0e-3}),
        ("K", {"thickness_mm": 100.0, "spans_mm": (5000.0,) * 3}),
    ],
)
def test_each_condition_failing_uses_the_solver(condition: str, changes: dict[str, object]) -> None:
    steps = _steps(design_strip(_strip(**changes), RULES))
    assert steps[f"slab.S1.analysis.coefficients.{condition}"].value == "not met"
    assert "conditions not met" in str(steps["slab.S1.analysis.method"].value)
    assert any(".analysis.assumption" in i for i in steps)


# --- spacing (cl. 3.12.11.2.7) -----------------------------------------------------


def _spacing_limit(design: SlabStripDesign, loc: str) -> float:
    check = _steps(design)[f"slab.S1.detailing.{loc}.spacing_max"].check
    assert check is not None
    return check.limit


def test_spacing_3d_for_thin_slabs() -> None:
    design = design_strip(_strip(), RULES)  # h 175 ≤ 200 (fy 460): 3d = 435
    assert _spacing_limit(design, "span1") == pytest.approx(3 * 145)


def test_spacing_table_3_28_over_the_steel_ratio_for_deep_slabs() -> None:
    heavy = _strip(spans_mm=(7000.0,), thickness_mm=250.0, gk_N_per_mm2=3e-3, qk_N_per_mm2=5e-3)
    design = design_strip(heavy, RULES)
    span = design.sections[0]
    assert span.bars is not None
    pct = 100 * span.bars.area_mm2_per_m / (1000 * span.d_mm)
    assert 0.3 <= pct < 1.0  # h 250 > 200 and 0.3 % ≤ 100As/bd < 1 %: Table 3.28 / ratio
    assert _spacing_limit(design, "span1") == pytest.approx(155 / pct, rel=REL)  # Table 3.28, 0 %
    # nominal top steel: half the span steel governs here
    top = _value(design, "slab.S1.detailing.supportA_top.as_req")
    assert top == pytest.approx(0.5 * span.bars.area_mm2_per_m, rel=REL)


def test_coefficient_strip_uses_minus_20_percent_at_supports_and_0_at_spans() -> None:
    # Three 6.0 m spans, h 210, SDL 1.5, qk 5.0 (≤ 1.25 × 6.54): every condition met, and
    # 0.3 % ≤ 100As/bd < 1 %: Table 3.28 / ratio, at -20 % (125 mm) for the support bars and
    # 0 % (155 mm) for the span bars (founder: Table 3.12 redistributes the supports only;
    # was -20 % (115 mm) for every bar).
    strip = _strip(spans_mm=(6000.0,) * 3, thickness_mm=210.0, qk_N_per_mm2=5e-3)
    design = design_strip(strip, RULES)
    steps = _steps(design)
    assert steps["slab.S1.analysis.method"].value == "Table 3.12 moment and shear coefficients"
    assert _value(design, "slab.S1.analysis.redistribution") == -20.0
    span = next(s for s in design.sections if s.action.location == "span1")
    assert span.bars is not None
    pct = 100 * span.bars.area_mm2_per_m / (1000 * span.d_mm)
    assert 0.3 <= pct < 1.0
    assert _spacing_limit(design, "span1") == pytest.approx(155 / pct, rel=REL)
    assert "at 0 %" in steps["slab.S1.detailing.span1.spacing_max"].formula
    support = next(s for s in design.sections if s.action.location == "supportB")
    assert support.bars is not None
    pct = 100 * support.bars.area_mm2_per_m / (1000 * support.d_mm)
    assert 0.3 <= pct < 1.0
    assert _spacing_limit(design, "supportB") == pytest.approx(125 / pct, rel=REL)
    assert "-20 %" in steps["slab.S1.detailing.supportB.spacing_max"].formula


def test_solver_strip_uses_the_0_percent_column() -> None:
    # Same slab on two spans: solver, Table 3.28 at 0 % (155 mm; was 160) / ratio
    strip = _strip(spans_mm=(6000.0,) * 2, thickness_mm=210.0, qk_N_per_mm2=5e-3)
    design = design_strip(strip, RULES)
    assert "slab.S1.analysis.redistribution" not in _steps(design)
    span = next(s for s in design.sections if s.action.location == "supportB")
    assert span.bars is not None
    pct = 100 * span.bars.area_mm2_per_m / (1000 * span.d_mm)
    assert 0.3 <= pct < 1.0
    assert _spacing_limit(design, "supportB") == pytest.approx(155 / pct, rel=REL)
    assert "0 %" in _steps(design)["slab.S1.detailing.supportB.spacing_max"].formula


def test_spacing_3d_for_deep_slabs_below_0_3_percent() -> None:
    light = _strip(spans_mm=(3000.0,), thickness_mm=250.0)
    design = design_strip(light, RULES)
    span = design.sections[0]
    assert span.bars is not None
    assert 100 * span.bars.area_mm2_per_m / (1000 * span.d_mm) < 0.3
    assert _spacing_limit(design, "span1") == pytest.approx(3 * span.d_mm)


# --- failures and suggestions -------------------------------------------------------


def _applied(design: SlabStripDesign, strip: SlabStrip) -> list[SlabStripDesign]:
    out = []
    for s in design.result.suggestions:
        if s.field == "thickness_mm":
            out.append(design_strip(replace(strip, thickness_mm=float(s.proposed_value)), RULES))
        else:
            out.append(design_strip(strip, RULES.with_grade(float(s.proposed_value))))
    return out


def test_shear_failure_is_fixed_by_the_suggestions() -> None:
    strip = _strip(spans_mm=(1000.0,), thickness_mm=125.0, gk_N_per_mm2=150e-3, qk_N_per_mm2=5e-3)
    design = design_strip(strip, RULES)
    assert "slab.S1.shear.span1-left.v_vc" in _failing(design)
    assert design.result.suggestions
    assert all(d.result.status == "pass" for d in _applied(design, strip))


def test_deflection_failure_is_fixed_by_a_thicker_slab() -> None:
    strip = _strip(spans_mm=(6000.0,), thickness_mm=150.0, gk_N_per_mm2=1e-3)
    design = design_strip(strip, RULES)
    assert "slab.S1.deflection.span1.actual" in _failing(design)
    fields = {s.field for s in design.result.suggestions}
    assert "thickness_mm" in fields
    assert all(d.result.status == "pass" for d in _applied(design, strip))


def test_compression_steel_is_not_used_in_slabs() -> None:
    strip = _strip(spans_mm=(6000.0,), thickness_mm=100.0)
    design = design_strip(strip, RULES)
    assert "slab.S1.flexure.span1.no_compression_steel" in _failing(design)
    assert all(d.result.status == "pass" for d in _applied(design, strip))


def test_every_step_has_a_clause_and_a_unique_id() -> None:
    for strip in (_strip(), _strip(spans_mm=(4000.0, 1500.0), end="free")):
        steps = design_strip(strip, RULES).result.steps
        ids = [s.id for s in steps]
        assert len(ids) == len(set(ids))
        assert all(s.clause and s.id.startswith("slab.S1.") for s in steps)


def test_mild_steel_bars_are_labelled_r() -> None:
    rules = BS8110SlabRules(BS8110(), BeamMaterials(fcu_MPa=30.0, fy_MPa=250.0))
    labels = design_strip(_strip(), rules).result.reinforcement.values()
    assert all(str(label).startswith("R") for label in labels)


def test_original_edition_changes_the_steel_strength() -> None:
    original = BS8110(CodeSettings(edition=BS8110Edition.ORIGINAL_1997.value))
    rules = BS8110SlabRules(original, BeamMaterials(fcu_MPa=30.0, fy_MPa=460.0))
    section = next(
        s for s in design_strip(_strip(), rules).sections if s.action.location == "span1"
    )
    assert section.as_req_mm2 == pytest.approx(
        0.086 * 191.68e6 / (460 / 1.05 * 0.95 * 145), rel=REL
    )


def test_steel_other_than_250_or_460_is_refused() -> None:
    with pytest.raises(DesignInputError):
        BS8110SlabRules(BS8110(), BeamMaterials(fcu_MPa=30.0, fy_MPa=500.0))


# --- published examples (founder to supply the references) --------------------------


@pytest.mark.skip(
    reason="pending: founder to supply the published BS 8110 one-way slab example (book, page)"
)
def test_published_bs8110_one_way_slab() -> None:
    raise AssertionError("not written")


# Founder's Excel sheet docs/verification/RC_Design_BS8110.xlsx, sheet "Slab Design", on a
# copy with E9 = "One-way continuous" (type 2) and E12 (ly) = 8 m so the bay is 32 m² > 30
# (ly is only used by the sheet's bar schedule), recalculated in Excel: lx 4 m, h 150,
# c 25, fcu 25, fy 460 (0.95 fy: "1997 original"), gk 1.5 + 3.6, qk 2.0. The sheet takes
# 0.086 n lx² for span and support (end span, first interior support) and 0.6 n lx.
EXCEL_CASE_2 = {  # step id: value (cell)
    "analysis.n": 10.34,  # E28
    "analysis.span1.M": 14.22784,  # E43 Msx
    "analysis.supportB.M": 14.22784,  # E44 Msx-
    "analysis.span1-right.V": 24.816,  # E48
    "flexure.span1.K": 0.0401888,  # E54, d 119
    "flexure.span1.As": 287.9963,  # E56
    "flexure.supportB.K": 0.0401888,  # E76, d 119
    "flexure.supportB.As": 287.9963,  # E78
}
EXCEL_CASE_2_VC = 0.5541463  # E88, at the sheet's T12 @ 350 = 323.1 mm²/m (E62)


def test_founder_excel_one_way_slab() -> None:
    """Three 4 m spans by Table 3.12 against the sheet within 2 %; bar choices are not
    compared. As -0.25 %: fy/1.05 vs 0.95 fy. vc is checked as the sheet's formula at the
    engine's As,prov (engine Y12 @ 300, sheet T12 @ 350: +5.3 % on vc from the steel)."""
    original = BS8110(CodeSettings(edition=BS8110Edition.ORIGINAL_1997.value))
    rules = BS8110SlabRules(original, BeamMaterials(fcu_MPa=25.0, fy_MPa=460.0))
    strip = _strip(thickness_mm=150.0, qk_N_per_mm2=2.0e-3, bay_area_mm2=32e6, bar_sizes_mm=(12.0,))
    design = design_strip(strip, rules)
    assert "Table 3.12" in str(_steps(design)["slab.S1.analysis.method"].value)
    for key, value in EXCEL_CASE_2.items():
        assert _value(design, f"slab.S1.{key}") == pytest.approx(value, rel=0.02), key
    as_prov = _value(design, "slab.S1.detailing.supportB.as_prov")
    sheet_as_prov = 1000 * math.pi * 12**2 / 4 / 350
    expected_vc = EXCEL_CASE_2_VC * (as_prov / sheet_as_prov) ** (1 / 3)
    assert _value(design, "slab.S1.shear.span1-right.vc") == pytest.approx(expected_vc, rel=1e-6)
