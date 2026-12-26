"""Beam reinforcement drawings (spec 26 step 1, unit 6.3a).

One drawing per group of identical beam lines (same supports, sizes and bar runs: the same
marks), titled with every line of the group as the BBS member column does,
"B1+B2, B13+B14, B25+B26 (L1–L3)", with:
- a longitudinal elevation at 1:50: beam outline, supports, every bar run at its extent with
  its legs, links at their spacing, labels "3Y20-B03" / "28Y10-B05-200" with leaders, the
  extent of every bar and the spans dimensioned;
- cross-sections at mid-span and at each support with top bars, at 1:20 (1:25 for sections
  over 750 mm): concrete, link, bars in their designed layers (the two largest at the
  corners), labels and the section's b and h; cut letters on the elevation.
Bars, marks and extents come from the bar runs and the building's bar marks (`detailing.bbs`),
the same as the bar bending schedule, so a drawing cannot show a bar the schedule does not.
Ids are semantic: a run is "{location}:{role}:{n}", n counting runs of that location and role.
"""

import copy
import itertools
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from engine.analysis.beam_lines import BeamLine, beam_lines
from engine.analysis.calc_steps import support_label
from engine.codes.base import DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.errors import DesignInputError
from engine.detailing.bars import BarArrangement, parse_bars
from engine.detailing.bbs import BarMarks, bar_marks, natural
from engine.detailing.beam_runs import BAR_LETTERS, BarRun, LineRuns, LINK_FIRST_FROM_FACE_mm
from engine.detailing.beam_runs import line_bar_runs as runs_of
from engine.drawings.placement import (
    Board,
    Outline,
    Want,
    long_leaders,
    mark_only,
    member_outlines,
    outside_mm,
    place_in_rows,
    place_label,
)
from engine.drawings.scales import NO_SCALES
from engine.drawings.scene import (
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
)
from engine.model.elements import Beam
from engine.model.project import Project

ELEVATION_SCALE = 50  # founder
STUB_mm = 600.0  # support drawn this far above and below the beam (model mm)
# Drawn at most this long on paper (= 600 mm at the default 1:50), so labels beyond the stubs
# stay near the member at the larger scales (6.5a; drawing convention, VERIFY).
STUB_PAPER_MAX_mm = 12.0
ROW_mm = 4.5  # paper pitch of label and dimension rows
BAR_STAGGER_mm = 0.8  # paper offset between bar runs drawn on one face
SECTION_SCALE = 20
LARGE_SECTION_SCALE = 25  # sections over LARGE_SECTION_mm
LARGE_SECTION_mm = 750.0
TOP_ROLES = ("top", "through", "hanger")
MAX_ROWS = 30
_SHIFTS_mm = tuple(1.5 * n for n in range(1, 17))  # sideways tries for a label (paper)
_SPACING = re.compile(r"@ (\d+(?:\.\d+)?)")
_EPS = 1e-6


def beam_drawings(project: Project, code: DesignCode) -> tuple[Drawing, ...]:
    """Every designed beam line, grouped; a line without a design is left out."""
    return tuple(
        b.drawing()
        for b in beam_builders(project, code, bar_marks(project, code))
        if not isinstance(b, Refused)
    )


NAME_CLEAR_mm = 0.5  # clear paper between a support's name and the sides of its stub


def beam_builders(project: Project, code: DesignCode, marks: BarMarks) -> list[DrawingBuilder]:
    """Designed lines grouped; a line with a member it cannot draw is listed on its own with
    the reason (founder: the rest still open, with provisional marks)."""
    found: dict[object, list[tuple[BeamLine, LineRuns]] | Refused] = {}
    for storey in project.storeys:
        lines = beam_lines(project, storey.id)
        by_id = {x.id: x for x in lines}
        for line in sorted(lines, key=lambda x: natural(x.id)):
            try:
                runs = runs_of(project, code, line, by_id)
            except DesignInputError as error:
                found[line.id] = Refused(
                    DrawingHead(
                        f"beam:{line.id}", "beam", f"{line.id} ({storey.name})", (line.id,),
                        False, marks.provisional, str(error),
                    )
                )  # fmt: skip
                continue
            group = found.setdefault(_signature(project, line, runs), [])
            assert isinstance(group, list)
            group.append((line, runs))
    return [g if isinstance(g, Refused) else _Beam(project, code, marks, g) for g in found.values()]


def _signature(project: Project, line: BeamLine, runs: LineRuns) -> tuple[object, ...]:
    elements = {e.id: e for e in project.elements}

    def r(x: float) -> float:
        return round(x, 1)

    beams = []
    for b in line.beams:
        e = elements[b.beam_id]
        assert isinstance(e, Beam)
        beams.append(
            (r(min(b.start_x_mm, b.end_x_mm)), r(max(b.start_x_mm, b.end_x_mm)), e.b_mm, e.h_mm)
        )
    bars = [
        (x.location, x.role, x.count, x.letter, x.shape.code, x.shape.bar_mm,
         tuple((k, r(v)) for k, v in x.shape.dims.items()), r(x.x_start_mm), r(x.x_end_mm))
        for x in runs.runs
    ]  # fmt: skip
    supports = [(r(x), r(w)) for x, w in zip(runs.support_x_mm, runs.support_width_mm, strict=True)]
    return tuple(beams), tuple(supports), tuple(bars)


def _spacing_mm(rule: str) -> float:
    """A link run's spacing, from its rule text ("φ10 @ 200, first 50 mm from the face")."""
    m = _SPACING.search(rule)
    if m is None:
        raise DesignInputError(f"link run without a spacing: {rule}")
    return float(m.group(1))


def _box(half_mm: float, top_mm: float, bottom_mm: float) -> tuple[Point, ...]:
    """A rectangle centred on x = 0 (paper mm)."""
    return (
        (-half_mm, top_mm), (half_mm, top_mm), (half_mm, bottom_mm), (-half_mm, bottom_mm)
    )  # fmt: skip


def _sections(data: object) -> list[dict[str, object]]:
    design = data.get("design") if isinstance(data, dict) else None
    sections = design.get("sections") if isinstance(design, dict) else None
    if not isinstance(sections, list):
        return []
    return [x for x in sections if isinstance(x, dict) and x.get("reinforcement")]


@dataclass(frozen=True)
class _Run:
    key: str  # "{location}:{role}:{n}"
    run: BarRun
    mark: str

    @property
    def label(self) -> str:
        r = self.run
        text = f"{r.count}{r.letter}{r.shape.bar_mm:g}-{self.mark}"
        return f"{text}-{_spacing_mm(r.rule):g}" if r.role == "link" else text


class _Beam:
    def __init__(
        self,
        project: Project,
        code: DesignCode,
        marks: BarMarks,
        group: Sequence[tuple[BeamLine, LineRuns]],
    ) -> None:
        self.project, self.code, self.marks = project, code, marks
        self.line, self.runs = group[0]
        self.group = group
        s = project.settings
        self.cover, self.link = s.covers.beam_mm, s.beam_detailing.link_diameter_mm
        self.gap = s.beam_detailing.layer_gap_mm
        self.labels = {  # the designed bars, for the layers at a section (parsed: see tracker)
            str(x["location"]): str(x["reinforcement"])
            for r in project.results
            if r.element_id in {b.beam_id for b in self.line.beams}
            for x in _sections(r.data)
        }
        self.xs, self.widths = self.runs.support_x_mm, self.runs.support_width_mm
        self.key: dict[str, str] = {}  # mark-only label -> full label (the bar key)
        self.layout_warnings: list[str] = []  # labels past the leader cap or clashing
        self.scales: Mapping[str, int] = NO_SCALES  # chosen view scales (6.5a)
        elements = {e.id: e for e in project.elements}
        self.beams = [(b, elements[b.beam_id]) for b in self.line.beams]
        counted: dict[str, int] = {}
        self.bars: list[_Run] = []
        for run in self.runs.runs:
            base = f"{run.location.removesuffix(' links')}:{run.role}"
            counted[base] = counted.get(base, 0) + 1
            mark = marks.of("beam", run.letter, run.shape)
            self.bars.append(_Run(f"{base}:{counted[base]}", run, mark))

    # --- geometry -----------------------------------------------------------------------

    def _h_at(self, x_mm: float) -> float:
        for b, e in self.beams:
            if min(b.start_x_mm, b.end_x_mm) - _EPS <= x_mm <= max(b.start_x_mm, b.end_x_mm) + _EPS:
                assert isinstance(e, Beam)
                return e.h_mm
        e = self.beams[-1][1]
        assert isinstance(e, Beam)
        return e.h_mm

    def _bar_y(self, item: _Run, h_mm: float) -> float:
        """Model y of a bar run (top of beam at 0), staggered by its order on its face."""
        top = item.run.role in TOP_ROLES
        same = [b for b in self.bars if (b.run.role in TOP_ROLES) == top and b.run.role != "link"]
        k = same.index(item) % 3
        inset = (
            self.cover
            + self.link
            + item.run.shape.bar_mm / 2
            + k * BAR_STAGGER_mm * self._elevation_scale()
        )
        return -inset if top else -h_mm + inset

    def _legs(self, run: BarRun) -> tuple[float, float]:
        dims = run.shape.dims
        if run.shape.code == "21":
            return dims["A"], dims["C"]
        if run.shape.code != "11":
            return 0.0, 0.0
        ends = (self.xs[0], self.xs[-1])
        start_near = min(abs(run.x_start_mm - e) for e in ends)
        end_near = min(abs(run.x_end_mm - e) for e in ends)
        return (dims["B"], 0.0) if start_near <= end_near else (0.0, dims["B"])

    # --- drawing ------------------------------------------------------------------------

    def head(self) -> DrawingHead:
        ids = [line.id for line, _ in self.group]
        storeys = {s.id: k for k, s in enumerate(self.project.storeys)}
        names = {s.id: s.name for s in self.project.storeys}
        at = sorted({line.storey_id for line, _ in self.group}, key=storeys.__getitem__)
        where = ", ".join(names[s] for s in at)
        if len(at) > 1 and [storeys[s] for s in at] == list(
            range(storeys[at[0]], storeys[at[-1]] + 1)
        ):
            where = f"{names[at[0]]}–{names[at[-1]]}"
        title = f"{', '.join(ids)} ({where})"
        beams = {b.beam_id for line, _ in self.group for b in line.beams}
        stale = any(
            r.status == "out_of_date" for r in self.project.results if r.element_id in beams
        )
        return DrawingHead(
            f"beam:{ids[0]}", "beam", title, tuple(ids), stale, self.marks.provisional
        )

    def drawing(self, scales: Mapping[str, int] = NO_SCALES) -> Drawing:
        fresh = copy.copy(self)  # each layout starts afresh (6.5a: one per set of scales)
        fresh.scales, fresh.key, fresh.layout_warnings = scales, {}, []
        return fresh._draw()

    def _elevation_scale(self) -> int:
        return self.scales.get("elevation", ELEVATION_SCALE)

    def _stub(self) -> float:
        """The support stubs' paper length above and below the beam."""
        return min(STUB_mm / self._elevation_scale(), STUB_PAPER_MAX_mm)

    def _draw(self) -> Drawing:
        sections = self._section_places()
        views = [self._elevation(sections)]
        views += [self._section(loc, x, letter) for letter, (loc, x) in sections]
        warnings = tuple(w for _, runs in self.group for w in runs.warnings)
        warnings += tuple(self.layout_warnings) + tuple(long_leaders(views))
        return Drawing.of(
            self.head(), tuple(views), self._notes(), warnings, tuple(self.key.items())
        )

    def _notes(self) -> tuple[str, ...]:
        m = code_inputs(self.project, self.code).section_materials()
        return (
            "All dimensions in mm.",
            "DO NOT SCALE – use figured dimensions.",
            f"Nominal cover to links: {self.cover:g} mm.",
            f"Concrete {m.grade_label(m.grade_MPa)}; "
            f"design to {self.project.settings.code_label()}.",
            "Laps and anchorages as shown and scheduled in the bar bending schedule.",
        )

    def _section_places(self) -> list[tuple[str, tuple[str, float]]]:
        places: list[tuple[str, float]] = []
        n = len(self.xs)
        for j in range(n):
            location = f"support{support_label(j)}"
            if any(b.run.location == location for b in self.bars):
                side = 1 if j < n - 1 else -1  # the face on the span side
                places.append((location, self.xs[j] + side * (self.widths[j] / 2 + 1)))
        for s in range(n - 1):
            f0, f1 = self.xs[s] + self.widths[s] / 2, self.xs[s + 1] - self.widths[s + 1] / 2
            places.append((f"span{s + 1}", (f0 + f1) / 2))
        places.sort(key=lambda p: p[1])
        return [(chr(ord("A") + k), p) for k, p in enumerate(places)]

    def _elevation(self, sections: list[tuple[str, tuple[str, float]]]) -> View:
        k = 1 / self._elevation_scale()
        items: list[Item] = []
        h_max = max(e.h_mm for _, e in self.beams if isinstance(e, Beam))
        for b, e in self.beams:
            assert isinstance(e, Beam)
            x0, x1 = sorted((b.start_x_mm * k, b.end_x_mm * k))
            box = ((x0, 0.0), (x1, 0.0), (x1, -e.h_mm * k), (x0, -e.h_mm * k))
            items.append(Polyline(f"outline:{b.beam_id}", "concrete", box, closed=True))
        for j, p in enumerate(self.line.supports):
            if p.holder.kind == "free":
                continue
            x, w = self.xs[j] * k, self.widths[j] * k
            y0, y1 = -h_max * k - self._stub(), self._stub()
            # both stub ends are drawn cut short: break lines (founder)
            bottom = break_line((x - w / 2, y0), (x + w / 2, y0))
            top = break_line((x + w / 2, y1), (x - w / 2, y1))
            label = support_label(j)
            outline = (*bottom, *top)
            items.append(Polyline(f"support:{label}", "outline", outline, closed=True))
            name = p.holder.element_id or label
            mid = (y0 - h_max * k) / 2 - LABEL_HEIGHT_mm / 2  # half way down the stub
            text = Text(f"support-name:{label}", name, (x, mid), anchor="middle")
            if text.width_mm + 2 * NAME_CLEAR_mm > w:  # a narrow stub: beside it
                text = replace(text, at=(x + w / 2 + NAME_CLEAR_mm, mid), anchor="start")
            items.append(text)
        top_labels: list[tuple[_Run, float, Point]] = []
        bottom_labels: list[tuple[_Run, float, Point]] = []
        for item in self.bars:
            run = item.run
            if run.role == "link":
                items += self._links(item)
                mid = (run.x_start_mm + run.x_end_mm) / 2 * k
                target = (mid, -self._h_at(mid / k) / 2 * k)
                bottom_labels.append((item, mid, target))
                continue
            h = self._h_at((run.x_start_mm + run.x_end_mm) / 2)
            y = self._bar_y(item, h) * k
            x0, x1 = run.x_start_mm * k, run.x_end_mm * k
            sign = -1 if run.role in TOP_ROLES else 1  # legs go into the beam
            leg0, leg1 = (leg * k for leg in self._legs(run))
            points: list[Point] = [(x0, y + sign * leg0)] if leg0 else []
            points += [(x0, y), (x1, y)]
            points += [(x1, y + sign * leg1)] if leg1 else []
            items.append(Polyline(f"bar:{item.key}", "bar", tuple(points)))
            target = ((x0 + x1) / 2, y)
            (top_labels if run.role in TOP_ROLES else bottom_labels).append(
                (item, target[0], target)
            )
        top_y = self._stub() + 6.0
        bottom_y = -h_max * k - self._stub() - 6.0
        board = Board()
        for drawn in items:
            board.add(drawn)
        last_top = self._labels(items, board, top_labels, top_y, up=True)
        last_bottom = self._labels(items, board, bottom_labels, bottom_y, up=False)
        last_top = self._extents(
            items, [b for b in self.bars if b.run.role in TOP_ROLES], last_top, 1
        )
        bottoms = [b for b in self.bars if b.run.role == "bottom"]
        last_bottom = self._extents(items, bottoms, last_bottom, -1)
        span_y = last_bottom - ROW_mm
        for s in range(len(self.xs) - 1):
            x0, x1 = self.xs[s], self.xs[s + 1]
            items.append(
                Dimension(
                    f"dim:span{s + 1}", (x0 * k, span_y), (x1 * k, span_y), 0.0, f"{x1 - x0:.0f}"
                )
            )
        for letter, (location, x) in sections:
            for end, y in (
                ("top", last_top + ROW_mm),
                ("bottom", span_y - ROW_mm - TITLE_HEIGHT_mm),
            ):
                items.append(
                    Text(f"cut:{location}:{end}", letter, (x * k, y), TITLE_HEIGHT_mm, "middle")
                )
        held = sorted(
            x for x, p in zip(self.xs, self.line.supports, strict=True) if p.holder.kind != "free"
        )
        cuts = tuple((a + b) / 2 * k for a, b in itertools.pairwise(held))  # mid-span (6.5b)
        return View("elevation", "Elevation", self._elevation_scale(), tuple(items), "x", cuts)

    def _links(self, item: _Run) -> list[Item]:
        """Each link as a line across the beam, outer links only (inner links share them)."""
        run = item.run
        if "inner link" in run.rule:
            return []
        k = 1 / self._elevation_scale()
        spacing = _spacing_mm(run.rule)
        z0, z1 = run.x_start_mm, run.x_end_mm
        low = any(abs(z0 - (x + w / 2)) < _EPS for x, w in zip(self.xs, self.widths, strict=True))
        out: list[Item] = []
        for n in range(run.count):
            x = (
                z0 + LINK_FIRST_FROM_FACE_mm + n * spacing
                if low
                else z1 - LINK_FIRST_FROM_FACE_mm - n * spacing
            )
            h = self._h_at(x)
            ends = ((x * k, -self.cover * k), (x * k, -(h - self.cover) * k))
            out.append(Polyline(f"link:{item.key}:{n + 1}", "link", ends))
        return out

    def _labels(
        self,
        items: list[Item],
        board: Board,
        labels: list[tuple[_Run, float, Point]],
        y0: float,
        up: bool,
    ) -> float:
        """Labels in rows from `y0` outwards, each as near its bar as it fits clear of every
        line and text (founder), with a leader crossing no text; the last row's y."""
        last = y0
        for item, x, target in sorted(labels, key=lambda lab: lab[1]):
            y = self._label(items, board, item, x, target, y0, up)
            last = max(last, y) if up else min(last, y)
        return last + (ROW_mm if up else -ROW_mm) if labels else y0

    def _label(
        self,
        items: list[Item],
        board: Board,
        item: _Run,
        x: float,
        target: Point,
        y0: float,
        up: bool,
    ) -> float:
        """One label through `place_label`'s chain; the y it went to."""
        ys: list[float] = []

        def put(text: Text) -> None:
            leader = Leader(f"leader:{item.key}", (self._foot(text, up), target))
            for drawn in (text, leader):
                items.append(drawn)
                board.add(drawn)
            ys.append(text.at[1])

        outlines = member_outlines(items)

        def attempt(shown: str, cap: float | None) -> bool:
            text = Text(f"label:{item.key}", shown, (0.0, 0.0))
            spot = self._spot(board, text.width_mm, x, target, y0, up, cap, outlines)
            if spot is not None:
                put(replace(text, at=spot))
            return spot is not None

        def force(shown: str) -> None:
            text = Text(f"label:{item.key}", shown, (0.0, 0.0), clash=True)
            put(replace(text, at=(x - text.width_mm / 2, y0)))

        place_label(
            item.label, mark_only(item.label), attempt, force, self.key, self.layout_warnings
        )
        return ys[-1]

    @staticmethod
    def _foot(text: Text, up: bool) -> Point:
        x0, y_lo, x1, y_hi = text.box()
        return (x0 + x1) / 2, y_lo if up else y_hi

    def _spot(
        self,
        board: Board,
        width_mm: float,
        x: float,
        target: Point,
        y0: float,
        up: bool,
        cap: float | None,
        outlines: Sequence[Outline],
    ) -> Point | None:
        """The first clear spot row by row outwards, its leader at most `cap` long outside the
        member (founder, 6.5a: the run inside the beam is free)."""
        shifts = [0.0, *(s * d for s in _SHIFTS_mm for d in (1, -1))]
        for row in range(MAX_ROWS if cap is not None else 3 * MAX_ROWS):
            y = y0 + row * ROW_mm if up else y0 - row * ROW_mm
            for shift in shifts:
                start = x - width_mm / 2 + shift
                box = (start, y, start + width_mm, y + LABEL_HEIGHT_mm)
                foot = (start + width_mm / 2, y if up else y + LABEL_HEIGHT_mm)
                if cap is not None and outside_mm(foot, target, outlines) > cap:
                    continue
                if board.clear(box, (foot, target)):
                    return start, y
        return None

    def _extents(self, items: list[Item], bars: list[_Run], y0: float, sign: int) -> float:
        """Each bar run's extent dimensioned in rows beyond its labels; the last row's y."""
        k = 1 / self._elevation_scale()
        wants = [
            Want(b.key, b.run.x_start_mm * k, (b.run.x_end_mm - b.run.x_start_mm) * k) for b in bars
        ]
        placed = place_in_rows(wants, max_shift_mm=0.0, gap_mm=0.5)
        last = y0
        for b in bars:
            _, row = placed[b.key]
            y = y0 + sign * row * ROW_mm
            last = max(last, y) if sign > 0 else min(last, y)
            a, z = b.run.x_start_mm, b.run.x_end_mm
            items.append(Dimension(f"dim:{b.key}", (a * k, y), (z * k, y), 0.0, f"{z - a:.0f}"))
        return last + sign * ROW_mm if bars else y0

    def _section(self, location: str, x_mm: float, letter: str) -> View:
        here = [
            e
            for b, e in self.beams
            if isinstance(e, Beam)
            and min(b.start_x_mm, b.end_x_mm) - 1 <= x_mm <= max(b.start_x_mm, b.end_x_mm) + 1
        ]
        beam = min(here, key=lambda e: e.b_mm * e.h_mm)
        b, h = beam.b_mm, beam.h_mm
        default = LARGE_SECTION_SCALE if max(b, h) > LARGE_SECTION_mm else SECTION_SCALE
        scale = self.scales.get(f"section:{location}", default)
        k = 1 / scale
        c = self.cover + self.link / 2
        items: list[Item] = [
            Polyline("outline", "concrete", _box(b / 2 * k, 0.0, -h * k), closed=True),
            Polyline("link", "link", _box((b / 2 - c) * k, -c * k, -(h - c) * k), closed=True),
        ]
        label_y = 0.0
        for top in (True, False):
            chosen = self._at_section(location, x_mm, top)
            if not chosen:
                continue
            arrangement = self._arrangement(chosen, top)
            in_layer1 = arrangement.bars if arrangement else sum(r.run.count for r in chosen)
            bars = sorted(
                ((r.run.shape.bar_mm, r) for r in chosen for _ in range(r.run.count)),
                key=lambda br: -br[0],
            )
            layers = [bars[:in_layer1], bars[in_layer1:]]
            first: dict[str, Point] = {}
            y_face = 0.0 if top else -h
            inside = (b - 2 * (self.cover + self.link)) / 2
            y_prev, phi_prev = 0.0, 0.0
            for n_layer, layer in enumerate(layers):
                if not layer:
                    continue
                big = layer[0][0]
                if n_layer == 0:
                    depth = self.cover + self.link + big / 2
                else:
                    depth = y_prev + phi_prev / 2 + self.gap + big / 2
                y_prev, phi_prev = depth, big
                y = (y_face - depth if top else y_face + depth) * k
                # the two largest bars at the corners, the rest between them
                n = len(layer)
                pitch = (2 * inside - big) / (n - 1) if n > 1 else 0.0
                xs = [-inside + big / 2 + i * pitch for i in range(n)] if n > 1 else [0.0]
                positions = [xs[0], xs[-1], *xs[1:-1]] if len(xs) > 1 else xs
                counts: dict[str, int] = {}
                for (phi, r), x in zip(layer, positions, strict=True):
                    counts[r.key] = counts.get(r.key, 0) + 1
                    centre = (x * k, y)
                    first.setdefault(r.key, centre)
                    items.append(Circle(f"bar:{r.key}:{counts[r.key]}", "bar", centre, phi / 2 * k))
            for r in chosen:
                text = Text(f"label:{r.key}", r.label, ((b / 2 * k) + 8.0, label_y - 2.0))
                items.append(text)
                items.append(
                    Leader(f"leader:{r.key}", ((text.at[0] - 1.0, text.at[1] + 1.0), first[r.key]))
                )
                label_y -= ROW_mm
        items.append(
            Dimension("dim:b", (-b / 2 * k, -h * k - 6.0), (b / 2 * k, -h * k - 6.0), 0.0, f"{b:g}")
        )
        items.append(
            Dimension("dim:h", (-b / 2 * k - 6.0, -h * k), (-b / 2 * k - 6.0, 0.0), 0.0, f"{h:g}")
        )
        view = f"section:{location}"  # ids unique in the drawing: the view's id first
        named = tuple(replace(i, id=f"{view}:{i.id}") for i in items)
        return View(view, f"{letter}–{letter}", scale, named)

    def _arrangement(self, chosen: list[_Run], top: bool) -> BarArrangement | None:
        """The designed arrangement the bars at a section come from (its first layer's count):
        support bars for top bars, span bars for bottom bars; None for hangers and through bars."""
        location = chosen[0].run.location
        if len({r.run.location for r in chosen}) > 1:
            return None  # bars lapping side by side: all in the first layer
        if location.startswith("support") != top or location not in self.labels:
            return None
        return parse_bars(self.labels[location], BAR_LETTERS)

    def _at_section(self, location: str, x_mm: float, top: bool) -> list[_Run]:
        roles = TOP_ROLES if top else ("bottom",)
        covering = [
            b for b in self.bars
            if b.run.role in roles and b.run.x_start_mm - _EPS <= x_mm <= b.run.x_end_mm + _EPS
        ]  # fmt: skip
        if not covering:
            return []
        if not top and location.startswith("support"):
            return covering  # inside the lap: both spans' bars are at the cut (founder)
        if any(b.run.location == location for b in covering):
            return [b for b in covering if b.run.location == location]
        best = max(
            {b.run.location for b in covering},
            key=lambda loc: sum(
                b.run.count * b.run.shape.bar_mm**2 for b in covering if b.run.location == loc
            ),
        )
        return [b for b in covering if b.run.location == best]
