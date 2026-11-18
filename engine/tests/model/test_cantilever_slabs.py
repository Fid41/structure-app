"""Cantilever slabs (spec 10 step 3c, unit 3.7): outline from the beam's outer face, side
from a point, the back-slab rule, overlaps, later breakage as issues, delete warnings and
edits. Expected values are hand calculations given beside each test."""

import math

import pytest
from pydantic import ValidationError

from engine.model import commands as cmd
from engine.model.cantilever_slabs import outline, side_toward
from engine.model.commands import PlanPoint
from engine.model.elements import Beam, Slab, SlabCantilever
from engine.model.grid_geometry import Point
from engine.model.project import Project, revalidated
from engine.model.tree import model_tree
from engine.validation.slabs import slab_issues

from .test_panels import empty, rectangle, with_beams


def ok(applied: cmd.Applied) -> Project:
    return revalidated(applied.project)


def element(project: Project, element_id: str) -> object:
    return next(e for e in project.elements if e.id == element_id)


def bay_with_slab() -> Project:
    """Beams B1 (bottom, 0,0 → 6000,0), B2 (right), B3 (top, 6000,4500 → 0,4500), B4 (left),
    all 230 wide; slab S1 in the bay."""
    project = with_beams(empty(), *rectangle(0, 0, 6000, 4500))
    return ok(cmd.add_slab(project, "S1", at=PlanPoint(3000, 2000)))


def corners(polygon: tuple[Point, ...]) -> set[tuple[float, float]]:
    return {(round(p.x_mm, 3), round(p.y_mm, 3)) for p in polygon}


def beam(project: Project, beam_id: str) -> Beam:
    found = element(project, beam_id)
    assert isinstance(found, Beam)
    return found


def test_outline_edge_is_half_the_width_plus_the_projection_from_the_centreline() -> None:
    # Founder check: 230-wide beam, projection 1500 → outer edge 115 + 1500 = 1615 from the
    # centreline (y = 4500), inner edge at the face (4500 + 115).
    applied = cmd.add_cantilever_slab(bay_with_slab(), "S1", "B3", 1500, PlanPoint(3000, 5500))
    assert (applied.label, applied.created) == ("Add slab S2", ("S2",))
    project = ok(applied)
    slab = element(project, "S2")
    assert slab == Slab(
        id="S2",
        storey_id="S1",
        boundary=("B3",),
        slab_type="one_way",
        thickness_mm=150,
        cantilever=SlabCantilever(projection_mm=1500, side="right"),
    )
    assert isinstance(slab, Slab) and slab.cantilever is not None
    ring = outline(project, beam(project, "B3"), slab.cantilever)
    assert corners(ring) == {(0, 4615), (6000, 4615), (6000, 6115), (0, 6115)}
    assert max(p.y_mm for p in ring) - 4500 == 1615


def test_side_follows_the_point_and_the_beam_direction() -> None:
    project = bay_with_slab()
    b1 = beam(project, "B1")  # (0, 0) → (6000, 0): left is up
    assert side_toward(project, b1, Point(3000, 100)) == "left"
    assert side_toward(project, b1, Point(3000, -100)) == "right"
    below = ok(cmd.add_cantilever_slab(project, "S1", "B1", 1000, PlanPoint(3000, -500)))
    slab = element(below, "S2")
    assert isinstance(slab, Slab) and slab.cantilever is not None
    assert corners(outline(below, b1, slab.cantilever)) == {
        (0, -115),
        (6000, -115),
        (6000, -1115),
        (0, -1115),
    }
    with pytest.raises(cmd.CommandError, match="point to one side of B1"):
        cmd.add_cantilever_slab(project, "S1", "B1", 1000, PlanPoint(3000, 0.5))


def test_outline_on_a_skewed_beam() -> None:
    # Beam at 30°: (0, 0) → (5196.152, 3000); left normal n = (-sin 30°, cos 30°)
    # = (-0.5, 0.866025). Left, projection 1000: inner 115 n, outer 1115 n.
    # A + 115 n = (-57.5, 99.593); B + 115 n = (5138.652, 3099.593)
    # B + 1115 n = (4638.652, 3965.618); A + 1115 n = (-557.5, 965.618)
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    project = with_beams(empty(), (0, 0, 6000 * c, 6000 * s))
    ring = outline(project, beam(project, "B1"), SlabCantilever(projection_mm=1000, side="left"))
    assert corners(ring) == {
        (-57.5, 99.593),
        (5138.652, 3099.593),
        (4638.652, 3965.618),
        (-557.5, 965.618),
    }


def test_no_back_slab_is_refused() -> None:
    project = with_beams(empty(), *rectangle(0, 0, 6000, 4500))  # no slab in the bay
    with pytest.raises(cmd.CommandError) as refused:
        cmd.add_cantilever_slab(project, "S1", "B3", 1500, PlanPoint(3000, 5500))
    assert str(refused.value) == "S1 is a cantilever slab with no back slab across B3"


def test_pointing_into_a_panel_is_refused() -> None:
    with pytest.raises(cmd.CommandError) as refused:
        cmd.add_cantilever_slab(bay_with_slab(), "S1", "B3", 1500, PlanPoint(3000, 3000))
    assert str(refused.value) == (
        "S2 overlaps a panel on storey S1: place a slab inside the panel instead"
    )


def test_a_side_takes_one_cantilever_slab() -> None:
    project = ok(cmd.add_cantilever_slab(bay_with_slab(), "S1", "B3", 1500, PlanPoint(0, 5000)))
    with pytest.raises(cmd.CommandError, match="S3 overlaps cantilever slab S2"):
        cmd.add_cantilever_slab(project, "S1", "B3", 900, PlanPoint(0, 5000))
    duplicate = Slab(
        id="S3",
        storey_id="S1",
        boundary=("B3",),
        slab_type="one_way",
        thickness_mm=150,
        cantilever=SlabCantilever(projection_mm=900, side="right"),
    )
    with pytest.raises(ValidationError, match="S3 duplicates S2: same side of B3 on storey S1"):
        revalidated(project.model_copy(update={"elements": (*project.elements, duplicate)}))


def test_cantilevers_on_two_beams_at_a_corner_leave_the_corner_square() -> None:
    # Off B3 (up) and B4 (left): rectangles x 0..6000 / y 4615..6115 and
    # x -1615..-115 / y 0..4500 do not touch; the corner square is not modelled (open item).
    project = ok(cmd.add_cantilever_slab(bay_with_slab(), "S1", "B3", 1500, PlanPoint(0, 5000)))
    project = ok(cmd.add_cantilever_slab(project, "S1", "B4", 1500, PlanPoint(-500, 2000)))
    assert [e.id for e in project.elements if isinstance(e, Slab)] == ["S1", "S2", "S3"]
    assert slab_issues(project) == ()


def test_bad_supports_and_projections() -> None:
    project = bay_with_slab()
    with pytest.raises(cmd.CommandError, match="S1 is not a beam on storey S1"):
        cmd.add_cantilever_slab(project, "S1", "S1", 1500, PlanPoint(0, 5000))
    with pytest.raises(cmd.CommandError, match="B3 is not a beam on storey S2"):
        cmd.add_cantilever_slab(project, "S2", "B3", 1500, PlanPoint(0, 5000))
    with pytest.raises(cmd.UnknownIdError, match="no element B9"):
        cmd.add_cantilever_slab(project, "S1", "B9", 1500, PlanPoint(0, 5000))
    with pytest.raises(cmd.CommandError, match="projection must be more than 0"):
        cmd.add_cantilever_slab(project, "S1", "B3", 0, PlanPoint(0, 5000))
    with pytest.raises(cmd.CommandError, match="unknown storey S9"):
        cmd.add_cantilever_slab(project, "S9", "B3", 1500, PlanPoint(0, 5000))


def test_model_rules_for_cantilever_slabs() -> None:
    cantilever = SlabCantilever(projection_mm=1500, side="left")
    with pytest.raises(ValidationError, match="a cantilever slab is one-way"):
        Slab(id="S9", storey_id="S1", boundary=("B1",), thickness_mm=150, cantilever=cantilever)
    with pytest.raises(ValidationError, match="spans from one beam"):
        Slab(
            id="S9",
            storey_id="S1",
            boundary=("B1", "B2"),
            slab_type="one_way",
            thickness_mm=150,
            cantilever=cantilever,
        )
    project = ok(
        cmd.add_wall(bay_with_slab(), "S1", None, [PlanPoint(9000, 0), PlanPoint(9000, 4500)])
    )
    on_wall = Slab(
        id="S9",
        storey_id="S1",
        boundary=("W1",),
        slab_type="one_way",
        thickness_mm=150,
        cantilever=cantilever,
    )
    with pytest.raises(ValidationError, match="S9: a cantilever slab needs a beam on storey S1"):
        revalidated(project.model_copy(update={"elements": (*project.elements, on_wall)}))


def test_a_back_slab_in_one_of_two_bays_behind_is_enough() -> None:
    # B5 splits the bay at x = 3000 (T-junctions into B1 and B3); only the left half has a
    # slab. The probes along B3 at x = 4500, 3000, 1500 find it at 1500.
    project = with_beams(empty(), *rectangle(0, 0, 6000, 4500), (3000, 0, 3000, 4500))
    project = ok(cmd.add_slab(project, "S1", at=PlanPoint(1000, 2000)))
    placed = ok(cmd.add_cantilever_slab(project, "S1", "B3", 1500, PlanPoint(3000, 5500)))
    assert slab_issues(placed) == ()


def test_losing_the_back_slab_warns_on_delete_and_leaves_an_issue() -> None:
    project = ok(cmd.add_cantilever_slab(bay_with_slab(), "S1", "B3", 1500, PlanPoint(0, 5000)))
    preview = cmd.preview_delete(project, ["S1"])
    assert preview.dependents == ()
    assert preview.warnings == ("S2 will become an unsupported cantilever slab",)
    after = ok(cmd.delete_elements(project, ["S1"]))
    assert [e.id for e in after.elements if isinstance(e, Slab)] == ["S2"]
    assert slab_issues(after) == (("S2", "S2 is a cantilever slab with no back slab across B3"),)
    # A beam of the back panel: the back slab goes with it, and the cantilever warns too.
    b1 = cmd.preview_delete(project, ["B1"])
    assert (b1.dependents, b1.warnings) == (
        ("S1",),
        ("S2 will become an unsupported cantilever slab",),
    )
    # The supporting beam: the cantilever goes with it (no warning for a deleted slab).
    b3 = cmd.preview_delete(project, ["B3"])
    assert (b3.dependents, b3.warnings) == (("S1", "S2"), ())


def test_a_panel_closed_later_on_the_cantilever_side_is_an_issue() -> None:
    project = ok(cmd.add_cantilever_slab(bay_with_slab(), "S1", "B3", 1500, PlanPoint(0, 5000)))
    closed = with_beams(
        project, (0, 4500, 0, 9000), (0, 9000, 6000, 9000), (6000, 9000, 6000, 4500)
    )
    assert slab_issues(closed) == (
        ("S2", "S2 overlaps a panel on storey S1: place a slab inside the panel instead"),
    )


def test_editing_a_cantilever_slab() -> None:
    project = ok(cmd.add_cantilever_slab(bay_with_slab(), "S1", "B3", 1500, PlanPoint(0, 5000)))
    shorter = ok(
        cmd.set_property(project, ["S2"], "cantilever", {"projection_mm": 1200, "side": "right"})
    )
    slab = element(shorter, "S2")
    assert isinstance(slab, Slab) and slab.cantilever == SlabCantilever(
        projection_mm=1200, side="right"
    )
    with pytest.raises(cmd.CommandError, match="S2 overlaps a panel"):
        cmd.set_property(project, ["S2"], "cantilever", {"projection_mm": 1200, "side": "left"})
    with pytest.raises(cmd.CommandError, match="S2: a cantilever slab is one-way"):
        cmd.set_property(project, ["S2"], "slab_type", "two_way")
    with pytest.raises(cmd.CommandError, match="only a cantilever slab's projection and side"):
        cmd.set_property(project, ["S1"], "cantilever", {"projection_mm": 900, "side": "left"})
    with pytest.raises(cmd.CommandError, match="only a cantilever slab's projection and side"):
        cmd.set_property(project, ["S2"], "cantilever", None)
    thicker = ok(cmd.set_property(project, ["S1", "S2"], "thickness_mm", 175))
    assert [e.thickness_mm for e in thicker.elements if isinstance(e, Slab)] == [175, 175]


def test_explorer_says_cantilever() -> None:
    project = ok(cmd.add_cantilever_slab(bay_with_slab(), "S1", "B3", 1500, PlanPoint(0, 5000)))
    storeys = next(c for c in model_tree(project).children if c.key == "storeys")
    s1 = next(c for c in storeys.children if c.storey_id == "S1")
    slabs = next(c for c in s1.children if c.label == "Slabs")
    assert [(n.label, n.detail) for n in slabs.children] == [
        ("S1", "150 mm"),
        ("S2", "150 mm · cantilever"),
    ]
