"""Suggested grid labels and quick bay entry (spec 09 step 2, founder rules)."""

import re

import pytest

from engine.model.grid_entry import MAX_BAYS, Bays, GridEntryError, parse_bays
from engine.model.grid_labels import next_label
from engine.model.settings import ProjectSettings

# --- labels ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("last", "expected"),
    [
        ("A", "B"),
        ("G", "H"),
        ("H", "J"),  # I skipped
        ("N", "P"),  # O skipped
        ("Y", "Z"),
        ("Z", "AA"),
        ("AH", "AJ"),
        ("AN", "AP"),
        ("AZ", "BA"),
        ("HZ", "JA"),  # every I? label skipped
        ("NZ", "PA"),
        ("ZZ", "AAA"),
        ("a", "b"),
        ("h", "j"),
        ("z", "aa"),
        ("1", "2"),
        ("9", "10"),
        ("99", "100"),
        ("A1", "A2"),
        ("X09", "X10"),
        ("G-9", "G-10"),
    ],
)
def test_next_label_with_io_skipped(last: str, expected: str) -> None:
    assert next_label(last, "x", set(), skip_io=True) == expected


@pytest.mark.parametrize(
    ("last", "expected"), [("H", "I"), ("N", "O"), ("Z", "AA"), ("HZ", "IA"), ("I", "J")]
)
def test_next_label_without_skips(last: str, expected: str) -> None:
    assert next_label(last, "x", set(), skip_io=False) == expected


def test_a_typed_i_still_continues() -> None:
    assert next_label("I", "x", set()) == "J"


@pytest.mark.parametrize("last", ["Roof", "Ab", "Ä", "A-", "Line A", "1a"])
def test_no_suggestion_without_trailing_number(last: str) -> None:
    assert next_label(last, "x", set()) is None


def test_taken_labels_are_skipped() -> None:
    assert next_label("A", "x", {"B", "C"}) == "D"
    assert next_label("1", "y", {"2"}) == "3"
    assert next_label("H", "x", {"J", "K"}) == "L"


def test_empty_axis_starts_at_a_or_1() -> None:
    assert next_label(None, "x", set()) == "A"
    assert next_label(None, "y", set()) == "1"
    assert next_label(None, "x", {"A"}) == "B"


def test_skip_io_is_a_project_setting_defaulting_on() -> None:
    settings = ProjectSettings()
    assert settings.skip_io_labels is True
    changed = settings.model_copy(update={"skip_io_labels": False})
    assert changed.design_basis() == settings.design_basis()


# --- quick bay entry ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "count", "spacing_m"),
    [
        ("5 × 6.0", 5, 6.0),
        ("5×6", 5, 6.0),
        ("5x6", 5, 6.0),
        ("5 X 6.5", 5, 6.5),
        ("3*4.25", 3, 4.25),
        ("  2 x 7.  ", 2, 7.0),
        ("6.0", 1, 6.0),
        (".75", 1, 0.75),
        ("1 x 3", 1, 3.0),
        ("100 x 1", 100, 1.0),
        ("05 x 6", 5, 6.0),
    ],
)
def test_bay_entries_accepted(text: str, count: int, spacing_m: float) -> None:
    assert parse_bays(text, "m") == Bays(count=count, spacing=spacing_m)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("5 × 6,0", "no commas"),
        ("6,5", "no commas"),
        ("", "is not a bay entry"),
        ("five x 6", "is not a bay entry"),
        ("5 x", "is not a bay entry"),
        ("x 6", "is not a bay entry"),
        ("-6", "is not a bay entry"),
        ("5 x -6", "is not a bay entry"),
        ("2.5 x 6", "is not a bay entry"),
        ("5 x 6 m", "is not a bay entry"),
        ("5 x 6 x 2", "is not a bay entry"),
        ("0 x 6", f"number of bays must be 1 to {MAX_BAYS}, got 0"),
        ("101 x 6", f"number of bays must be 1 to {MAX_BAYS}, got 101"),
        ("5 x 0", "bay spacing must be more than 0 m, got 0"),
        ("0.0", "bay spacing must be more than 0 m"),
    ],
)
def test_bad_bay_entries_say_what_to_type(text: str, message: str) -> None:
    with pytest.raises(GridEntryError, match=message):
        parse_bays(text, "m")


@pytest.mark.parametrize(
    ("text", "count", "spacing"),
    [("5 × 6000", 5, 6000.0), ("5x6000", 5, 6000.0), ("3*4500", 3, 4500.0), ("7500", 1, 7500.0)],
)
def test_bay_entries_in_mm(text: str, count: int, spacing: float) -> None:
    assert parse_bays(text, "mm") == Bays(count=count, spacing=spacing)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("5 x 6,000", 'no commas (use a decimal point, no thousands separator), e.g. "5 × 6000"'),
        ("lots", 'type e.g. "5 × 6000"'),
        ("5 x 0", "bay spacing must be more than 0 mm, got 0"),
    ],
)
def test_bad_bay_entries_in_mm_show_the_mm_example(text: str, message: str) -> None:
    with pytest.raises(GridEntryError, match=re.escape(message)):
        parse_bays(text, "mm")
