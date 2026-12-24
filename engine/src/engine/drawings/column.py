"""Column reinforcement drawings (spec 26 step 1, unit 6.3b-2).

One drawing per group of identical columns (same section, lifts and bar runs: the same
marks), titled "C1, C3, C7, C9 (L1–L4)", with:
- an elevation over the whole height at 1:50 (founder; 1:100 an option in the editor, sheets
  split with match lines in 6.5): the footing top, each lift with its kicker, the floors with
  their deepest beam, the main bars of each lift (starters with their foot on the mat, bars
  bent into the roof beam), the links at their count over each lift, labels "8Y16-C02" and
  "26Y8-C05-175" with leaders, every lap dimensioned and the floor levels marked;
- a cross-section at 1:20 for each lift whose bars or links differ from the lift below:
  concrete, link, the lift's bars (the larger at the corners), labels; cut letters on the
  elevation.
Bars and marks come from the column bar runs and the building's bar marks (`detailing.bbs`),
as the bar bending schedule. Ids are semantic: a run is "{storey}:{role}:{n}".
"""

import copy
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from engine.calc_trace.display import level_text_m
from engine.codes.base import DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.column_section import BARS_PER_FACE, ColumnSection
from engine.design.errors import DesignInputError
from engine.detailing.bbs import BarMarks, bar_marks, natural
from engine.detailing.column_runs import ColumnBarRun, ColumnRunCache, ColumnRuns
from engine.drawings.placement import Board, long_leaders, mark_only, outside_mm, place_label
from engine.drawings.scales import NO_SCALES
from engine.drawings.scene import (
    Anchor,
    Circle,
    Dimension,
    Drawing,
    DrawingBuilder,
    DrawingHead,
    Item,
    LABEL_HEIGHT_mm,
    Leader,
    Point,
    Polyline,
    Refused,
    Text,
    TITLE_HEIGHT_mm,
    View,
    break_line,
    text_width_mm,
)
from engine.model.elements import Beam, Column
from engine.model.project import Project

ELEVATION_SCALE = 50  # founder
SECTION_SCALE = 20
STUB_mm = 600.0  # floors drawn this far either side of the column (model mm)
# Drawn at most this long on paper (= 600 mm at the default 1:50), so labels beyond the stubs
# stay near the member at the larger scales (6.5a; drawing convention, VERIFY).
STUB_PAPER_MAX_mm = 12.0
CUT_AT_SHARE = 0.65  # where a tall elevation may be cut, up a storey (drawing convention)
LABEL_OFFSET_mm = 8.0  # labels this far beyond the floor stubs (paper)
DIM_OFFSET_mm = 6.0  # lap dimensions this far left of the floor stubs (paper)
_SHIFTS_mm = tuple(1.5 * n for n in range(17))  # up and down tries for a label (paper)
_FAR_SHIFTS_mm = tuple(1.5 * n for n in range(80))  # past the leader cap (a warning)
_SPACING = re.compile(r"@ (\d+(?:\.\d+)?)(?: \(@ (\d+(?:\.\d+)?) near)?")
_EPS = 1e-6


def column_drawings(project: Project, code: DesignCode) -> tuple[Drawing, ...]:
    """Every designed column, grouped; a column without a design is left out."""
    cache = ColumnRunCache(project, code)
    builders = column_builders(project, code, bar_marks(project, code, cache), cache)
    return tuple(b.drawing() for b in builders if not isinstance(b, Refused))


def column_builders(
    project: Project, code: DesignCode, marks: BarMarks, cache: ColumnRunCache
) -> list[DrawingBuilder]:
    """Identical columns grouped; a column it cannot draw (no design, or a lift that needs one
    above) is listed on its own with the reason."""
    groups: dict[object, list[tuple[Column, ColumnRuns]] | Refused] = {}
    names = {s.id: s.name for s in project.storeys}
    columns = (e for e in project.elements if isinstance(e, Column))
    for column in sorted(columns, key=lambda c: natural(c.id)):
        try:
            runs = cache.runs(column)
        except DesignInputError as error:
            a, b = names[column.storey_from], names[column.storey_to]
            where = a if a == b else f"{a}–{b}"
            groups[column.id] = Refused(
                DrawingHead(
                    f"column:{column.id}", "column", f"{column.id} ({where})", (column.id,),
                    False, marks.provisional, str(error),
                )
            )  # fmt: skip
            continue
        group = groups.setdefault(_signature(column, runs), [])
        assert isinstance(group, list)
        group.append((column, runs))
    return [
        g if isinstance(g, Refused) else _Column(project, code, marks, g) for g in groups.values()
    ]


def _signature(column: Column, runs: ColumnRuns) -> tuple[object, ...]:
    def r(x: float) -> float:
        return round(x, 1)

    bars = tuple(
        (x.storey_id, x.role, x.count, x.letter, x.shape.code, x.shape.bar_mm,
         tuple((k, r(v)) for k, v in x.shape.dims.items()), r(x.z_start_mm), r(x.z_end_mm))
        for x in runs.runs
    )  # fmt: skip
    return column.b_mm, column.h_mm, column.storey_from, column.storey_to, bars


@dataclass(frozen=True)
class _Run:
    key: str  # "{storey}:{role}:{n}"
    run: ColumnBarRun
    mark: str
    spacing: str = ""  # links: "175" or "225 (125 near)"

    @property
    def label(self) -> str:
        r = self.run
        text = f"{r.count}{r.letter}{r.shape.bar_mm:g}-{self.mark}"
        return f"{text}-{self.spacing}" if r.role == "link" else text


class _Column:
    def __init__(
        self,
        project: Project,
        code: DesignCode,
        marks: BarMarks,
        group: Sequence[tuple[Column, ColumnRuns]],
    ) -> None:
        self.project, self.code, self.marks, self.group = project, code, marks, group
        self.column, runs = group[0]
        s = project.settings
        self.cover, self.link = s.covers.column_mm, s.column_detailing.link_mm
        self.kicker = s.column_detailing.kicker_mm
        self.storeys = {st.id: st for st in project.storeys}
        self.order = [st.id for st in project.storeys]
        design = next(
            (r.data.get("design") for r in project.results if r.element_id == self.column.id), None
        )
        storeys = design.get("storeys") if isinstance(design, dict) else None
        self.links = {
            str(x["storey_id"]): str(x["links"])
            for x in (storeys if isinstance(storeys, list) else [])
            if isinstance(x, dict)
        }
        counted: dict[str, int] = {}
        self.bars: list[_Run] = []
        for run in runs.runs:
            if "inner link" in run.rule:
                continue  # drawn and labelled with the outer link of its lift
            base = f"{run.storey_id}:{run.role}"
            counted[base] = counted.get(base, 0) + 1
            mark = marks.of("column", run.letter, run.shape)
            spacing = ""
            if run.role == "link":
                m = _SPACING.search(self.links.get(run.storey_id, ""))
                if m is None:
                    raise DesignInputError(f"{self.column.id} at {run.storey_id} has no links")
                spacing = m.group(1) + (f" ({m.group(2)} near)" if m.group(2) else "")
            self.bars.append(_Run(f"{base}:{counted[base]}", run, mark, spacing))
        self.lifts = [s for s in self.order if any(b.run.storey_id == s for b in self.bars)]
        self.warnings = runs.warnings
        self.key: dict[str, str] = {}  # mark-only label -> full label (the bar key)
        self.layout_warnings: list[str] = []  # labels past the leader cap or clashing
        self.scales: Mapping[str, int] = NO_SCALES  # chosen view scales (6.5a)

    def head(self) -> DrawingHead:
        ids = [c.id for c, _ in self.group]
        names = [self.storeys[s].name for s in self.lifts]
        where = names[0] if len(names) == 1 else f"{names[0]}–{names[-1]}"
        title = f"{', '.join(ids)} ({where})"
        stale = any(r.status == "out_of_date" for r in self.project.results if r.element_id in ids)
        return DrawingHead(
            f"column:{ids[0]}", "column", title, tuple(ids), stale, self.marks.provisional
        )

    def drawing(self, scales: Mapping[str, int] = NO_SCALES) -> Drawing:
        fresh = copy.copy(self)  # each layout starts afresh (6.5a: one per set of scales)
        fresh.scales, fresh.key, fresh.layout_warnings = scales, {}, []
        return fresh._draw()

    def _elevation_scale(self) -> int:
        return self.scales.get("elevation", ELEVATION_SCALE)

    def _stub(self) -> float:
        """The floor stubs' paper length either side of the column."""
        return min(STUB_mm / self._elevation_scale(), STUB_PAPER_MAX_mm)

    def _draw(self) -> Drawing:
        sections = self._section_lifts()
        views = [self._elevation(sections)]
        views += [self._section(storey, letter) for letter, storey in sections]
        m = code_inputs(self.project, self.code).section_materials()
        notes = (
            "All dimensions in mm.",
            "DO NOT SCALE – use figured dimensions.",
            f"Nominal cover to links: {self.cover:g} mm; kicker {self.kicker:g} mm.",
            f"Concrete {m.grade_label(m.grade_MPa)}; "
            f"design to {self.project.settings.code_label()}.",
            "Laps as dimensioned; starters and laps as scheduled in the bar bending schedule.",
        )
        warnings = (*self.warnings, *self.layout_warnings, *long_leaders(views))
        return Drawing.of(self.head(), tuple(views), notes, warnings, tuple(self.key.items()))

    # --- elevation ----------------------------------------------------------------------

    def _top(self, storey: str) -> float:
        st = self.storeys[storey]
        return st.level_mm + st.height_mm

    def _beam_h(self, storey: str) -> float:
        hs = [
            e.h_mm
            for e in self.project.elements
            if isinstance(e, Beam)
            and e.storey_id == storey
            and self.column.node in (e.start_node, e.end_node)
        ]
        return max(hs, default=0.0)

    def _elevation(self, sections: list[tuple[str, str]]) -> View:
        k = 1 / self._elevation_scale()
        half = self.column.b_mm / 2
        items: list[Item] = []
        base = min(b.run.z_start_mm for b in self.bars if b.run.role == "main") - self.kicker
        top = self._top(self.lifts[-1])
        box = (
            (-half * k, base * k),
            (half * k, base * k),
            (half * k, top * k),
            (-half * k, top * k),
        )
        items.append(Polyline("outline", "concrete", box, closed=True))
        self.outline = box  # the leaders' cap counts only their run outside it (6.5a)
        for storey in self.lifts:  # each floor: the deepest beam framing in, both sides
            z1 = self._top(storey)
            z0 = z1 - max(self._beam_h(storey), 150.0)
            for side, sign in (("left", -1), ("right", 1)):
                inner, outer = sign * half * k, sign * (half * k + self._stub())
                # the outer end is drawn cut short: a break line (founder)
                cut = break_line((outer, z0 * k), (outer, z1 * k))
                ring = ((inner, z1 * k), (inner, z0 * k), *cut)
                items.append(Polyline(f"floor:{storey}:{side}", "outline", ring, closed=True))
        if any(b.run.role == "starter" for b in self.bars):  # the footing below the first lift
            x0, x1 = -(half * k + self._stub()), half * k + self._stub()
            items.append(Polyline("footing", "outline", ((x0, base * k), (x1, base * k))))
        labels: list[tuple[_Run, Point, int]] = []
        for n, item in enumerate(self.bars):
            run = item.run
            if run.role == "link":
                items += self._links(item)
                z = (run.z_start_mm + run.z_end_mm) / 2
                labels.append((item, ((half - self.cover) * k * -1, z * k), -1))
                continue
            lift = self.lifts.index(run.storey_id)
            inset = self.cover + self.link + run.shape.bar_mm / 2
            offset = (lift % 2) * 1.5 * run.shape.bar_mm + (n % 2) * run.shape.bar_mm
            x = half - inset - offset
            z0, z1 = run.z_start_mm, run.z_end_mm
            for side, sign in (("left", -1), ("right", 1)):
                points: list[Point] = [(sign * x * k, z0 * k), (sign * x * k, z1 * k)]
                leg = run.shape.dims.get("B", 0.0) if run.shape.code == "11" else 0.0
                if leg and run.role == "starter":  # the foot, outwards on the mat
                    points.insert(0, (sign * (x + leg) * k, z0 * k))
                elif leg:  # bent into the roof beam, inwards
                    points.append((sign * (x - leg) * k, z1 * k))
                items.append(Polyline(f"bar:{item.key}:{side}", "bar", tuple(points)))
            labels.append((item, (x * k, (z0 + z1) / 2 * k), 1))
        items += self._laps(half)
        for storey in self.lifts:
            z = self._top(storey)
            at = (-(half * k + self._stub()) - DIM_OFFSET_mm - 2.0, z * k - LABEL_HEIGHT_mm / 2)
            items.append(Text(f"level:{storey}", level_text_m(z / 1000), at, anchor="end"))
        for letter, storey in sections:
            z = (self._top(storey) - self.storeys[storey].height_mm / 2) * k
            for side, sign in (("left", -1), ("right", 1)):
                at = (sign * (half * k + 1.5), z)
                anchor: Anchor = "start" if sign > 0 else "end"
                items.append(Text(f"cut:{storey}:{side}", letter, at, TITLE_HEIGHT_mm, anchor))
        board = Board()
        for drawn in items:
            board.add(drawn)
        for item, target, sign in labels:
            items += self._label(board, item, target, sign)
        # A tall elevation may be cut just above mid-storey (6.5b), clear of the section letters
        heights = ((self._top(s), self.storeys[s].height_mm) for s in self.lifts)
        cuts = tuple(sorted((top - (1 - CUT_AT_SHARE) * h) * k for top, h in heights))
        return View("elevation", "Elevation", self._elevation_scale(), tuple(items), "y", cuts)

    def _links(self, item: _Run) -> list[Item]:
        """The lift's links, its count spread over the lift (their zones as the schedule)."""
        k, run = 1 / self._elevation_scale(), item.run
        half = self.column.b_mm / 2 - self.cover
        z0, z1, n = run.z_start_mm, run.z_end_mm, run.count
        pitch = (z1 - z0) / (n - 1) if n > 1 else 0.0
        return [
            Polyline(f"link:{item.key}:{i + 1}", "link",
                     ((-half * k, (z0 + i * pitch) * k), (half * k, (z0 + i * pitch) * k)))
            for i in range(n)
        ]  # fmt: skip

    def _laps(self, half: float) -> list[Item]:
        """Each lap: from the bars above starting on the kicker to the bars below ending."""
        k = 1 / self._elevation_scale()
        x = -(half * k + self._stub()) - DIM_OFFSET_mm
        out: list[Item] = []
        for lower in self.lifts[:-1]:
            z0 = self._top(lower) + self.kicker
            ends = [
                b.run.z_end_mm
                for b in self.bars
                if b.run.storey_id == lower and b.run.role == "main" and b.run.z_end_mm > z0
            ]
            if ends:
                z1 = max(ends)
                out.append(
                    Dimension(f"dim:lap:{lower}", (x, z1 * k), (x, z0 * k), 0.0, f"{z1 - z0:.0f}")
                )
        starters = [b.run for b in self.bars if b.run.role == "starter"]
        if starters:
            first = self.lifts[0]
            z0 = min(
                b.run.z_start_mm
                for b in self.bars
                if b.run.storey_id == first and b.run.role == "main"
            )
            z1 = max(s.z_end_mm for s in starters)
            out.append(
                Dimension("dim:lap:starters", (x, z1 * k), (x, z0 * k), 0.0, f"{z1 - z0:.0f}")
            )
        return out

    def _label(self, board: Board, item: _Run, target: Point, sign: int) -> list[Item]:
        """The label beside the floors on the bar's side, as near its bar's height as it fits
        clear of every line and text, with a leader crossing no text; never refuses the drawing
        (`place_label`'s chain)."""
        k = 1 / self._elevation_scale()
        x = sign * (self.column.b_mm / 2 * k + self._stub() + LABEL_OFFSET_mm)
        out: list[Item] = []

        def put(shown: str, y: float, clash: bool = False) -> None:
            width = text_width_mm(shown, LABEL_HEIGHT_mm)
            x0 = x if sign > 0 else x - width
            foot = (x0 if sign > 0 else x0 + width, y + LABEL_HEIGHT_mm / 2)
            text = Text(f"label:{item.key}", shown, (x0, y), clash=clash)
            leader = Leader(f"leader:{item.key}", (foot, target))
            board.add(text)
            board.add(leader)
            out.extend((text, leader))

        def attempt(shown: str, cap: float | None) -> bool:
            width = text_width_mm(shown, LABEL_HEIGHT_mm)
            x0 = x if sign > 0 else x - width
            shifts = _SHIFTS_mm if cap is not None else _FAR_SHIFTS_mm
            for shift in (s * d for s in shifts for d in (1, -1)):
                y = target[1] + shift - LABEL_HEIGHT_mm / 2
                box = (x0, y, x0 + width, y + LABEL_HEIGHT_mm)
                foot = (x0 if sign > 0 else x0 + width, y + LABEL_HEIGHT_mm / 2)
                if cap is not None and outside_mm(foot, target, [self.outline]) > cap:
                    continue
                if board.clear(box, (foot, target)):
                    put(shown, y)
                    return True
            return False

        place_label(
            item.label,
            mark_only(item.label),
            attempt,
            lambda shown: put(shown, target[1] - LABEL_HEIGHT_mm / 2, clash=True),
            self.key,
            self.layout_warnings,
        )
        return out

    # --- sections -----------------------------------------------------------------------

    def _lift_key(self, storey: str) -> tuple[object, ...]:
        return (
            tuple(sorted((b.run.count, b.run.shape.bar_mm) for b in self.bars
                         if b.run.storey_id == storey and b.run.role == "main")),
            self.links.get(storey, ""),
        )  # fmt: skip

    def _section_lifts(self) -> list[tuple[str, str]]:
        """A letter for each lift whose bars or links differ from the lift below."""
        found: list[str] = []
        for storey in self.lifts:
            if not found or self._lift_key(storey) != self._lift_key(found[-1]):
                found.append(storey)
        return [(chr(ord("A") + n), s) for n, s in enumerate(found)]

    def _section(self, storey: str, letter: str) -> View:
        scale = self.scales.get(f"section:{storey}", SECTION_SCALE)
        k = 1 / scale
        b, h = self.column.b_mm, self.column.h_mm
        mains = [x for x in self.bars if x.run.storey_id == storey and x.run.role == "main"]
        sizes = sorted(((x.run.shape.bar_mm, x) for x in mains for _ in range(x.run.count)),
                       key=lambda p: -p[0])  # fmt: skip
        count = len(sizes) if len(sizes) in BARS_PER_FACE else max(BARS_PER_FACE)
        layout = ColumnSection(b, h, self.cover, self.link, count, sizes[0][0]).bars
        corners = [p for p in layout if abs(abs(p[0]) - abs(layout[0][0])) < _EPS
                   and abs(abs(p[1]) - abs(layout[0][1])) < _EPS]  # fmt: skip
        order = corners + [p for p in layout if p not in corners]
        c = self.cover + self.link / 2
        items: list[Item] = [
            Polyline("outline", "concrete", _box(b / 2 * k, h / 2 * k), closed=True),
            Polyline("link", "link", _box((b / 2 - c) * k, (h / 2 - c) * k), closed=True),
        ]
        first: dict[str, Point] = {}
        counts: dict[str, int] = {}
        for (phi, x), (px, py) in zip(sizes, order, strict=False):
            counts[x.key] = counts.get(x.key, 0) + 1
            centre = (px * k, py * k)
            first.setdefault(x.key, centre)
            items.append(Circle(f"bar:{x.key}:{counts[x.key]}", "bar", centre, phi / 2 * k))
        links = [x for x in self.bars if x.run.storey_id == storey and x.run.role == "link"]
        y = h / 2 * k
        for x in [*mains, *links]:
            text = Text(f"label:{x.key}", x.label, (b / 2 * k + 8.0, y - 2.0))
            point = first.get(x.key, ((b / 2 - c) * k, (h / 2 - c) * k))
            items += [
                text,
                Leader(f"leader:{x.key}", ((text.at[0] - 1.0, text.at[1] + 1.0), point)),
            ]
            y -= 4.5
        items.append(
            Dimension(
                "dim:b",
                (-b / 2 * k, -h / 2 * k - 6.0),
                (b / 2 * k, -h / 2 * k - 6.0),
                0.0,
                f"{b:g}",
            )
        )
        items.append(
            Dimension(
                "dim:h",
                (-b / 2 * k - 6.0, -h / 2 * k),
                (-b / 2 * k - 6.0, h / 2 * k),
                0.0,
                f"{h:g}",
            )
        )
        view = f"section:{storey}"
        named = tuple(replace(i, id=f"{view}:{i.id}") for i in items)
        return View(view, f"{letter}–{letter} ({self.storeys[storey].name})", scale, named)


def _box(half_x: float, half_y: float) -> tuple[Point, ...]:
    return ((-half_x, -half_y), (half_x, -half_y), (half_x, half_y), (-half_x, half_y))
