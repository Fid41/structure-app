"""Strap footings (spec 22 step 2c). Hand calcs by Claude (not an engineer), worked separately
from the engine.

C1 300 × 300 at the boundary (Gk 400, Qk 150 kN), C2 300 × 300 interior (Gk 600, Qk 200 kN),
l = 4.0 m, soil 150 kN/m² gross, γs 18, D 1.2 m, γc 24; BS 8110 ULS 1.4Gk + 1.6Qk (P1 800 kN).
Boundary pad flush: x1 = 0.150 m; with L1 = 2.450 m, e = 1.225 - 0.150 = 1.075 m:
  R1 (Gk + Qk) = 550 × 4.0 / (4.0 - 1.075) = 752.14 kN; R1 (Gk) = 400 × 4 / 2.925 = 547.01 kN.
  Bearing (h 350): w = 0.35 × 24 + 0.85 × 18 = 23.7 kN/m²; q = 752.14 / 2.45² + 23.7 = 149.0
  ≤ 150; at L1 2.400 (e 1.050): R1 = 2200 / 2.95 = 745.76 kN, B needed = 745.76 / (2.4 ×
  126.3) = 2.460 m > 2.400, so 2.450 is the first L1 needing no more width than L1.
Strap 300 × 600: g = 0.3 × 0.6 × 24 × 1.4 = 6.048 kN/m from L1 to C2's face (x 4.000 m),
  1.550 m, lever to C2 4.150 - (2.450 + 4.000)/2 = 0.925 m: ULS R1 = (800 × 4.0 + 6.048 ×
  1.55 × 0.925) / 2.925 = 1096.98 kN, w = R1 / L1 = 447.75 kN/m. Zero shear x0 = 800 / 447.75
  = 1.787 m: M_hog = 447.75 × 1.787² / 2 - 800 × (1.787 - 0.150) = 594.69 kN·m. Largest |V|
  from C1's inner face (x 0.300): 447.75 × 0.3 - 800 = -665.68 kN.
"""

import pytest
from pydantic import ValidationError

from engine.analysis.dependencies import input_hashes
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.bs8110.code import BS8110
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.design.beam_sections import Detailing
from engine.design.combined import CombinedColumn
from engine.design.pad import PadLoads, PadSoil
from engine.design.pad_rules import PadRequest, _BS8110Pads, _EC2Pads
from engine.design.quick_beam_codes import BS8110BeamInputs, EC2BeamInputs
from engine.design.strap import StrapInputs, design_strap, forces, hogging, r1, shear
from engine.model.elements import BoundarySide, Column, Foundation
from engine.model.geometry import Grid, GridLine, GridLineRef, Node
from engine.model.project import Project, revalidated
from engine.validation.rules import validate
from model.test_foundations import base

REL = 1e-3
CODE = BS8110()
PADS = _BS8110Pads(CODE, BeamMaterials(30, 460), (24.0, 50.0, (12.0, 16.0, 20.0, 25.0), "Y"))
BEAMS = BS8110BeamInputs(30, 460, 460, "moderate")
DETAILING = Detailing(50, 10, 2, 20, 20, 12, "Y", 25)
SOIL = PadSoil("SP1", "Clay", 150, "gross", 18, 1200)


def column(cid: str, gk: float, qk: float, my_kNm: float = 0.0) -> CombinedColumn:
    uls = (("1.4Gk + 1.6Qk", (1.4 * gk + 1.6 * qk) * 1e3),)
    return CombinedColumn(cid, 300, 300, PadLoads(gk * 1e3, qk * 1e3, uls, 0, my_kNm * 1e6))


def inputs(
    spacing_mm: float = 4000,
    beam: tuple[float | None, float | None] = (None, None),
    my_kNm: float = 0.0,
    pad_h: float | None = None,
) -> StrapInputs:
    return StrapInputs(
        "F1",
        column("C1", 400, 150, my_kNm),
        column("C2", 600, 200),
        spacing_mm,
        SOIL,
        24,
        (1.4,),
        300,
        (None, None, pad_h),
        beam,
    )


def test_boundary_reaction_both_sls_cases() -> None:
    i = inputs()
    assert r1(i, 2450, 550e3, 0) / 1e3 == pytest.approx(752.14, rel=REL)
    assert r1(i, 2450, 400e3, 0) / 1e3 == pytest.approx(547.01, rel=REL)
    d = design_strap(i, CODE, PADS, BEAMS, DETAILING)
    steps = {s.id: s for s in d.steps}
    assert steps["foundation.F1.strap.sls1.R1"].value == pytest.approx(752.14, rel=REL)
    assert steps["foundation.F1.strap.sls2.R1"].value == pytest.approx(547.01, rel=REL)
    assert steps["foundation.F1.strap.geometry"].value == pytest.approx(1075)


def test_boundary_pad_is_the_first_l1_needing_no_more_width_than_l1() -> None:
    d = design_strap(inputs(), CODE, PADS, BEAMS, DETAILING)
    l1, b1, h1 = d.pads[0]
    assert (l1, b1) == (2450, 2450)
    assert 752.14 / (l1 / 1e3) ** 2 + (h1 * 24 + (1200 - h1) * 18) / 1e3 <= 150
    assert 745.76 / (2.4 * (150 - 23.7)) > 2.4  # L1 2.400 needs a wider pad
    assert d.status == "pass"


def test_interior_pad_takes_p2_without_relief() -> None:
    d = design_strap(inputs(), CODE, PADS, BEAMS, DETAILING)
    direct, size = PADS.design(
        PadRequest(
            "F1.interior",
            column("C2", 600, 200).loads,
            SOIL,
            (300, 300),
            (None, None, None),
            (None, None),
        )
    )
    assert d.pads[1] == size
    ids = {s.id for s in d.steps}
    assert {s.id for s in direct.steps} <= ids


def test_strap_moment_and_shear_hand_calc() -> None:
    i = inputs(beam=(300, 600))
    fs = forces(i, 2450, 300, 600)
    assert fs[0].r1_N / 1e3 == pytest.approx(1096.98, rel=REL)
    _, x, m = hogging(fs)
    assert x == pytest.approx(1787, rel=REL)
    assert m / 1e6 == pytest.approx(594.69, rel=REL)
    _, xv, v = shear(fs, 300)
    assert xv == 300 and v / 1e3 == pytest.approx(665.68, rel=REL)
    d = design_strap(i, CODE, PADS, BEAMS, DETAILING)
    steps = {s.id: s for s in d.steps}
    assert steps["foundation.F1.strap.M"].value == pytest.approx(594.69, rel=REL)
    assert steps["foundation.F1.strap.V"].value == pytest.approx(665.68, rel=REL)
    assert any(s.id.startswith("beam.F1.strap") for s in d.steps)  # beam rules used


def test_strap_shallower_than_the_pad_fails_stiffness() -> None:
    d = design_strap(inputs(beam=(300, 300), pad_h=400), CODE, PADS, BEAMS, DETAILING)
    stiffness = next(s for s in d.steps if s.id == "foundation.F1.strap.stiffness")
    assert stiffness.check is not None and stiffness.check.status == "fail"
    assert d.status == "fail"


def test_column_moments_only_increase_r1() -> None:
    for my in (50.0, -50.0):
        i = inputs(my_kNm=my)
        assert r1(i, 2450, 550e3, 0) / 1e3 == pytest.approx((550 * 4 + 50) / 2.925, rel=REL)


def test_pads_that_meet_fail_with_a_combined_footing_message() -> None:
    d = design_strap(inputs(spacing_mm=2600), CODE, PADS, BEAMS, DETAILING)
    gap = next(s for s in d.steps if s.id == "foundation.F1.strap.gap")
    assert gap.check is not None and gap.check.status == "fail"
    assert "combined footing" in gap.title


def test_ec2_strap_designs_with_its_own_rules() -> None:
    code = EC2()
    pads = _EC2Pads(code, EC2BeamMaterials(30, 500), (25.0, 50.0, (12.0, 16.0, 20.0, 25.0), "Y"))
    beams = EC2BeamInputs(30, 500, 500)
    i = StrapInputs(
        "F1", column("C1", 400, 150), column("C2", 600, 200), 4000, SOIL, 25, (1.35,), 300
    )
    d = design_strap(i, code, pads, beams, DETAILING)
    assert d.status == "pass"
    assert not any("BS 8110" in s.clause for s in d.steps)
    assert d.pads[0][0] == d.pads[0][1]  # B1 = L1


def given(
    pad: tuple[float | None, float | None, float | None] = (None, None, None),
    interior: tuple[float | None, float | None, float | None] = (None, None, None),
) -> StrapInputs:
    i = inputs()
    return StrapInputs(
        i.element_id,
        i.boundary,
        i.interior,
        i.spacing_mm,
        i.soil,
        i.concrete_unit_weight_kN_per_m3,
        i.dead_factors,
        i.min_gap_mm,
        pad,
        given_interior_mm=interior,
    )


def bearing_passes(d: object) -> bool:
    steps = d.steps  # type: ignore[attr-defined]
    return not any(
        s.check is not None and s.check.status == "fail" and ".boundary.sizing." in s.id
        for s in steps
    )


def test_given_l1_is_used_as_given() -> None:
    d = design_strap(given((2600, None, None)), CODE, PADS, BEAMS, DETAILING)
    assert d.pads[0][0] == 2600 and d.pads[0][1] >= 2600  # B1 ≥ L1


def test_given_b1_is_kept_and_l1_is_the_first_passing() -> None:
    """B1 2600 (was overwritten by max(B, L1) and ended the search at L1 = B1)."""
    d = design_strap(given((None, 2600, None)), CODE, PADS, BEAMS, DETAILING)
    l1, b1, _ = d.pads[0]
    assert b1 == 2600 and l1 < 2450  # a wider pad needs a shorter L1
    assert d.status == "pass"
    shorter = design_strap(given((l1 - 50, 2600, None)), CODE, PADS, BEAMS, DETAILING)
    assert not bearing_passes(shorter)  # one 50 mm step less fails


def test_given_b1_smaller_than_l1_is_kept_and_checked() -> None:
    d = design_strap(given((2450, 2000, None)), CODE, PADS, BEAMS, DETAILING)
    assert d.pads[0][:2] == (2450, 2000)  # checked, not replaced (B1 ≥ L1 is the design's rule)
    assert not bearing_passes(d) and d.status == "fail"


def test_given_thickness_is_the_boundary_pads() -> None:
    d = design_strap(given((None, None, 450)), CODE, PADS, BEAMS, DETAILING)
    assert d.pads[0][2] == 450
    assert d.beam_mm[1] >= 450  # strap at least the pad thickness


def test_interior_pad_overrides_are_checked_not_replaced() -> None:
    d = design_strap(given(interior=(2000, 2000, 300)), CODE, PADS, BEAMS, DETAILING)
    assert d.pads[1] == (2000, 2000, 300)
    assert d.status == "fail"  # 800 + self-weight on 4 m² > 150 kN/m²


# --- model -----------------------------------------------------------------------------------


def strap(*supports: str) -> Foundation:
    return Foundation(id="F1", foundation_type="strap", supports=supports, soil_ref="SP1")


def flagged(side: BoundarySide | None) -> Column:
    return Column(
        id="C1", node="N1", storey_from="GF", storey_to="L1", b_mm=300, h_mm=300, boundary_side=side
    )


def with_c1(project: Project, c1: Column, *extra: Foundation) -> Project:
    elements = tuple(c1 if e.id == "C1" else e for e in project.elements)
    return revalidated(project.model_copy(update={"elements": (*elements, *extra)}))


def test_strap_needs_a_flagged_boundary_column_facing_away() -> None:
    p = base()
    assert with_c1(p, flagged("-x"), strap("C1", "C2"))  # boundary at -x, strap runs +x
    with pytest.raises(ValidationError, match="needs C1 at a site boundary"):
        with_c1(p, flagged(None), strap("C1", "C2"))
    with pytest.raises(ValidationError, match="must run away from the boundary"):
        with_c1(p, flagged("+x"), strap("C1", "C2"))
    with pytest.raises(ValidationError, match="must run away from the boundary"):
        with_c1(p, flagged("-y"), strap("C1", "C2"))  # 90° off the normal
    with pytest.raises(ValidationError, match="strap footing sits under"):
        with_c1(p, flagged("-x"), strap("C1", "C2", "C3"))


def test_boundary_side_is_in_the_axes_of_the_columns_grid() -> None:
    import math

    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    grid = Grid(
        id="G1",
        grid_type="skewed",
        angle_deg=30,
        lines=(
            GridLine(label="A", axis="x", offset_mm=0),
            GridLine(label="B", axis="x", offset_mm=5000),
            GridLine(label="1", axis="y", offset_mm=0),
        ),
    )
    nodes = (
        Node(
            id="N1",
            x_mm=0,
            y_mm=0,
            grid_lines=(GridLineRef(grid_id="G1", label="A"), GridLineRef(grid_id="G1", label="1")),
        ),
        Node(
            id="N2",
            x_mm=5000 * c,
            y_mm=5000 * s,
            grid_lines=(GridLineRef(grid_id="G1", label="B"), GridLineRef(grid_id="G1", label="1")),
        ),
        Node(id="N3", x_mm=9000, y_mm=-3000),
        Node(id="N4", x_mm=9000, y_mm=3000),
    )
    plain = tuple(n.model_copy(update={"grid_lines": ()}) for n in nodes)
    p = base(nodes=plain).model_copy(update={"grids": (grid,), "nodes": nodes})
    assert with_c1(p, flagged("-x"), strap("C1", "C2"))  # grid -x: 30° in plan


def test_boundary_column_on_a_pad_is_a_warning() -> None:
    p = with_c1(
        base(),
        flagged("-x"),
        Foundation(id="F1", foundation_type="pad", supports=("C1",), soil_ref="SP1"),
    )
    issues = [x for x in validate(p).issues if x.rule_id == "BOUNDARY_COLUMN_ON_PAD"]
    assert len(issues) == 1 and issues[0].severity == "warning"
    assert issues[0].message == "C1 is at the site boundary: use a strap or combined footing"


def test_boundary_side_marks_the_foundation_not_the_column() -> None:
    pad = Foundation(id="F1", foundation_type="pad", supports=("C1",), soil_ref="SP1")
    before = input_hashes(with_c1(base(), flagged(None), pad))
    after = input_hashes(with_c1(base(), flagged("-x"), pad))
    assert before["C1"] == after["C1"]
    assert before["F1"] != after["F1"]
