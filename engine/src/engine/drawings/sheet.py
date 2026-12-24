"""Drawing sheets (spec 26 step 3, unit 6.5b): a drawing's views laid out on A3 or A4.

Sheets are landscape with margins of 20 mm on the binding (left) edge and 10 mm elsewhere
(founder, practice). A3 has a 170 × 55 mm title block in the bottom-right corner, A4 a strip
along the bottom; the notes (generated, the engineer's, the bar key) sit in a box above the
title block on the right. Every view is drawn at its own scale, never scaled to fit: views are
packed in rows from the top left, each with its title above and a scale bar below. A view too
large for an empty sheet is cut where its builder allows (column elevations at mid-storey, beam
elevations at mid-span) into parts on as many sheets as needed, with numbered match lines that
name the sheet the part continues on; any other view that does not fit is refused with the
reason. Items are in paper mm with the sheet's origin at its bottom-left corner; a placed view
gives the paper position of its origin and, for a part, the window of the view it shows (lines
are clipped to it, texts are drawn whole when their anchor lies in it).
"""

import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from engine.design.errors import DesignInputError
from engine.drawings.scene import (
    Box,
    Drawing,
    Item,
    Point,
    Polyline,
    Text,
    TITLE_HEIGHT_mm,
    View,
    text_width_mm,
    wrap,
)
from engine.model.drawing_edits import DrawingEdit, DrawingStatus
from engine.model.project import Project

Paper = Literal["A3", "A4"]
BINDING_MARGIN_mm = 20.0  # founder, practice
MARGIN_mm = 10.0
GAP_mm = 10.0  # between views and from the notes and title block
PAD_mm = 5.0  # views and titles kept this far inside the frame
MATCH_SPACE_mm = 5.0  # room for a match line's label beside its cut, within its part
VIEW_TITLE_SPACE_mm = TITLE_HEIGHT_mm + 2.0
SCALE_BAR_SPACE_mm = 10.0
SCALE_BAR_SEGMENT_mm = 10.0  # paper length of one segment (10 × scale model mm)
BANNER_HEIGHT_mm = 5.0
NOTE_HEIGHT_mm = 2.5
NOTE_PITCH_mm = 4.0
CAPTION_HEIGHT_mm = 1.8
VALUE_HEIGHT_mm = 2.5


class SheetLayoutError(DesignInputError):
    """A view that cannot go on the chosen paper (it says why)."""


@dataclass(frozen=True)
class PaperSpec:
    width_mm: float
    height_mm: float
    block: Box  # title block (paper mm)
    notes_width_mm: float  # the notes box above the title block, at the right


PAPERS: dict[Paper, PaperSpec] = {
    "A3": PaperSpec(420.0, 297.0, (240.0, 10.0, 410.0, 65.0), 170.0),
    "A4": PaperSpec(297.0, 210.0, (20.0, 10.0, 287.0, 40.0), 100.0),
}

# Title block cells (key, caption, x0, y0, x1, y1 as fractions of the block).
_A3_CELLS = (
    ("company", "", 0.0, 0.78, 0.7, 1.0),
    ("status", "Status", 0.7, 0.78, 1.0, 1.0),
    ("project", "Project", 0.0, 0.62, 1.0, 0.78),
    ("title", "Drawing", 0.0, 0.4, 1.0, 0.62),
    ("drawn_by", "Drawn", 0.0, 0.2, 0.25, 0.4),
    ("checked_by", "Checked", 0.25, 0.2, 0.5, 0.4),
    ("date", "Date", 0.5, 0.2, 0.75, 0.4),
    ("scale", "Scale", 0.75, 0.2, 1.0, 0.4),
    ("number", "Drawing no.", 0.0, 0.0, 0.25, 0.2),
    ("revision", "Rev.", 0.25, 0.0, 0.4, 0.2),
    ("code", "Code", 0.4, 0.0, 0.75, 0.2),
    ("sheet", "Sheet", 0.75, 0.0, 1.0, 0.2),
)
_A4_CELLS = (
    ("company", "", 0.0, 0.5, 0.25, 1.0),
    ("project", "Project", 0.25, 0.5, 0.5, 1.0),
    ("title", "Drawing", 0.5, 0.5, 0.85, 1.0),
    ("status", "Status", 0.85, 0.5, 1.0, 1.0),
    ("drawn_by", "Drawn", 0.0, 0.0, 0.12, 0.5),
    ("checked_by", "Checked", 0.12, 0.0, 0.24, 0.5),
    ("date", "Date", 0.24, 0.0, 0.38, 0.5),
    ("scale", "Scale", 0.38, 0.0, 0.5, 0.5),
    ("number", "Drawing no.", 0.5, 0.0, 0.65, 0.5),
    ("revision", "Rev.", 0.65, 0.0, 0.73, 0.5),
    ("code", "Code", 0.73, 0.0, 0.88, 0.5),
    ("sheet", "Sheet", 0.88, 0.0, 1.0, 0.5),
)
_CELLS: dict[Paper, tuple[tuple[str, str, float, float, float, float], ...]] = {
    "A3": _A3_CELLS,
    "A4": _A4_CELLS,
}


@dataclass(frozen=True)
class SheetTitle:
    """The title block's values (the engineer's or generated); `scale` and `sheet` are filled
    in by the layout."""

    company: str
    project: str
    title: str
    number: str
    revision: str
    date: str
    status: DrawingStatus
    drawn_by: str
    checked_by: str
    code: str


def sheet_title(
    project: Project, drawing: Drawing, edit: DrawingEdit | None, number: str = ""
) -> SheetTitle:
    """The title block's values: the engineer's per-drawing fields, else generated (`number`:
    the default drawing number)."""
    given = edit.title if edit else None
    block = project.title_block
    return SheetTitle(
        company=block.company,
        project=project.settings.name,
        title=(given.title if given else None) or drawing.title,
        number=(given.number if given else None) or number,
        revision=(given.revision if given else None) or "",
        date=(given.date if given else None) or "",
        status=(given.status if given else None) or "PRELIMINARY",
        drawn_by=block.drawn_by,
        checked_by=block.checked_by,
        code=project.settings.code_label(),
    )


@dataclass(frozen=True)
class PlacedView:
    view_id: str
    offset: Point  # paper position of the view's origin on the sheet
    window: Box | None = None  # the part of the view shown (view paper mm); None: all of it


@dataclass(frozen=True)
class Sheet:
    drawing_id: str
    paper: Paper
    number: int  # 1-based, among this drawing's sheets
    total: int
    views: tuple[PlacedView, ...]
    items: tuple[Item, ...]  # frame, title block, notes, banners, view titles, scale bars


@dataclass(frozen=True)
class _Part:
    view: View
    window: Box | None  # None: the whole view
    extent: Box  # what is drawn, view paper mm
    index: int  # 1-based part number (0: the view is not cut)
    parts: int

    @property
    def width(self) -> float:
        return self.extent[2] - self.extent[0]

    @property
    def height(self) -> float:
        return self.extent[3] - self.extent[1] + VIEW_TITLE_SPACE_mm + SCALE_BAR_SPACE_mm


# A view of the same drawing laid out again at each other scale offered for it (6.5a).
Rescaled = Callable[[View], Sequence[View]]


def lay_out(
    drawing: Drawing,
    title: SheetTitle,
    paper: Paper = "A3",
    engineer_notes: Sequence[str] = (),
    rescaled: Rescaled | None = None,
) -> tuple[Sheet, ...]:
    """The drawing on one or more sheets of `paper`; refuses a view that cannot fit, naming
    the sheet sizes, and the scales from `rescaled`, that would fit (founder)."""
    spec = PAPERS[paper]
    notes = _notes(drawing, spec, engineer_notes)
    room = _room(drawing, paper, engineer_notes)
    pages: list[list[tuple[_Part, Point]]] = [[]]
    for part in _parts(drawing, room, engineer_notes, rescaled):
        spot = room.place(part, [_box(p, at) for p, at in pages[-1]])
        if spot is None:
            pages.append([])
            spot = room.place(part, [])
            assert spot is not None  # every part fits an empty sheet (`_parts`)
        pages[-1].append((part, spot))
    sheet_of = {(p.view.id, p.index): n for n, page in enumerate(pages, 1) for p, _ in page}
    scale = _scale_text(drawing.views)
    sheets = []
    for n, page in enumerate(pages, 1):
        items: list[Item] = [*_frame(spec), *notes, *_banners_at(drawing, room)]
        items += _title_block(spec, paper, title, scale, f"{n} of {len(pages)}")
        placed: list[PlacedView] = []
        for part, (x, y_top) in page:
            origin = (x - part.extent[0], y_top - VIEW_TITLE_SPACE_mm - part.extent[3])
            placed.append(PlacedView(part.view.id, origin, part.window))
            items += _view_furniture(part, origin, x, y_top, sheet_of)
        sheets.append(Sheet(drawing.id, paper, n, len(pages), tuple(placed), tuple(items)))
    return tuple(sheets)


def _box(part: "_Part", top_left: Point) -> Box:
    x, top = top_left
    return x, top - part.height, x + part.width, top


class _Area:
    """Where views may go on a sheet: the frame less the banners, the notes and title block."""

    def __init__(self, spec: PaperSpec, paper: Paper, notes_top: float, banner: bool) -> None:
        self.paper = paper
        self.left = BINDING_MARGIN_mm + PAD_mm
        self.right = spec.width_mm - MARGIN_mm - PAD_mm
        frame_top = spec.height_mm - MARGIN_mm - PAD_mm
        self.top = frame_top - (BANNER_HEIGHT_mm * 2 + 4.0 if banner else 0.0)
        self.side = self.right - spec.notes_width_mm  # left of the notes column (less the pad)
        self.side_top = notes_top + PAD_mm  # views reaching below this stop at `side`
        full_width = spec.block[2] - spec.block[0] >= self.right - self.left - 1.0
        self.bottom = spec.block[3] + PAD_mm if full_width else MARGIN_mm + PAD_mm

    def width_limit(self, y_bottom: float) -> float:
        return self.right if y_bottom >= self.side_top else self.side

    def place(self, part: "_Part", taken: Sequence[Box]) -> Point | None:
        """Top-left corner for `part`: the highest, then leftmost, free spot (the top left,
        right of or below a view already placed) clear of every placed view, else None."""
        spots = {(self.left, self.top)}
        for x0, y0, x1, y1 in taken:
            spots |= {(x1 + GAP_mm, y1), (x0, y0 - GAP_mm), (self.left, y0 - GAP_mm)}
        for x, top in sorted(spots, key=lambda s: (-s[1], s[0])):
            box = (x, top - part.height, x + part.width, top)
            if self._fits(x, top, part) and not any(_meet(box, t) for t in taken):
                return x, top
        return None

    def _fits(self, x: float, top: float, part: _Part) -> bool:
        y = top - part.height
        return y >= self.bottom and x + part.width <= self.width_limit(y)

    def fits_empty(self, part: "_Part") -> bool:
        return self._fits(self.left, self.top, part)


def _meet(one: Box, other: Box) -> bool:
    """The boxes are closer than the gap between views."""
    g = GAP_mm - 1e-6
    return not (
        one[2] + g <= other[0]
        or other[2] + g <= one[0]
        or one[3] + g <= other[1]
        or other[3] + g <= one[1]
    )


def _room(drawing: Drawing, paper: Paper, engineer_notes: Sequence[str]) -> "_Area":
    spec = PAPERS[paper]
    notes = _notes(drawing, spec, engineer_notes)
    return _Area(spec, paper, _top_of(notes[0]), bool(_banners(drawing)))


def _placeable(view: View, room: "_Area") -> bool:
    whole = _Part(view, None, view.bounds(), 0, 1)
    return room.fits_empty(whole) or _windows(view, whole, room) is not None


def _parts(
    drawing: Drawing, room: "_Area", engineer_notes: Sequence[str], rescaled: Rescaled | None
) -> list[_Part]:
    """Every view as one part, or cut into parts where it allows; refuses what cannot fit."""
    out: list[_Part] = []
    for view in drawing.views:
        whole = _Part(view, None, view.bounds(), 0, 1)
        if room.fits_empty(whole):
            out.append(whole)
            continue
        windows = _windows(view, whole, room)
        if windows is None:
            w, h = whole.width, whole.height - VIEW_TITLE_SPACE_mm - SCALE_BAR_SPACE_mm
            instead = _instead(drawing, view, room, engineer_notes, rescaled)
            raise SheetLayoutError(
                f"{drawing.title}: {view.title} at 1:{view.scale} ({w:.0f} × {h:.0f} mm) does "
                f"not fit on {room.paper}: {instead}"
            )
        out += [
            _Part(view, wdw, _part_extent(view, wdw, n, len(windows)), n, len(windows))
            for n, wdw in enumerate(windows, 1)
        ]
    return out


def _instead(
    drawing: Drawing,
    view: View,
    room: "_Area",
    engineer_notes: Sequence[str],
    rescaled: Rescaled | None,
) -> str:
    """What would fit instead: "use A3, or 1:25/1:50" (other sheet sizes at this scale, then
    the offered scales on this sheet), else "use A3 at 1:100", else that nothing offered does."""
    papers = [
        p for p in PAPERS if p != room.paper and _placeable(view, _room(drawing, p, engineer_notes))
    ]
    others = sorted(rescaled(view) if rescaled else [], key=lambda v: v.scale)
    scales = [f"1:{v.scale}" for v in others if v.scale != view.scale and _placeable(v, room)]
    if papers and scales:
        return f"use {'/'.join(papers)}, or {'/'.join(scales)}"
    if papers or scales:
        return f"use {'/'.join(papers or scales)}"
    for p in PAPERS:  # neither alone: another sheet size at another scale
        other_room = _room(drawing, p, engineer_notes)
        both = [f"1:{v.scale}" for v in others if p != room.paper and _placeable(v, other_room)]
        if both:
            return f"use {p} at {'/'.join(both)}"
    return "no offered sheet size or scale fits it"


def _windows(view: View, whole: _Part, room: _Area) -> list[Box] | None:
    """Windows along the view's cut axis, each fitting an empty sheet (bottom part first for
    vertical cuts, from the foundation up (founder); left part first for horizontal), else
    None."""
    if not view.cut_axis or not view.cuts:
        return None
    x0, y0, x1, y1 = whole.extent
    lo, hi = (y0, y1) if view.cut_axis == "y" else (x0, x1)

    def fits(low_mm: float, high_mm: float) -> bool:
        window = _window(whole.extent, view.cut_axis, low_mm, high_mm)
        extent = _part_extent(view, window, 2, 3)  # room for a match line at both cuts
        return room.fits_empty(_Part(view, window, extent, 1, 1))

    bounds: list[float] = [lo]
    while not fits(bounds[-1], hi):
        start = bounds[-1]
        ok = [c for c in view.cuts if start < c < hi and fits(start, c)]
        if not ok:
            return None
        bounds.append(max(ok))
    bounds.append(hi)
    spans = list(itertools.pairwise(bounds))  # from the foundation up, or left to right
    return [_window(whole.extent, view.cut_axis, a, b) for a, b in spans]


def _window(extent: Box, axis: str | None, low_mm: float, high_mm: float) -> Box:
    x0, y0, x1, y1 = extent
    return (x0, low_mm, x1, high_mm) if axis == "y" else (low_mm, y0, high_mm, y1)


def _extent(view: View, window: Box | None) -> Box:
    """What a part draws: the window, widened by texts anchored in it (drawn whole)."""
    if window is None:
        return view.bounds()
    x0, y0, x1, y1 = window
    for t in view.texts():
        if x0 <= t.at[0] <= x1 and y0 <= t.at[1] <= y1:
            bx0, by0, bx1, by1 = t.box()
            x0, y0, x1, y1 = min(x0, bx0), min(y0, by0), max(x1, bx1), max(y1, by1)
    return x0, y0, x1, y1


def _cut_edges(view: View, index: int, parts: int) -> tuple[bool, bool]:
    """Whether the part's low and high edge (y for vertical cuts, x for horizontal) are cuts;
    parts run bottom up or left to right."""
    return index > 1, index < parts


def _part_extent(view: View, window: Box, index: int, parts: int) -> Box:
    """A part's extent with room for its match line labels on its own side of each cut."""
    x0, y0, x1, y1 = _extent(view, window)
    low, high = _cut_edges(view, index, parts)
    width = text_width_mm(_match_text(99, 99), VALUE_HEIGHT_mm)
    if view.cut_axis == "y":
        if low:
            y0 = min(y0, window[1] - MATCH_SPACE_mm)
        if high:
            y1 = max(y1, window[3] + MATCH_SPACE_mm)
        return x0, y0, max(x1, x0 + width), y1
    if low or high:
        y0 -= MATCH_SPACE_mm
    if low:
        x1 = max(x1, window[0] + width)
    if high:
        x0 = min(x0, window[2] - width)
    return x0, y0, x1, y1


def _match_text(line: int, sheet: int, part: int | None = None) -> str:
    """Across sheets "continued on sheet m"; on the same sheet "see part k" (founder)."""
    where = f"see part {part}" if part is not None else f"continued on sheet {sheet}"
    return f"MATCH LINE {line} – {where}"


def _view_furniture(
    part: _Part, origin: Point, x: float, y_top: float, sheet_of: dict[tuple[str, int], int]
) -> list[Item]:
    """The part's title above, its scale bar below and, for a cut view, its match lines."""
    view = part.view
    ident = f"{view.id}:{part.index}" if part.index else view.id
    name = f"{view.title} 1:{view.scale}"
    if part.index:
        name += f" (part {part.index} of {part.parts})"
    items: list[Item] = [
        Text(f"view-title:{ident}", name, (x, y_top - TITLE_HEIGHT_mm), TITLE_HEIGHT_mm)
    ]
    bottom = y_top - part.height + SCALE_BAR_SPACE_mm - 4.0
    items += _scale_bar(ident, view.scale, (x, bottom), part.width)
    if part.window is not None:
        items += _match_lines(part, origin, ident, sheet_of)
    return items


def _match_lines(
    part: _Part, origin: Point, ident: str, sheet_of: dict[tuple[str, int], int]
) -> list[Item]:
    """A chain line at each cut edge of the part, numbered from the first cut, labelled on the
    part's own side with the sheet the neighbouring part is on."""
    view, window = part.view, part.window
    assert window is not None
    ex0, ey0, ex1, ey1 = part.extent
    ox, oy = origin
    low, high = _cut_edges(view, part.index, part.parts)
    vertical = view.cut_axis == "y"
    # Cut n lies between part n and part n + 1 (bottom up, or left to right).
    edges = []
    if low:
        edges.append((window[1] if vertical else window[0], part.index - 1, part.index - 1, True))
    if high:
        edges.append((window[3] if vertical else window[2], part.index, part.index + 1, False))
    out: list[Item] = []
    here = sheet_of[(view.id, part.index)]
    for at, line, other, low_edge in edges:
        there = sheet_of[(view.id, other)]
        text = _match_text(line, there, other if there == here else None)
        if vertical:  # labelled in the room beyond the cut, on the part's own side
            ends = ((ex0 + ox, at + oy), (ex1 + ox, at + oy))
            y = at + oy - 1.0 - VALUE_HEIGHT_mm if low_edge else at + oy + 1.0
            label = Text(f"match:{ident}:{line}", text, (ex0 + ox, y), VALUE_HEIGHT_mm)
        else:
            ends = ((at + ox, ey0 + oy), (at + ox, ey1 + oy))
            spot = (at + ox + (1.0 if low_edge else -1.0), ey0 + oy + 1.0)
            anchor: Literal["start", "end"] = "start" if low_edge else "end"
            label = Text(f"match:{ident}:{line}", text, spot, VALUE_HEIGHT_mm, anchor)
        out += [Polyline(f"match-line:{ident}:{line}", "outline", ends, dashed=True), label]
    return out


def _scale_bar(ident: str, scale: int, at: Point, room_mm: float) -> list[Item]:
    """Alternate solid and open segments of 10 × scale model mm (10 mm on paper), labelled in
    model mm: a print can be checked against it at any enlargement."""
    count = max(1, min(4, math.floor(room_mm / SCALE_BAR_SEGMENT_mm)))
    x, y = at
    out: list[Item] = []
    for n in range(count):
        x0, x1 = x + n * SCALE_BAR_SEGMENT_mm, x + (n + 1) * SCALE_BAR_SEGMENT_mm
        box = ((x0, y), (x1, y), (x1, y + 1.5), (x0, y + 1.5))
        out.append(
            Polyline(f"scale-bar:{ident}:{n + 1}", "outline", box, closed=True, solid=n % 2 == 0)
        )
    end = count * SCALE_BAR_SEGMENT_mm
    out.append(Text(f"scale-bar:{ident}:0", "0", (x, y - 3.0), 2.0, "middle"))
    length = f"{round(end * scale)} mm"
    out.append(Text(f"scale-bar:{ident}:end", length, (x + end, y - 3.0), 2.0, "middle"))
    return out


def _scale_text(views: Sequence[View]) -> str:
    scales = {v.scale for v in views}
    return f"1:{scales.pop()}" if len(scales) == 1 else "As shown"


def _frame(spec: PaperSpec) -> list[Item]:
    x0, y0 = BINDING_MARGIN_mm, MARGIN_mm
    x1, y1 = spec.width_mm - MARGIN_mm, spec.height_mm - MARGIN_mm
    return [Polyline("frame", "outline", ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), True)]


def _title_block(
    spec: PaperSpec, paper: Paper, title: SheetTitle, scale: str, sheet: str
) -> list[Item]:
    bx0, by0, bx1, by1 = spec.block
    w, h = bx1 - bx0, by1 - by0
    values = {**vars(title), "scale": scale, "sheet": sheet}
    out: list[Item] = []
    for key, caption, fx0, fy0, fx1, fy1 in _CELLS[paper]:
        x0, y0, x1, y1 = bx0 + fx0 * w, by0 + fy0 * h, bx0 + fx1 * w, by0 + fy1 * h
        out.append(
            Polyline(
                f"title-block:{key}", "outline", ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), True
            )
        )
        room = x1 - x0 - 3.0
        if caption:
            out.append(
                Text(
                    f"title-caption:{key}",
                    caption,
                    (x0 + 1.5, y1 - 1.5 - CAPTION_HEIGHT_mm),
                    CAPTION_HEIGHT_mm,
                )
            )
        size = 4.0 if key in ("company", "status") else VALUE_HEIGHT_mm
        value = str(values[key])
        lines = wrap(value, size, room) if key == "title" else ((value,) if value else ())
        top = y1 - (3.5 + CAPTION_HEIGHT_mm if caption else 2.0)
        for n, line in enumerate(lines[: _rows(y1 - y0, size, bool(caption))]):
            at = (x0 + 1.5, top - size - n * (size + 1.0))
            out.append(Text(f"title:{key}:{n + 1}", _fit(line, size, room), at, size))
    return out


def _rows(height_mm: float, size_mm: float, captioned: bool) -> int:
    """How many lines of `size_mm` text fit in a cell `height_mm` tall (paper)."""
    room = height_mm - (5.3 if captioned else 2.0) - 1.0
    return max(1, int(room // (size_mm + 1.0)))


def _fit(text: str, size: float, room: float) -> str:
    """`text`, shortened with "…" to fit `room` (paper mm)."""
    if text_width_mm(text, size) <= room:
        return text
    while text and text_width_mm(text + "…", size) > room:
        text = text[:-1]
    return text + "…"


def _note_lines(drawing: Drawing, spec: PaperSpec, engineer: Sequence[str]) -> list[str]:
    room = spec.notes_width_mm - 4.0
    lines = ["NOTES"]
    for n, note in enumerate([*drawing.notes, *engineer], 1):
        lines += _words(f"{n}. {note}", room)
    if drawing.bar_key:
        lines.append("BAR KEY")
        for short, full in drawing.bar_key:
            lines += _words(f"{short} = {full}", room)
    return lines


def _words(text: str, room: float) -> list[str]:
    lines: list[str] = []
    for word in text.split(" "):
        if lines and text_width_mm(f"{lines[-1]} {word}", NOTE_HEIGHT_mm) <= room:
            lines[-1] = f"{lines[-1]} {word}"
        else:
            lines.append(word)
    return lines


def _notes(drawing: Drawing, spec: PaperSpec, engineer: Sequence[str]) -> list[Item]:
    lines = _note_lines(drawing, spec, engineer)
    x1 = spec.width_mm - MARGIN_mm
    x0 = x1 - spec.notes_width_mm
    y0 = spec.block[3] + GAP_mm / 2
    y1 = y0 + len(lines) * NOTE_PITCH_mm + 3.0
    if y1 > spec.height_mm - MARGIN_mm:
        raise SheetLayoutError(f"{drawing.title}: the notes do not fit on the sheet")
    out: list[Item] = [Polyline("notes", "outline", ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), True)]
    for n, line in enumerate(lines):
        out.append(
            Text(f"note:{n + 1}", line, (x0 + 2.0, y1 - (n + 1) * NOTE_PITCH_mm), NOTE_HEIGHT_mm)
        )
    return out


def _top_of(box: Item) -> float:
    assert isinstance(box, Polyline)
    return max(p[1] for p in box.points)


def _banners(drawing: Drawing) -> list[str]:
    out = []
    if drawing.out_of_date:
        out.append("OUT OF DATE: re-run Design before issuing")
    if drawing.provisional_marks:
        out.append("PROVISIONAL MARKS – may change when all members are designed")
    return out


def _banners_at(drawing: Drawing, room: _Area) -> list[Item]:
    top = room.top + (BANNER_HEIGHT_mm * 2 + 4.0)
    return [
        Text(
            f"banner:{n + 1}",
            text,
            (room.left, top - (n + 1) * (BANNER_HEIGHT_mm + 1.0)),
            BANNER_HEIGHT_mm,
        )
        for n, text in enumerate(_banners(drawing))
    ]
