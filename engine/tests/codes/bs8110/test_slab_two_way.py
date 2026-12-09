"""BS 8110 two-way slab rules (spec 19 step 2b, unit 5.2).

Panel 4.0 m × 5.0 m (ly/lx 1.25), h 175, cover 25, C30, fy 460, SDL 1.5, qk 2.5 kN/m²,
24 kN/m³: gk = 0.175 × 24 + 1.5 = 5.7, n = 1.4 × 5.7 + 1.6 × 2.5 = 11.98 kN/m². Edges round
it B1 (long), B2 (short), B3 (long), B4 (short); B1 and B4 discontinuous.

Most tests run on PLACEHOLDER coefficients (tests/fixtures/two_way_placeholder.py) to
check conditions, method choice, citations, spacing column and torsion steel; the hand
checks use the entered BS 8110-1 Tables 3.13-3.15 (docs/verification/bs8110-tables.md).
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
from engine.codes.bs8110.slab_two_way import BS8110PanelRules
from engine.design.errors import DesignInputError
from engine.design.slab_panel import PanelDesign, PanelEdge, SlabPanel, design_panel
from fixtures.two_way_placeholder import PLACEHOLDER_TABLES

CODE = BS8110()
SLAB = BS8110SlabRules(CODE, BeamMaterials(fcu_MPa=30.0, fy_MPa=460.0))
RULES = BS8110PanelRules(SLAB, PLACEHOLDER_TABLES)
GK, QK = 5.7e-3, 2.5e-3  # the panel's own characteristic loads, N/mm²


def edge(label: str, is_short: bool, gk: float = GK, span: float | None = None) -> PanelEdge:
    if label in ("B1", "B4"):
        return PanelEdge(label, is_short, "discontinuous")
    own = 5000.0 if is_short else 4000.0
    return PanelEdge(label, is_short, "continuous", gk, QK, span or own)


def panel(**changes: object) -> SlabPanel:
    base = SlabPanel(
        "S1",
        4000.0,
        5000.0,
        (edge("B1", False), edge("B2", True), edge("B3", False), edge("B4", True)),
        175.0,
        1.5e-3,
        QK,
        24.0,
        25.0,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def steps(design: PanelDesign) -> dict[str, CalcStep]:
    return {s.id.removeprefix("slab.S1."): s for s in design.result.steps}


def text(step: CalcStep) -> str:
    assert isinstance(step.value, str)
    return step.value


def with_b2(gk: float = GK, span: float | None = None) -> SlabPanel:
    edges = (edge("B1", False), edge("B2", True, gk, span), edge("B3", False), edge("B4", True))
    return panel(edges=edges)


def test_two_way_slabs_are_refused_until_the_tables_are_entered() -> None:
    with pytest.raises(DesignInputError, match=r"Tables 3\.13-3\.15, which are not entered"):
        design_panel(panel(), BS8110PanelRules(SLAB, None))


def test_conditions_are_printed_and_a_restrained_panel_uses_table_3_14() -> None:
    s = steps(design_panel(panel(), RULES))
    load = s["analysis.two_way.B2.load"]
    assert load.value == "8.20 vs 8.20 kN/m²: met"
    assert "practice value" in load.title
    assert s["analysis.two_way.B2.span"].value == "5000 vs 5000 mm: met"
    assert s["analysis.two_way.B3.span"].value == "4000 vs 4000 mm: met"
    assert text(s["analysis.two_way.corners"]).startswith("met")
    assert "B1" not in {k.split(".")[2] for k in s if k.startswith("analysis.two_way.B")}
    conditions = [
        k for k in s if k.startswith("analysis.two_way.") and k != "analysis.two_way.ratio"
    ]
    assert len(conditions) == 5 and all("cl. 3.5.3.5" in s[k].clause for k in conditions)
    method = s["analysis.method"].value
    assert method == "Table 3.14 restrained panel: two adjacent edges discontinuous"
    assert s["analysis.n"].value == pytest.approx(11.98)
    assert s["analysis.two_way.ratio"].value == pytest.approx(1.25)
    assert "Table 3.14" in s["analysis.x_span.M"].clause
    assert "Table 3.15" in s["analysis.edge_B2.V"].clause
    assert "BS 8110-1:1997" in s["analysis.x_span.M"].clause
    # placeholder βsx 0.05 at ly/lx 1.25: wiring only, not a code value
    assert s["analysis.x_span.M"].value == pytest.approx(0.05 * 11.98 * 4.0**2)


@pytest.mark.parametrize(
    ("b2", "met"),
    [
        ({"gk": GK + 0.2 * (GK + QK)}, False),
        ({"span": 5000.0 * 1.16}, False),
        ({"span": 5000.0 * 1.14}, True),
        ({"span": 5000.0 * 0.86}, True),
        ({"span": 5000.0 * 0.84}, False),
    ],
)
def test_each_condition_decides_the_method(b2: dict[str, float], met: bool) -> None:
    design = design_panel(with_b2(**b2), RULES)
    s = steps(design)
    if met:
        assert text(s["analysis.method"]).startswith("Table 3.14")
        assert design.warnings == ()
    else:
        assert text(s["analysis.method"]).startswith("Table 3.13 simply supported")
        assert design.warnings == (
            "S1: a cl. 3.5.3.5 condition is not met: span moments from Table 3.13 (simply "
            "supported), nominal top steel at every edge",
        )
        assert {sec.action.location for sec in design.sections} == {"x_span", "y_span"}
        assert text(s["detailing.corners"]).startswith("corners assumed free to lift")
        assert not any(k.endswith(".torsion") for k in s)


def test_load_condition_limit_is_15_percent_of_gk_plus_qk() -> None:
    own = GK + QK
    met = steps(design_panel(with_b2(gk=GK + 0.149 * own), RULES))
    assert text(met["analysis.two_way.B2.load"]).endswith(": met")
    failed = steps(design_panel(with_b2(gk=GK + 0.151 * own), RULES))
    assert failed["analysis.two_way.B2.load"].value == "9.44 vs 8.20 kN/m²: not met"


def test_a_continuous_edge_needs_the_adjacent_panel() -> None:
    edges = (
        edge("B1", False),
        PanelEdge("B2", True, "continuous"),
        edge("B3", False),
        edge("B4", True),
    )
    with pytest.raises(DesignInputError, match="edge B2 needs the adjacent panel's loads and span"):
        design_panel(panel(edges=edges), RULES)


def test_spacing_uses_the_table_3_28_0_percent_column() -> None:
    # no redistribution of Table 3.14 moments (cl. 3.5.3.5 rule 2; was the -20 % column)
    s = steps(design_panel(panel(), RULES))
    spacing = [v for k, v in s.items() if k.endswith(".spacing_max")]
    assert spacing and all("Table 3.28 at 0 % redistribution" in v.formula for v in spacing)


def test_corner_torsion_steel() -> None:
    design = design_panel(panel(), RULES)
    s = steps(design)
    mid = max(
        sec.as_req_mm2 or 0.0 for sec in design.sections if sec.action.location.endswith("span")
    )
    both, one = s["detailing.corner_B4_B1.torsion"], s["detailing.corner_B1_B2.torsion"]
    assert both.value == pytest.approx(0.75 * mid)
    assert one.value == pytest.approx(0.5 * mid)
    assert both.title == "Corner torsion steel (both edges discontinuous)"
    assert "cl. 3.5.3.5" in both.clause
    assert s["detailing.corner_B4_B1.extent"].value == pytest.approx(800.0)
    assert s["detailing.corner_B4_B1.bars"].title == "Torsion bars per metre"
    assert "detailing.corner_B2_B3.torsion" not in s  # both edges continuous


def test_steps_have_unique_ids_and_clauses() -> None:
    design = design_panel(panel(), RULES)
    ids = [s.id for s in design.result.steps]
    assert len(ids) == len(set(ids))
    assert all(s.clause for s in design.result.steps)


def test_hand_check_with_the_entered_tables() -> None:
    """Founder-style hand check on BS 8110-1 Tables 3.14 / 3.15 (docs/verification/
    bs8110-tables.md), worked here, not by an engineer: corner panel (case 4), ly/lx 1.25
    (midway between the 1.2 and 1.3 columns), n 11.98 kN/m², lx 4 m, n lx² = 191.68 kN·m:
      βsx+ (0.047 + 0.051)/2 = 0.049 → 9.392; βsx- (0.063 + 0.069)/2 = 0.066 → 12.651;
      βsy+ 0.034 → 6.517; βsy- 0.045 → 8.626 kN·m;
      n lx = 47.92 kN: βvx cont (0.47 + 0.50)/2 = 0.485 → 23.241; βvx disc (0.31 + 0.33)/2
      = 0.32 → 15.334; βvy cont 0.40 → 19.168; βvy disc 0.26 → 12.459 kN."""
    s = steps(design_panel(panel(), BS8110PanelRules(SLAB)))
    expected = {
        "analysis.x_span.M": 9.39232,
        "analysis.edge_B3.M": 12.65088,
        "analysis.y_span.M": 6.51712,
        "analysis.edge_B2.M": 8.6256,
        "analysis.edge_B1.V": 15.3344,
        "analysis.edge_B3.V": 23.2412,
        "analysis.edge_B2.V": 19.168,
        "analysis.edge_B4.V": 12.4592,
    }
    for key, value in expected.items():
        assert s[key].value == pytest.approx(value, rel=1e-6), key


def test_hand_check_table_3_13_fallback() -> None:
    """A failed condition: Table 3.13 at ly/lx 1.25: αsx (0.084 + 0.093)/2 = 0.0885 →
    16.964, αsy (0.059 + 0.055)/2 = 0.057 → 10.926 kN·m; shears as case 9: βvx (0.39 +
    0.41)/2 = 0.40 → 19.168, βvy 0.33 → 15.814 kN."""
    s = steps(design_panel(with_b2(span=5000.0 * 1.2), BS8110PanelRules(SLAB)))
    assert s["analysis.x_span.M"].value == pytest.approx(16.96368, rel=1e-6)
    assert s["analysis.y_span.M"].value == pytest.approx(10.92576, rel=1e-6)
    assert s["analysis.edge_B1.V"].value == pytest.approx(19.168, rel=1e-6)
    assert s["analysis.edge_B2.V"].value == pytest.approx(15.8136, rel=1e-6)


@pytest.mark.skip(
    reason="pending: a published BS 8110 two-way example (book, page) from the founder"
)
def test_published_two_way_example_interior_panel() -> None:
    """Two published examples (different edge cases) within 2 %, plus the founder's Excel."""


@pytest.mark.skip(
    reason="pending: a published BS 8110 two-way example (book, page) from the founder"
)
def test_published_two_way_example_corner_panel() -> None:
    """Second published example: a corner panel (two adjacent edges discontinuous)."""


# Founder's Excel sheet docs/verification/RC_Design_BS8110.xlsx, sheet "Slab Design", as
# saved (cells E9-E22): two-way restrained, case 4, lx 4, ly 5 m, h 150, c 25, fcu 25,
# fy 460, gk 1.5 + self-weight 3.6, qk 2.0; the sheet uses 0.95 fy, so "1997 original".
EXCEL_CASE_1 = {  # cell: value (cached results of the saved sheet)
    "analysis.x_span.M": 8.10656,  # E43 Msx
    "analysis.edge_B3.M": 10.91904,  # E44 Msx-
    "analysis.y_span.M": 5.62496,  # E45 Msy
    "analysis.edge_B2.M": 7.4448,  # E46 Msy-
    "analysis.edge_B3.V": 20.0596,  # E48 V = max(βvx, βvy) n lx
    "flexure.x_span.K": 0.0228983,  # E54, d 119
    "flexure.x_span.As": 164.0909,  # E56
    "flexure.y_span.K": 0.0192900,  # E65, d 108 (Y12 outer + Y10 inner)
    "flexure.y_span.As": 125.4558,  # E67
    "flexure.edge_B3.K": 0.0308426,  # E76, d 119
    "flexure.edge_B3.As": 221.0204,  # E78
}
EXCEL_CASE_1_VC = 0.5541463  # E88, at the sheet's adopted T12 @ 350 = 323.1 mm²/m (E62)
EXCEL_CASE_1_AS_PROV = 1000 * math.pi * 12**2 / 4 / 350


def test_founder_excel_two_way_panel() -> None:
    """Moments, V, K and As within 2 % of the sheet; bar choices are not compared (the
    sheet fixes T12 / T10 and widens the spacing). The engine uses one bar size per panel,
    so Y12 is given for both layers: the long-span d is 107 (sheet 108 with an inner T10),
    K +1.9 %, As +0.7 %. As differs by -0.25 % elsewhere: fy/1.05 = 0.9524 fy vs 0.95 fy.
    vc depends on the steel provided: the engine's Y12 @ 300 (spacing ≤ 300 mm) against the
    sheet's T12 @ 350, so vc is checked as the sheet's formula at the engine's As,prov."""
    code = BS8110(CodeSettings(edition=BS8110Edition.ORIGINAL_1997.value))
    rules = BS8110PanelRules(BS8110SlabRules(code, BeamMaterials(fcu_MPa=25.0, fy_MPa=460.0)))
    gk, qk = 1.5e-3 + 0.150 * 24 * 1e-3, 2.0e-3
    edges = (
        PanelEdge("B1", False, "discontinuous"),
        PanelEdge("B2", True, "continuous", gk, qk, 5000.0),
        PanelEdge("B3", False, "continuous", gk, qk, 4000.0),
        PanelEdge("B4", True, "discontinuous"),
    )
    excel = SlabPanel(
        "S1", 4000.0, 5000.0, edges, 150.0, 1.5e-3, qk, 24.0, 25.0, bar_sizes_mm=(12.0,)
    )
    s = steps(design_panel(excel, rules))
    assert s["analysis.n"].value == pytest.approx(10.34, rel=1e-9)  # E28
    for key, value in EXCEL_CASE_1.items():
        assert s[key].value == pytest.approx(value, rel=0.02), key
    for key in ("x_span", "edge_B3"):
        assert s[f"geometry.{key}.d"].value == 119.0  # E53, E75
    as_prov = s["detailing.edge_B3.as_prov"].value
    assert isinstance(as_prov, float)
    sheet_vc_at_engine_steel = EXCEL_CASE_1_VC * (as_prov / EXCEL_CASE_1_AS_PROV) ** (1 / 3)
    assert s["shear.edge_B3.vc"].value == pytest.approx(sheet_vc_at_engine_steel, rel=1e-6)
