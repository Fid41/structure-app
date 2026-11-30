"""Beam lines, what holds their supports and the solve order (spec 15 step 2a).

Storeys S1 Ground / S2 First (`empty`); beams 230 × 450; columns on S1 only."""

import pytest

from api.test_validation_rules import issues
from engine.analysis.beam_lines import BeamLine, beam_lines, crossings
from engine.analysis.beam_model import SupportType
from engine.analysis.errors import AnalysisInputError
from engine.model import commands as cmd
from engine.model.commands import FreeEnd, PlanPoint
from engine.model.project import Project
from loads.test_self_weight import beam, beam_at, empty, ok


def column(project: Project, x: float, y: float) -> Project:
    return ok(cmd.add_column(project, PlanPoint(x, y), "S1"))


def columns(project: Project, *points: tuple[float, float]) -> Project:
    for x, y in points:
        project = column(project, x, y)
    return project


def line_of(lines: tuple[BeamLine, ...], beam_id: str) -> BeamLine:
    (found,) = [line for line in lines if beam_id in {b.beam_id for b in line.beams}]
    return found


def holders(line: BeamLine) -> list[tuple[str, str | None, float | None]]:
    return [(s.holder.kind, s.holder.element_id, s.holder.position_mm) for s in line.supports]


def test_collinear_beams_form_one_line_over_columns() -> None:
    project = columns(empty(), (0, 0), (6000, 0), (12000, 0))
    project = beam(project, 0, 0, 6000, 0)
    project = beam(project, 12000, 0, 6000, 0)  # drawn the other way
    (line,) = beam_lines(project, "S1")
    assert line.id == "B1+B2"
    assert line.spans_mm == pytest.approx((6000, 6000))
    assert [h[0] for h in holders(line)] == ["column"] * 3
    assert [s.support for s in line.supports] == [SupportType.PINNED] * 3
    # positions along the line from each beam's own start
    b2 = line.beams[1]
    assert (b2.start_x_mm, b2.end_x_mm, b2.x_mm(1000)) == pytest.approx((12000, 6000, 11000))


def test_perpendicular_beams_are_separate_lines() -> None:
    project = columns(empty(), (0, 0), (6000, 0), (6000, 4500))
    project = beam(beam(project, 0, 0, 6000, 0), 6000, 0, 6000, 4500)
    assert sorted(line.id for line in beam_lines(project, "S1")) == ["B1", "B2"]


def test_secondary_on_a_primary_span_is_solved_first() -> None:
    # primary B1 0-12000 on columns; secondary from its mid-span (no node there) to a column
    project = columns(empty(), (0, 0), (12000, 0), (6000, 4500))
    project = beam(project, 0, 0, 12000, 0)
    project = beam(project, 6000, 0, 6000, 4500)
    lines = beam_lines(project, "S1")
    assert [line.id for line in lines] == ["B2", "B1"]
    secondary = line_of(lines, "B2")
    assert holders(secondary)[0] == ("beam", "B1", 6000.0)
    assert holders(secondary)[1][0] == "column"
    # the primary has no support at the secondary
    assert [h[0] for h in holders(line_of(lines, "B1"))] == ["column", "column"]


def test_secondary_at_an_interior_node_of_the_primary() -> None:
    project = columns(empty(), (0, 0), (12000, 0), (6000, 4500))
    project = beam(beam(project, 0, 0, 6000, 0), 6000, 0, 12000, 0)
    project = beam(project, 6000, 4500, 6000, 0)
    lines = beam_lines(project, "S1")
    assert [line.id for line in lines] == ["B3", "B1+B2"]
    assert holders(line_of(lines, "B3"))[1] == ("beam", "B1+B2", 6000.0)
    assert line_of(lines, "B1").spans_mm == pytest.approx((12000,))


def test_lines_resting_on_each_other_raise() -> None:
    # pinwheel: A rests on B, B on C, C on D, D on A; each has a column at its other end
    project = columns(empty(), (-2000, 0), (6000, -2000), (8000, 6000), (0, 8000))
    project = beam(project, -2000, 0, 6000, 0)
    project = beam(project, 6000, -2000, 6000, 6000)
    project = beam(project, 8000, 6000, 0, 6000)
    project = beam(project, 0, 8000, 0, 0)
    with pytest.raises(AnalysisInputError, match="rest on each other"):
        beam_lines(project, "S1")


def crossing_frame(column_at_crossing: bool) -> Project:
    project = columns(empty(), (0, 0), (6000, 0), (3000, -3000), (3000, 3000))
    if column_at_crossing:
        project = column(project, 3000, 0)
    project = beam(beam(project, 0, 0, 3000, 0), 3000, 0, 6000, 0)
    return beam(beam(project, 3000, -3000, 3000, 0), 3000, 0, 3000, 3000)


def test_crossing_lines_are_listed_and_independent() -> None:
    project = crossing_frame(column_at_crossing=False)
    node = next(n.id for n in project.nodes if (n.x_mm, n.y_mm) == (3000, 0))
    assert crossings(project, "S1") == [("B1", "B3", node)]
    for line in beam_lines(project, "S1"):
        assert [h[0] for h in holders(line)] == ["column", "column"]
        assert line.spans_mm == pytest.approx((6000,))


def test_crossing_at_a_column_is_not_listed() -> None:
    project = crossing_frame(column_at_crossing=True)
    assert crossings(project, "S1") == []
    assert all(len(line.supports) == 3 for line in beam_lines(project, "S1"))


def test_crossing_warning() -> None:
    project = crossing_frame(column_at_crossing=False)
    node = next(n.id for n in project.nodes if (n.x_mm, n.y_mm) == (3000, 0))
    (found,) = issues(project, "CROSSING_BEAMS_NO_SUPPORT")
    assert (found.severity, found.select_keys, found.storey_id) == (
        "warning",
        ("element:B1", "element:B3"),
        "S1",
    )
    assert found.message == (
        f"B1 and B3 cross at {node} with no column: analysed as independent; "
        "check deflection compatibility"
    )
    assert found.fix == f"Add a column at {node}, or end one beam on the other."
    assert found.extent is not None
    assert issues(crossing_frame(column_at_crossing=True), "CROSSING_BEAMS_NO_SUPPORT") == []


def test_wall_support() -> None:
    # the beam ends at the wall's first node
    project = column(empty(), 0, 0)
    project = ok(cmd.add_wall(project, "S1", None, [PlanPoint(6000, 0), PlanPoint(6000, 3000)]))
    project = beam(project, 0, 0, 6000, 0)
    wall = next(e.id for e in project.elements if e.kind == "wall")
    (line,) = beam_lines(project, "S1")
    assert holders(line) == [("column", "C1", None), ("wall", wall, None)]


def test_free_cantilever_tip_and_a_lone_cantilever() -> None:
    project = columns(empty(), (0, 0), (6000, 0))
    project = beam(project, 0, 0, 6000, 0)
    project = ok(
        cmd.add_beam(project, "S1", PlanPoint(6000, 0), FreeEnd(PlanPoint(8000, 0), 1500), 230, 450)
    )
    (line,) = beam_lines(project, "S1")
    assert line.spans_mm == pytest.approx((6000, 1500))
    assert [s.support for s in line.supports] == [
        SupportType.PINNED,
        SupportType.PINNED,
        SupportType.FREE,
    ]
    assert holders(line)[2] == ("free", None, None)
    lone = ok(
        cmd.add_beam(
            column(empty(), 0, 0), "S1", PlanPoint(0, 0), FreeEnd(PlanPoint(10, 0), 2000), 230, 450
        )
    )
    (root,) = beam_lines(lone, "S1")
    assert [s.support for s in root.supports] == [SupportType.FIXED, SupportType.FREE]


def test_unsupported_end_raises() -> None:
    project = beam(column(empty(), 0, 0), 0, 0, 6000, 0)
    beam_id = beam_at(project, 0, 0, 6000, 0)
    with pytest.raises(AnalysisInputError, match=f"{beam_id}: end at .* is not supported"):
        beam_lines(project, "S1")


def test_lines_are_per_storey() -> None:
    project = columns(empty(), (0, 0), (6000, 0))
    project = beam(project, 0, 0, 6000, 0)
    assert beam_lines(project, "S2") == ()
