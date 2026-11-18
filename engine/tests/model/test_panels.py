"""Slab panels (spec 10 step 3, unit 3.7): closed loops of beams and walls on a storey,
rectangular / L-shaped / skewed bays, T-junctions, crossings, dangling and open edges; slab
placement in a panel, type rules, overlapping walls and duplicate slabs. Expected values
are hand calculations given beside each test."""

import math

import pytest
from pydantic import ValidationError

from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Slab, Wall
from engine.model.geometry import Storey
from engine.model.grid_geometry import Point
from engine.model.panels import (
    IRREGULAR_NOTE,
    contains,
    detect_panels,
    label_point,
    panel_at,
    slab_panel,
)
from engine.model.project import Project, new_project, revalidated
from engine.model.settings import ProjectSettings
from engine.validation.slabs import slab_issues
from model.sample import CREATED, full_project

Segment = tuple[float, float, float, float]


def empty() -> Project:
    storeys = (
        Storey(id="S1", name="Ground", level_mm=0, height_mm=3000),
        Storey(id="S2", name="First", level_mm=3000, height_mm=3000),
    )
    return new_project(ProjectSettings(), CREATED).model_copy(update={"storeys": storeys})


def with_beams(project: Project, *segments: Segment, storey: str = "S1") -> Project:
    for x1, y1, x2, y2 in segments:
        project = revalidated(
            cmd.add_beam(project, storey, PlanPoint(x1, y1), PlanPoint(x2, y2)).project
        )
    return project


def rectangle(x0: float, y0: float, x1: float, y1: float) -> tuple[Segment, ...]:
    return ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0))


def corners(panel_polygon: tuple[Point, ...]) -> set[tuple[float, float]]:
    return {(round(p.x_mm, 3), round(p.y_mm, 3)) for p in panel_polygon}


def ok(applied: cmd.Applied) -> Project:
    return revalidated(applied.project)


# --- detection ---------------------------------------------------------------------------


def test_two_by_two_bays_give_four_rectangular_panels() -> None:
    # Grid x 0 / 6000 / 12000, y 0 / 4500 / 9000; a beam on every bay side (12 beams).
    segments: list[Segment] = []
    for y in (0, 4500, 9000):
        segments += [(0, y, 6000, y), (6000, y, 12000, y)]
    for x in (0, 6000, 12000):
        segments += [(x, 0, x, 4500), (x, 4500, x, 9000)]
    panels = detect_panels(with_beams(empty(), *segments), "S1")
    assert len(panels) == 4
    assert [corners(p.polygon) for p in panels] == [
        {(0, 0), (6000, 0), (6000, 4500), (0, 4500)},
        {(6000, 0), (12000, 0), (12000, 4500), (6000, 4500)},
        {(0, 4500), (6000, 4500), (6000, 9000), (0, 9000)},
        {(6000, 4500), (12000, 4500), (12000, 9000), (6000, 9000)},
    ]
    for p in panels:
        assert (p.shape, p.lx_mm, p.ly_mm, p.suggested_type) == (
            "rectangular",
            4500,
            6000,
            "two_way",
        )
        assert len(p.members) == 4
        assert p.area_mm2 == pytest.approx(6000 * 4500)


def test_continuous_beams_crossing_without_nodes_are_split() -> None:
    # Three full-length beams each way (nodes only at their ends): 4 panels, as above.
    segments: list[Segment] = [(0, y, 12000, y) for y in (0, 4500, 9000)]
    segments += [(x, 0, x, 9000) for x in (0, 6000, 12000)]
    project = with_beams(empty(), *segments)
    panels = detect_panels(project, "S1")
    assert len(panels) == 4
    # bottom-left: H0 (B1), H1 (B2), V0 (B4), V1 (B5)
    assert set(panels[0].members) == {"B1", "B2", "B4", "B5"}
    assert len(project.nodes) == 8  # beam ends only: no node at the 5 inner crossings


def test_t_junction_splits_the_long_beam() -> None:
    # 6000 × 4500 bay; B5 from the middle of B1 (no node there) to the middle of B3.
    project = with_beams(empty(), *rectangle(0, 0, 6000, 4500), (3000, 0, 3000, 4500))
    left, right = detect_panels(project, "S1")
    assert corners(left.polygon) == {(0, 0), (3000, 0), (3000, 4500), (0, 4500)}
    assert corners(right.polygon) == {(3000, 0), (6000, 0), (6000, 4500), (3000, 4500)}
    assert set(left.members) == {"B1", "B5", "B3", "B4"}
    assert set(right.members) == {"B1", "B2", "B3", "B5"}
    assert (left.lx_mm, left.ly_mm, left.suggested_type) == (3000, 4500, "two_way")


def test_crossing_beams_inside_a_bay_make_four_panels() -> None:
    # Two beams T into the sides and cross at (3000, 2250) without a node: 3000 × 2250 each.
    project = with_beams(
        empty(), *rectangle(0, 0, 6000, 4500), (3000, 0, 3000, 4500), (0, 2250, 6000, 2250)
    )
    panels = detect_panels(project, "S1")
    assert len(panels) == 4
    assert all((p.lx_mm, p.ly_mm) == (2250, 3000) for p in panels)


def test_l_shaped_bay_is_one_irregular_panel() -> None:
    # Area = 6000 × 3000 + 3000 × 3000 = 27e6 mm²; centroid (2500, 2500) by hand.
    outline: list[Segment] = [
        (0, 0, 6000, 0),
        (6000, 0, 6000, 3000),
        (6000, 3000, 3000, 3000),
        (3000, 3000, 3000, 6000),
        (3000, 6000, 0, 6000),
        (0, 6000, 0, 0),
    ]
    (panel,) = detect_panels(with_beams(empty(), *outline), "S1")
    assert panel.shape == "irregular"
    assert panel.suggested_type == "irregular"
    assert (panel.lx_mm, panel.ly_mm) == (None, None)
    assert len(panel.polygon) == 6
    assert len(panel.members) == 6
    assert panel.area_mm2 == pytest.approx(27e6)
    centre = label_point(panel.polygon)
    assert (centre.x_mm, centre.y_mm) == pytest.approx((2500, 2500))


def test_skewed_bay_is_rectangular() -> None:
    # 6000 × 4500 bay turned 30° about (1000, 2000): u = (cos 30°, sin 30°), v = (-sin, cos).
    # P1 = (1000 + 6000 × 0.866025, 2000 + 3000) = (6196.152, 5000)
    # P2 = P1 + 4500 v = (3946.152, 8897.114); P3 = (-1250, 5897.114)
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    p0 = (1000.0, 2000.0)
    p1 = (p0[0] + 6000 * c, p0[1] + 6000 * s)
    p2 = (p1[0] - 4500 * s, p1[1] + 4500 * c)
    p3 = (p0[0] - 4500 * s, p0[1] + 4500 * c)
    ring = [p0, p1, p2, p3]
    segments = [(*ring[i], *ring[(i + 1) % 4]) for i in range(4)]
    (panel,) = detect_panels(with_beams(empty(), *segments), "S1")
    assert corners(panel.polygon) == {
        (1000, 2000),
        (6196.152, 5000),
        (3946.152, 8897.114),
        (-1250, 5897.114),
    }
    assert panel.shape == "rectangular"
    assert (panel.lx_mm, panel.ly_mm) == pytest.approx((4500, 6000))
    assert panel.suggested_type == "two_way"


@pytest.mark.parametrize(
    ("long_mm", "expected"),
    [(9000, "two_way"), (9001, "one_way")],  # ly/lx = 2.0 exactly / 2.0002
)
def test_one_way_suggested_above_an_aspect_ratio_of_two(long_mm: float, expected: str) -> None:
    (panel,) = detect_panels(with_beams(empty(), *rectangle(0, 0, long_mm, 4500)), "S1")
    assert panel.suggested_type == expected


def test_a_corner_off_square_by_more_than_one_degree_is_irregular() -> None:
    # Top-right corner moved 100 mm right: the right side leans atan(100/4500) = 1.27°.
    segments: list[Segment] = [
        (0, 0, 6000, 0),
        (6000, 0, 6100, 4500),
        (6100, 4500, 0, 4500),
        (0, 4500, 0, 0),
    ]
    (panel,) = detect_panels(with_beams(empty(), *segments), "S1")
    assert panel.shape == "irregular"


def test_dangling_beams_and_open_regions_give_no_panel() -> None:
    project = with_beams(empty(), *rectangle(0, 0, 6000, 4500), (6000, 0, 8000, 0))
    (panel,) = detect_panels(project, "S1")
    assert "B5" not in panel.members  # the overhang is not part of any panel
    three_sides = with_beams(empty(), *rectangle(0, 0, 6000, 4500)[:3])
    assert detect_panels(three_sides, "S1") == ()


def test_outer_face_is_not_a_panel_and_other_storeys_are_separate() -> None:
    project = with_beams(empty(), *rectangle(0, 0, 6000, 4500))
    (panel,) = detect_panels(project, "S1")
    assert panel.area_mm2 > 0
    assert detect_panels(project, "S2") == ()


def test_walls_bound_panels_on_every_storey_they_span() -> None:
    project = ok(
        cmd.add_wall(
            empty(), "S1", "S2", [PlanPoint(0, 0), PlanPoint(6000, 0), PlanPoint(6000, 4500)]
        )
    )
    project = with_beams(project, (6000, 4500, 0, 4500), (0, 4500, 0, 0), storey="S2")
    (panel,) = detect_panels(project, "S2")
    assert set(panel.members) == {"W1", "B1", "B2"}
    assert detect_panels(project, "S1") == ()  # the beams are on S2 only


def test_a_wall_on_another_storey_is_ignored() -> None:
    project = ok(
        cmd.add_wall(empty(), "S1", None, [PlanPoint(0, 0), PlanPoint(6000, 0)], is_core=False)
    )
    project = with_beams(
        project, (6000, 0, 6000, 4500), (6000, 4500, 0, 4500), (0, 4500, 0, 0), storey="S2"
    )
    assert detect_panels(project, "S2") == ()


def test_beam_on_a_wall_line_is_one_edge_with_both_members() -> None:
    project = ok(cmd.add_wall(empty(), "S1", None, [PlanPoint(0, 0), PlanPoint(6000, 0)]))
    project = with_beams(project, *rectangle(0, 0, 6000, 4500))
    (panel,) = detect_panels(project, "S1")
    assert set(panel.members) == {"W1", "B1", "B2", "B3", "B4"}


def test_point_picks_the_innermost_panel() -> None:
    project = with_beams(empty(), *rectangle(0, 0, 12000, 9000), *rectangle(3000, 3000, 6000, 6000))
    panels = detect_panels(project, "S1")
    assert len(panels) == 2
    inner = panel_at(panels, Point(4000, 4000))
    outer = panel_at(panels, Point(1000, 1000))
    assert inner is not None and set(inner.members) == {"B5", "B6", "B7", "B8"}
    assert outer is not None and set(outer.members) == {"B1", "B2", "B3", "B4"}
    assert panel_at(panels, Point(-1, -1)) is None


def test_label_point_moves_inside_a_thin_l() -> None:
    # Arms 500 mm wide: centroid (1684.8, 1684.8) lies outside; the line y = 1684.8 is
    # inside for 0 < x < 500, so the label goes to (250, 1684.8).
    polygon = (
        Point(0, 0),
        Point(6000, 0),
        Point(6000, 500),
        Point(500, 500),
        Point(500, 6000),
        Point(0, 6000),
    )
    at = label_point(polygon)
    assert (at.x_mm, at.y_mm) == pytest.approx((250, 1684.783), abs=1e-3)
    assert contains(polygon, at)


# --- slabs in panels ---------------------------------------------------------------------


def bay(long_mm: float = 6000) -> Project:
    return with_beams(empty(), *rectangle(0, 0, long_mm, 4500))


def test_slab_placed_by_a_point_takes_the_panel_boundary_and_suggestion() -> None:
    applied = cmd.add_slab(bay(10000), "S1", at=PlanPoint(1000, 1000))
    assert applied.label == "Add slab S1"
    slab = ok(applied).elements[-1]
    assert slab == Slab(
        id="S1",
        storey_id="S1",
        boundary=("B1", "B2", "B3", "B4"),
        slab_type="one_way",  # 10000 / 4500 = 2.22 > 2
        thickness_mm=150,
    )


def test_slab_point_outside_every_panel_is_refused() -> None:
    with pytest.raises(cmd.CommandError, match="no closed panel here"):
        cmd.add_slab(bay(), "S1", at=PlanPoint(-500, 1000))
    with pytest.raises(cmd.CommandError, match="unknown storey S9"):
        cmd.add_slab(bay(), "S9", at=PlanPoint(1000, 1000))
    with pytest.raises(cmd.CommandError, match="not both"):
        cmd.add_slab(bay(), "S1", ["B1"], at=PlanPoint(1000, 1000))


def test_a_panel_takes_one_slab() -> None:
    project = ok(cmd.add_slab(bay(), "S1", at=PlanPoint(1000, 1000)))
    with pytest.raises(cmd.CommandError, match="this panel already has slab S1"):
        cmd.add_slab(project, "S1", at=PlanPoint(2000, 2000))
    duplicate = Slab(id="S2", storey_id="S1", boundary=("B4", "B1", "B2", "B3"), thickness_mm=150)
    with pytest.raises(ValidationError, match="S2 duplicates S1: same boundary on storey S1"):
        revalidated(project.model_copy(update={"elements": (*project.elements, duplicate)}))


def l_bay() -> Project:
    return with_beams(
        empty(),
        (0, 0, 6000, 0),
        (6000, 0, 6000, 3000),
        (6000, 3000, 3000, 3000),
        (3000, 3000, 3000, 6000),
        (3000, 6000, 0, 6000),
        (0, 6000, 0, 0),
    )


def test_irregular_panel_takes_only_the_irregular_type() -> None:
    project = ok(cmd.add_slab(l_bay(), "S1", at=PlanPoint(1000, 1000)))
    assert project.elements[-1].slab_type == "irregular"  # type: ignore[union-attr]
    with pytest.raises(cmd.CommandError) as refused:
        cmd.add_slab(l_bay(), "S1", slab_type="two_way", at=PlanPoint(1000, 1000))
    assert str(refused.value) == (
        f"S1: the panel is not rectangular, so its type is irregular ({IRREGULAR_NOTE})"
    )
    assert IRREGULAR_NOTE == "irregular panel: add a beam to split it into rectangular panels"
    with pytest.raises(cmd.CommandError, match="S1: the panel is not rectangular"):
        cmd.set_property(project, ["S1"], "slab_type", "one_way")


def test_rectangular_panel_refuses_the_irregular_type() -> None:
    with pytest.raises(cmd.CommandError, match="S1: the panel is rectangular; choose one-way"):
        cmd.add_slab(bay(), "S1", slab_type="irregular", at=PlanPoint(1000, 1000))
    project = ok(cmd.add_slab(bay(), "S1", at=PlanPoint(1000, 1000)))
    with pytest.raises(cmd.CommandError, match="S1: the panel is rectangular"):
        cmd.set_property(project, ["S1"], "slab_type", "irregular")
    changed = ok(cmd.set_property(project, ["S1"], "slab_type", "one_way"))
    assert changed.elements[-1].slab_type == "one_way"  # type: ignore[union-attr]


def test_ambiguous_boundary_is_refused() -> None:
    # A closed core wall crossed by one beam: both halves are bounded by {W1, B1}.
    square = [PlanPoint(0, 0), PlanPoint(6000, 0), PlanPoint(6000, 4500), PlanPoint(0, 4500)]
    project = ok(cmd.add_wall(empty(), "S1", None, [*square, PlanPoint(0, 0)], is_core=True))
    project = with_beams(project, (0, 2250, 6000, 2250))
    assert len(detect_panels(project, "S1")) == 2
    with pytest.raises(cmd.CommandError, match="also bound another panel"):
        cmd.add_slab(project, "S1", at=PlanPoint(1000, 1000))


def test_splitting_a_panel_breaks_its_slab_which_is_kept() -> None:
    project = ok(cmd.add_slab(bay(), "S1", at=PlanPoint(1000, 1000)))
    slab = project.elements[-1]
    assert isinstance(slab, Slab) and slab_panel(project, slab) is not None
    assert slab_issues(project) == ()
    split = with_beams(project, (3000, 0, 3000, 4500))
    assert [e.id for e in split.elements if isinstance(e, Slab)] == ["S1"]
    assert slab_panel(split, slab) is None
    assert slab_issues(split) == (
        ("S1", "S1: its beams and walls no longer close exactly one panel"),
    )


def test_type_that_no_longer_fits_is_an_issue() -> None:
    project = ok(cmd.add_slab(bay(), "S1", at=PlanPoint(1000, 1000)))
    irregular = project.model_copy(
        update={
            "elements": tuple(
                e.model_copy(update={"slab_type": "irregular"}) if isinstance(e, Slab) else e
                for e in project.elements
            )
        }
    )
    assert slab_issues(irregular) == (
        ("S1", "S1: the panel is rectangular; choose one-way or two-way"),
    )


def test_boundary_form_must_close_exactly_one_panel() -> None:
    with pytest.raises(cmd.CommandError) as refused:
        cmd.add_slab(bay(), "S1", ["B1"])
    assert str(refused.value) == (
        "no closed panel has the boundary B1 on storey S1;"
        " a slab needs beams or walls that close a loop"
    )
    project = ok(cmd.add_slab(bay(), "S1", ["B3", "B1", "B2", "B4"]))
    slab = project.elements[-1]
    assert isinstance(slab, Slab) and slab.slab_type == "two_way"
    assert slab_issues(project) == ()


# --- walls -------------------------------------------------------------------------------


def wall(
    project: Project, storey_from: str, storey_to: str, *points: tuple[float, float]
) -> Project:
    return ok(cmd.add_wall(project, storey_from, storey_to, [PlanPoint(x, y) for x, y in points]))


def test_collinear_walls_on_overlapping_storeys_are_refused() -> None:
    project = wall(empty(), "S1", "S2", (0, 0), (6000, 0))
    with pytest.raises(ValidationError, match=r"W2 overlaps W1 \(collinear walls sharing a length"):
        wall(project, "S2", "S2", (3000, 0), (9000, 0))
    on_s1_only = wall(empty(), "S1", "S1", (0, 0), (6000, 0))
    other_storey = wall(on_s1_only, "S2", "S2", (3000, 0), (9000, 0))
    assert [e.id for e in other_storey.elements] == ["W1", "W2"]
    end_to_end = wall(project, "S1", "S2", (6000, 0), (9000, 0))
    assert [e.id for e in end_to_end.elements] == ["W1", "W2"]


def test_a_wall_doubling_back_is_refused() -> None:
    with pytest.raises(ValidationError, match="W1 doubles back on itself"):
        wall(empty(), "S1", "S1", (0, 0), (6000, 0), (3000, 0))
    with pytest.raises(ValidationError, match="W1 doubles back on itself"):
        wall(empty(), "S1", "S1", (0, 0), (6000, 0), (0, 0))
    straight = wall(empty(), "S1", "S1", (0, 0), (3000, 0), (6000, 0))
    assert isinstance(straight.elements[0], Wall)


def test_sample_project_slab_s1_closes_and_s2_is_broken() -> None:
    project = full_project()
    (panel,) = detect_panels(project, "L1")
    assert (panel.members, panel.shape) == (("B1", "B2", "W1"), "rectangular")
    assert slab_issues(project) == (
        ("S2", "S2: its beams and walls no longer close exactly one panel"),
    )
