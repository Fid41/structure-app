"""Quick bay entry for grid lines (spec 09 step 2, founder): "5 × 6000" adds five bays.

Accepted: "<count> × <spacing>" with ×, x, X or * (spaces optional), or a plain
"<spacing>" for one bay. The spacing is in the project's length unit ("5 × 6000" in mm,
"5 × 6.0" in m), with a decimal point. Count 1 to `MAX_BAYS` (practice limit, founder).
The engine parses the text; the UI sends it as typed.
"""

import re
from dataclasses import dataclass

MAX_BAYS = 100

# The example shown in the field and in messages, per length unit.
BAY_ENTRY_EXAMPLE = {"mm": "5 × 6000", "m": "5 × 6.0"}

_ENTRY = re.compile(r"^\s*(?:(\d+)\s*[×xX*]\s*)?(\d+(?:\.\d*)?|\.\d+)\s*$")


class GridEntryError(ValueError):
    """Quick entry text that cannot be read; the message says what to type."""


@dataclass(frozen=True)
class Bays:
    count: int
    spacing: float  # in the project length unit


def check_count(count: int) -> int:
    if not 1 <= count <= MAX_BAYS:
        raise GridEntryError(f"number of bays must be 1 to {MAX_BAYS}, got {count}")
    return count


def check_spacing(value: float, unit: str) -> float:
    """A bay spacing `value` given in `unit` (the project length unit) must be positive."""
    if not value > 0:
        raise GridEntryError(f"bay spacing must be more than 0 {unit}, got {value:g}")
    return value


def parse_bays(text: str, unit: str) -> Bays:
    """Read "5 × 6000", "5x6000", "5*6000" or "6000" (or the m forms) into a count and a
    spacing in `unit`."""
    example = BAY_ENTRY_EXAMPLE[unit]
    if "," in text:
        raise GridEntryError(
            f'"{text}": no commas (use a decimal point, no thousands separator), e.g. "{example}"'
        )
    match = _ENTRY.match(text)
    if match is None:
        raise GridEntryError(f'"{text}" is not a bay entry; type e.g. "{example}"')
    count_text, spacing_text = match.groups()
    count = check_count(int(count_text)) if count_text is not None else 1
    return Bays(count=count, spacing=check_spacing(float(spacing_text), unit))
