"""Quick bay entry for grid lines (spec 09 step 2, founder): "5 × 6.0" adds five 6.0 m bays.

Accepted: "<count> × <spacing>" with ×, x, X or * (spaces optional), or a plain
"<spacing>" for one bay. Spacing in m with a decimal point. Count 1 to `MAX_BAYS`
(practice limit, founder). The engine parses the text; the UI sends it as typed.
"""

import re
from dataclasses import dataclass

MAX_BAYS = 100

_ENTRY = re.compile(r"^\s*(?:(\d+)\s*[×xX*]\s*)?(\d+(?:\.\d*)?|\.\d+)\s*$")


class GridEntryError(ValueError):
    """Quick entry text that cannot be read; the message says what to type."""


@dataclass(frozen=True)
class Bays:
    count: int
    spacing_m: float


def check_count(count: int) -> int:
    if not 1 <= count <= MAX_BAYS:
        raise GridEntryError(f"number of bays must be 1 to {MAX_BAYS}, got {count}")
    return count


def check_spacing(spacing_m: float) -> float:
    if not spacing_m > 0:
        raise GridEntryError(f"bay spacing must be more than 0 m, got {spacing_m:g}")
    return spacing_m


def parse_bays(text: str) -> Bays:
    """Read "5 × 6.0", "5x6", "5*6" or "6.0" into a count and a spacing in m."""
    if "," in text:
        raise GridEntryError(f'"{text}": use a decimal point, e.g. "5 × 6.0"')
    match = _ENTRY.match(text)
    if match is None:
        raise GridEntryError(f'"{text}" is not a bay entry; type e.g. "5 × 6.0" or "6.0"')
    count_text, spacing_text = match.groups()
    count = check_count(int(count_text)) if count_text is not None else 1
    return Bays(count=count, spacing_m=check_spacing(float(spacing_text)))
