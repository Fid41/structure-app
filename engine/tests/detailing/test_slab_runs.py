"""Bar runs of building slabs (spec 25 step 1d), BS 8110 Amd 3, fcu 30, fy 460, slab cover 25,
230 wide beams, Y10 bars (P 120 per BS 8666 Table 2 as the engine reads it). Hand calculations by
Claude in each test from the founder's 1d settings:
- count = (clear width - 2 × 50) / s + 1 rounded up, the clear width between the faces of the
  supports at the ends of the row;
- bottom bars the full bay with 12φ = 120 past the centre-line; at a discontinuous 230 beam the
  room is 115 - 25 = 90 < 120, so the bar stops there with a 90° leg of max(P, 30);
- two-way top bars over a continuous edge: 100 % to max(0.15l, 45φ), 50 % to 0.3l from the faces,
  l the span perpendicular to the edge (the longer of the two panels');
- one-way strips: Figure 3.25 (40 % continue; the rest stop 0.2l from an interior and 0.1l
  from an end support centre-line) where the spans are within 15 %."""

import itertools
import math
from collections.abc import Sequence
from typing import Any

import pytest

from design.test_slab_designer import floor
from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import output_of, with_designs
from engine.analysis.takedown import takedown
from engine.codes import get_code
from engine.design.errors import DesignInputError
from engine.design.slab_designer import design_slabs
from engine.detailing.slab_runs import SlabBarRun, bar_count, storey_slab_runs
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Slab
from engine.model.geometry import Storey
from engine.model.project import Project, new_project
from engine.model.settings import ProjectSettings
from engine.units import kn_per_m2_to_n_per_mm2
from loads.test_self_weight import ok
from model.sample import CREATED
from verification import slabs_cases as sc

LEG = 120.0  # max(P = 120, 120 - 90)


def designed(p: Project) -> Project:
    code = get_code(p.settings.code, p.settings.code_settings())
    out = with_designs(output_of(p, takedown(p, code), input_hashes(p)), design_slabs(p, code))
    return p.model_copy(update={"results": out.results})


def runs(p: Project, slab: str) -> list[SlabBarRun]:
    code = get_code(p.settings.code, p.settings.code_settings())
    return [x for r in storey_slab_runs(p, code, "L1") if r.slab_id == slab for x in r.runs]


def at(found: list[SlabBarRun], location: str, role: str | None = None) -> list[SlabBarRun]:
    return [x for x in found if x.location == location and (role is None or x.role == role)]


def bays(xs: Sequence[float], ys: Sequence[float], slab_type: str) -> Project:
    settings = ProjectSettings(name="Bays", code="BS8110", concrete_unit_weight_kN_per_m3=24)
    storey = Storey(id="L1", name="L1", level_mm=0, height_mm=3000)
    p = new_project(settings, CREATED).model_copy(update={"storeys": (storey,)})
    for x, y in itertools.product(xs, ys):
        p = ok(cmd.add_column(p, PlanPoint(x, y), "L1", "L1", 300, 300))
    for y in ys:
        for x0, x1 in itertools.pairwise(xs):
            p = ok(cmd.add_beam(p, "L1", PlanPoint(x0, y), PlanPoint(x1, y)))
    for x in xs:
        for y0, y1 in itertools.pairwise(ys):
            p = ok(cmd.add_beam(p, "L1", PlanPoint(x, y0), PlanPoint(x, y1)))
    for (x0, x1), (y0, y1) in itertools.product(itertools.pairwise(xs), itertools.pairwise(ys)):
        mid = PlanPoint((x0 + x1) / 2, (y0 + y1) / 2)
        p = ok(cmd.add_slab(p, "L1", thickness_mm=175, at=mid, slab_type=slab_type))  # type: ignore[arg-type]
    slabs = [e.id for e in p.elements if isinstance(e, Slab)]
    p = ok(load_cmd.set_load_types(p, ["dead", "superimposed_dead", "imposed"]))
    for load_type, value in (("superimposed_dead", 1.5), ("imposed", 2.5)):
        p = ok(load_cmd.add_area_loads(p, slabs, load_type, kn_per_m2_to_n_per_mm2(value)))  # type: ignore[arg-type]
    return p


@pytest.fixture(scope="module")
def grid() -> Project:
    return designed(sc.grid("BS8110"))


def test_bar_count() -> None:
    assert bar_count(5770, 300) == 20  # 5670 / 300 = 18.9 → 19 + 1
    assert bar_count(1000, 200) == 6  # 900 / 200 = 4.5 → 5 + 1
    assert bar_count(900, 200) == 5  # exactly 4 gaps
    assert bar_count(50, 200) == 1


def test_extra_steel_and_edge_locations_are_stored(grid: Project) -> None:
    s1 = sc.slab_at(grid, 3000, 2250)
    design: Any = next(r for r in grid.results if r.element_id == s1).data["design"]
    extra = {x["location"]: x for x in design["extra_steel"]}
    assert extra["edge_B1_top"] == {
        "location": "edge_B1_top",
        "bars": "Y10 @ 300",
        "extent_mm": 675.0,
    }
    # torsion over lx / 5 = 900 at the 3 corners with a discontinuous edge
    assert sorted(k for k in extra if k.startswith("corner_")) == [
        "corner_B10_B1",
        "corner_B1_B12",
        "corner_B4_B10",
    ]
    assert design["edge_locations"] == {
        "B1": "edge_B1",
        "B10": "edge_B10",
        "B12": "edge_B12",
        "B4": "edge_B4",
    }


def test_two_way_corner_panel(grid: Project) -> None:
    s1 = sc.slab_at(grid, 3000, 2250)  # 6000 × 4500, B1 (y 0) and B10 (x 0) discontinuous
    found = runs(grid, s1)
    # x_span Y10 @ 300 spans lx 4500 between B1 and B4, 20 bars over 6000 - 230
    (x,) = at(found, "x_span")
    assert (x.count, x.shape.code) == (20, "11")
    assert (x.x_start_mm, x.x_end_mm) == (-90, 4500 + 120)
    assert x.shape.dims["B"] == LEG
    # y_span spans ly 6000, 15 bars over 4500 - 230 (4170 / 300 = 13.9 → 14 + 1)
    (y,) = at(found, "y_span")
    assert (y.count, y.x_end_mm - y.x_start_mm) == (15, 6000 + 120 + 90)
    # nominal top at B1: from 90 outside the centre-line to 115 + 675
    (top,) = at(found, "edge_B1_top")
    assert (top.count, top.x_start_mm, top.x_end_mm) == (20, -90, 115 + 675)
    # corner torsion over 900 from the face: (900 - 100) / 300 → 3 + 1 = 4 bars, top and bottom
    corner = at(found, "corner_B1_B12")
    assert [c.count for c in corner] == [8, 8]
    assert [(c.x_start_mm, c.x_end_mm) for c in corner] == [(-90, 1015), (0, 1015)]


def test_two_way_top_bars_take_the_span_perpendicular_to_the_edge(grid: Project) -> None:
    s1 = sc.slab_at(grid, 3000, 2250)
    found = runs(grid, s1)
    # B12 (x 6000) is a short edge: l = ly = 6000 → 0.15l = 900, 0.3l = 1800; 15 bars, 8 long
    long, short = at(found, "edge_B12")
    assert (long.count, long.x_start_mm, long.x_end_mm) == (8, -115 - 1800, 115 + 1800)
    assert (short.count, short.x_end_mm) == (7, 115 + 900)
    # B4 (y 4500) is a long edge: l = lx = 4500 → 675 and 1350; 24 bars over 6000 - 230
    long, short = at(found, "edge_B4")
    assert (long.count, long.x_end_mm, short.count, short.x_end_mm) == (
        12,
        115 + 1350,
        12,
        115 + 675,
    )


def test_a_shared_edge_is_scheduled_once_with_the_longer_span() -> None:
    # lower panel 6000 × 4500 (lx 4500), upper 6000 × 5000 (lx 5000): l = 5000 over y 4500
    p = designed(bays((0, 6000), (0, 4500, 9500), "two_way"))
    lower, upper = sc.slab_at(p, 3000, 2000), sc.slab_at(p, 3000, 7000)
    shared = [
        x
        for x in runs(p, lower) + runs(p, upper)
        if x.role == "top" and not x.location.endswith("_top")
    ]
    assert {x.slab_id for x in shared} == {min(lower, upper)}
    long, short = shared
    assert (long.x_end_mm, short.x_end_mm) == (115 + 0.3 * 5000, 115 + 0.15 * 5000)


def test_one_way_chain_follows_figure_3_25() -> None:
    p = designed(floor(bays=3))  # equal loads: Table 3.12 coefficients, the single load case
    s1, s2 = sc.slab_at(p, 2000, 5000), sc.slab_at(p, 6000, 5000)
    found = runs(p, s1)  # end span 4000 × 10000, Y10 @ 250, continuous at B8 (x 4000)
    keep, cut = at(found, "span")
    # 40 bars over 10000 - 230; ceil(0.4 × 40) = 16 continue: 120 past B8, B7 end bent
    assert (keep.count, cut.count) == (16, 24)
    assert (keep.x_start_mm, keep.x_end_mm) == (-120, 4000 + 90)
    # the rest stop 0.2l = 800 from the interior and 0.1l = 400 from the end centre-line
    assert (cut.x_start_mm, cut.x_end_mm) == (800, 3600)
    # support B Y10 @ 250: (9770 - 100) / 250 → 39 + 1 = 40 bars, 20 to 0.3l = 1200
    long, short = at(found, "supportB")
    assert (long.count, long.x_end_mm, short.count, short.x_end_mm) == (20, 1315, 20, 715)
    assert at(runs(p, s2), "supportB") == []  # scheduled with S1
    # distribution Y10 @ 300 along ly, 14 bars over 4000 - 230, both ends bent
    (dist,) = at(found, "distribution")
    assert (dist.count, dist.shape.code, dist.x_end_mm - dist.x_start_mm) == (14, "21", 10180)


def test_a_chain_with_pattern_loading_runs_every_bar_full_length() -> None:
    p = designed(sc.chain("BS8110"))  # the middle bay's finishes differ: pattern loading
    s1 = sc.slab_at(p, 2000, 5000)
    found = runs(p, s1)
    (span,) = at(found, "span")
    assert (span.count, span.x_start_mm, span.x_end_mm) == (40, -120, 4000 + 90)
    (support,) = at(found, "supportB")
    assert (support.count, support.x_start_mm, support.x_end_mm) == (50, -4000, 4000)
    code = get_code(p.settings.code, p.settings.code_settings())
    steps = next(r for r in storey_slab_runs(p, code, "L1") if r.slab_id == s1).steps
    load_case = next(x for x in steps if x.id.endswith("conditions.load_case"))
    assert load_case.value == "not met: every bar over the full spans"


def test_nominal_top_bars_are_anchored_with_a_leg_into_the_beam() -> None:
    p = designed(floor(bays=3))
    (top,) = at(runs(p, sc.slab_at(p, 2000, 5000)), "supportA_top")
    # 230 - 25 = 205 straight < anchorage 400 × 10 / (4 × 0.5 √30) = 365.1: leg 160.1 > P 120
    anchorage = 400 * 10 / (4 * 0.5 * 30**0.5)
    assert top.shape.code == "11"
    assert top.shape.dims["B"] == pytest.approx(anchorage - 205)
    assert (top.x_start_mm, top.x_end_mm) == (-90, 115 + 600)


def test_unequal_one_way_spans_run_every_bar_full_length() -> None:
    p = designed(bays((0, 4000, 7000), (0, 10000), "one_way"))  # 3000 < 0.85 × 4000
    s1 = sc.slab_at(p, 2000, 5000)
    found = runs(p, s1)
    (span,) = at(found, "span")
    assert span.x_end_mm - span.x_start_mm == 120 + 4000 + 90
    (support,) = [x for x in found if x.role == "top" and x.location != "supportA_top"]
    assert (support.x_start_mm, support.x_end_mm) == (-3000, 4000)  # over both spans


def test_cantilever_and_back_slab() -> None:
    p = designed(sc.cantilever("BS8110"))
    cant, back = sc.cantilever_slab(p), sc.back_slab(p)
    found = runs(p, cant)
    # root Y10 @ 175 over the 10000 beam: 9900 / 175 → 57 + 1 = 58, half to the tip
    long, short = at(found, "root")
    tip = 115 + 1500 - 25
    assert (long.count, short.count, long.x_end_mm, short.x_end_mm) == (29, 29, tip, 115 + 750)
    # back into the back slab by its top steel length from the beam centre-line
    design: Any = next(r for r in p.results if r.element_id == back).data["design"]
    x_back = next(
        x["extent_mm"] for x in design["extra_steel"] if x["location"].endswith("_uplift")
    )
    assert long.x_start_mm == pytest.approx(-x_back)
    # the back slab's nominal top over the cantilever's beam is not scheduled
    back_runs = runs(p, back)
    assert [x.location for x in back_runs if x.role == "top"] == ["supportA_top"]
    # single span (Figure 3.25 b): ceil(0.4 × 57) = 23 continue, the rest cut 0.1l = 400
    keep, cut = at(back_runs, "span")
    assert (keep.count, cut.count, cut.x_start_mm, cut.x_end_mm) == (23, 34, 400, 3600)


def test_steps_record_each_run(grid: Project) -> None:
    code = get_code(grid.settings.code, grid.settings.code_settings())
    for r in storey_slab_runs(grid, code, "L1"):
        bbs = [s for s in r.steps if ".bbs.run" in s.id]
        assert len(bbs) == len(r.runs)
        for s, x in zip(bbs, r.runs, strict=True):
            assert s.value == pytest.approx(x.shape.length_mm)
            assert s.clause == "BS 8110-1:1997 + Amd 3 (2007) cl. 3.12.10.3, Figure 3.25"
    assert all(math.isfinite(x.shape.mass_kg) for x in runs(grid, sc.slab_at(grid, 3000, 2250)))


def test_needs_a_stored_design() -> None:
    p = sc.grid("BS8110")
    code = get_code(p.settings.code, p.settings.code_settings())
    with pytest.raises(DesignInputError, match="run Design"):
        storey_slab_runs(p, code, "L1")
