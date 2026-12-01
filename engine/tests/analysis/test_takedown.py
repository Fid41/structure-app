"""Column and wall takedown (spec 15 step 3b), against hand takedowns.

The 4-storey building (`fixtures/building_4storey.py`): hand takedown worked separately from
the engine (three-moment equation for each slab source on its two-span beam line, then the
founder rule max(continuous, simply supported) per source and support). Per 1 kN/m² of slab
load, a 6 × 4.5 m panel puts 8.4375 m² on each long-side beam (trapezoid) and 5.0625 m² on
each short-side beam (triangle). On a 2-span line with the load on one span:
- long (2 × 6 m): end A W/2 = 4.21875, middle B 5.520630, far end 0 (uplift not passed);
- short (2 × 4.5 m): end A W/2 = 2.53125, middle B 3.322266, far end 0.
Slab area per column (sum over the slabs that reach it): corner 6.75 m², edge on a long line
(6000, 0) 16.103760, edge on a short line (0, 4500) 15.082031, internal 35.371582.
Beam self-weight: edge 2.070, internal 1.656 kN/m (net of the slab), per beam on its own span:
end wL/2, middle 5/8 wL. Column self-weight 0.3 × 0.3 × 3 × 24 = 6.48 kN per storey.
Gk per floor = slab area × (3.6 + 1.5) + beams; Qk floor 2.5, roof imposed 0.75 kN/m².
"""

import os
import shutil
from pathlib import Path

import pytest

from engine.analysis.errors import AnalysisInputError
from engine.analysis.takedown import Section, Takedown, takedown
from engine.codes import CodeSettings, get_code
from engine.codes.ec2 import EC2NationalAnnex
from engine.io.project_store import open_project
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Column
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from fixtures.building_4storey import MTSD, build, write_mtsd
from loads.test_self_weight import beam, empty, ok

BS = get_code("BS8110")
KN = 1e3
REL = 0.02  # spec 15 §6

# (Gk, Qk, Qk,reduced BS) in kN at the bottom of each storey, from the hand takedown.
HAND: dict[str, dict[str, tuple[float, float, float]]] = {
    "corner": {
        "L4": (51.7725, 5.0625, 5.0625),
        "L3": (103.5450, 21.9375, 21.9375),
        "L2": (155.3175, 38.8125, 35.4375),
        "L1": (207.0900, 55.6875, 45.5625),
    },
    "edge_long": {
        "L4": (107.8602, 12.0778, 12.0778),
        "L3": (215.7203, 52.3372, 52.3372),
        "L2": (323.5805, 92.5966, 84.5447),
        "L1": (431.4407, 132.8560, 108.7004),
    },
    "edge_short": {
        "L4": (100.0101, 11.3115, 11.3115),
        "L3": (200.0202, 49.0166, 49.0166),
        "L2": (300.0303, 86.7217, 79.1807),
        "L1": (400.0404, 124.4268, 101.8037),
    },
    "internal": {
        "L4": (208.6101, 26.5287, 26.5287),
        "L3": (417.2201, 114.9576, 114.9576),
        "L2": (625.8302, 203.3866, 185.7008),
        "L1": (834.4403, 291.8156, 238.7582),
    },
}


def kind_at(x: float, y: float) -> str:
    on_x_edge, on_y_edge = x in (0, 12000), y in (0, 9000)
    if on_x_edge and on_y_edge:
        return "corner"
    if on_y_edge:
        return "edge_long"  # on a 2 × 6 m edge line
    if on_x_edge:
        return "edge_short"
    return "internal"


def column_at(project: Project, x: float, y: float) -> str:
    nodes = {n.id: (n.x_mm, n.y_mm) for n in project.nodes}
    columns = [e for e in project.elements if isinstance(e, Column)]
    return next(e.id for e in columns if nodes[e.node] == (x, y))


@pytest.fixture(scope="module")
def building() -> Project:
    return build()


@pytest.fixture(scope="module")
def result(building: Project) -> Takedown:
    return takedown(building, BS)


def kn(section: Section) -> tuple[float, float, float]:
    return (section.gk_N / KN, section.qk_N / KN, section.qk_reduced_N / KN)


def step_ids(section: Section) -> list[str]:
    prefix = f"{section.kind}.{section.element_id}.takedown.{section.storey_id}."
    return [s.id.removeprefix(prefix) for s in section.steps]


@pytest.mark.parametrize("x", [0, 6000, 12000])
@pytest.mark.parametrize("y", [0, 4500, 9000])
def test_every_column_at_every_storey_matches_the_hand_takedown(
    building: Project, result: Takedown, x: float, y: float
) -> None:
    column = column_at(building, x, y)
    for storey, expected in HAND[kind_at(x, y)].items():
        assert kn(result.section(column, storey)) == pytest.approx(expected, rel=REL)


def test_base_reactions_are_the_lowest_sections(building: Project, result: Takedown) -> None:
    assert len(result.bases) == 9
    assert {b.storey_id for b in result.bases} == {"L1"}
    internal = next(b for b in result.bases if b.element_id == column_at(building, 6000, 4500))
    assert kn(internal) == pytest.approx(HAND["internal"]["L1"], rel=REL)
    ids = step_ids(internal)
    assert {"base.gk", "base.qk", "base.qk_reduced"} <= set(ids)
    base_qk = next(s for s in internal.steps if s.id.endswith(".base.qk_reduced"))
    assert base_qk.value == pytest.approx(238.7582, rel=REL)


def test_floors_counted_exclude_the_roof(building: Project, result: Takedown) -> None:
    column = column_at(building, 6000, 4500)
    assert result.section(column, "L4").floors == ()  # roof imposed only
    assert result.section(column, "L3").floors == ("L3",)
    assert result.section(column, "L2").floors == ("L3", "L2")
    base = result.section(column, "L1")
    assert base.floors == ("L3", "L2", "L1")
    assert base.factor == pytest.approx(0.8)
    floors = next(s for s in base.steps if s.id.endswith(".floors"))
    assert floors.substituted == "n = 3 (L3, L2, L1)"
    assert floors.clause == "BS 6399-1:1996 Table 2"
    reduction = next(s for s in base.steps if s.id.endswith(".reduction"))
    assert reduction.value == pytest.approx(0.8)
    # the reduction is a step of its own; Qk is kept unreduced beside it
    assert {"qk", "floors", "reduction", "reduction.note", "qk_reduced"} <= set(step_ids(base))


def test_one_and_two_floors_in_the_takedown(building: Project, result: Takedown) -> None:
    column = column_at(building, 6000, 4500)
    assert result.section(column, "L3").factor == pytest.approx(1.0)  # 1 floor: 0 %
    assert result.section(column, "L2").factor == pytest.approx(0.9)  # 2 floors: 10 %


def test_sources_stay_apart_and_name_where_they_came_from(
    building: Project, result: Takedown
) -> None:
    base = result.section(column_at(building, 6000, 4500), "L1")
    carried = base.carried()
    storeys = {s.storey_id for s, _ in carried}
    assert storeys == {"L1", "L2", "L3", "L4"}
    assert len({s.key for s, _ in carried}) == len(carried)
    roof = sum(n for s, n in carried if s.load_type == "roof_imposed") / KN
    assert roof == pytest.approx(26.5287, rel=REL)
    top = result.section(column_at(building, 6000, 4500), "L4")
    vias = {c.via for c in top.entering}
    assert "self-weight" in vias
    assert any(v.endswith("support B") for v in vias)  # middle of both beam lines
    first = next(s for s in top.steps if s.id.endswith(".in1"))
    assert first.title.startswith("From ")
    assert "(Gk)" in first.title or "(Qk)" in first.title


def test_reduction_off_keeps_qk(building: Project) -> None:
    settings = building.settings.model_copy(update={"imposed_load_reduction": False})
    off = takedown(building.model_copy(update={"settings": settings}), BS)
    base = off.section(column_at(building, 6000, 4500), "L1")
    assert base.factor == 1.0
    assert base.qk_reduced_N == pytest.approx(base.qk_N)
    assert "reduction.off" in step_ids(base)
    assert "floors" not in step_ids(base)


def test_ec2_carries_qk_and_qk_reduced_with_the_psi_note(building: Project) -> None:
    # CEN αn for 3 floors = (2 + 0.7)/3 = 0.9: Qk,red = 0.9 × 265.2869 + 26.5287 = 265.2869
    cen = get_code("EC2", CodeSettings(edition=EC2NationalAnnex.CEN))
    base = takedown(building, cen).section(column_at(building, 6000, 4500), "L1")
    assert base.qk_N / KN == pytest.approx(291.8156, rel=REL)
    assert base.qk_reduced_N / KN == pytest.approx(0.9 * 265.2869 + 26.5287, rel=REL)
    ids = step_ids(base)
    assert {"qk", "qk_reduced", "base.qk", "base.qk_reduced"} <= set(ids)
    note = next(s for s in base.steps if s.id.endswith(".reduction.note"))
    assert "cl. 6.2.2(2)" in note.formula


def test_steps_have_unique_ids_and_clauses(result: Takedown) -> None:
    ids = [s.id for section in result.sections for s in section.steps]
    assert len(ids) == len(set(ids))
    assert all(s.clause.strip() for section in result.sections for s in section.steps)


def test_saved_fixture_matches_the_builder(tmp_path: Path) -> None:
    if os.environ.get("UPDATE_FIXTURES"):
        write_mtsd()
    copy = tmp_path / MTSD.name  # opening an older file migrates it: never the repo's file
    shutil.copyfile(MTSD, copy)
    saved = open_project(copy)
    built = build()
    assert saved.model_copy(update={"meta": built.meta}) == built


# --- transfer column and walls -----------------------------------------------------------


def transfer_frame() -> Project:
    """12 m primary B1 on S1 between columns; a column on S2 only at its mid-span with an
    applied 100 kN dead load (L1). Columns 230 × 230, storeys 3.5 / 3.0 m."""
    project = ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1"))
    project = ok(cmd.add_column(project, PlanPoint(12000, 0), "S1"))
    project = beam(project, 0, 0, 12000, 0)
    project = ok(cmd.add_column(project, PlanPoint(6000, 0), "S2"))
    return ok(load_cmd.add_point_load(project, "C3", "dead", 100 * KN, storey_id="S2"))


def test_transfer_column_lands_on_the_beam_below_as_a_point_load() -> None:
    project = transfer_frame()
    result = takedown(project, BS)
    transfer = result.section("C3", "S2")
    own = 0.23 * 0.23 * 3.0 * 24  # 3.8088
    assert transfer.gk_N / KN == pytest.approx(100 + own)
    assert not transfer.is_base
    (primary,) = result.lines  # S1 only: S2 has no beams
    keys = {s.key for s in primary.sources}
    assert {"L1", "C3.S2.self_weight", "B1.self_weight"} <= keys
    # 12 m single span: P/2 to each column per source; beam 2.484 × 12 / 2 = 14.904
    a = result.section("C1", "S1")
    by_key = {s.key: n / KN for s, n in a.carried()}
    assert by_key["L1"] == pytest.approx(50.0)
    assert by_key["C3.S2.self_weight"] == pytest.approx(own / 2)
    assert by_key["B1.self_weight"] == pytest.approx(14.904)
    assert a.gk_N / KN == pytest.approx(50 + own / 2 + 14.904 + 0.23 * 0.23 * 3.5 * 24)
    assert a.is_base


def test_column_with_nothing_below_raises() -> None:
    project = ok(cmd.add_column(empty(), PlanPoint(6000, 0), "S2"))
    with pytest.raises(AnalysisInputError, match="C1 above: nothing below at"):
        takedown(project, BS)


def wall_frame() -> Project:
    """Wall W1 (0,0)-(3000,0)-(6000,0), 200 thick, S1-S2; column at (3000, 4500) S1-S2; beam
    on S2 from the wall's middle node to the column with 10 kN/m superimposed dead (L1)."""
    project = ok(
        cmd.add_wall(empty(), "S1", "S2", [PlanPoint(0, 0), PlanPoint(3000, 0), PlanPoint(6000, 0)])
    )
    project = ok(cmd.add_column(project, PlanPoint(3000, 4500), "S1", "S2"))
    project = ok(cmd.add_beam(project, "S2", PlanPoint(3000, 0), PlanPoint(3000, 4500), 230, 450))
    project = ok(load_cmd.set_load_types(project, ["dead", "superimposed_dead", "imposed"]))
    return ok(load_cmd.add_line_loads(project, ["B1"], "superimposed_dead", 10))


def test_wall_collects_beam_reactions_and_self_weight_per_metre() -> None:
    project = wall_frame()
    result = takedown(project, BS)
    wall = next(e.id for e in project.elements if e.kind == "wall")
    # S2: beam 10 × 4.5 / 2 = 22.5 + bare self-weight 2.484 × 4.5 / 2 = 5.589; wall
    # 0.2 × 6 × 3.0 × 24 = 86.4 → 114.489 kN, 19.0815 kN/m over 6 m
    top = result.section(wall, "S2")
    assert top.length_mm == pytest.approx(6000)
    assert top.gk_N / KN == pytest.approx(114.489)
    per_m = next(s for s in top.steps if s.id.endswith(".gk_per_m"))
    assert per_m.value == pytest.approx(19.0815)
    assert per_m.unit == "kN/m"
    # base: + 0.2 × 6 × 3.5 × 24 = 100.8 → 215.289 kN, 35.8815 kN/m
    base = result.section(wall, "S1")
    assert base.is_base
    assert base.gk_N / KN == pytest.approx(215.289)
    assert next(s for s in base.steps if s.id.endswith(".base.gk")).value == pytest.approx(215.289)
    assert next(s for s in base.steps if s.id.endswith(".gk_per_m")).value == pytest.approx(35.8815)


def test_wall_on_two_columns_passes_half_to_each() -> None:
    # wall on S2 only, 6 m long, on columns at both ends on S1: 86.4 kN → 43.2 each
    project = ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1"))
    project = ok(cmd.add_column(project, PlanPoint(6000, 0), "S1"))
    project = ok(cmd.add_wall(project, "S2", None, [PlanPoint(0, 0), PlanPoint(6000, 0)]))
    result = takedown(project, BS)
    for column in ("C1", "C2"):
        section = result.section(column, "S1")
        (from_wall,) = section.above
        assert from_wall.via == "W1 above"
        assert from_wall.force_N / KN == pytest.approx(43.2)
        assert section.gk_N / KN == pytest.approx(43.2 + 0.23 * 0.23 * 3.5 * 24)


def test_ec2_unit_weight_from_the_project_settings() -> None:
    settings = ProjectSettings(code="EC2")
    assert takedown(empty(settings), get_code("EC2")).sections == ()
