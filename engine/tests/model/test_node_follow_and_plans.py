"""Spec 10 step 2a: nodes follow grid edits, column angle and rotation, plan outlines.
Expected points are hand calculations (cos 30° = 0.866025, sin 30° = 0.5)."""

import math

import pytest
from pydantic import ValidationError

from engine.model import commands as cmd
from engine.model.commands import PlanPoint, quarter_turned
from engine.model.element_geometry import beam_outline, column_outline, element_plans
from engine.model.elements import Column
from engine.model.geometry import Grid, GridLine, GridLineRef, Node, Storey
from engine.model.grid_geometry import Point
from engine.model.node_follow import nodes_following_grids
from engine.model.project import Project, new_project, revalidated
from engine.model.settings import ProjectSettings
from model.sample import CREATED

REL = 1e-9


def grid(gid: str = "G1", **kw: object) -> Grid:
    lines = kw.pop("lines", None) or (
        GridLine(label="A", axis="x", offset_mm=0),
        GridLine(label="B", axis="x", offset_mm=6000),
        GridLine(label="C", axis="x", offset_mm=12000),
        GridLine(label="1", axis="y", offset_mm=0),
        GridLine(label="2", axis="y", offset_mm=4500),
    )
    return Grid.model_validate({"id": gid, "lines": lines, **kw})


def project_with(*grids: Grid) -> Project:
    base = new_project(ProjectSettings(), CREATED)
    storeys = (Storey(id="S1", name="Ground", level_mm=0, height_mm=3500),)
    return base.model_copy(update={"grids": grids, "storeys": storeys})


def at(project: Project, x_mm: float, y_mm: float) -> tuple[Project, str]:
    return cmd.node_at(project, PlanPoint(x_mm, y_mm))


def xy(project: Project, node_id: str) -> tuple[float, float]:
    n = next(n for n in project.nodes if n.id == node_id)
    return n.x_mm, n.y_mm


def edited(project: Project, *grids: Grid) -> Project:
    after = project.model_copy(update={"grids": grids})
    return revalidated(cmd.without_missing_grid_refs(nodes_following_grids(project, after)))


def with_line(g: Grid, label: str, offset_mm: float) -> Grid:
    lines = tuple(
        line.model_copy(update={"offset_mm": offset_mm}) if line.label == label else line
        for line in g.lines
    )
    return g.model_copy(update={"lines": lines})


def close(actual: tuple[float, float], expected: tuple[float, float]) -> None:
    assert actual == pytest.approx(expected, rel=REL, abs=1e-6)


# --- nodes follow grid edits -------------------------------------------------------------


def test_intersection_node_follows_a_spacing_edit() -> None:
    project, n = at(project_with(grid()), 6000, 4500)  # B/2
    after = edited(project, with_line(grid(), "B", 7000))
    close(xy(after, n), (7000, 4500))


def test_node_on_one_line_keeps_its_other_coordinate() -> None:
    project, n = at(project_with(grid()), 6000, 2000)  # on B only
    after = edited(project, with_line(grid(), "B", 7000))
    close(xy(after, n), (7000, 2000))


def test_node_follows_a_moved_line_row() -> None:
    # Moving row B below C in the table: A 0, C 6000, B 12000.
    project, n = at(project_with(grid()), 6000, 4500)
    moved = with_line(with_line(grid(), "C", 6000), "B", 12000)
    lines = sorted(moved.lines, key=lambda line: (line.axis, line.offset_mm))
    after = edited(project, moved.model_copy(update={"lines": tuple(lines)}))
    close(xy(after, n), (12000, 4500))


def test_origin_move_carries_every_node_on_the_grid() -> None:
    project, n1 = at(project_with(grid()), 6000, 4500)
    project, n2 = at(project, 6000, 2000)
    after = edited(project, grid(origin_x_mm=1000, origin_y_mm=500))
    close(xy(after, n1), (7000, 5000))
    close(xy(after, n2), (7000, 2500))


def test_skewed_angle_change_turns_the_node_about_the_origin() -> None:
    skewed = grid(grid_type="skewed", angle_deg=30)
    # B/2 at 30°: (6000 cos30 - 4500 sin30, 6000 sin30 + 4500 cos30) = (2946.152, 6897.114)
    project, n = at(project_with(skewed), 2946.1524227, 6897.1143170)
    assert next(x for x in project.nodes).grid_lines == (
        GridLineRef(grid_id="G1", label="B"),
        GridLineRef(grid_id="G1", label="2"),
    )
    after = edited(project, grid(grid_type="skewed", angle_deg=45))
    s = math.sqrt(0.5)  # 45°: (6000 - 4500) s, (6000 + 4500) s
    close(xy(after, n), (1500 * s, 10500 * s))


def test_cross_grid_node_goes_to_the_new_crossing() -> None:
    g2 = Grid(
        id="G2",
        grid_type="skewed",
        origin_x_mm=20000,
        angle_deg=30,
        lines=(GridLine(label="P", axis="x", offset_mm=0),),
    )
    # G2 line P runs from (20000, 0) along (-sin30, cos30); it meets G1 line 2 (y 4500)
    # at t = 4500 / cos30 = 5196.152: x = 20000 - 0.5 t = 17401.924.
    project, n = at(project_with(grid(), g2), 17401.9237886, 4500)
    labels = {(r.grid_id, r.label) for r in project.nodes[0].grid_lines}
    assert labels == {("G1", "2"), ("G2", "P")}
    after = edited(project, with_line(grid(), "2", 6000), g2)
    # y 6000: t = 6000 / cos30 = 6928.203, x = 20000 - 3464.102 = 16535.898
    close(xy(after, n), (16535.8983849, 6000))


def test_deleted_line_drops_the_ref_and_keeps_following_the_rest() -> None:
    project, n = at(project_with(grid()), 6000, 4500)
    lines = tuple(line for line in grid().lines if line.label != "B")
    after = edited(project, with_line(grid(lines=lines), "2", 5000))
    close(xy(after, n), (6000, 5000))
    assert after.nodes[0].grid_lines == (GridLineRef(grid_id="G1", label="2"),)


def test_editing_another_grid_leaves_the_node_untouched() -> None:
    other = Grid(id="G2", lines=(GridLine(label="Z", axis="x", offset_mm=50_000),))
    project, _ = at(project_with(grid(grid_type="skewed", angle_deg=30), other), 0, 0)
    after = project.model_copy(update={"grids": (project.grids[0], with_line(other, "Z", 60_000))})
    assert nodes_following_grids(project, after).nodes == project.nodes


def test_nodes_meeting_after_a_grid_edit_are_refused() -> None:
    project, _ = at(project_with(grid()), 0, 0)  # A/1
    project, _ = at(project, 6000, 0)  # B/1
    with pytest.raises(ValidationError, match=r"nodes N1 and N2 are 0.5 mm apart"):
        edited(project, with_line(grid(), "B", 0.5))


def test_node_without_refs_stays() -> None:
    base = project_with(grid())
    free = Node(id="N1", x_mm=3000, y_mm=2000)
    project = base.model_copy(update={"nodes": (free,)})
    after = edited(project, grid(origin_x_mm=1000))
    assert xy(after, "N1") == (3000, 2000)


# --- column angle and rotation -----------------------------------------------------------


def test_column_on_a_skewed_grid_takes_the_grid_angle() -> None:
    project = project_with(grid(grid_type="skewed", angle_deg=30))
    applied = cmd.add_column(project, PlanPoint(0, 0), "S1")
    column = revalidated(applied.project).elements[0]
    assert isinstance(column, Column) and column.angle_deg == 30


def test_column_off_the_grid_or_given_an_angle() -> None:
    project = project_with(grid(grid_type="skewed", angle_deg=30))
    off = revalidated(cmd.add_column(project, PlanPoint(-7777, 3333), "S1").project)
    assert off.elements[0].angle_deg == 0  # type: ignore[union-attr]
    given = revalidated(cmd.add_column(project, PlanPoint(0, 0), "S1", angle_deg=-45).project)
    assert given.elements[0].angle_deg == -45  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("angle", "turned"), [(0, 90), (90, 0), (30, -60), (-60, 30), (17.5, -72.5), (-89, 1)]
)
def test_quarter_turn_stays_in_minus_90_to_90(angle: float, turned: float) -> None:
    assert quarter_turned(angle, 1) == pytest.approx(turned)


def test_rotate_columns_label_and_kind_check() -> None:
    project = revalidated(cmd.add_column(project_with(grid()), PlanPoint(0, 0), "S1").project)
    project = revalidated(cmd.add_column(project, PlanPoint(6000, 0), "S1").project)
    one = cmd.rotate_columns(project, ["C1"])
    assert one.label == "Rotate C1 90°"
    assert revalidated(one.project).elements[0].angle_deg == 90  # type: ignore[union-attr]
    assert cmd.rotate_columns(project, ["C1", "C2"]).label == "Rotate 2 columns 90°"
    beamed = revalidated(cmd.add_beam(project, "S1", "N1", "N2").project)
    with pytest.raises(cmd.CommandError, match="B1 is not a column"):
        cmd.rotate_columns(beamed, ["B1"])


@pytest.mark.parametrize("angle", [-90.0, 95.0, math.inf])
def test_column_angle_outside_range_is_refused(angle: float) -> None:
    with pytest.raises(ValidationError):
        Column(id="C1", node="N1", storey_from="S", storey_to="S", b_mm=1, h_mm=1, angle_deg=angle)


# --- plan outlines -----------------------------------------------------------------------


def test_column_outline_orthogonal() -> None:
    corners = column_outline(Point(6000, 4500), 300, 500, 0)
    assert corners == (
        Point(5850, 4250),
        Point(6150, 4250),
        Point(6150, 4750),
        Point(5850, 4750),
    )


def test_column_outline_on_a_30_degree_grid() -> None:
    corners = column_outline(Point(0, 0), 300, 500, 30)
    # (-150, -250): x = -150 cos30 + 250 sin30 = -4.904, y = -150 sin30 - 250 cos30 = -291.506
    # (150, -250):  x = 150 cos30 + 250 sin30 = 254.904, y = 150 sin30 - 250 cos30 = -141.506
    expected = [(-4.9038106, -291.5063509), (254.9038106, -141.5063509)]
    for corner, (x, y) in zip(corners[:2], expected, strict=True):
        close((corner.x_mm, corner.y_mm), (x, y))
    close((corners[2].x_mm, corners[2].y_mm), (4.9038106, 291.5063509))  # point symmetry


def test_beam_outline_horizontal() -> None:
    assert beam_outline(Point(0, 0), Point(6000, 0), 230) == (
        Point(0, -115),
        Point(6000, -115),
        Point(6000, 115),
        Point(0, 115),
    )


def test_beam_outline_and_label_on_a_sloping_beam() -> None:
    project = project_with(grid())
    project = revalidated(
        cmd.add_beam(project, "S1", PlanPoint(0, 0), PlanPoint(-3000, 4000), b_mm=230).project
    )
    _, beams = element_plans(project)
    plan = beams[0]
    # length 5000; left normal (-0.8, -0.6) × 115 = (-92, -69)
    assert plan.outline[0] == Point(92, 69)
    assert plan.outline[2] == Point(-3000 - 92, 4000 - 69)
    assert plan.label_point == Point(-1500, 2000)
    # atan2(4000, -3000) = 126.870° → readable -53.130°
    assert plan.text_angle_deg == pytest.approx(-53.1301024)


def test_column_plan_lists_every_storey_it_spans() -> None:
    base = project_with(grid())
    storeys = (
        Storey(id="S1", name="G", level_mm=0, height_mm=3000),
        Storey(id="S2", name="1", level_mm=3000, height_mm=3000),
        Storey(id="S3", name="2", level_mm=6000, height_mm=3000),
    )
    project = base.model_copy(update={"storeys": storeys})
    project = revalidated(cmd.add_column(project, PlanPoint(0, 0), "S3", "S1").project)
    columns, _ = element_plans(project)
    assert columns[0].storey_ids == ("S1", "S2", "S3")
