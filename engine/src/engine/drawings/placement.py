"""Placing labels and dimensions in rows so none overlap (spec 26).

Each item wants a position along the row (`want_mm`, paper mm); items are taken in that order
and put in the first row where they fit no more than `max_shift_mm` from where they want to be,
pushed along past the items already there. Rows are numbered from the drawing outwards.
"""

import math
from collections.abc import Hashable, Sequence
from dataclasses import dataclass, field

from engine.drawings.scene import Box, Item, Segment, boxes, overlaps, segment_hits_box, segments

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


CELL_mm = 10.0  # grid index of the board (paper mm)


@dataclass
class Board:
    """What a view already holds, for placing a new text clear of it: text and mark areas
    and every straight line (founder: labels avoid bars, outlines and dimensions), indexed by
    10 mm cells so a check reads only what is near."""

    areas: dict[tuple[int, int], list[Box]] = field(default_factory=dict)
    lines: dict[tuple[int, int], list[Segment]] = field(default_factory=dict)

    def add(self, item: Item) -> None:
        for box in boxes(item):
            for cell in _cells(box):
                self.areas.setdefault(cell, []).append(box)
        for s in segments(item):
            for cell in _cells(_extent(s)):
                self.lines.setdefault(cell, []).append(s)

    def clear(self, box: Box, leader: Segment | None = None, gap_mm: float = 0.5) -> bool:
        """`box` overlaps no area and no line crosses it; its leader crosses no area."""
        grown = (box[0] - gap_mm, box[1] - gap_mm, box[2] + gap_mm, box[3] + gap_mm)
        for cell in _cells(grown):
            if any(overlaps(grown, a) for a in self.areas.get(cell, ())):
                return False
            if any(segment_hits_box(s, grown) for s in self.lines.get(cell, ())):
                return False
        return leader is None or not self.crosses_area(leader)

    def crosses_area(self, s: Segment) -> bool:
        """Whether a line would cross any text or mark already placed."""
        return any(
            segment_hits_box(s, a) for c in _cells(_extent(s)) for a in self.areas.get(c, ())
        )


def _extent(s: Segment) -> Box:
    (x0, y0), (x1, y1) = s
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def _cells(box: Box) -> list[tuple[int, int]]:
    i0, j0 = math.floor(box[0] / CELL_mm), math.floor(box[1] / CELL_mm)
    i1, j1 = math.floor(box[2] / CELL_mm), math.floor(box[3] / CELL_mm)
    return [(i, j) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1)]
