"""Project model: ids, references, settings and defaults (spec 08 step 1)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from engine.codes.base import CodeSettings
from engine.codes.registry import get_code
from engine.model.elements import Beam, Column
from engine.model.geometry import Grid, GridLine, Storey
from engine.model.project import Project, new_project
from engine.model.settings import ProjectSettings

from .sample import full_project


def with_changes(**changes: Any) -> Project:
    """The sample project with some fields replaced, re-validated."""
    data = full_project().model_dump()
    data.update(changes)
    return Project.model_validate(data)


def test_sample_project_is_valid() -> None:
    project = full_project()
    kinds = {e.kind for e in project.elements}
    assert kinds == {"slab", "beam", "column", "wall", "foundation"}


def test_models_are_frozen() -> None:
    project = full_project()
    with pytest.raises(ValidationError):
        project.settings.name = "changed"


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError, match="extra"):
        Storey.model_validate({"id": "GF", "name": "G", "level_mm": 0, "height_mm": 1, "x": 1})


def test_new_project_defaults() -> None:
    now = datetime(2026, 11, 16, tzinfo=UTC)
    project = new_project(ProjectSettings(), now)
    assert project.meta.created == project.meta.modified == now
    assert project.elements == () and project.storeys == ()
    s = project.settings
    # Practice defaults (founder, unit 3.1), the same as the quick beam form.
    assert (s.code, s.bs8110.fcu_MPa, s.bs8110.fy_MPa, s.bs8110.fyv_MPa) == ("BS8110", 30, 460, 460)
    assert (s.ec2.fck_MPa, s.ec2.fyk_MPa, s.ec2.fywk_MPa, s.ec2.delta_c_dev_mm) == (
        30,
        500,
        500,
        10,
    )
    assert s.covers.beam_mm == 30
    assert s.bar_mark == "Y"
    assert project.loads.selected_types == ("dead", "imposed")


def test_new_project_needs_a_timezone() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        new_project(ProjectSettings(), datetime(2026, 11, 16))


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        (ProjectSettings(), CodeSettings(edition="1997 + Amd 3 (2007)")),
        (ProjectSettings(code="EC2"), CodeSettings(edition="UK NA", combination_rule="6.10")),
        (
            full_project().settings,
            CodeSettings(edition="Recommended (CEN)", combination_rule="6.10a/b"),
        ),
    ],
)
def test_code_settings_build_the_chosen_code(
    settings: ProjectSettings, expected: CodeSettings
) -> None:
    assert settings.code_settings() == expected
    code = get_code(settings.code, settings.code_settings())
    assert code.name == settings.code


def test_unknown_edition_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ProjectSettings.model_validate({"bs8110": {"edition": "2026 draft"}})


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("storeys", "dup_storey", "duplicate storey id: GF"),
        ("elements", "dup_element", "duplicate element id: B1"),
        ("elements", "bad_storey", "B9: unknown storey L9"),
        ("elements", "bad_node", "C9: unknown node N9"),
        ("elements", "slab_on_column", "S9: unknown beam or wall C1"),
        ("elements", "foundation_on_beam", "F9: unknown column or wall B1"),
        ("elements", "bad_soil", "F9: unknown soil SOIL9"),
    ],
)
def test_ids_and_references_are_checked(field: str, value: str, message: str) -> None:
    data = full_project().model_dump()
    gf = data["storeys"][0]
    extra = {
        "dup_storey": {**gf, "name": "copy"},
        "dup_element": data["elements"][2],
        "bad_storey": {**data["elements"][2], "id": "B9", "storey_id": "L9"},
        "bad_node": {**data["elements"][0], "id": "C9", "node": "N9"},
        "slab_on_column": {**data["elements"][5], "id": "S9", "boundary": ("C1",)},
        "foundation_on_beam": {**data["elements"][7], "id": "F9", "supports": ("B1",)},
        "bad_soil": {**data["elements"][7], "id": "F9", "soil_ref": "SOIL9"},
    }[value]
    with pytest.raises(ValidationError, match=message):
        with_changes(**{field: (*data[field], extra)})


def test_load_references_are_checked() -> None:
    data = full_project().model_dump()
    loads = data["loads"]
    bad_case = {**loads["applied"][1], "id": "L9", "case_id": "XX"}
    with pytest.raises(ValidationError, match="L9: unknown load case XX"):
        with_changes(loads={**loads, "applied": (*loads["applied"], bad_case)})
    bad_target = {**loads["applied"][1], "id": "L9", "target_id": "B9"}
    with pytest.raises(ValidationError, match="L9: unknown element B9"):
        with_changes(loads={**loads, "applied": (*loads["applied"], bad_target)})


def test_drawing_edits_one_per_drawing_and_each_item_once() -> None:
    edit = full_project().model_dump()["drawing_edits"][0]
    with pytest.raises(ValidationError, match="duplicate drawing edit"):
        with_changes(drawing_edits=(edit, edit))
    twice = {**edit, "labels": [*edit["labels"], *edit["labels"]]}
    with pytest.raises(ValidationError, match="beam:B1\\+B2: a label is edited twice"):
        with_changes(drawing_edits=(twice,))


def test_results_and_overrides_must_name_an_element() -> None:
    data = full_project().model_dump()
    for field in ("results", "overrides"):
        orphan = {**data[field][0], "element_id": "X9"}
        if field == "overrides":
            orphan["id"] = "O9"
        with pytest.raises(ValidationError, match="unknown element X9"):
            with_changes(**{field: (*data[field], orphan)})


def test_beam_needs_two_nodes() -> None:
    with pytest.raises(ValidationError, match="start and end nodes must differ"):
        Beam(id="B", storey_id="L1", start_node="N1", end_node="N1", b_mm=300, h_mm=600)


def test_sizes_must_be_positive_and_finite() -> None:
    for bad in (0, -300, float("inf"), float("nan")):
        with pytest.raises(ValidationError):
            Column(id="C", node="N", storey_from="GF", storey_to="GF", b_mm=bad, h_mm=300)


def test_grid_rules() -> None:
    with pytest.raises(ValidationError, match="orthogonal grid has angle 0"):
        Grid(id="G", angle_deg=10)
    line = GridLine(label="A", axis="x", offset_mm=0)
    with pytest.raises(ValidationError, match="labels must be unique"):
        Grid(id="G", lines=(line, line))


def test_ids_must_not_be_blank() -> None:
    for bad in ("", "B 1", "x" * 65):
        with pytest.raises(ValidationError):
            Storey(id=bad, name="G", level_mm=0, height_mm=3000)


@pytest.mark.parametrize(
    ("x_mm", "y_mm", "rejected"),
    [
        (6000.0, 0.0, True),  # same point as N2
        (6000.3, 0.4, True),  # 0.5 mm away
        (6000.0, 1.0, True),  # exactly 1 mm: within 1 mm
        (6001.0, 0.5, False),  # 1.118 mm
        (6000.0, 1.001, False),
        (5999.5, 3000.0, False),  # close in x only
    ],
)
def test_nodes_within_1_mm_are_rejected(x_mm: float, y_mm: float, rejected: bool) -> None:
    data = full_project().model_dump()
    near = {"id": "N9", "x_mm": x_mm, "y_mm": y_mm}
    if rejected:
        with pytest.raises(ValidationError, match=r"nodes N2 and N9 are .* mm apart"):
            with_changes(nodes=(*data["nodes"], near))
    else:
        assert len(with_changes(nodes=(*data["nodes"], near)).nodes) == 5
