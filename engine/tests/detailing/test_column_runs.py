"""Column bar runs (spec 25 step 2c): the 4-storey building (BS 8110 Amd 3, fcu 30, fy 460,
300 × 300 columns, cover 40, Y8 links, 230 × 450 beams, storeys of 3 m) on pads at a founding
depth of 1.8 m. Hand calculations by Claude in each test:
- Y16: tension anchorage 400 × 16 / (4 × 0.5 √30) = 584.2; compression 400 × 16 / (4 × 0.63 √30)
  = 463.7; Table 2 r 32, P 130;
- laps (cl. 3.12.8.13): cover 40 + 8 = 48 ≥ 2φ = 32, so only the lap spacing counts: inner face
  300 - 2 × 48 = 204; 3 lap pairs on a face (6 or 8 bars): (204 - 3 × 32) / 2 = 54 < max(75, 96)
  → × 1.4 = 817.9; 2 pairs (4 bars): 204 - 64 = 140 ≥ 96 → × 1.0 = 584.2."""

import pytest

from analysis.test_dependencies import with_pads
from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import Designed, output_of, with_designs
from engine.analysis.takedown import takedown
from engine.codes import get_code
from engine.design.beam_designer import design_beams
from engine.design.column_designer import design_columns
from engine.design.foundation_designer import design_foundations
from engine.design.slab_designer import design_slabs
from engine.detailing import column_runs as cr
from engine.detailing.bbs import building_schedule
from engine.detailing.column_runs import ColumnBarRun, storey_column_runs
from engine.model import commands as cmd
from engine.model.elements import Column
from engine.model.project import Project
from engine.model.settings import ColumnDetailing
from fixtures.building_4storey import build

ANCHOR_16 = 400 * 16 / (4 * 0.5 * 30**0.5)  # 584.2
COMPRESSION_16 = 400 * 16 / (4 * 0.63 * 30**0.5)  # 463.7
LAP_16_CLOSE = 1.4 * ANCHOR_16  # 817.9


def designed(p: Project) -> Project:
    code = get_code(p.settings.code, p.settings.code_settings())
    t = takedown(p, code)
    columns = design_columns(p, code, t)
    designs: list[Designed] = [
        *design_beams(p, code, t),
        *design_slabs(p, code),
        *columns,
        *design_foundations(p, code, columns, t),
    ]
    out = with_designs(output_of(p, t, input_hashes(p)), designs)
    return p.model_copy(update={"results": out.results})


def founded(depth_mm: int = 1800) -> Project:
    p = with_pads(build())
    return cmd.edit_soil(p, "SP1", {"founding_depth_mm": depth_mm}).project


@pytest.fixture(scope="module")
def building() -> Project:
    return designed(founded())


def runs(p: Project, column: str) -> cr.ColumnRuns:
    code = get_code(p.settings.code, p.settings.code_settings())
    return next(r for r in storey_column_runs(p, code) if r.column_id == column)


def of(found: cr.ColumnRuns, storey: str, role: str) -> list[ColumnBarRun]:
    return [x for x in found.runs if x.storey_id == storey and x.role == role]


def design_bars(p: Project, column: str) -> dict[str, str]:
    r = next(x for x in p.results if x.element_id == column)
    design = r.data["design"]
    assert isinstance(design, dict)
    rows = design["storeys"]
    assert isinstance(rows, list)
    return {str(x["storey_id"]): str(x["bars"]) for x in rows if isinstance(x, dict)}


def test_starters_sit_on_the_bottom_mat_and_the_lowest_lift_includes_the_stub(
    building: Project,
) -> None:
    # F1 300 thick, bottom mat Y12 both ways: foot at -1800 + 50 + 12 + 12 = -1726; the
    # footing top at -1800 + 300 = -1500, so the stub below the ground floor is 1500
    assert design_bars(building, "C1")["L1"] == "4Y16"
    c1 = runs(building, "C1")
    starters = of(c1, "L1", "starter")
    assert {x.z_start_mm for x in starters} == {-1726}
    # 6 starters (the L1 lift is detailed with L2's 6 bars), up through the kicker and the lap
    assert sum(x.count for x in starters) == 6
    top = -1500 + 75 + LAP_16_CLOSE
    assert starters[0].z_end_mm == pytest.approx(top)
    assert starters[0].shape.dims["A"] == pytest.approx(top + 1726)
    assert starters[0].shape.dims["B"] == max(130, 12 * 16)  # foot 192
    # the lowest lift starts on the kicker on the footing, not at the ground floor
    mains = of(c1, "L1", "main")
    assert {x.z_start_mm for x in mains} == {-1500 + 75}
    assert mains[0].z_end_mm == pytest.approx(3000 + 75 + LAP_16_CLOSE)
    # embedment: 300 - 74 - 16 - 32 + min(128, 192) = 306 (tension: the bend counts) against
    # the force-based anchorage: As,req = As,min 0.4 % × 300 × 300 = 360 of 6Y16 = 1206.4,
    # 584.2 × 360 / 1206.4 = 174.3: no warning
    assert not any("starters" in w for w in c1.warnings)
    (step,) = [x for x in c1.steps if "starters φ16" in x.title]
    assert step.value == pytest.approx(306)
    assert step.check is not None and step.check.limit == pytest.approx(
        ANCHOR_16 * 360 / 1206.37, rel=1e-4
    )
    assert "in tension" in step.title


def test_a_lift_with_fewer_bars_takes_the_upper_count(building: Project) -> None:
    assert design_bars(building, "C1")["L2"] == "6Y16"
    mains = of(runs(building, "C1"), "L1", "main")
    assert sorted(x.count for x in mains) == [2, 4]  # 4Y16 + the 2 extra bars of L2


def test_bars_with_nothing_above_stop_in_the_slab(building: Project) -> None:
    bars = design_bars(building, "C5")
    assert (bars["L1"], bars["L2"]) == ("8Y16", "4Y16")
    mains = of(runs(building, "C5"), "L1", "main")
    assert all(x.shape.code == "00" for x in mains)  # no bend into the slab
    lapped = max(mains, key=lambda x: x.z_end_mm)
    stopped = min(mains, key=lambda x: x.z_end_mm)
    assert (lapped.count, stopped.count) == (4, 4)
    # 4 Y16 laps, 140 apart: × 1.0
    assert lapped.z_end_mm == pytest.approx(3000 + 75 + ANCHOR_16)
    # the others: 450 - 25 = 425 above the soffit < 463.7 and bends do not count in
    # compression (founder), so straight on to 3000 - 450 + 463.7 = 3013.7, into L2
    assert stopped.z_end_mm == pytest.approx(3000 - 450 + COMPRESSION_16)


def test_a_bar_stops_straight_when_the_beam_gives_the_compression_anchorage(
    building: Project,
) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    c5 = next(e for e in building.elements if isinstance(e, Column) and e.id == "C5")
    column = cr._Column(building, code, c5)
    lift = cr._Lift("L1", 0.0, 3000.0, 8, "Y", 16.0, "", 525.0)  # 525 - 25 = 500 ≥ 463.7
    column._stop(lift, 4, "Y", 16.0, 75.0, top=False)
    (run,) = column.runs
    assert run.shape.code == "00" and run.z_end_mm == 3000 - 25


def test_the_top_lift_bends_into_the_roof_beam(building: Project) -> None:
    (top,) = of(runs(building, "C5"), "L4", "main")
    # up to 12000 - 30 = 11970; 450 - 30 = 420 above the soffit; tension 584.2:
    # leg max(130, 584.2 - 420 - 128 + 64 = 100.2) = 130
    assert top.z_end_mm == 12000 - 30 and top.shape.code == "11"
    assert top.shape.dims["B"] == 130


def test_laps_and_the_cranked_bar_check(building: Project) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    c1 = next(e for e in building.elements if isinstance(e, Column) and e.id == "C1")
    column = cr._Column(building, code, c1)
    assert column._lap_clear(16, 6) == pytest.approx(54)  # (204 - 96) / 2
    assert column._lap_clear(16, 4) == pytest.approx(140)
    assert column._bond(16, 6)[0] == pytest.approx(LAP_16_CLOSE)
    assert column._bond(16, 4)[0] == pytest.approx(ANCHOR_16)
    # 12 Y25 in a 300 column: (204 - 4 × 50) / 3 = 1.3 < 20 + 5: cranked bars needed
    clear = column._lap_clear(25, 12)
    assert clear == pytest.approx(4 / 3)
    column._check("lap gap at L1 top", clear, 25, "gap")
    assert any("cranked bars needed" in w for w in column.warnings)


def test_links_per_lift(building: Project) -> None:
    (links,) = of(runs(building, "C1"), "L1", "link")
    # φ8 @ 175 from -1500 + 50 to 3000: floor(4450 / 175) + 1 = 26; 300 - 80 = 220 square
    assert links.count == 26 and dict(links.shape.dims) == {"A": 220, "B": 220}


def test_a_column_on_another_section_gets_dowels(building: Project) -> None:
    p = founded()
    c1 = next(e for e in p.elements if isinstance(e, Column) and e.id == "C1")
    p = cmd.set_property(p, ["C1"], "storey_to", "L2").project
    p = cmd.add_column(p, cmd.PlanPoint(0, 0), "L3", "L4", 250, 250).project
    p = designed(p)
    upper = next(
        e for e in p.elements if isinstance(e, Column) and e.node == c1.node and e.id != "C1"
    )
    lower = runs(p, "C1")
    # the lower column's top lift stops straight (compression), not bent into a roof beam:
    # the compression anchorage above the 450 beam soffit reaches past the slab top
    mains = of(lower, "L2", "main")
    assert all(x.shape.code == "00" and x.z_end_mm > 6000 - 25 for x in mains)
    dowels = of(runs(p, upper.id), "L3", "dowel")
    assert dowels and any("another section" in w for w in runs(p, upper.id).warnings)


def test_the_kicker_marks_nothing() -> None:
    a, b = ColumnDetailing(), ColumnDetailing(kicker_mm=100)
    assert a.design_part() == b.design_part()


def test_columns_join_the_schedule(building: Project) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    s = building_schedule(building, code)
    columns = [r for r in s.rows if r.member_type == "column"]
    assert columns and all(r.mark.startswith("C") for r in columns)
    assert columns[0].mark == "C01" and columns[0].shape.code == "11"  # C1's starters first
