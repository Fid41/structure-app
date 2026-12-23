"""Placing labels and dimensions in rows so none overlap (spec 26).

Each item wants a position along the row (`want_mm`, paper mm); items are taken in that order
and put in the first row where they fit no more than `max_shift_mm` from where they want to be,
pushed along past the items already there. Rows are numbered from the drawing outwards.
"""

import itertools
import math
import re
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass, field

from engine.drawings.scene import (
    Box,
    Item,
    Leader,
    Polyline,
    Segment,
    View,
    boxes,
    overlaps,
    segment_hits_box,
    segments,
)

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


LEADER_CAP_mm = 25.0  # VERIFY: longest leader on paper (founder); beyond it, the mark only
_MARK = re.compile(r"-([A-Z]{1,2}\d{2,})(?=-|\s|$)")
_LAYER = re.compile(r" ([TB]\d(?:\+[TB]\d)?)$")

Attempt = Callable[[str, float | None], bool]  # place `text` with a leader ≤ cap (None: any)


def mark_only(label: str) -> str:
    """ "16Y10-S05-250 B1" → "S05 B1", "3Y20-B03" → "B03" (the label itself without a mark)."""
    mark, layer = _MARK.search(label), _LAYER.search(label)
    if mark is None:
        return label
    return f"{mark.group(1)} {layer.group(1)}" if layer else mark.group(1)


def place_label(
    full: str,
    short: str,
    attempt: Attempt,
    at_bar: Callable[[str], None],
    key: dict[str, str],
    warnings: list[str],
) -> None:
    """A label never refuses its drawing (founder, 6.4a-2): the full label within the leader
    cap; else its mark only within the cap, with a bar key row; else the mark only with a longer
    leader and a warning; else the mark only at the bar even where it clashes (`at_bar`
    highlights it), with a warning."""
    if attempt(full, LEADER_CAP_mm):
        return
    shown = short or full
    if shown != full:
        base, n = shown, 1
        while key.get(shown, full) != full:  # the same mark and layer naming another label
            n += 1
            shown = f"{base} ({n})"
    if attempt(shown, LEADER_CAP_mm):
        pass
    elif attempt(shown, None):
        warnings.append(f"{full}: shown as {shown} with a leader longer than {LEADER_CAP_mm:g} mm")
    else:
        at_bar(shown)
        warnings.append(f"{full}: no clear place; shown as {shown} where it clashes (highlighted)")
    if shown != full:
        key[shown] = full


Outline = Sequence[tuple[float, float]]


def member_outlines(items: Sequence[Item]) -> list[Outline]:
    """The member's concrete outlines (closed): where a leader runs inside the member."""
    return [
        i.points for i in items if isinstance(i, Polyline) and i.layer == "concrete" and i.closed
    ]


def _inside(p: tuple[float, float], polygon: Outline) -> bool:
    x, y, inside = p[0], p[1], False
    for (x0, y0), (x1, y1) in zip(polygon, [*polygon[1:], polygon[0]], strict=True):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside


def outside_mm(
    foot: tuple[float, float], target: tuple[float, float], outlines: Sequence[Outline]
) -> float:
    """The length of the leader foot → target outside every outline (founder, 6.5a: for beam
    and column views the cap counts only this part; the run inside the member is free)."""
    (ax, ay), (bx, by) = foot, target
    ts = {0.0, 1.0}
    for polygon in outlines:
        for (x0, y0), (x1, y1) in zip(polygon, [*polygon[1:], polygon[0]], strict=True):
            den = (bx - ax) * (y1 - y0) - (by - ay) * (x1 - x0)
            if abs(den) < 1e-12:
                continue
            t = ((x0 - ax) * (y1 - y0) - (y0 - ay) * (x1 - x0)) / den
            u = ((x0 - ax) * (by - ay) - (y0 - ay) * (bx - ax)) / den
            if 0.0 < t < 1.0 and 0.0 <= u <= 1.0:
                ts.add(t)
    cuts, out = sorted(ts), 0.0
    for t0, t1 in itertools.pairwise(cuts):
        mid = (ax + (bx - ax) * (t0 + t1) / 2, ay + (by - ay) * (t0 + t1) / 2)
        if not any(_inside(mid, polygon) for polygon in outlines):
            out += (t1 - t0) * math.hypot(bx - ax, by - ay)
    return out


def long_leaders(views: Sequence[View]) -> list[str]:
    """A warning for each beam or column view whose leaders run more than the cap outside the
    member (labels sit in rows beside it, so a larger scale lengthens them; 6.5a)."""
    found = []
    for view in views:
        outlines = member_outlines(view.items)
        over = sum(
            1
            for i in view.items
            if isinstance(i, Leader)
            and outside_mm(i.points[0], i.points[-1], outlines) > LEADER_CAP_mm
        )
        if over:
            found.append(
                f"{view.title} at 1:{view.scale}: {over} "
                f"{'leaders run' if over > 1 else 'leader runs'} "
                f"more than {LEADER_CAP_mm:g} mm outside the member; a smaller scale shortens them"
            )
    return found
