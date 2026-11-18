"""Grid and storey rules (spec 09 step 1): spacing, labels, skew angle, stacked levels."""

import pytest
from pydantic import ValidationError

from engine.model.geometry import (
    Grid,
    GridLine,
    Storey,
    STOREY_HEIGHT_MAX_mm,
    stack_storeys,
    stacked_levels_mm,
)
from engine.model.project import Project, revalidated
from engine.model.settings import ProjectSettings
from model.sample import full_project


def line(label: str, axis: str, offset_mm: float) -> GridLine:
    return GridLine.model_validate({"label": label, "axis": axis, "offset_mm": offset_mm})


def test_offsets_increasing_per_axis_are_accepted() -> None:
    grid = Grid(
        id="G1",
        lines=(line("A", "x", 0), line("1", "y", -500), line("B", "x", 6000), line("2", "y", 0)),
    )
    assert [g.label for g in grid.lines] == ["A", "1", "B", "2"]


@pytest.mark.parametrize("second_mm", [6000.0, 5999.0])
def test_zero_or_negative_spacing_is_rejected(second_mm: float) -> None:
    gap_mm = second_mm - 6000.0
    with pytest.raises(ValidationError, match=f"from line B to C is {gap_mm:g} mm"):
        Grid(id="G1", lines=(line("A", "x", 0), line("B", "x", 6000), line("C", "x", second_mm)))


def test_spacing_is_checked_on_each_axis_separately() -> None:
    with pytest.raises(ValidationError, match="from line 1 to 2"):
        Grid(id="G1", lines=(line("A", "x", 0), line("1", "y", 3000), line("2", "y", 3000)))


def test_labels_unique_within_one_grid_only() -> None:
    with pytest.raises(ValidationError, match="labels must be unique"):
        Grid(id="G1", lines=(line("A", "x", 0), line("A", "y", 0)))
    first = Grid(id="G1", lines=(line("A", "x", 0), line("1", "y", 0)))  # sample N1 is on A/1
    second = Grid(id="G2", lines=(line("A", "x", 0),))
    Project.model_validate({**full_project().model_dump(), "grids": [first, second]})


@pytest.mark.parametrize("angle_deg", [0.0, 90.0, -90.0, 120.0])
def test_skewed_angle_must_be_between_0_and_90(angle_deg: float) -> None:
    with pytest.raises(ValidationError, match="skewed grid needs 0 < \\|angle\\| < 90°"):
        Grid(id="G1", grid_type="skewed", angle_deg=angle_deg)


@pytest.mark.parametrize("angle_deg", [0.5, 30.0, -45.0, 89.9])
def test_skewed_angles_accepted(angle_deg: float) -> None:
    assert Grid(id="G1", grid_type="skewed", angle_deg=angle_deg).angle_deg == angle_deg


@pytest.mark.parametrize("height_mm", [0.0, -3000.0, STOREY_HEIGHT_MAX_mm + 1, float("nan")])
def test_storey_height_must_be_positive_and_at_most_20_m(height_mm: float) -> None:
    with pytest.raises(ValidationError):
        Storey(id="S1", name="Ground", level_mm=0, height_mm=height_mm)


def test_storey_height_of_20_m_is_accepted() -> None:
    assert Storey(id="S1", name="G", level_mm=0, height_mm=20_000).height_mm == 20_000


def test_levels_stack_from_the_base_level() -> None:
    assert stacked_levels_mm(-1500.0, [3500.0, 3000.0, 3000.0]) == [-1500.0, 2000.0, 5000.0]
    assert stacked_levels_mm(0.0, []) == []


def test_stack_storeys_keeps_order_and_restacks() -> None:
    storeys = (
        Storey(id="S2", name="Level 1", level_mm=99, height_mm=3000),
        Storey(id="S1", name="Ground", level_mm=-7, height_mm=3500),
    )
    stacked = stack_storeys(0.0, storeys)
    assert [(s.id, s.level_mm) for s in stacked] == [("S2", 0.0), ("S1", 3000.0)]


def with_storeys(base_level_mm: float, *storeys: Storey) -> dict[str, object]:
    project = full_project()
    settings = project.settings.model_copy(update={"base_level_mm": base_level_mm})
    return {**project.model_dump(), "settings": settings, "storeys": storeys, "elements": []} | {
        "results": [],
        "overrides": [],
        "drawing_edits": [],
        "loads": {},
    }


def test_project_accepts_stacked_levels() -> None:
    data = with_storeys(
        -1200,
        Storey(id="GF", name="Ground", level_mm=-1200, height_mm=3500),
        Storey(id="L1", name="Level 1", level_mm=2300, height_mm=3000),
    )
    assert Project.model_validate(data).storeys[1].level_mm == 2300


@pytest.mark.parametrize(
    ("first_mm", "second_mm", "bad"),
    [(0.0, 3500.0, "GF"), (-1200.0, 3500.0, "L1"), (-1200.0, 2300.1, "L1")],
)
def test_project_rejects_levels_that_do_not_stack(
    first_mm: float, second_mm: float, bad: str
) -> None:
    data = with_storeys(
        -1200,
        Storey(id="GF", name="Ground", level_mm=first_mm, height_mm=3500),
        Storey(id="L1", name="Level 1", level_mm=second_mm, height_mm=3000),
    )
    with pytest.raises(ValidationError, match=f"storey {bad}: level .* does not match"):
        Project.model_validate(data)


def test_storey_names_must_be_unique() -> None:
    data = with_storeys(
        0,
        Storey(id="GF", name="Level", level_mm=0, height_mm=3500),
        Storey(id="L1", name="Level", level_mm=3500, height_mm=3000),
    )
    with pytest.raises(ValidationError, match="duplicate storey name: Level"):
        Project.model_validate(data)


def test_revalidated_catches_what_model_copy_skips() -> None:
    project = full_project()
    broken = project.model_copy(
        update={"settings": project.settings.model_copy(update={"base_level_mm": 100.0})}
    )
    with pytest.raises(ValidationError, match="does not match"):
        revalidated(broken)
    assert revalidated(project) == project


def test_base_level_defaults_to_zero_and_is_not_design_basis() -> None:
    settings = ProjectSettings()
    assert settings.base_level_mm == 0.0
    moved = settings.model_copy(update={"base_level_mm": -1500.0})
    assert moved.design_basis() == settings.design_basis()
