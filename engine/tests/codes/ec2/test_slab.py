"""EC2 one-way slab strip (spec 19 step 1b, unit 5.2).

Founder-style hand check (worked here from the code formulas, not by an engineer; the
founder's Excel slab sheet is to be the second source): three 4.0 m spans, h 175, cover 25,
C30/37, fyk 500, UK NA (αcc 0.85, γc 1.5, γs 1.15), Expr. (6.10), SDL 1.5 and qk 2.5 kN/m²,
25 kN/m³, bay 40 m².
  gk = 0.175 × 25 + 1.5 = 5.875; n = 1.35 × 5.875 + 1.5 × 2.5 = 11.681 kN/m²
  F = 46.725 kN; F l = 186.9 kN·m; end span MEd = 0.086 F l = 16.07 kN·m
  Y10: d = 145; K = 0.02548; z = 0.95d (cap); As = MEd / (fyd z) = 268.4 mm²/m
  As,min = max(0.26 fctm/fyk, 0.0013) b d = 218.4 → Y10 @ 250 (2h = 350, cap 250)
All values VERIFY (EC2 factors); tolerance 0.1 % (hand formulas, no rounding).
"""

import itertools
import math
from dataclasses import replace

import pytest

from engine.calc_trace import CalcStep
from engine.codes.base import CodeSettings
from engine.codes.ec2.beam import EC2BeamMaterials, design_flexure
from engine.codes.ec2.beam_deflection import check_deflection
from engine.codes.ec2.code import EC2
from engine.codes.ec2.slab import EC2SlabRules
from engine.design.beam_geometry import BeamSection
from engine.design.slab_strip import SlabSection, SlabStrip, SlabStripDesign, design_strip
from engine.detailing.slab_bars import BarSpacing

REL = 1e-3
MATERIALS = EC2BeamMaterials(fck_MPa=30.0, fyk_MPa=500.0)
RULES = EC2SlabRules(EC2(), MATERIALS)
CEN = EC2SlabRules(EC2(CodeSettings(edition="Recommended (CEN)")), MATERIALS)
FYD = 500 / 1.15
N_ULS = 1.35 * 5.875 + 1.5 * 2.5
FL = N_ULS * 4 * 4  # kN·m per m width


def _strip(**changes: object) -> SlabStrip:
    base = SlabStrip(
        element_id="S1",
        spans_mm=(4000.0, 4000.0, 4000.0),
        start="discontinuous",
        end="discontinuous",
        thickness_mm=175.0,
        gk_N_per_mm2=1.5e-3,
        qk_N_per_mm2=2.5e-3,
        concrete_unit_weight_kN_per_m3=25.0,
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


def _limit(design: SlabStripDesign, step_id: str) -> float:
    check = _steps(design)[step_id].check
    assert check is not None
    return check.limit


def _failing(design: SlabStripDesign) -> set[str]:
    return {s.id for s in design.result.steps if s.check and s.check.status == "fail"}


def _section(design: SlabStripDesign, location: str) -> SlabSection:
    return next(s for s in design.sections if s.action.location == location)


# --- hand check ----------------------------------------------------------------------


def test_coefficients_used_with_every_condition_met() -> None:
    design = design_strip(_strip(), RULES)
    steps = _steps(design)
    for key in ("ends", "spans", "equal", "area", "qk_gk", "qk", "xu_d"):
        assert steps[f"slab.S1.analysis.coefficients.{key}"].value == "met"
    assert steps["slab.S1.analysis.method"].value == "One-way coefficients (Concrete Centre)"
    assert _value(design, "slab.S1.analysis.n") == pytest.approx(N_ULS, rel=REL)
    assert _value(design, "slab.S1.analysis.redistribution") == -20.0


def test_moments_shears_and_flexure_hand_calc() -> None:
    design = design_strip(_strip(), RULES)
    assert _value(design, "slab.S1.analysis.span1.M") == pytest.approx(0.086 * FL, rel=REL)
    assert _value(design, "slab.S1.analysis.span2.M") == pytest.approx(0.063 * FL, rel=REL)
    assert _value(design, "slab.S1.analysis.supportB.M") == pytest.approx(0.086 * FL, rel=REL)
    assert _value(design, "slab.S1.analysis.span1-right.V") == pytest.approx(
        0.6 * N_ULS * 4, rel=REL
    )
    span1 = _section(design, "span1")
    assert span1.d_mm == pytest.approx(145.0)
    k = 0.086 * FL * 1e6 / (1000 * 145**2 * 30)
    assert _value(design, "slab.S1.flexure.span1.K") == pytest.approx(k, rel=REL)
    assert span1.as_req_mm2 == pytest.approx(0.086 * FL * 1e6 / (FYD * 0.95 * 145), rel=REL)
    fctm = 0.30 * 30 ** (2 / 3)
    as_min = max(0.26 * fctm / 500, 0.0013) * 1000 * 145
    assert _value(design, "slab.S1.detailing.span1.as_min") == pytest.approx(as_min, rel=REL)
    assert span1.bars == BarSpacing(10.0, 250.0)
    assert design.result.status == "pass"


def test_vrd_c_with_k_capped_at_2_and_vmin_governing() -> None:
    design = design_strip(_strip(), RULES)
    loc = "slab.S1.shear.span1-right"  # top bars at B: Y10 @ 250, d 145
    k = min(1 + math.sqrt(200 / 145), 2.0)
    assert k == 2.0 and _value(design, f"{loc}.k") == pytest.approx(2.0)
    rho = 314.159 / (1000 * 145)
    v_c = 0.18 / 1.5 * k * (100 * rho * 30) ** (1 / 3)
    v_min = 0.035 * k**1.5 * math.sqrt(30)
    assert v_min > v_c  # vmin governs this lightly reinforced slab
    assert _limit(design, f"{loc}.VEd") == pytest.approx(v_min * 1000 * 145 / 1e3, rel=REL)
    assert _value(design, f"{loc}.VEd") == pytest.approx(0.6 * N_ULS * 4, rel=REL)


def test_secondary_steel_and_top_steel_at_simple_edges() -> None:
    design = design_strip(_strip(), RULES)
    span1 = _section(design, "span1")
    main = max(
        s.bars.area_mm2_per_m for s in design.sections if s.action.face == "sagging" and s.bars
    )
    assert _value(design, "slab.S1.detailing.distribution.as_req") == pytest.approx(0.2 * main)
    top = _value(design, "slab.S1.detailing.supportA_top.as_req")
    assert span1.bars is not None
    assert top == pytest.approx(0.25 * span1.bars.area_mm2_per_m)
    assert _value(design, "slab.S1.detailing.supportA_top.extent") == pytest.approx(800.0)  # 0.2 l


def test_two_spans_use_the_solver() -> None:
    design = design_strip(_strip(spans_mm=(4000.0, 4000.0)), RULES)
    assert _steps(design)["slab.S1.analysis.coefficients.spans"].value == "not met"
    assert "slab.S1.analysis.redistribution" not in _steps(design)
    assert any(".analysis.assumption" in i for i in _steps(design))


@pytest.mark.parametrize(
    ("condition", "changes"),
    [
        ("ends", {"end": "continuous"}),
        ("equal", {"spans_mm": (4000.0, 4000.0, 3000.0)}),
        ("area", {"bay_area_mm2": 30e6}),
        ("qk_gk", {"thickness_mm": 100.0, "gk_N_per_mm2": 0.0, "qk_N_per_mm2": 4.0e-3}),
        ("qk", {"gk_N_per_mm2": 4.0e-3, "qk_N_per_mm2": 6.0e-3}),
        ("xu_d", {"thickness_mm": 100.0, "spans_mm": (6000.0,) * 3}),
    ],
)
def test_each_condition_failing_uses_the_solver(condition: str, changes: dict[str, object]) -> None:
    steps = _steps(design_strip(_strip(**changes), RULES))
    assert steps[f"slab.S1.analysis.coefficients.{condition}"].value == "not met"
    assert "conditions not met" in str(steps["slab.S1.analysis.method"].value)


@pytest.mark.parametrize(("rules", "limit"), [(RULES, "0.4"), (CEN, "0.288")])
def test_xu_d_limit_per_annex(rules: EC2SlabRules, limit: str) -> None:
    # δ 0.8: UK NA (0.8 - 0.4) / 1.0 = 0.4; recommended (0.8 - 0.44) / 1.25 = 0.288
    step = _steps(design_strip(_strip(), rules))["slab.S1.analysis.coefficients.xu_d"]
    assert step.substituted.endswith(f"≤ {limit}")


# --- spacing, crack control, cover --------------------------------------------------


def test_spacing_limits_main_and_secondary() -> None:
    design = design_strip(_strip(thickness_mm=100.0, spans_mm=(3000.0,)), RULES)
    assert _limit(design, "slab.S1.detailing.span1.spacing_max") == 200.0  # 2h ≤ 250
    assert _limit(design, "slab.S1.detailing.distribution.spacing_max") == 300.0  # 3h ≤ 400
    assert _limit(design, "slab.S1.detailing.supportA_top.spacing_max") == 300.0  # 3h ≤ 400
    deep = design_strip(_strip(thickness_mm=250.0), RULES)
    assert _limit(deep, "slab.S1.detailing.span1.spacing_max") == 250.0  # 2h capped
    assert _limit(deep, "slab.S1.detailing.distribution.spacing_max") == 400.0


def test_crack_control_only_above_200_mm() -> None:
    thin = _steps(design_strip(_strip(thickness_mm=200.0), RULES))
    assert not any(i.endswith(".crack") for i in thin)
    design = design_strip(_strip(thickness_mm=250.0, qk_N_per_mm2=5e-3), RULES)
    span1 = _section(design, "span1")
    assert span1.bars is not None and span1.as_req_mm2 is not None
    gk = 0.25 * 25 + 1.5
    ratio = (gk + 0.3 * 5.0) / max(1.35 * gk + 1.5 * 5.0, 1.35 * 0.925 * gk + 1.5 * 5.0)
    as_req = max(span1.as_req_mm2, _value(design, "slab.S1.detailing.span1.as_min"))
    sigma = FYD * ratio * as_req / span1.bars.area_mm2_per_m
    table = ((160, 300), (200, 250), (240, 200), (280, 150), (320, 100), (360, 50))
    smax = (
        300.0
        if sigma <= 160
        else next(
            w0 + (w1 - w0) * (sigma - s0) / (s1 - s0)
            for (s0, w0), (s1, w1) in itertools.pairwise(table)
            if sigma <= s1
        )
    )
    assert _limit(design, "slab.S1.detailing.span1.crack") == pytest.approx(smax, rel=REL)


def test_cover_checks_fail_and_get_no_suggestion() -> None:
    design = design_strip(_strip(cover_mm=15.0), RULES)
    assert {"slab.S1.detailing.span1.cover_bond", "slab.S1.detailing.span1.cover_min"} <= _failing(
        design
    )
    assert _limit(design, "slab.S1.detailing.span1.cover_min") == 20.0  # 10 + Δcdev
    assert design.result.suggestions == ()  # cover stays the engineer's choice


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
    assert "slab.S1.shear.span1-left.VEd" in _failing(design)
    assert design.result.suggestions
    assert all(d.result.status == "pass" for d in _applied(design, strip))


def test_deflection_failure_is_fixed_by_the_suggestions() -> None:
    strip = _strip(spans_mm=(6000.0,), thickness_mm=150.0, gk_N_per_mm2=1e-3)
    design = design_strip(strip, RULES)
    assert "slab.S1.deflection.span1.actual" in _failing(design)
    assert any(s.field == "thickness_mm" for s in design.result.suggestions)
    assert all(d.result.status == "pass" for d in _applied(design, strip))


def test_steps_use_ec2_clauses_and_unique_ids() -> None:
    for strip in (_strip(), _strip(spans_mm=(4000.0, 1500.0), end="free")):
        steps = design_strip(strip, RULES).result.steps
        ids = [s.id for s in steps]
        assert len(ids) == len(set(ids))
        for s in steps:
            assert s.clause and s.id.startswith("slab.S1.")
            assert "BS 8110" not in s.clause and "fcu" not in s.formula


# --- published examples ---------------------------------------------------------------
#
# JRC report EUR 26566 EN (2014), "Eurocode 2: Background & Applications - Design of Concrete
# Buildings - Worked Examples", Ch. 3 (Walraven, Gmainer), slab on beams: C25/30, B500,
# d 143 mm, CEN recommended values (αcc 1.0, γc 1.5, γs 1.15). The report takes MEd from its
# own frame analysis, so the engine designs the sections at the report's moments (the engine's
# moment method is not compared). The report's strip spans between beams like a one-way strip.

JRC_SLAB = BeamSection(b_mm=1000.0, h_mm=180.0, d_mm=143.0, d2_mm=30.0)
JRC_C25 = EC2BeamMaterials(fck_MPa=25.0, fyk_MPa=500.0)
JRC_CEN = EC2(CodeSettings(edition="Recommended (CEN)"))


def _jrc_slab_as(location: str, moment_kNm: float) -> tuple[float, float]:
    r = design_flexure(
        element_id="S1",
        location=location,
        face="sagging",
        section=JRC_SLAB,
        materials=JRC_C25,
        moment_Nmm=moment_kNm * 1e6,
        code=JRC_CEN,
        element_kind="slab",
    )
    assert r.as_req_mm2 is not None and r.z_mm is not None
    return r.as_req_mm2, r.z_mm / 143.0


@pytest.mark.parametrize(
    ("location", "moment_kNm", "z_over_d", "as_mm2"),
    [
        ("supportX2", 49.18, 0.922, 856.0),  # p. 65-66
        ("span23", 36.95, 0.942, 630.0),  # p. 66
        ("supportYB", 68.15, 0.887, 1235.0),  # p. 66-67
        ("spanY", 52.14, 0.917, 915.0),  # p. 67
    ],
)
def test_published_ec2_one_way_slab(
    location: str, moment_kNm: float, z_over_d: float, as_mm2: float
) -> None:
    """JRC EUR 26566 EN pp. 65-67: As = MEd/(fyd z) within 2 % of the report."""
    as_req, z = _jrc_slab_as(location, moment_kNm)
    assert z == pytest.approx(z_over_d, rel=0.02)
    assert as_req == pytest.approx(as_mm2, rel=0.02)


def test_published_ec2_slab_mid_span_lever_arm_cap() -> None:
    """JRC p. 66, mid-span 1-2 (MEd 18.32 kN·m/m): the report keeps z = 0.972d and gets
    303 mm²/m; the engine caps z at 0.95d (Concrete Centre practice limit, not in EN 1992-1-1)
    and gives 310 mm²/m, +2.4 %. The uncapped lever arm matches the report."""
    as_req, z = _jrc_slab_as("span12", 18.32)
    assert z == 0.95
    assert as_req == pytest.approx(18.32e6 / (500 / 1.15 * 0.95 * 143), rel=1e-9)
    assert as_req / 303.0 - 1 == pytest.approx(0.024, abs=0.002)


def test_published_ec2_slab_span_depth_basic_ratio() -> None:
    """JRC pp. 94-95: end span (K 1.3), fck 25, ρ 0.44 % < ρ0 0.5 % (Expr. 7.16a), As,req =
    As,prov: basic l/d 26.4; actual 5775/144 = 40.1. The report then raises the limit to 33.9
    with σs 241 N/mm² estimated from MEk/MEd; the engine uses Expr. (7.17) 500/(fyk As,req/
    As,prov) = 1.0 (no quasi-permanent σs estimate), so it keeps 26.4. Both fail the check."""
    d = check_deflection(
        element_id="S1",
        location="span1",
        support="end_span",
        span_mm=5775.0,
        section=replace(JRC_SLAB, d_mm=144.0),
        materials=JRC_C25,
        as_req_mm2=0.0044 * 1000 * 144,
        as_prov_mm2=0.0044 * 1000 * 144,
        supports_brittle_partitions=False,
        code=JRC_CEN,
        element_kind="slab",
    )
    assert d.basic_ratio == pytest.approx(26.4, rel=0.02)
    assert d.actual_ratio == pytest.approx(40.1, rel=0.02)
    assert d.status == "fail"


@pytest.mark.skip(reason="pending: second source, the founder's Excel slab sheet")
def test_founder_excel_ec2_one_way_slab() -> None:
    raise AssertionError("not written")
