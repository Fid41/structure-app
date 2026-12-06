"""One-way slab strip orchestration (spec 19 step 1) with a stand-in code.

`FakeRules` holds placeholder rules (not code values): As = M / (360 d), any bars within a
300 mm spacing, and records what the orchestrator asks of it. The design code is BS 8110,
used only for its pattern loading in the solver path. Moments and shears by hand for two
equal pinned spans (all spans 1.4g + 1.6q, or alternate spans with the other at 1.0g).
"""

from dataclasses import dataclass, field, replace
from typing import Self

import pytest

from engine.calc_trace import CalcStep, trace
from engine.codes.base import DesignCode
from engine.codes.registry import get_code
from engine.design.errors import DesignInputError
from engine.design.slab_strip import (
    Actions,
    MomentAction,
    ShearAction,
    SlabSection,
    SlabStrip,
    SpanKind,
    SpanLoad,
    Steps,
    design_strip,
)
from engine.detailing.slab_bars import BarSpacing, select_bar_spacing

KN = 1e3
KNM = 1e6


@dataclass
class Calls:
    shear: list[tuple[str, float, float, float]] = field(default_factory=list)
    deflection: list[tuple[str, SpanKind, str]] = field(default_factory=list)
    distribution: list[tuple[float, float]] = field(default_factory=list)
    nominal: list[tuple[str, float, float]] = field(default_factory=list)
    redistribution: set[float] = field(default_factory=set)
    redistribution_at: dict[str, float] = field(default_factory=dict)


def _info(key: str, value: float | str = "-", **check: float) -> CalcStep:
    limit = check.get("limit")
    return trace.step(
        id=f"slab.S1.fake.{key}",
        group="fake",
        title=key,
        clause="fake",
        formula="f",
        template="",
        values={},
        value=value,
        unit="-" if isinstance(value, str) else "mm",
        limit=limit,
        comparator=">=" if limit is not None else None,
    )


@dataclass
class FakeRules:
    code: DesignCode = field(default_factory=lambda: get_code("BS8110"))
    grade_MPa: float = 30.0
    min_d_mm: float = 0.0  # a check d ≥ this, to make designs fail
    min_grade_MPa: float = 0.0  # a check grade ≥ this
    coefficients: Actions | None = None
    calls: Calls = field(default_factory=Calls)

    grade_field = "fcu_MPa"
    suggested_grades_MPa = (25.0, 30.0, 35.0, 40.0)

    def grade_label(self, grade_MPa: float) -> str:
        return f"C{grade_MPa:g}"

    def with_grade(self, grade_MPa: float) -> Self:
        return replace(self, grade_MPa=grade_MPa)

    def bar_prefix(self, mark: str) -> str:
        return mark

    def cantilever_span(
        self, strip: SlabStrip, projection_mm: float, support_width_mm: float
    ) -> tuple[Steps, float]:
        return (), projection_mm + support_width_mm / 2

    def coefficient_actions(
        self, strip: SlabStrip, gk_N_per_mm2: float, d_min_mm: float
    ) -> tuple[Steps, Actions | None]:
        return (
            _info("method", "coefficients" if self.coefficients else "solver"),
        ), self.coefficients

    def flexure(self, strip: SlabStrip, a: MomentAction, d_mm: float) -> tuple[Steps, float | None]:
        steps = [
            _info(f"{a.location}.d", d_mm, limit=self.min_d_mm),
            _info(f"{a.location}.grade", self.grade_MPa, limit=self.min_grade_MPa),
        ]
        return tuple(steps), a.moment_Nmm / (360 * d_mm)

    def main_bars(
        self,
        strip: SlabStrip,
        location: str,
        d_mm: float,
        as_mm2: float,
        redistribution_percent: float,
    ) -> tuple[Steps, BarSpacing | None]:
        self.calls.redistribution.add(redistribution_percent)
        self.calls.redistribution_at[location] = redistribution_percent
        bars = select_bar_spacing(as_mm2, strip.bar_sizes_mm, strip.spacings_mm, lambda _: 300.0)
        return (_info(f"{location}.bars"),), bars

    def shear(
        self, strip: SlabStrip, location: str, d_mm: float, shear_N: float, as_mm2: float
    ) -> Steps:
        self.calls.shear.append((location, d_mm, shear_N, as_mm2))
        return (_info(f"{location}.shear"),)

    def deflection(
        self, strip: SlabStrip, location: str, kind: SpanKind, span_mm: float, s: SlabSection
    ) -> Steps:
        self.calls.deflection.append((location, kind, s.action.location))
        return (_info(f"{location}.deflection"),)

    def distribution(
        self, strip: SlabStrip, d_mm: float, main_as_mm2: float, redistribution_percent: float
    ) -> Steps:
        self.calls.redistribution.add(redistribution_percent)
        self.calls.redistribution_at["distribution"] = redistribution_percent
        self.calls.distribution.append((d_mm, main_as_mm2))
        return (_info("distribution"),)

    def nominal_top(
        self,
        strip: SlabStrip,
        location: str,
        span_mm: float,
        bottom_as_mm2: float,
        redistribution_percent: float,
    ) -> Steps:
        self.calls.redistribution.add(redistribution_percent)
        self.calls.redistribution_at[f"{location}_top"] = redistribution_percent
        self.calls.nominal.append((location, span_mm, bottom_as_mm2))
        return (_info(f"{location}.top"),)


def _strip(**changes: object) -> SlabStrip:
    base = SlabStrip(
        element_id="S1",
        spans_mm=(4000.0, 4000.0),
        start="discontinuous",
        end="discontinuous",
        thickness_mm=150.0,
        gk_N_per_mm2=1.5e-3,
        qk_N_per_mm2=2.5e-3,
        concrete_unit_weight_kN_per_m3=24.0,
        bay_area_mm2=40e6,
        cover_mm=25.0,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def _step(steps: tuple[CalcStep, ...], step_id: str) -> CalcStep:
    return next(s for s in steps if s.id == step_id)


def test_self_weight_and_load_steps() -> None:
    steps = design_strip(_strip(), FakeRules()).result.steps
    assert _step(steps, "slab.S1.loads.sw").value == pytest.approx(3.6)  # 0.15 × 24
    assert _step(steps, "slab.S1.loads.gk").value == pytest.approx(5.1)  # 3.6 + 1.5
    assert _step(steps, "slab.S1.loads.qk").value == pytest.approx(2.5)


def test_solver_path_hand_calc_two_equal_spans() -> None:
    design = design_strip(_strip(), FakeRules())
    sections = {s.action.location: s for s in design.sections}
    assert set(sections) == {"span1", "span2", "supportB"}
    w_all, w_g = 1.4 * 5.1 + 1.6 * 2.5, 5.1  # kN/m on a 1 m strip
    assert sections["supportB"].action.moment_Nmm == pytest.approx(w_all * 16 / 8 * KNM)
    m_b = (w_all + w_g) * 16 / 16  # alternate spans: span 1 at w_all, span 2 at 1.0g
    r_a = w_all * 4 / 2 - m_b / 4
    assert sections["span1"].action.moment_Nmm == pytest.approx(r_a**2 / (2 * w_all) * KNM)
    rules = FakeRules()
    design_strip(_strip(), rules)
    shear = {loc: v for loc, _, v, _ in rules.calls.shear}
    assert shear["span1-left"] == pytest.approx(r_a * KN)  # 18.22 kN
    assert shear["span1-right"] == pytest.approx((w_all * 2 + w_all * 16 / 8 / 4) * KN)  # 27.85
    assert any(s.id.startswith("slab.S1.analysis.") for s in design.result.steps)


def test_d_is_recomputed_with_the_bar_chosen() -> None:
    sections = {s.action.location: s for s in design_strip(_strip(), FakeRules()).sections}
    support = sections["supportB"]  # As 520 at d 119 → Y10 @ 150 → d 120, still Y10 @ 150
    assert support.bars == BarSpacing(10.0, 150.0)
    assert support.d_mm == pytest.approx(120.0)
    steps = support.steps
    assert _step(steps, "slab.S1.geometry.supportB.d").value == pytest.approx(120.0)
    check = _step(steps, "slab.S1.geometry.supportB.bar_size").check
    assert check is not None and check.status == "pass"


def test_a_flip_between_two_sizes_keeps_the_larger_bar_pass() -> None:
    # 3 spans: at d 119 (Y12 assumed) span 1 takes Y10, at d 120 (Y10) it takes Y12
    rules = FakeRules()
    sections = {
        s.action.location: s for s in design_strip(_strip(spans_mm=(4000.0,) * 3), rules).sections
    }
    span1 = sections["span1"]
    assert span1.bars is not None and span1.bars.diameter_mm == 10.0
    assert span1.d_mm == pytest.approx(119.0)  # d for Y12: the smaller d, conservative
    check = _step(span1.steps, "slab.S1.geometry.span1.bar_size").check
    assert check is not None and check.status == "pass"


def test_shear_deflection_distribution_and_nominal_top_sources() -> None:
    rules = FakeRules()
    design = design_strip(_strip(), rules)
    sections = {s.action.location: s for s in design.sections}
    by_loc = {loc: (d, area) for loc, d, _, area in rules.calls.shear}
    support = sections["supportB"]
    assert support.bars is not None
    assert by_loc["span1-right"] == (support.d_mm, support.bars.area_mm2_per_m)  # top bars at B
    span1 = sections["span1"]
    assert span1.bars is not None
    assert by_loc["span1-left"] == (span1.d_mm, span1.bars.area_mm2_per_m)  # bottom bars at A
    assert rules.calls.deflection == [("span1", "end", "span1"), ("span2", "end", "span2")]
    assert len(rules.calls.distribution) == 1
    d_dist, main_as = rules.calls.distribution[0]
    assert main_as == span1.bars.area_mm2_per_m
    assert d_dist == pytest.approx(span1.d_mm - span1.bars.diameter_mm / 2 - 10.0 / 2)
    assert [loc for loc, *_ in rules.calls.nominal] == ["supportA", "supportC"]
    assert design.result.reinforcement["supportB"] == "Y10 @ 150"


def test_cantilever_strip() -> None:
    rules = FakeRules()
    design = design_strip(_strip(spans_mm=(4000.0, 1500.0), end="free"), rules)
    assert rules.calls.deflection == [
        ("span1", "end", "span1"),
        ("span2", "cantilever", "supportB"),
    ]
    assert all(not loc.startswith("span2-right") for loc, *_ in rules.calls.shear)
    assert [loc for loc, *_ in rules.calls.nominal] == ["supportA"]
    assert {s.action.location for s in design.sections} >= {"span2", "supportB"}


@pytest.mark.parametrize(
    ("spans", "start", "end", "kinds"),
    [
        ((4000.0,), "discontinuous", "discontinuous", ["simple"]),
        ((4000.0,), "continuous", "discontinuous", ["end"]),
        ((4000.0,) * 3, "discontinuous", "discontinuous", ["end", "interior", "end"]),
        ((4000.0,) * 2, "continuous", "continuous", ["interior", "interior"]),
    ],
)
def test_span_kinds(spans: tuple[float, ...], start: str, end: str, kinds: list[str]) -> None:
    rules = FakeRules()
    design_strip(_strip(spans_mm=spans, start=start, end=end), rules)
    assert [kind for _, kind, _ in rules.calls.deflection] == kinds


def test_coefficient_actions_replace_the_solver() -> None:
    actions = Actions(
        (_info("coefficient.M"),),
        (
            MomentAction("span1", "sagging", 0, None, 10 * KNM, "Table"),
            MomentAction("span2", "sagging", 1, None, 10 * KNM, "Table"),
        ),
        (ShearAction("span1-left", 0, 0, 12 * KN),),
    )
    rules = FakeRules(coefficients=actions)
    steps = design_strip(_strip(), rules).result.steps
    assert not any(s.id.startswith("slab.S1.analysis.") for s in steps)
    assert [(loc, v) for loc, _, v, _ in rules.calls.shear] == [("span1-left", 12 * KN)]


def test_support_bars_get_the_redistribution_and_span_bars_none() -> None:
    solver = FakeRules()
    design_strip(_strip(), solver)
    assert solver.calls.redistribution == {0.0}
    actions = Actions(
        (),
        (
            MomentAction("span1", "sagging", 0, None, 10 * KNM, "Table"),
            MomentAction("span2", "sagging", 1, None, 10 * KNM, "Table"),
            MomentAction("supportB", "hogging", -1, 1, 10 * KNM, "Table"),
        ),
        (),
        -20.0,
    )
    coefficients = FakeRules(coefficients=actions)
    design_strip(_strip(), coefficients)
    # founder: Table 3.12 redistributes the support moments only (was -20 % for every bar)
    assert coefficients.calls.redistribution_at == {
        "span1": 0.0,
        "span2": 0.0,
        "supportB": -20.0,
        "distribution": 0.0,
        "supportA_top": -20.0,
        "supportC_top": -20.0,
    }


def test_thickness_suggestion_is_the_smallest_passing_step() -> None:
    rules = FakeRules(min_d_mm=150.0)  # d = h - 25 - 5 → h 175 gives 145, h 200 gives 170
    design = design_strip(_strip(), rules)
    assert design.result.status == "fail"
    (suggestion,) = design.result.suggestions
    assert (suggestion.field, suggestion.proposed_value) == ("thickness_mm", 200.0)
    failing = {s.id for s in design.result.steps if s.check and s.check.status == "fail"}
    assert set(suggestion.check_ids) == failing
    assert design_strip(_strip(thickness_mm=200.0), rules).result.status == "pass"


def test_grade_suggestion() -> None:
    rules = FakeRules(min_grade_MPa=35.0)
    design = design_strip(_strip(), rules)
    (suggestion,) = design.result.suggestions
    assert (suggestion.field, suggestion.proposed_value) == ("fcu_MPa", 35.0)
    assert suggestion.message == "Use concrete grade C35 (from C30)"
    assert design_strip(_strip(), rules.with_grade(35.0)).result.status == "pass"


def test_passing_design_has_no_suggestions() -> None:
    design = design_strip(_strip(), FakeRules())
    assert design.result.status == "pass" and design.result.suggestions == ()


@pytest.mark.parametrize(
    "changes",
    [
        {"element_id": " "},
        {"spans_mm": ()},
        {"spans_mm": (0.0,)},
        {"thickness_mm": 0.0},
        {"qk_N_per_mm2": -1.0},
        {"cover_mm": -1.0},
    ],
)
def test_bad_inputs_are_refused(changes: dict[str, object]) -> None:
    with pytest.raises(DesignInputError):
        _strip(**changes)


def test_span_loads_per_span_support_and_thickened() -> None:
    loads = (SpanLoad(150.0, 1.5e-3, 2.5e-3), SpanLoad(200.0, 3.5e-3, 2.5e-3))
    strip = _strip(span_loads=loads)
    assert not strip.uniform and _strip().uniform
    assert strip.span(1).thickness_mm == 200.0 and strip.span(1).gk_N_per_mm2 == 3.5e-3
    assert strip.support(1).thickness_mm == 150.0  # the thinner span beside support B
    assert strip.support(2).thickness_mm == 200.0
    thick = strip.thickened(175.0)  # never thins a span
    assert [x.thickness_mm for x in thick.span_loads] == [175.0, 200.0]
    with pytest.raises(DesignInputError):
        _strip(span_loads=loads[:1])
    with pytest.raises(DesignInputError):
        _strip(span_loads=(loads[0], SpanLoad(0.0, 0.0, 0.0)))
