"""Underlay model rules and commands (spec 11 step 2)."""

import math
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from engine.model.commands import CommandError, PlanPoint, UnknownIdError
from engine.model.geometry import Grid, GridLine, Storey
from engine.model.project import Project, new_project, revalidated
from engine.model.settings import ProjectSettings
from engine.model.underlay_commands import (
    add_underlays,
    edit_underlay,
    effective_view,
    remove_underlay,
    set_underlay_view,
    underlay_transform,
    without_underlays_on,
)
from engine.model.underlays import UnderlayDrawing, UnderlayLayer, UnderlayView

NOW = datetime(2026, 11, 19, tzinfo=UTC)
SHA = "0" * 64


def base_project() -> Project:
    grid = Grid(
        id="G1",
        lines=(
            GridLine(label="A", axis="x", offset_mm=0),
            GridLine(label="B", axis="x", offset_mm=6000),
            GridLine(label="1", axis="y", offset_mm=0),
        ),
    )
    storeys = (
        Storey(id="S1", name="Ground", level_mm=0, height_mm=3500),
        Storey(id="S2", name="First", level_mm=3500, height_mm=3000),
    )
    return new_project(ProjectSettings(), NOW).model_copy(
        update={"grids": (grid,), "storeys": storeys}
    )


def drawing(drawing_id: str = "D1") -> UnderlayDrawing:
    return UnderlayDrawing(
        id=drawing_id,
        file_name="plan.dxf",
        source_path="C:/drawings/plan.dxf",
        sha256=SHA,
        units="mm",
        layers=(
            UnderlayLayer(name="A-WALL", entity_count=3, visible_in_file=True),
            UnderlayLayer(name="Frozen", entity_count=1, visible_in_file=False),
        ),
        entity_count=4,
        extent=None,
    )


def with_underlays(*storeys: str) -> Project:
    applied = add_underlays(
        base_project(), drawing(), storeys, PlanPoint(1000, 500), PlanPoint(0, 0), 30, ["Frozen"]
    )
    return revalidated(applied.project)


def test_default_view_hides_layers_off_in_the_file() -> None:
    project = with_underlays("S1")
    bare = project.model_copy(update={"view": project.view.model_copy(update={"underlays": ()})})
    view = effective_view(bare, bare.underlays[0])
    assert view == UnderlayView(placement_id="U1", hidden_layers=("Frozen",), opacity_percent=40)


def test_one_underlay_per_storey() -> None:
    project = with_underlays("S1")
    twin = project.underlays[0].model_copy(update={"id": "U2"})
    with pytest.raises(ValidationError, match="storey S1 already has underlay U1"):
        revalidated(project.model_copy(update={"underlays": (*project.underlays, twin)}))


def test_every_drawing_must_be_used() -> None:
    project = with_underlays("S1")
    extra = (*project.underlay_drawings, drawing("D2"))
    with pytest.raises(ValidationError, match="underlay drawing D2 is not used by any underlay"):
        revalidated(project.model_copy(update={"underlay_drawings": extra}))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"storey_id": "S9"}, "U1: unknown storey S9"),
        ({"drawing_id": "D9"}, "U1: unknown underlay drawing D9"),
        ({"target_node": "N9"}, "U1: unknown node N9"),
    ],
)
def test_placement_references(change: dict[str, str], message: str) -> None:
    project = with_underlays("S1")
    broken = project.underlays[0].model_copy(update=change)
    with pytest.raises(ValidationError, match=message):
        revalidated(project.model_copy(update={"underlays": (broken,)}))


def test_views_name_known_underlays_and_layers() -> None:
    project = with_underlays("S1")
    for views, message in (
        ((UnderlayView(placement_id="U9"),), "view settings: unknown underlay U9"),
        ((UnderlayView(placement_id="U1", hidden_layers=("Nope",)),), "U1: unknown layer Nope"),
        (
            (UnderlayView(placement_id="U1"), UnderlayView(placement_id="U1")),
            "duplicate underlay view id: U1",
        ),
    ):
        bad = project.model_copy(
            update={"view": project.view.model_copy(update={"underlays": views})}
        )
        with pytest.raises(ValidationError, match=message):
            revalidated(bad)


@pytest.mark.parametrize("rotation", [-180.0, 180.5, math.inf])
def test_rotation_range(rotation: float) -> None:
    project = with_underlays("S1")
    with pytest.raises(ValidationError):
        bad = project.underlays[0].model_copy(update={"rotation_deg": rotation})
        revalidated(project.model_copy(update={"underlays": (bad,)}))


@pytest.mark.parametrize(
    ("given", "stored"), [(270, -90), (-180, 180), (540, 180), (-190, 170), (30, 30), (0, 0)]
)
def test_rotation_is_normalised(given: float, stored: float) -> None:
    project = with_underlays("S1")
    applied = edit_underlay(project, "U1", rotation_deg=given)
    assert revalidated(applied.project).underlays[0].rotation_deg == pytest.approx(stored)


def test_transform_by_hand() -> None:
    """base (1000, 500) on (0, 0) at 30°: drawing (2000, 500) → (866.025, 500)."""
    project = with_underlays("S1")
    t = underlay_transform(project, project.underlays[0], 1.0)
    at_base = t.apply(1000, 500)
    assert at_base[0] == pytest.approx(0, abs=1e-9) and at_base[1] == pytest.approx(0, abs=1e-9)
    x, y = t.apply(2000, 500)
    assert x == pytest.approx(1000 * math.cos(math.radians(30)))
    assert y == pytest.approx(500)
    scaled = underlay_transform(project, project.underlays[0], 0.1)
    sx, sy = scaled.apply(20000, 5000)
    assert sx == pytest.approx(x) and sy == pytest.approx(y)


def test_add_refusals() -> None:
    project = base_project()
    with pytest.raises(CommandError, match="choose at least one storey"):
        add_underlays(project, drawing(), [], PlanPoint(0, 0), PlanPoint(0, 0), 0, [])
    with pytest.raises(UnknownIdError, match="no storey S9"):
        add_underlays(project, drawing(), ["S9"], PlanPoint(0, 0), PlanPoint(0, 0), 0, [])
    taken = with_underlays("S1")
    with pytest.raises(CommandError, match="drawing D1 already exists"):
        add_underlays(taken, drawing(), ["S2"], PlanPoint(0, 0), PlanPoint(0, 0), 0, [])


def test_set_view_merges_with_the_effective_view() -> None:
    project = with_underlays("S1")
    faded = set_underlay_view(project, "U1", opacity_percent=60)
    assert faded.view.underlays == (
        UnderlayView(placement_id="U1", hidden_layers=("Frozen",), opacity_percent=60),
    )
    with pytest.raises(CommandError):
        set_underlay_view(project, "U1")
    with pytest.raises(UnknownIdError):
        set_underlay_view(project, "U9", opacity_percent=10)


def test_remove_and_storey_removal_clean_up() -> None:
    project = with_underlays("S1", "S2")
    one = revalidated(remove_underlay(project, "U1").project)
    assert [u.id for u in one.underlays] == ["U2"] and [d.id for d in one.underlay_drawings] == [
        "D1"
    ]
    gone = revalidated(without_underlays_on(one, "S2"))
    assert gone.underlays == () and gone.underlay_drawings == () and gone.nodes == ()
    assert gone.view.underlays == ()
    assert without_underlays_on(project, "S9") is project
