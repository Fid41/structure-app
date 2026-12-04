"""Two-way panel orchestration (spec 19 step 2b) with a stand-in code.

`FakePanelRules` takes its coefficients from the PLACEHOLDER tables (not code values) and
`FakeRules` (from the strip tests) designs the sections: As = M / (360 d). The panel is
4 m × 5 m (ly/lx 1.25), edges round it B1 (long), B2 (short), B3 (long), B4 (short); B1 and
B4 discontinuous, so the case is "two adjacent edges discontinuous". n = 10 kN/m².
"""

from dataclasses import dataclass, field, replace
from typing import Self

import pytest

from design.test_slab_strip import FakeRules, _info
from engine.calc_trace import CalcStep
from engine.codes.shared import two_way_coefficients as tw
from engine.design.errors import DesignInputError
from engine.design.slab_panel import (
    PanelBasis,
    PanelDesign,
    PanelEdge,
    SlabPanel,
    design_panel,
)
from engine.design.slab_strip import Steps
from fixtures.two_way_placeholder import PLACEHOLDER_TABLES

N_PER_MM2 = 0.01  # 10 kN/m²
LX, LY = 4000.0, 5000.0


@dataclass
class FakePanelRules:
    strip_rules: FakeRules = field(default_factory=FakeRules)
    restrained: bool = True
    torsion_calls: list[tuple[str, int, float, float]] = field(default_factory=list)

    def with_grade(self, grade_MPa: float) -> Self:
        return replace(self, strip_rules=self.strip_rules.with_grade(grade_MPa))

    def basis(self, panel: SlabPanel, gk_N_per_mm2: float) -> PanelBasis:
        short = sum(e.condition == "discontinuous" for e in panel.edges if e.is_short)
        long_ = sum(e.condition == "discontinuous" for e in panel.edges) - short
        coefficients = (
            tw.restrained(PLACEHOLDER_TABLES, tw.panel_case_name(short, long_), panel.ratio)
            if self.restrained
            else tw.simply_supported(PLACEHOLDER_TABLES, panel.ratio)
        )
        warnings = () if self.restrained else ("S1: simply supported",)
        return PanelBasis(
            (_info("basis"),),
            self.restrained,
            N_PER_MM2,
            coefficients,
            "Mtab",
            "Vtab",
            warnings,
            -20.0,
        )

    def torsion(
        self,
        panel: SlabPanel,
        corner: str,
        discontinuous_edges: int,
        mid_as_mm2: float,
        d_mm: float,
        redistribution_percent: float,
    ) -> Steps:
        self.torsion_calls.append((corner, discontinuous_edges, mid_as_mm2, d_mm))
        return (_info(f"{corner}.torsion"),)


def edges(*discontinuous: str) -> tuple[PanelEdge, ...]:
    def edge(label: str, is_short: bool) -> PanelEdge:
        if label in discontinuous:
            return PanelEdge(label, is_short, "discontinuous")
        return PanelEdge(label, is_short, "continuous", 0.005, 0.0025, LY if is_short else LX)

    return (edge("B1", False), edge("B2", True), edge("B3", False), edge("B4", True))


def panel(**changes: object) -> SlabPanel:
    base = SlabPanel(
        "S1",
        LX,
        LY,
        edges("B1", "B4"),
        200.0,
        0.0015,
        0.0025,
        24.0,
        25.0,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def run(p: SlabPanel | None = None, **rules: object) -> tuple[PanelDesign, FakePanelRules]:
    r = FakePanelRules(**rules)  # type: ignore[arg-type]
    return design_panel(p or panel(), r), r


def step(design: PanelDesign, key: str) -> CalcStep:
    return next(s for s in design.result.steps if s.id == f"slab.S1.{key}")


def section(design: PanelDesign, location: str) -> tuple[float, float, float]:
    s = next(s for s in design.sections if s.action.location == location)
    assert s.bars is not None and s.as_req_mm2 is not None
    return s.d_mm, s.bars.diameter_mm, s.as_req_mm2


def test_moments_are_beta_n_lx_squared_with_hogging_only_at_continuous_edges() -> None:
    design, _ = run()
    # placeholder β at ly/lx 1.25: βsx 0.05, βsx,neg 0.0625, βsy 0.03, βsy,neg 0.04
    expected = {"x_span": 0.05, "y_span": 0.03, "edge_B3": 0.0625, "edge_B2": 0.04}
    for loc, beta in expected.items():
        m = step(design, f"analysis.{loc}.M")
        assert m.value == pytest.approx(beta * 10 * 4.0**2)
        assert m.clause == "Mtab" and m.formula == "M = β n lx²"
    faces = {s.action.location: s.action.face for s in design.sections}
    assert faces == {
        "x_span": "sagging",
        "y_span": "sagging",
        "edge_B2": "hogging",
        "edge_B3": "hogging",
    }


def test_short_span_bars_are_the_outer_layer() -> None:
    design, _ = run()
    outer = max(section(design, loc)[1] for loc in ("x_span", "edge_B3"))
    for loc in ("x_span", "edge_B3"):
        d, phi, _ = section(design, loc)
        assert d == 200 - 25 - phi / 2
    for loc in ("y_span", "edge_B2"):
        d, phi, _ = section(design, loc)
        assert d == 200 - 25 - outer - phi / 2
        assert step(design, f"geometry.{loc}.d").formula == "d = h - c - φx - φ/2"
    assert step(design, "geometry.x_span.d").formula == "d = h - c - φ/2"


def test_shears_use_the_edge_coefficient_and_the_steel_there() -> None:
    design, rules = run()
    calls = {loc: (d, v) for loc, d, v, _ in rules.strip_rules.calls.shear}
    # βvx,disc 0.25, βvy,cont 0.35, βvx,cont 0.35, βvy,disc 0.25 at ly/lx 1.25
    betas = {"edge_B1": 0.25, "edge_B2": 0.35, "edge_B3": 0.35, "edge_B4": 0.25}
    sources = {"edge_B1": "x_span", "edge_B2": "edge_B2", "edge_B3": "edge_B3", "edge_B4": "y_span"}
    for loc, beta in betas.items():
        d, v = calls[loc]
        assert v == pytest.approx(beta * N_PER_MM2 * 1000 * LX)
        assert d == section(design, sources[loc])[0]
        assert step(design, f"analysis.{loc}.V").clause == "Vtab"
    assert step(design, "analysis.edge_B2.V").title == "Shear at continuous edge B2 (βvy)"


@pytest.mark.parametrize(
    ("discontinuous", "kind"), [(("B1", "B3"), "simple"), (("B1",), "end"), ((), "interior")]
)
def test_span_depth_on_lx_by_the_long_edges(discontinuous: tuple[str, ...], kind: str) -> None:
    _, rules = run(panel(edges=edges(*discontinuous)))
    assert rules.strip_rules.calls.deflection == [("x_span", kind, "x_span")]


def test_nominal_top_at_discontinuous_edges_and_torsion_at_their_corners() -> None:
    design, rules = run()
    _, _, x_as = section(design, "x_span")
    _, _, y_as = section(design, "y_span")
    nominal = {loc: span for loc, span, _ in rules.strip_rules.calls.nominal}
    assert nominal == {"edge_B1": LX, "edge_B4": LY}
    assert [(c, n) for c, n, *_ in rules.torsion_calls] == [
        ("corner_B1_B2", 1),
        ("corner_B3_B4", 1),
        ("corner_B4_B1", 2),
    ]
    d_x = section(design, "x_span")[0]
    assert {(a, d) for *_, a, d in rules.torsion_calls} == {(max(x_as, y_as), d_x)}
    assert rules.strip_rules.calls.redistribution == {-20.0}


def test_interior_panel_has_no_torsion_steel() -> None:
    _, rules = run(panel(edges=edges()))
    assert rules.torsion_calls == [] and rules.strip_rules.calls.nominal == []


def test_simply_supported_fallback() -> None:
    design, rules = run(restrained=False)
    assert {s.action.location for s in design.sections} == {"x_span", "y_span"}
    # Table 3.13 placeholder at 1.25: αsx 0.075, αsy 0.045
    assert step(design, "analysis.x_span.M").value == pytest.approx(0.075 * 10 * 16)
    assert step(design, "analysis.y_span.M").value == pytest.approx(0.045 * 10 * 16)
    assert {loc for loc, *_ in rules.strip_rules.calls.nominal} == {
        "edge_B1",
        "edge_B2",
        "edge_B3",
        "edge_B4",
    }
    shears = {loc: v for loc, _, v, _ in rules.strip_rules.calls.shear}
    assert shears["edge_B2"] == pytest.approx(0.25 * N_PER_MM2 * 1000 * LX)  # discontinuous
    assert rules.torsion_calls == []
    corners = step(design, "detailing.corners")
    assert corners.value == "corners assumed free to lift; corner cracking possible"
    assert corners.check is None
    assert design.warnings == ("S1: simply supported",)


def test_steps_have_unique_ids_and_bar_labels() -> None:
    design, _ = run()
    ids = [s.id for s in design.result.steps]
    assert len(ids) == len(set(ids))
    assert step(design, "loads.gk").value == pytest.approx(1.5 + 0.2 * 24)
    assert set(design.result.reinforcement) == {"x_span", "y_span", "edge_B2", "edge_B3"}


def test_a_failing_panel_gets_a_verified_thickness_suggestion() -> None:
    design, _ = run(strip_rules=FakeRules(min_d_mm=175.0))
    assert design.result.status == "fail"
    (s,) = design.result.suggestions
    # y sections are the inner layer: d = h - 25 - 10 - 5 ≥ 175 → h ≥ 215 → 225 (25 mm steps)
    assert (s.field, s.proposed_value) == ("thickness_mm", 225.0)
    passed, _ = run(panel(thickness_mm=225.0), strip_rules=FakeRules(min_d_mm=175.0))
    assert passed.result.status == "pass"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"lx_mm": 6000.0}, "lx is the shorter span"),
        ({"ly_mm": 8100.0}, r"ly/lx = 2.02 > 2: design as a one-way strip"),
        (
            {"edges": (PanelEdge("B1", False, "discontinuous"),) * 2 + edges()[2:]},
            "short and long alternating",
        ),
        (
            {"edges": (*edges()[:3], PanelEdge("B1", True, "continuous"))},
            "labels must differ",
        ),
        ({"thickness_mm": 0.0}, "thickness"),
    ],
)
def test_panel_inputs_are_checked(changes: dict[str, object], message: str) -> None:
    with pytest.raises(DesignInputError, match=message):
        panel(**changes)
