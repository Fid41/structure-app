"""Quick beam orchestration (spec 05 step 1, unit 2.7): analysis → BS 8110 design."""

from dataclasses import replace

import pytest

import engine.design.beam_sections as beam_sections
from engine.analysis.beam_model import SupportType
from engine.calc_trace import CalcStep
from engine.codes.bs8110.code import BS8110
from engine.design.errors import DesignInputError
from engine.design.quick_beam import QuickBeamInput, QuickPointLoad, design_quick_beam
from engine.design.quick_beam_codes import BS8110BeamInputs
from engine.detailing.bars import BarArrangement

P, FX, FR = SupportType.PINNED, SupportType.FIXED, SupportType.FREE


def beam(**changes: object) -> QuickBeamInput:
    """Founder three-moment reference: spans 6/4/6 m, pinned, gk 25, qk 10 kN/m.
    BS 8110 material keys (fcu_MPa, fy_MPa, fyv_MPa, exposure) go to `code_inputs`."""
    materials: dict[str, object] = {
        "fcu_MPa": 30.0,
        "fy_MPa": 460.0,
        "fyv_MPa": 460.0,
        "exposure": "mild",
    }
    for key in list(materials):
        if key in changes:
            materials[key] = changes.pop(key)
    base = QuickBeamInput(
        element_id="B1",
        spans_mm=(6000.0, 4000.0, 6000.0),
        supports=(P, P, P, P),
        b_mm=300.0,
        h_mm=600.0,
        flange=None,
        cover_mm=30.0,
        link_diameter_mm=10.0,
        link_legs=2,
        aggregate_mm=20.0,
        main_bar_diameter_mm=20.0,
        dead_udl_N_per_mm=(25.0, 25.0, 25.0),
        imposed_udl_N_per_mm=(10.0, 10.0, 10.0),
        point_loads=(),
        include_self_weight=False,
        concrete_unit_weight_kN_per_m3=24.0,
        code=BS8110(),
        code_inputs=BS8110BeamInputs(**materials),  # type: ignore[arg-type]
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def textbook(**changes: object) -> QuickBeamInput:
    """structuralguide.com "Beam Design to BS 8110": M 250 kN·m, b 225, d 550, fcu 25,
    fy 460. Simply supported 8 m with 1.4 × 12.5 + 1.6 × 8.59375 = 31.25 kN/m gives
    M = 31.25 × 8² / 8 = 250 kN·m. h = 550 + 25 + 10 + 25/2 so d = 550 with Y25."""
    fields: dict[str, object] = {
        "spans_mm": (8000.0,),
        "supports": (P, P),
        "b_mm": 225.0,
        "h_mm": 597.5,
        "fcu_MPa": 25.0,
        "cover_mm": 25.0,
        "main_bar_diameter_mm": 25.0,
        "dead_udl_N_per_mm": (12.5,),
        "imposed_udl_N_per_mm": (8.59375,),
    }
    return beam(**(fields | changes))


PUBLISHED_BARS = {"span1": BarArrangement(3, 25.0)}


def test_textbook_selection_prefers_two_y32_on_a_narrow_web() -> None:
    # b 225 < 250: 2 bars allowed. As ≈ 1430: smallest valid 3Y25 (1472.6); 2Y32 (1608.5 ≤
    # 1.2 × 1472.6 = 1767.1) has fewer bars → 2Y32, d = 597.5 - 25 - 10 - 16 = 546.5.
    steps = design_quick_beam(textbook()).design.steps
    assert by_id(steps, "beam.B1.detailing.span1.bars").value == "2Y32"
    assert num(by_id(steps, "beam.B1.geometry.span1.d")) == pytest.approx(546.5)


def by_id(steps: tuple[CalcStep, ...], step_id: str) -> CalcStep:
    return next(s for s in steps if s.id == step_id)


def num(step: CalcStep) -> float:
    assert isinstance(step.value, float)
    return step.value


def test_three_moment_reference_through_quick_beam() -> None:
    # Founder Clapeyron three-moment hand calc (tracker 2.2), 1 % tolerance.
    result = design_quick_beam(beam())
    sections = {s.location: s for s in result.sections}
    assert sections["supportB"].design_value / 1e6 == pytest.approx(148.75, rel=0.01)
    assert sections["span1"].design_value / 1e6 == pytest.approx(168.49, rel=0.01)
    assert sections["span2"].design_value / 1e6 == pytest.approx(11.75, rel=0.01)
    assert result.analysis.reactions[1].force_max_N / 1e3 == pytest.approx(279.79, rel=0.01)
    assert result.design.status == "pass"


def test_published_singly_example_through_quick_beam() -> None:
    # structuralguide.com: K 0.147, z 437.0; founder hand calc As 1430 mm² (Amd 3). 2 %.
    # 3Y25 pinned: the published d 550 is for φ25 (the 1.2 rule alone picks 2Y32).
    steps = design_quick_beam(textbook(tension_bars=PUBLISHED_BARS)).design.steps
    assert num(by_id(steps, "beam.B1.flexure.span1.M")) == pytest.approx(250.0, rel=1e-6)  # kN·m
    assert num(by_id(steps, "beam.B1.geometry.span1.d")) == pytest.approx(550.0)
    assert num(by_id(steps, "beam.B1.flexure.span1.K")) == pytest.approx(0.147, rel=0.02)
    assert num(by_id(steps, "beam.B1.flexure.span1.z")) == pytest.approx(437.0, rel=0.02)
    assert num(by_id(steps, "beam.B1.flexure.span1.As")) == pytest.approx(1430.0, rel=0.02)


def test_d_is_recomputed_when_y25_is_chosen_against_assumed_y20() -> None:
    # Hand calc: assumed φ20 → d = 597.5 - 25 - 10 - 10 = 552.5; As ≈ 1430 picks 3Y25,
    # so d = 597.5 - 25 - 10 - 12.5 = 550 and the redesign keeps 3Y25.
    result = design_quick_beam(textbook(main_bar_diameter_mm=20.0, tension_bars=PUBLISHED_BARS))
    steps = result.design.steps
    assert num(by_id(steps, "beam.B1.geometry.span1.d")) == pytest.approx(550.0)
    assert by_id(steps, "beam.B1.detailing.span1.bars").value == "3Y25"
    check = by_id(steps, "beam.B1.geometry.span1.bar_size").check
    assert check is not None and check.status == "pass"
    assert result.sections[0].d_mm == pytest.approx(550.0)
    assert num(by_id(steps, "beam.B1.flexure.span1.K")) == pytest.approx(0.1469, rel=1e-3)


def test_unconverged_bar_size_fails_the_consistency_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(beam_sections, "MAX_DEPTH_PASSES", 1)  # moved from quick_beam
    steps = design_quick_beam(textbook(main_bar_diameter_mm=20.0)).design.steps
    assert num(by_id(steps, "beam.B1.geometry.span1.d")) == pytest.approx(552.5)
    check = by_id(steps, "beam.B1.geometry.span1.bar_size").check
    assert check is not None and check.status == "fail"


def test_self_weight_is_added_to_dead_load_on_every_span() -> None:
    # Hand calc: 0.3 × 0.6 × 24 = 4.32 kN/m; SS 6 m, gk 10 + 4.32, qk 5:
    # w = 1.4 × 14.32 + 1.6 × 5 = 28.048 kN/m, M = 28.048 × 6² / 8 = 126.216 kN·m.
    result = design_quick_beam(
        beam(
            spans_mm=(6000.0,),
            supports=(P, P),
            dead_udl_N_per_mm=(10.0,),
            imposed_udl_N_per_mm=(5.0,),
            include_self_weight=True,
        )
    )
    weight = by_id(result.design.steps, "beam.B1.analysis.self_weight")
    assert num(weight) == pytest.approx(4.32)
    assert weight.substituted == "w_sw = 0.3 × 0.6 × 24"
    assert weight.unit == "kN/m"
    assert result.sections[0].design_value / 1e6 == pytest.approx(126.216, rel=1e-6)


def test_flanged_self_weight_includes_the_outstand() -> None:
    from engine.codes.bs8110.beam import Flange

    # (0.3 × 0.6 + (1.2 - 0.3) × 0.15) × 24 = 7.56 kN/m
    result = design_quick_beam(beam(flange=Flange(1200.0, 150.0), include_self_weight=True))
    assert num(by_id(result.design.steps, "beam.B1.analysis.self_weight")) == pytest.approx(7.56)


def test_self_weight_off_is_stated() -> None:
    step = by_id(design_quick_beam(beam()).design.steps, "beam.B1.analysis.self_weight")
    assert step.value == "not added"


def test_size_suggestions_are_re_analysed_with_self_weight() -> None:
    result = design_quick_beam(
        beam(
            spans_mm=(9000.0,),
            supports=(P, P),
            h_mm=450.0,
            dead_udl_N_per_mm=(30.0,),
            imposed_udl_N_per_mm=(15.0,),
            include_self_weight=True,
        )
    )
    assert result.design.status == "fail"
    depth = [s for s in result.design.suggestions if s.field == "h_mm"]
    assert depth and "re-analysed with added self-weight" in depth[0].message


def test_failures_carry_clauses_and_suggestions_point_at_failing_steps() -> None:
    result = design_quick_beam(
        beam(
            spans_mm=(9000.0,),
            supports=(P, P),
            h_mm=450.0,
            dead_udl_N_per_mm=(30.0,),
            imposed_udl_N_per_mm=(15.0,),
        )
    )
    failing = {s.id for s in result.design.steps if s.check and s.check.status == "fail"}
    assert failing
    assert all(by_id(result.design.steps, i).clause for i in failing)
    assert result.design.suggestions
    for suggestion in result.design.suggestions:
        assert suggestion.check_ids and set(suggestion.check_ids) <= failing


def test_simply_supported_designs_sagging_and_two_shear_ends() -> None:
    result = design_quick_beam(textbook())
    assert [s.location for s in result.sections] == ["span1", "span1-left", "span1-right"]
    basic = by_id(result.design.steps, "beam.B1.deflection.span1.basic")
    assert num(basic) == 20.0  # Table 3.9 simply supported, rectangular


def test_cantilever_designs_root_hogging_and_no_tip_shear() -> None:
    result = design_quick_beam(textbook(spans_mm=(2500.0,), supports=(FX, FR)))
    # A cantilever never sags: nominal bottom bars (founder: every span that never sags).
    assert [s.location for s in result.sections] == ["span1", "supportA", "span1-left"]
    assert result.sections[0].nominal and result.sections[0].kind == "sagging"
    assert result.sections[1].kind == "hogging"
    ids = {s.id for s in result.design.steps}
    assert "beam.B1.deflection.supportA.basic" in ids
    assert not any(".shear.span1-right." in i for i in ids)


def test_shear_at_a_continuous_support_uses_the_hogging_section() -> None:
    result = design_quick_beam(beam())
    sections = {s.location: s for s in result.sections}
    assert sections["span1-right"].d_mm == sections["supportB"].d_mm
    assert sections["span1-left"].d_mm == sections["span1"].d_mm


def test_point_loads_reach_the_analysis() -> None:
    # SS 6 m, central point Gk 20 kN, Qk 10 kN, no UDL: M = (1.4 × 20 + 1.6 × 10) × 6 / 4.
    result = design_quick_beam(
        beam(
            spans_mm=(6000.0,),
            supports=(P, P),
            dead_udl_N_per_mm=(0.0,),
            imposed_udl_N_per_mm=(0.0,),
            point_loads=(QuickPointLoad(0, 3000.0, 20e3, 10e3),),
        )
    )
    assert result.sections[0].design_value / 1e6 == pytest.approx(66.0, rel=1e-6)


def test_step_ids_are_unique() -> None:
    steps = design_quick_beam(beam(include_self_weight=True)).design.steps
    assert len({s.id for s in steps}) == len(steps)


@pytest.mark.parametrize(
    "changes",
    [
        {"dead_udl_N_per_mm": (25.0, 25.0)},
        {"imposed_udl_N_per_mm": (10.0, -1.0, 10.0)},
        {"concrete_unit_weight_kN_per_m3": 0.0},
        {"main_bar_diameter_mm": 0.0},
    ],
)
def test_invalid_inputs_are_rejected(changes: dict[str, object]) -> None:
    with pytest.raises(DesignInputError):
        design_quick_beam(beam(**changes))
