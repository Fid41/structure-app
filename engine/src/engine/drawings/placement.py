"""Placing labels and dimensions in rows so none overlap (spec 26).

Each item wants a position along the row (`want_mm`, paper mm); items are taken in that order
and put in the first row where they fit no more than `max_shift_mm` from where they want to be,
pushed along past the items already there. Rows are numbered from the drawing outwards.
"""

from collections.abc import Hashable, Sequence
from dataclasses import dataclass

GAP_mm = 1.5  # clear paper between neighbours in a row
MAX_SHIFT_mm = 25.0


@dataclass(frozen=True)
class Want:
    key: Hashable
    start_mm: float  # where the item would start
    length_mm: float


def place_in_rows(
    items: Sequence[Want], max_shift_mm: float = MAX_SHIFT_mm, gap_mm: float = GAP_mm
) -> dict[Hashable, tuple[float, int]]:
    """Start and row of each item."""
    rows: list[list[tuple[float, float]]] = []  # occupied intervals, in order of start
    placed: dict[Hashable, tuple[float, int]] = {}
    for item in sorted(items, key=lambda i: i.start_mm):
        for row, taken in enumerate([*rows, []]):
            start = item.start_mm
            for a, b in taken:
                if start < b + gap_mm and a < start + item.length_mm + gap_mm:
                    start = b + gap_mm
            if start - item.start_mm <= max_shift_mm or not taken:
                if row == len(rows):
                    rows.append([])
                rows[row].append((start, start + item.length_mm))
                rows[row].sort()
                placed[item.key] = (start, row)
                break
    return placed
