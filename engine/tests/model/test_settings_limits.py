"""Project settings: limits, code label and design basis (spec 08 step 3a)."""

from typing import Any

import pytest
from pydantic import ValidationError

from engine.model.project import mark_results_out_of_date
from engine.model.settings import (
    COVER_MAX_mm,
    COVER_MIN_mm,
    ProjectSettings,
    affects_design,
)

from .sample import full_project


def settings(**data: Any) -> ProjectSettings:
    return ProjectSettings.model_validate(data)


# (group, field, accepted values, rejected values, message start)
LIMITS = [
    ("bs8110", "fcu_MPa", [20, 30, 50], [19.9, 50.1, 0], "fcu must be 20 to 50 N/mm² (practice"),
    ("bs8110", "fy_MPa", [250, 410, 460], [500, 400, 0], "fy must be 250, 410 or 460 N/mm² (BS"),
    ("bs8110", "fyv_MPa", [250, 410, 460], [500, 300], "fyv must be 250, 410 or 460 N/mm² (pr"),
    ("ec2", "fck_MPa", [16, 30, 50], [15.9, 50.5, 60, 0], "fck must be 16 to 50 N/mm²"),
    ("ec2", "fyk_MPa", [400, 500, 600], [399, 601, 250], "fyk must be 400 to 600 N/mm² (EN 1992"),
    ("ec2", "fywk_MPa", [400, 500, 600], [399, 601], "fywk must be 400 to 600 N/mm² (practice"),
    ("ec2", "delta_c_dev_mm", [0, 5, 10, 15], [-1, 15.5], "Δcdev must be 0 to 15 mm (practice"),
    *[
        ("covers", f, [COVER_MIN_mm, COVER_MAX_mm], [COVER_MIN_mm - 1, COVER_MAX_mm + 1],
         "cover must be 15 to 100 mm (practice")
        for f in ("slab_mm", "beam_mm", "column_mm", "wall_mm", "foundation_mm")
    ],
]  # fmt: skip


@pytest.mark.parametrize(("group", "field", "good", "bad", "message"), LIMITS)
def test_limits_accept_and_reject_with_a_clear_message(
    group: str, field: str, good: list[float], bad: list[float], message: str
) -> None:
    for value in good:
        assert getattr(getattr(settings(**{group: {field: value}}), group), field) == value
    for value in bad:
        with pytest.raises(ValidationError) as caught:
            settings(**{group: {field: value}})
        error = caught.value.errors()[0]
        assert error["loc"] == (group, field)
        assert error["msg"].removeprefix("Value error, ").startswith(message), error["msg"]


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_limits_reject_nan_and_infinity(value: float) -> None:
    with pytest.raises(ValidationError):
        settings(bs8110={"fcu_MPa": value})


def test_limits_are_in_the_json_schema() -> None:
    """The setup screen reads these limits from the OpenAPI schema (step 3b)."""
    defs = ProjectSettings.model_json_schema()["$defs"]
    bs, ec2, covers = (defs[k]["properties"] for k in ("BS8110Settings", "EC2Settings", "Covers"))
    assert (bs["fcu_MPa"]["minimum"], bs["fcu_MPa"]["maximum"]) == (20, 50)
    assert bs["fy_MPa"]["enum"] == [250, 410, 460]
    assert bs["fyv_MPa"]["enum"] == [250, 410, 460]
    assert (ec2["fck_MPa"]["minimum"], ec2["fck_MPa"]["maximum"]) == (16, 50)
    assert (ec2["fyk_MPa"]["minimum"], ec2["fyk_MPa"]["maximum"]) == (400, 600)
    assert (ec2["fywk_MPa"]["minimum"], ec2["fywk_MPa"]["maximum"]) == (400, 600)
    assert (ec2["delta_c_dev_mm"]["minimum"], ec2["delta_c_dev_mm"]["maximum"]) == (0, 15)
    for field in ("slab_mm", "beam_mm", "column_mm", "wall_mm", "foundation_mm"):
        assert (covers[field]["minimum"], covers[field]["maximum"]) == (15, 100)


@pytest.mark.parametrize(
    ("data", "label"),
    [
        ({}, "BS 8110 Amd 3"),
        ({"bs8110": {"edition": "1997 original"}}, "BS 8110 (1997)"),
        ({"code": "EC2"}, "EC2 UK NA"),
        ({"code": "EC2", "ec2": {"national_annex": "Recommended (CEN)"}}, "EC2 (CEN)"),
    ],
)
def test_code_label_is_the_calc_sheet_short_label(data: dict[str, Any], label: str) -> None:
    assert settings(**data).code_label() == label


@pytest.mark.parametrize(
    "change",
    [
        {"code": "EC2"},
        {"bs8110": {"edition": "1997 original"}},
        {"bs8110": {"fcu_MPa": 35}},
        {"bs8110": {"fy_MPa": 250}},
        {"bs8110": {"fyv_MPa": 250}},
        {"bs8110": {"exposure": "severe"}},
        {"covers": {"beam_mm": 35}},
        {"bar_mark": "H"},
    ],
)
def test_design_settings_affect_design(change: dict[str, Any]) -> None:
    assert affects_design(ProjectSettings(), settings(**change))


@pytest.mark.parametrize(
    "change",
    [
        {"name": "Block B"},
        {"client": "Client Ltd"},
        {"engineer": "A. Engineer"},
        {"ec2": {"fck_MPa": 35}},  # the code not in use
    ],
)
def test_other_settings_do_not_affect_design(change: dict[str, Any]) -> None:
    assert not affects_design(ProjectSettings(), settings(**change))


def test_ec2_materials_affect_design_when_ec2_is_in_use() -> None:
    old = settings(code="EC2")
    for change in (
        {"fck_MPa": 35},
        {"fyk_MPa": 550},
        {"fywk_MPa": 550},
        {"delta_c_dev_mm": 5},
        {"national_annex": "Recommended (CEN)"},
        {"combination_rule": "6.10a/b"},
        {"exposure_class": "XC3"},
    ):
        assert affects_design(old, settings(code="EC2", ec2=change)), change
    assert not affects_design(old, settings(code="EC2", bs8110={"fcu_MPa": 40}))


def test_mark_results_out_of_date_marks_designed_results_only() -> None:
    project = full_project()  # results: B1 fail, C1 out_of_date
    marked, count = mark_results_out_of_date(project)
    assert count == 1
    assert {r.element_id: r.status for r in marked.results} == {
        "B1": "out_of_date",
        "C1": "out_of_date",
    }
    assert [r.input_hash for r in marked.results] == [r.input_hash for r in project.results]
