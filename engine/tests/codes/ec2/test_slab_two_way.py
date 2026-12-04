"""EC2 two-way slab rules (spec 19 step 2c, unit 5.2).

Panel 4.0 m × 5.0 m (ly/lx 1.25), h 175, cover 25, C30/37, fyk 500, UK NA, SDL 1.5, qk 2.5
kN/m², 25 kN/m³: gk = 0.175 × 25 + 1.5 = 5.875 kN/m²;
  Expr. (6.10): n = 1.35 × 5.875 + 1.5 × 2.5 = 11.681 kN/m²
  Expr. (6.10a): 1.35 × 5.875 + 1.5 × 0.7 × 2.5 = 10.556; (6.10b): 0.925 × 1.35 × 5.875 +
  1.5 × 2.5 = 11.086 → the worse, 6.10b, governs.
Edges round it B1 (long), B2 (short), B3 (long), B4 (short); B1 and B4 discontinuous.

Most tests run on PLACEHOLDER coefficients (tests/fixtures/two_way_placeholder.py) to
check citations, n, conditions, method, EC2 shear, spacing, crack check, Table 7.4N support
condition and torsion steel; the hand check uses the entered tables.
"""

from dataclasses import replace

import pytest

from engine.calc_trace import CalcStep
from engine.codes.base import CodeSettings
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.codes.ec2.slab import EC2SlabRules
from engine.codes.ec2.slab_two_way import EC2PanelRules
from engine.design.errors import DesignInputError
from engine.design.slab_panel import PanelDesign, PanelEdge, SlabPanel, design_panel
from fixtures.two_way_placeholder import PLACEHOLDER_TABLES

MATERIALS = EC2BeamMaterials(fck_MPa=30.0, fyk_MPa=500.0)
RULES = EC2PanelRules(EC2SlabRules(EC2(), MATERIALS), PLACEHOLDER_TABLES)
GK, QK = 5.875e-3, 2.5e-3
CC = "Concrete Centre, after BS 8110"


def edge(label: str, is_short: bool, gk: float = GK, span: float | None = None) -> PanelEdge:
    if label in ("B1", "B4"):
        return PanelEdge(label, is_short, "discontinuous")
    return PanelEdge(
        label, is_short, "continuous", gk, QK, span or (5000.0 if is_short else 4000.0)
    )


def panel(**changes: object) -> SlabPanel:
    base = SlabPanel(
        "S1",
        4000.0,
        5000.0,
        (edge("B1", False), edge("B2", True), edge("B3", False), edge("B4", True)),
        175.0,
        1.5e-3,
        QK,
        25.0,
        25.0,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def steps(design: PanelDesign) -> dict[str, CalcStep]:
    return {s.id.removeprefix("slab.S1."): s for s in design.result.steps}


def text(step: CalcStep) -> str:
    assert isinstance(step.value, str)
    return step.value


def test_two_way_slabs_are_refused_until_the_tables_are_entered() -> None:
    with pytest.raises(DesignInputError, match=r"Tables 3\.13-3\.15 \(Concrete Centre practice\)"):
        design_panel(panel(), EC2PanelRules(EC2SlabRules(EC2(), MATERIALS), None))


def test_citations_conditions_and_design_load() -> None:
    design = design_panel(panel(), RULES)
    s = steps(design)
    assert text(s["analysis.method"]) == "Restrained panel: two adjacent edges discontinuous"
    assert s["analysis.method"].clause == f"{CC} Table 3.14"
    assert s["analysis.x_span.M"].clause == f"{CC} Table 3.14"
    assert s["analysis.edge_B2.V"].clause == f"{CC} Table 3.15"
    assert s["analysis.two_way.B2.load"].clause == f"{CC} cl. 3.5.3.5"
    assert text(s["analysis.two_way.B2.load"]) == "8.38 vs 8.38 kN/m²: met"  # 5.875 + 2.5
    assert "15 %, practice value" in s["analysis.two_way.B2.load"].title
    n = s["analysis.n"]
    assert n.value == pytest.approx(1.35 * 5.875 + 1.5 * 2.5)
    assert n.clause.startswith("BS EN 1990") and "(6.10)" in n.clause
    # no clause cites BS 8110 itself: only the Concrete Centre's use of its tables
    assert not any("BS 8110-1" in st.clause for st in design.result.steps)


def test_6_10ab_takes_the_worse_expression() -> None:
    rules = EC2PanelRules(
        EC2SlabRules(EC2(CodeSettings(combination_rule="6.10a/b")), MATERIALS), PLACEHOLDER_TABLES
    )
    n = steps(design_panel(panel(), rules))["analysis.n"]
    assert n.value == pytest.approx(0.925 * 1.35 * 5.875 + 1.5 * 2.5)
    assert "(6.10b)" in n.clause


def test_a_failed_condition_falls_back_to_a_simply_supported_panel() -> None:
    edges = (edge("B1", False), edge("B2", True, GK * 1.3), edge("B3", False), edge("B4", True))
    design = design_panel(panel(edges=edges), RULES)
    s = steps(design)
    assert text(s["analysis.two_way.B2.load"]).endswith(": not met")
    assert s["analysis.method"].clause == f"{CC} Table 3.13"
    assert s["analysis.x_span.M"].clause == f"{CC} Table 3.13"
    assert design.warnings == (
        "S1: a restrained-panel condition is not met: span moments for a simply supported "
        "panel, nominal top steel at every edge",
    )
    assert text(s["detailing.corners"]).startswith("corners assumed free to lift")
    assert not any(k.endswith(".torsion") for k in s)
    assert {k for k in s if k.endswith("_top.as_req")} == {
        f"detailing.edge_B{i}_top.as_req" for i in range(1, 5)
    }


def test_shear_is_ved_against_vrd_c_without_links() -> None:
    s = steps(design_panel(panel(), RULES))
    for label in ("B1", "B2", "B3", "B4"):
        ved = s[f"shear.edge_{label}.VEd"]
        assert ved.check is not None and ved.check.comparator == "<="
        assert ved.value == pytest.approx(s[f"analysis.edge_{label}.V"].value)
        assert ved.check.limit == pytest.approx(s[f"shear.edge_{label}.v_rd_c"].value)
    assert s["shear.edge_B1.k"].value == 2.0  # k = 1 + √(200/145) > 2, capped


def test_spacing_at_maximum_moments_and_crack_check_above_200_mm() -> None:
    s = steps(design_panel(panel(), RULES))
    for loc in ("x_span", "y_span", "edge_B2", "edge_B3"):
        assert s[f"detailing.{loc}.spacing_max"].formula == "s ≤ min(2h, 250 mm)"
    assert not any(k.endswith(".crack") for k in s)
    thick = steps(design_panel(panel(thickness_mm=225.0), RULES))
    assert {"detailing.x_span.crack", "detailing.y_span.crack"} <= set(thick)
    assert "Table 7.3N" in thick["detailing.x_span.crack"].formula


@pytest.mark.parametrize(
    ("discontinuous", "k"), [(("B1", "B3", "B4"), 1.0), (("B1", "B4"), 1.3), (("B4",), 1.5)]
)
def test_span_depth_k_follows_the_long_edges(discontinuous: tuple[str, ...], k: float) -> None:
    edges = tuple(
        PanelEdge(e.label, e.is_short, "discontinuous") if e.label in discontinuous else e
        for e in (
            PanelEdge("B1", False, "continuous", GK, QK, 4000.0),
            edge("B2", True),
            edge("B3", False),
            PanelEdge("B4", True, "continuous", GK, QK, 5000.0),
        )
    )
    s = steps(design_panel(panel(edges=edges), RULES))
    assert s["deflection.x_span.K"].value == k
    assert s["deflection.x_span.K"].clause.endswith("Table 7.4N")


def test_corner_torsion_steel() -> None:
    design = design_panel(panel(), RULES)
    s = steps(design)
    mid = max(
        sec.as_req_mm2 or 0.0 for sec in design.sections if sec.action.location.endswith("span")
    )
    assert s["detailing.corner_B4_B1.torsion"].value == pytest.approx(0.75 * mid)
    assert s["detailing.corner_B1_B2.torsion"].value == pytest.approx(0.5 * mid)
    assert s["detailing.corner_B4_B1.torsion"].clause == f"{CC} cl. 3.5.3.5"
    assert s["detailing.corner_B4_B1.extent"].value == pytest.approx(800.0)
    assert "detailing.corner_B2_B3.torsion" not in s


def test_steps_have_unique_ids_and_clauses() -> None:
    design = design_panel(panel(), RULES)
    ids = [s.id for s in design.result.steps]
    assert len(ids) == len(set(ids)) and all(s.clause for s in design.result.steps)


def test_hand_check_with_the_entered_tables() -> None:
    """The same corner panel on the entered tables with EC2 n 11.681 kN/m² (Expr. 6.10):
    n lx² = 186.9 kN·m, n lx = 46.725 kN: βsx+ 0.049 → 9.158; βsx- 0.066 → 12.336;
    βsy+ 0.034 → 6.355; βsy- 0.045 → 8.411 kN·m; βvx cont 0.485 → 22.662 kN."""
    s = steps(design_panel(panel(), EC2PanelRules(EC2SlabRules(EC2(), MATERIALS))))
    n_lx2, n_lx = 11.68125 * 16, 11.68125 * 4
    expected = {
        "analysis.x_span.M": 0.049 * n_lx2,
        "analysis.edge_B3.M": 0.066 * n_lx2,
        "analysis.y_span.M": 0.034 * n_lx2,
        "analysis.edge_B2.M": 0.045 * n_lx2,
        "analysis.edge_B3.V": 0.485 * n_lx,
        "analysis.edge_B1.V": 0.32 * n_lx,
    }
    for key, value in expected.items():
        assert s[key].value == pytest.approx(value, rel=1e-6), key


@pytest.mark.skip(reason="pending: a published EC2 two-way example (book, page) from the founder")
def test_published_two_way_example_interior_panel() -> None:
    """Two published EC2 examples (different edge cases) within 2 %, plus the founder's Excel."""


@pytest.mark.skip(reason="pending: a published EC2 two-way example (book, page) from the founder")
def test_published_two_way_example_corner_panel() -> None:
    """Second published example: a corner panel (two adjacent edges discontinuous)."""


@pytest.mark.skip(reason="pending: the founder's Excel slab sheet (two-way)")
def test_founder_excel_two_way_panel() -> None:
    """Second source for both examples: the founder's Excel slab sheet."""
