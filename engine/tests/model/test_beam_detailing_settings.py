"""Beam detailing project settings (spec 18 step 1a): defaults, limits, design basis."""

from typing import Any

import pytest
from pydantic import ValidationError

from engine.model.settings import BeamDetailing, ProjectSettings, affects_design


def test_defaults_match_the_quick_beam_form() -> None:
    d = ProjectSettings().beam_detailing
    assert d == BeamDetailing(
        link_diameter_mm=10.0,
        link_legs=2,
        aggregate_mm=20.0,
        assumed_main_bar_mm=20.0,
        min_main_bar_mm=12.0,
        max_main_bar_mm=25.0,
        layer_gap_mm=25.0,
        supports_brittle_partitions=True,
    )


@pytest.mark.parametrize("gap", [9.0, 61.0])
def test_layer_gap_has_a_practice_range(gap: float) -> None:
    data = ProjectSettings().model_dump()
    data["beam_detailing"]["layer_gap_mm"] = gap
    with pytest.raises(ValueError, match="layer_gap_mm"):
        ProjectSettings.model_validate(data)


def test_layer_gap_is_part_of_the_design_basis() -> None:
    data = ProjectSettings().model_dump()
    data["beam_detailing"]["layer_gap_mm"] = 30.0
    changed = ProjectSettings.model_validate(data)
    assert changed.design_basis() != ProjectSettings().design_basis()


def test_settings_saved_before_spec_18_open_with_the_defaults() -> None:
    data = ProjectSettings().model_dump()
    del data["beam_detailing"]
    assert ProjectSettings.model_validate(data).beam_detailing == BeamDetailing()


@pytest.mark.parametrize(
    ("field", "bad", "message"),
    [
        ("link_diameter_mm", 9, "link size must be 6 or 8 or 10 or 12 or 16 mm"),
        ("assumed_main_bar_mm", 18, "assumed main bar must be 10 or 12"),
        ("min_main_bar_mm", 14, "smallest main bar must be 10 or 12"),
        ("max_main_bar_mm", 18, "largest main bar must be 10 or 12"),
        ("link_legs", 1, "greater than or equal to 2"),
        ("link_legs", 9, "less than or equal to 8"),
        ("aggregate_mm", 5, "greater than or equal to 10"),
        ("aggregate_mm", 50, "less than or equal to 40"),
    ],
)
def test_limits(field: str, bad: Any, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        BeamDetailing.model_validate({field: bad})


@pytest.mark.parametrize(
    "change",
    [
        {"link_diameter_mm": 8},
        {"link_legs": 3},
        {"aggregate_mm": 10},
        {"assumed_main_bar_mm": 25},
        {"min_main_bar_mm": 16},
        {"max_main_bar_mm": 32},
        {"supports_brittle_partitions": False},
    ],
)
def test_every_beam_detailing_field_affects_design(change: dict[str, Any]) -> None:
    old = ProjectSettings()
    new = old.model_copy(update={"beam_detailing": BeamDetailing.model_validate(change)})
    assert affects_design(old, new)


def test_largest_bar_must_not_be_smaller_than_the_smallest() -> None:
    with pytest.raises(ValidationError, match=r"largest main bar \(16 mm\) must not be smaller"):
        BeamDetailing.model_validate({"min_main_bar_mm": 20, "max_main_bar_mm": 16})


def test_bar_choice_takes_a_mixed_second_layer_or_says_why_not() -> None:
    from engine.model.elements import BarChoice

    ok = BarChoice.model_validate(
        {
            "count": 3,
            "diameter_mm": 25,
            "layer2": {"count": 2, "diameter_mm": 20, "extra_count": 1, "extra_diameter_mm": 16},
        }
    )
    assert ok.arrangement().label("Y") == "3Y25 / 2Y20 + 1Y16 (2 layers)"
    with pytest.raises(ValueError, match="no more bars than the first"):
        BarChoice.model_validate(
            {
                "count": 2,
                "diameter_mm": 25,
                "layer2": {
                    "count": 2,
                    "diameter_mm": 20,
                    "extra_count": 1,
                    "extra_diameter_mm": 16,
                },
            }
        )
    with pytest.raises(ValueError, match="no layer of its own"):
        BarChoice.model_validate(
            {
                "count": 3,
                "diameter_mm": 25,
                "layer2": {
                    "count": 2,
                    "diameter_mm": 20,
                    "layer2": {"count": 2, "diameter_mm": 16},
                },
            }
        )
