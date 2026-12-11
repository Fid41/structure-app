"""Braced column actions (spec 20 step 1b, unit 5.3): axial per storey and sub-frame moments.

Hand checks worked here from the founder's rule (not by an engineer): at each joint the
column takes ΔFEM × Kc / (Ka + Kb + ½Kb1 + ½Kb2), K = I/l gross, every beam at half
stiffness, remote ends fixed; half carries over to the column's far end (same sign = double
curvature); the base end gets ½ the ground column's top moment; a transfer column's bottom 0.
Frame: storeys S1 3500, S2 3000 mm; beams 230 × 450 with their self-weight (BS 24, EC2 25
kN/m³), SDL 10 and imposed 5 kN/m on every beam.
"""

import itertools
import math

import pytest

from engine.analysis.takedown import takedown
from engine.codes import get_code
from engine.codes.base import CodeSettings, DesignCode
from engine.design.column_actions import ColumnActions, column_actions
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import FreeEnd, PlanPoint
from engine.model.elements import Column
from engine.model.geometry import Grid, GridLine
from engine.model.project import Project, revalidated
from fixtures.building_4storey import build as building_4storey
from loads.test_self_weight import empty, ok

BS = get_code("BS8110")
EC2 = get_code("EC2")
SDL, QK = 10.0, 5.0  # kN/m = N/mm
L = 6000.0
COL_I = 300.0**4 / 12
BEAM_I = 230 * 450.0**3 / 12


def frame(
    xs: tuple[float, ...] = (0.0, L),
    storeys: tuple[str, ...] = ("S1", "S2"),
    size: tuple[float, float] = (300, 300),
    angle: float | None = 0.0,
) -> Project:
    """Columns at (x, 0) through `storeys`, a beam line along x on each storey, loads."""
    project = empty()
    for x in xs:
        project = ok(
            cmd.add_column(project, PlanPoint(x, 0), storeys[0], storeys[-1], *size, angle)
        )
    for s in storeys:
        for a, b in itertools.pairwise(xs):
            project = ok(cmd.add_beam(project, s, PlanPoint(a, 0), PlanPoint(b, 0), 230, 450))
    return loaded(project)


def loaded(project: Project) -> Project:
    beams = [e.id for e in project.elements if e.kind == "beam"]
    project = ok(load_cmd.set_load_types(project, ["dead", "superimposed_dead", "imposed"]))
    project = ok(load_cmd.add_line_loads(project, beams, "superimposed_dead", SDL))
    return on_pads(ok(load_cmd.add_line_loads(project, beams, "imposed", QK)))


def on_pads(project: Project) -> Project:
    """A pad under every column at the lowest storey (spec 22 step 1a: a fixed base needs a
    pad designed for the base moment; without one the base is pinned)."""
    lowest = project.storeys[0].id
    columns = [
        e.id
        for e in project.elements
        if isinstance(e, Column) and lowest in (e.storey_from, e.storey_to)
    ]
    if not columns:
        return project
    soil = cmd.add_soil(
        project, {"name": "Clay", "bearing_capacity_kPa": 150.0, "unit_weight_kN_per_m3": 19.0}
    )
    return ok(cmd.add_foundation(soil.project, "pad", columns, soil.created[0]))


def actions(project: Project, code: DesignCode = BS) -> dict[tuple[str, str], ColumnActions]:
    return {
        (a.column_id, a.storey_id): a
        for a in column_actions(project, code, takedown(project, code))
    }


def w_uls(code: DesignCode) -> float:
    """Factored UDL on a loaded span, N/mm: BS 1.4 g + 1.6 q, EC2 UK NA 1.35 g + 1.5 q."""
    if code is BS:
        return 1.4 * (SDL + 0.23 * 0.45 * 24) + 1.6 * QK
    return 1.35 * (SDL + 0.23 * 0.45 * 25) + 1.5 * QK


# --- edge column, both codes (founder's hand check) -------------------------------------


@pytest.mark.parametrize("code", [BS, EC2], ids=["BS8110", "EC2"])
def test_edge_column_sub_frame_hand_check(code: DesignCode) -> None:
    """C1 at x = 0, one 6 m span. Joint at the top of S1: ΔFEM = w L²/12, Ka = I/3000,
    Kb = I/3500, ½Kbeam = ½ × 230 × 450³/12/6000. Roof joint: no column above."""
    fem = w_uls(code) * L**2 / 12
    ka, kb, kbeam = COL_I / 3000, COL_I / 3500, 0.5 * BEAM_I / L
    s1_top = fem * kb / (ka + kb + kbeam)
    s2_bottom = fem * ka / (ka + kb + kbeam)
    roof = fem * ka / (ka + kbeam)
    a = actions(frame(), code)
    ground, first = a[("C1", "S1")], a[("C1", "S2")]
    # beam along x bends the column in the x-z plane: across b, about y; nothing about x
    assert abs(ground.y.top_Nmm) == pytest.approx(s1_top, rel=1e-9)
    assert ground.x.top_Nmm == 0 and ground.x.bottom_Nmm == 0
    assert abs(first.y.top_Nmm) == pytest.approx(roof + 0.5 * s2_bottom, rel=1e-9)
    assert abs(first.y.bottom_Nmm) == pytest.approx(s2_bottom + 0.5 * roof, rel=1e-9)


def test_base_moment_is_half_the_ground_column_top_moment() -> None:
    ground = actions(frame())[("C1", "S1")]
    assert ground.is_base
    assert ground.y.bottom_Nmm == pytest.approx(0.5 * ground.y.top_Nmm, rel=1e-12)
    assert ground.y.bottom.condition == 1
    assert "pad designed for the base moment" in ground.y.bottom.reason


def test_carry_over_gives_double_curvature() -> None:
    """Shares at both ends have the same sign (both joints unbalanced the same way), and
    carry-over adds the same sign: same-sign end moments = double curvature."""
    a = actions(frame())
    for key in (("C1", "S1"), ("C1", "S2"), ("C2", "S2")):
        y = a[key].y
        assert y.top_Nmm * y.bottom_Nmm > 0, key
    steps = {s.id: s for s in a[("C1", "S2")].steps}
    assert "double curvature" in steps["column.C1.actions.S2.y.M_bottom"].title


def test_roof_joint_has_no_column_above() -> None:
    """Top of S2: the whole share goes to the column below: ΔFEM Kb/(Kb + ½Kbeam)."""
    roof = w_uls(BS) * L**2 / 12 * (COL_I / 3000) / (COL_I / 3000 + 0.5 * BEAM_I / L)
    first = actions(frame())[("C2", "S2")]
    s2_bottom = (
        w_uls(BS) * L**2 / 12 * (COL_I / 3000) / (COL_I / 3000 + COL_I / 3500 + 0.5 * BEAM_I / L)
    )
    assert abs(first.y.top_Nmm) == pytest.approx(roof + 0.5 * s2_bottom, rel=1e-9)


def test_interior_joint_spans_6_and_4_m() -> None:
    """C2 at x = 6000 between a 6 m and a 4 m span, one storey: the worst BS arrangement is
    the 6 m span loaded and the 4 m span at 1.0 Gk: ΔFEM = w 6²/12 - g 4²/12."""
    project = frame(xs=(0.0, 6000.0, 10000.0), storeys=("S1",))
    g = SDL + 0.23 * 0.45 * 24
    candidates = (
        w_uls(BS) * (36e6 - 16e6) / 12,
        w_uls(BS) * 36e6 / 12 - 1.0 * g * 16e6 / 12,
        1.0 * g * 36e6 / 12 - w_uls(BS) * 16e6 / 12,
    )
    delta = max(candidates, key=abs)
    kc = COL_I / 3500
    d = kc + 0.5 * BEAM_I / 6000 + 0.5 * BEAM_I / 4000
    middle = actions(project)[("C2", "S1")]
    assert abs(middle.y.top_Nmm) == pytest.approx(abs(delta) * kc / d, rel=1e-9)


# --- cantilevers --------------------------------------------------------------------------


def cantilever(back_span: bool) -> Project:
    project = ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1", None, 300, 300, 0.0))
    if back_span:
        project = ok(cmd.add_column(project, PlanPoint(L, 0), "S1", None, 300, 300, 0.0))
        project = ok(cmd.add_beam(project, "S1", PlanPoint(0, 0), PlanPoint(L, 0), 230, 450))
    end = FreeEnd(toward=PlanPoint(-1000, 0), length_mm=2000)
    project = ok(cmd.add_beam(project, "S1", PlanPoint(0, 0), end, 230, 450))
    return loaded(project)


def test_cantilever_root_moment_goes_into_the_column() -> None:
    """No back span: the cantilever has no stiffness; the root moment w 2²/2 all to the one
    column (no column above): ΔM Kc/Kc."""
    root = w_uls(BS) * 2000.0**2 / 2
    c1 = actions(cantilever(back_span=False))[("C1", "S1")]
    assert abs(c1.y.top_Nmm) == pytest.approx(root, rel=1e-9)
    assert c1.y.bottom_Nmm == pytest.approx(0.5 * c1.y.top_Nmm)


def test_cantilever_with_a_back_span() -> None:
    """Root moment against the back span's FEM: the worst BS arrangement of the two
    'spans' (cantilever, back span), cantilever with no stiffness in ΣK."""
    g, w = SDL + 0.23 * 0.45 * 24, w_uls(BS)
    root = {True: w * 2000.0**2 / 2, False: g * 2000.0**2 / 2}
    fem = {True: w * L**2 / 12, False: g * L**2 / 12}
    delta = max((root[a] - fem[b] for a in (True, False) for b in (True, False)), key=abs)
    kc = COL_I / 3500
    c1 = actions(cantilever(back_span=True))[("C1", "S1")]
    assert abs(c1.y.top_Nmm) == pytest.approx(abs(delta) * kc / (kc + 0.5 * BEAM_I / L))


# --- local axes ---------------------------------------------------------------------------


def test_30_degree_rotated_column() -> None:
    """300 × 450 column turned 30°, beam along plan x (moment vector along plan y): about x
    takes sin 30°, about y cos 30° of the share; the column's stiffness in the plane is
    Ix sin²30° + Iy cos²30° (Ix = b h³/12, Iy = h b³/12)."""
    project = frame(xs=(0.0, L), storeys=("S1",), size=(300, 450), angle=30.0)
    ix, iy = 300 * 450.0**3 / 12, 450 * 300.0**3 / 12
    s30, c30 = math.sin(math.radians(30)), math.cos(math.radians(30))
    kc = (ix * s30**2 + iy * c30**2) / 3500
    share = w_uls(BS) * L**2 / 12 * kc / (kc + 0.5 * BEAM_I / L)
    c1 = actions(project)[("C1", "S1")]
    assert abs(c1.x.top_Nmm) == pytest.approx(share * s30, rel=1e-9)
    assert abs(c1.y.top_Nmm) == pytest.approx(share * c30, rel=1e-9)


def test_skewed_grid_column_bends_about_one_axis() -> None:
    """A 30° grid: columns placed on it take its angle; the beam along the grid line bends
    them about their own y axis only."""
    grid = Grid(
        id="G1",
        grid_type="skewed",
        angle_deg=30.0,
        lines=(
            GridLine(label="A", axis="x", offset_mm=0),
            GridLine(label="B", axis="x", offset_mm=L),
            GridLine(label="1", axis="y", offset_mm=0),
        ),
    )
    project = revalidated(empty().model_copy(update={"grids": (grid,)}))
    far = PlanPoint(L * math.cos(math.radians(30)), L * math.sin(math.radians(30)))
    for p in (PlanPoint(0, 0), far):
        project = ok(cmd.add_column(project, p, "S1", None, 300, 300))
    project = loaded(ok(cmd.add_beam(project, "S1", PlanPoint(0, 0), far, 230, 450)))
    c1 = actions(project)[("C1", "S1")]
    assert next(c for c in project.elements if c.id == "C1").angle_deg == 30.0  # type: ignore[union-attr]
    assert abs(c1.x.top_Nmm) < 1e-6 * abs(c1.y.top_Nmm)
    straight = actions(frame(storeys=("S1",)))[("C1", "S1")]
    assert c1.y.top_Nmm == pytest.approx(straight.y.top_Nmm, rel=1e-9)


# --- transfer column, emin, end conditions -------------------------------------------------


def test_transfer_column_bottom_condition_2_and_zero_moment() -> None:
    """C3 on S2 only, standing on B1 at mid-span; a beam on S2 from C1 to C3."""
    project = ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1", "S2", 300, 300, 0.0))
    project = ok(cmd.add_column(project, PlanPoint(L, 0), "S1", None, 300, 300, 0.0))
    project = ok(cmd.add_beam(project, "S1", PlanPoint(0, 0), PlanPoint(L, 0), 230, 450))
    project = ok(cmd.add_column(project, PlanPoint(3000, 0), "S2", None, 300, 300, 0.0))
    project = loaded(ok(cmd.add_beam(project, "S2", PlanPoint(0, 0), PlanPoint(3000, 0))))
    c3 = actions(project)[("C3", "S2")]
    assert c3.is_transfer
    for axis in (c3.x, c3.y):
        assert axis.bottom.condition == 2
        assert axis.bottom_Nmm == 0
    assert c3.y.top_Nmm != 0  # its own top joint only, nothing carried from the bottom


@pytest.mark.parametrize(
    ("code", "depth", "e_mm"),
    [(BS, 300, 15.0), (BS, 450, 20.0), (EC2, 300, 20.0), (EC2, 900, 30.0)],
)
def test_minimum_eccentricity_per_code(code: DesignCode, depth: float, e_mm: float) -> None:
    assert code.column_minimum_eccentricity(depth).e_mm == pytest.approx(e_mm)


def test_emin_floor_one_axis_at_a_time() -> None:
    """C1 on S1 bends about y only (cl. 3.8.2.4, founder 2026-12-10): case "about x" has no
    real Mx, so it is uniaxial: Mx = N emin (15 mm, 300 column), My 0; case "about y" keeps
    Mx 0 and My = max(|M2y|, N emin)."""
    c1 = actions(frame())[("C1", "S1")]
    n = c1.axial[0].N_N
    m2y = max(abs(c1.y.top_Nmm), abs(c1.y.bottom_Nmm))
    about_x, about_y = c1.cases[0], c1.cases[1]
    assert about_x.name == "Nmax, emin about x"
    assert (about_x.Mx_Nmm, about_x.My_Nmm) == pytest.approx((n * 15.0, 0.0))
    assert (about_y.Mx_Nmm, about_y.My_Nmm) == pytest.approx((0.0, max(m2y, n * 15.0)))
    assert {c.name for c in c1.cases} == {
        "Nmax, emin about x",
        "Nmax, emin about y",
        "Nmin, emin about x",
        "Nmin, emin about y",
    }


def test_condition_1_needs_deep_beams_on_both_sides() -> None:
    """Interior C2 of a 6 + 6 m line, 300 × 300, beams 450 deep both sides along x: about y
    (plane along x) condition 1, lo 3500 - 450 = 3050 (cl. 3.8.1.6.2 "either side")."""
    c2 = actions(frame(xs=(0.0, L, 2 * L)))[("C2", "S1")]
    assert (c2.y.top.condition, c2.y.clear_height_mm) == (1, 3050.0)
    assert "both sides" in c2.y.top.reason
    equal = actions(frame(xs=(0.0, L, 2 * L), size=(450, 300)))[("C2", "S1")]
    assert equal.y.top.condition == 1  # b 450 along x, beams 450 ≥ 450
    deep = actions(frame(xs=(0.0, L, 2 * L), size=(500, 300)))[("C2", "S1")]
    assert (deep.y.top.condition, deep.y.top.reason) == (2, "beams shallower than the column")


def test_edge_column_with_a_beam_on_one_side_is_condition_2() -> None:
    """Edge C1 at x = 0, one 450 deep beam on its +x side only: 2, lo still 3500 - 450."""
    c1 = actions(frame())[("C1", "S1")]
    assert (c1.y.top.condition, c1.y.top.reason) == (2, "beam on one side only")
    assert c1.y.clear_height_mm == 3050.0


def test_a_cantilever_does_not_count_as_a_side() -> None:
    """C1 with a back span on +x and a 2 m cantilever on -x: the cantilever gives no
    rotational restraint, so one side only: 2."""
    c1 = actions(cantilever(back_span=True))[("C1", "S1")]
    assert (c1.y.top.condition, c1.y.top.reason) == (2, "beam on one side only")


def test_no_beam_in_the_plane_and_no_slab_is_condition_3() -> None:
    """About x (plane along y) the frame has no beam and no slab: 3, lo 3500; a lone column
    likewise."""
    c1 = actions(frame())[("C1", "S1")]
    assert (c1.x.top.condition, c1.x.clear_height_mm) == (3, 3500.0)
    assert c1.x.top.reason == "no beam in this plane and no slab framing in"
    lone = ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1", "S2", 300, 300, 0.0))
    assert actions(lone)[("C1", "S1")].y.top.condition == 3


def test_no_beam_in_the_plane_but_a_slab_framing_in_is_condition_2() -> None:
    """Bay closed by walls along y at x = 0 and x = 6 m and beams along x: C1 has no beam in
    the y plane (a wall there), but slab S1 on the bay frames in through B1: 2, lo 3500."""
    project = ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1", None, 300, 300, 0.0))
    project = ok(cmd.add_column(project, PlanPoint(L, 0), "S1", None, 300, 300, 0.0))
    for y in (0.0, 4500.0):
        project = ok(cmd.add_beam(project, "S1", PlanPoint(0, y), PlanPoint(L, y), 230, 450))
    for x in (0.0, L):
        project = ok(cmd.add_wall(project, "S1", None, [PlanPoint(x, 0), PlanPoint(x, 4500)]))
    project = ok(cmd.add_slab(project, "S1", at=PlanPoint(L / 2, 2250)))
    c1 = actions(loaded(project))[("C1", "S1")]
    assert (c1.x.top.condition, c1.x.clear_height_mm) == (2, 3500.0)
    assert c1.x.top.reason == "no beam in this plane; slab frames in"


# --- axial: the 4-storey building ---------------------------------------------------------


def test_axial_from_the_takedown_bs8110() -> None:
    """Internal column C5 at the base: Gk 834.44, Qk,reduced 238.76 kN (hand takedown):
    Nmax = 1.4 Gk + 1.6 Qk,reduced = 1550.2 kN; Nmin = 1.0 Gk."""
    project = building_4storey()
    base = actions(project)[("C5", "L1")]
    n_max, n_min = base.axial
    assert pytest.approx(1.4 * 834.44 + 1.6 * 238.76, rel=0.001) == n_max.N_N / 1e3
    assert "Qk,reduced" in n_max.working
    assert pytest.approx(834.44, rel=0.001) == n_min.N_N / 1e3


def test_axial_ec2_6_10a_b_uses_qk_where_imposed_accompanies() -> None:
    code = get_code("EC2", CodeSettings(combination_rule="6.10a/b"))
    project = building_4storey()
    result = takedown(project, code)
    section = result.section("C5", "L1")
    gk, qk, qk_red = section.gk_N, section.qk_N, section.qk_reduced_N
    expected = max(1.35 * gk + 1.5 * 0.7 * qk, 0.925 * 1.35 * gk + 1.5 * qk_red)
    base = {(a.column_id, a.storey_id): a for a in column_actions(project, code, result)}
    assert pytest.approx(expected, rel=1e-9) == base[("C5", "L1")].axial[0].N_N
    assert pytest.approx(1.0 * gk, rel=1e-9) == base[("C5", "L1")].axial[1].N_N


def test_every_storey_and_unique_ids_and_clauses() -> None:
    a = actions(building_4storey())
    assert len(a) == 9 * 4
    ids = [s.id for x in a.values() for s in x.steps]
    assert len(ids) == len(set(ids))
    assert all(s.clause for x in a.values() for s in x.steps)


# --- base end condition follows the pad (spec 22 step 1a) --------------------------------


def without_pads(project: Project) -> Project:
    pads = [e.id for e in project.elements if e.kind == "foundation"]
    return ok(cmd.delete_elements(project, pads)) if pads else project


def test_a_base_column_on_a_pad_is_fixed_and_without_one_pinned() -> None:
    """BS 8110 cl. 3.8.1.6.2: condition 1 at a base designed for moment (a pad, spec 22);
    with no foundation the base is pinned: condition 3 and no base moment."""
    fixed = actions(frame())[("C1", "S1")]
    pinned = actions(without_pads(frame()))[("C1", "S1")]
    assert fixed.on_pad and fixed.y.bottom.condition == 1
    assert fixed.y.bottom_Nmm == pytest.approx(0.5 * fixed.y.top_Nmm)
    assert not pinned.on_pad and pinned.y.bottom.condition == 3
    assert "pinned" in pinned.y.bottom.reason
    assert pinned.y.bottom_Nmm == 0.0
    assert pinned.y.top_Nmm == pytest.approx(fixed.y.top_Nmm)  # the top share is unchanged
