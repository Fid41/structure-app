"""Duplicate columns and overlapping beams are refused (spec 10 step 2b, founder)."""

import pytest
from pydantic import ValidationError

from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.geometry import Grid, GridLine, Storey
from engine.model.project import Project, new_project, revalidated
from engine.model.settings import ProjectSettings
from model.sample import CREATED


def base() -> Project:
    grid = Grid(
        id="G1",
        lines=(
            GridLine(label="A", axis="x", offset_mm=0),
            GridLine(label="B", axis="x", offset_mm=6000),
            GridLine(label="C", axis="x", offset_mm=12000),
            GridLine(label="1", axis="y", offset_mm=0),
        ),
    )
    storeys = (
        Storey(id="S1", name="Ground", level_mm=0, height_mm=3000),
        Storey(id="S2", name="First", level_mm=3000, height_mm=3000),
        Storey(id="S3", name="Second", level_mm=6000, height_mm=3000),
    )
    project = new_project(ProjectSettings(), CREATED)
    return project.model_copy(update={"grids": (grid,), "storeys": storeys})


def done(applied: cmd.Applied) -> Project:
    return revalidated(applied.project)


def p(x_mm: float, y_mm: float = 0) -> PlanPoint:
    return PlanPoint(x_mm, y_mm)


# --- columns -----------------------------------------------------------------------------


@pytest.mark.parametrize(("second_from", "second_to"), [("S1", "S1"), ("S2", "S3"), ("S3", "S1")])
def test_column_on_the_same_node_and_a_shared_storey_is_refused(
    second_from: str, second_to: str
) -> None:
    project = done(cmd.add_column(base(), p(0), "S1", "S2"))
    with pytest.raises(
        ValidationError, match="C2 duplicates C1: same node N1 on overlapping storeys"
    ):
        done(cmd.add_column(project, "N1", second_from, second_to))


def test_columns_on_one_node_on_separate_storeys_are_allowed() -> None:
    project = done(cmd.add_column(base(), p(0), "S1", "S1"))
    project = done(cmd.add_column(project, "N1", "S2", "S3"))
    assert [e.id for e in project.elements] == ["C1", "C2"]


def test_extending_a_column_into_another_is_refused() -> None:
    project = done(cmd.add_column(base(), p(0), "S1", "S1"))
    project = done(cmd.add_column(project, "N1", "S3", "S3"))
    with pytest.raises(ValidationError, match="C2 duplicates C1"):
        done(cmd.set_property(project, ["C1"], "storey_to", "S3"))


# --- beams -------------------------------------------------------------------------------


def test_beam_between_the_same_nodes_is_refused_either_way_round() -> None:
    project = done(cmd.add_beam(base(), "S1", p(0), p(6000)))
    with pytest.raises(ValidationError, match="B2 duplicates B1: same nodes N1-N2 on storey S1"):
        done(cmd.add_beam(project, "S1", "N2", "N1"))


def test_same_nodes_on_another_storey_are_allowed() -> None:
    project = done(cmd.add_beam(base(), "S1", p(0), p(6000)))
    project = done(cmd.add_beam(project, "S2", "N1", "N2"))
    assert len(project.elements) == 2


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (3000, 9000),  # partial overlap of 3000 mm
        (1000, 5000),  # inside B1
        (-2000, 8000),  # covers B1
        (6000, 2000),  # shares B1's end and runs back along it
    ],
)
def test_collinear_overlapping_beam_is_refused(start: float, end: float) -> None:
    project = done(cmd.add_beam(base(), "S1", p(0), p(6000)))
    with pytest.raises(ValidationError, match="B2 overlaps B1 on storey S1"):
        done(cmd.add_beam(project, "S1", p(start), p(end)))


def test_beams_meeting_end_to_end_on_one_line_are_allowed() -> None:
    project = done(cmd.add_beam(base(), "S1", p(0), p(6000)))
    project = done(cmd.add_beam(project, "S1", "N2", p(12000)))  # chain along grid 1
    assert [e.id for e in project.elements] == ["B1", "B2"]


def test_parallel_and_crossing_beams_are_allowed() -> None:
    project = done(cmd.add_beam(base(), "S1", p(0), p(6000)))
    project = done(cmd.add_beam(project, "S1", p(0, 2), p(6000, 2)))  # 2 mm off the line
    project = done(cmd.add_beam(project, "S1", p(3000, -3000), p(3000, 3000)))  # crossing
    assert len(project.elements) == 3


def test_overlap_tolerance_along_the_line() -> None:
    project = done(cmd.add_beam(base(), "S1", p(0), p(6000)))
    # 0.9 mm from N2 reuses N2 (node tolerance), so B2 only meets B1; 1.5 mm overlaps.
    allowed = done(cmd.add_beam(project, "S1", p(5999.1, 0.0), p(12000)))
    assert len(allowed.elements) == 2
    with pytest.raises(ValidationError, match="B2 overlaps B1"):
        done(cmd.add_beam(project, "S1", p(5998.5), p(12000)))
