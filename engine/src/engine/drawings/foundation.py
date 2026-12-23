"""Footing drawings (spec 26 step 1, units 6.3b-3 and 6.3b-4): pads, strips, combined and
strap footings.

One drawing per group of identical footings (same size, mats and starters: the same marks),
titled "F1, F3, F7, F9". Everything lies in the footing's frame: a pad's column axes, a
wall segment, or (combined and strap) x from the first column along the footing. A footing
is a set of blocks (the pad, strip or combined footing; a strap's boundary pad, beam and
interior pad) standing on one underside, and its supports (columns, a wall). Views:
- a plan (1:25, 1:50 above 4 m; strips 1:50 per distinct wall segment): outlines, supports,
  one typical bar of each run, its range across each band with end ticks, labels
  "13Y16-F02-200 B1" (B1 the outer, lowest layer; T top, L links) and the sizes;
- sections (1:25, 1:50 above 4 m): pads along each bar direction; strips across the wall;
  combined and strap footings along the footing and across it at each column: the bars of
  the cut's direction with their legs, the other way as dots at their positions (strap
  links as their legs), the starters with their foot on the mat, legs, the starter foot's
  height above the underside, the depths and the levels.
Bars and marks come from the footing bar runs, the column bar runs and the building's bar
marks (`detailing.bbs`), as the bar bending schedule. Ids are semantic: "{segment}:{role}:
{axis}:{n}".
"""

import copy
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from engine.calc_trace.display import level_text_m
from engine.codes.base import DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.errors import DesignInputError
from engine.design.two_column_footings import column_extent
from engine.detailing.bbs import BarMarks, bar_marks, natural
from engine.detailing.column_runs import ColumnBarRun, ColumnRunCache
from engine.detailing.footing_runs import FootingBarRun, FootingRuns, bars_way, footing_runs
from engine.drawings.placement import Board, mark_only, place_label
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
    View,
    text_width_mm,
)
from engine.model.elements import Column, Foundation, Wall
from engine.model.project import Project

SCALES = ((4000.0, 25), (math.inf, 50))  # largest extent up to → 1:n (plans and sections)
STRIP_PLAN_SCALE = 50
STUB_mm = 600.0  # column / wall drawn this far above the footing (model mm)
TICK_mm = 1.0  # range line end ticks (paper)
_RADII_mm = tuple(3.0 + 1.5 * n for n in range(15))  # label tries around a target (paper)
_FAR_RADII_mm = tuple(3.0 + 1.5 * n for n in range(80))  # past the leader cap (a warning)
_TURNS = 32
_EPS = 1e-6

Target = tuple[str, str, tuple[Point, ...]]


def foundation_drawings(project: Project, code: DesignCode) -> tuple[Drawing, ...]:
    """Every designed footing with bar runs, grouped."""
    cache = ColumnRunCache(project, code)
    builders = foundation_builders(project, code, bar_marks(project, code, cache), cache)
    return tuple(b.drawing() for b in builders if not isinstance(b, Refused))


def foundation_builders(
    project: Project, code: DesignCode, marks: BarMarks, cache: ColumnRunCache
) -> list[DrawingBuilder]:
    """Identical footings grouped; a footing it cannot draw (no design, or a column on it
    without one) is listed on its own with the reason."""
    kinds = {f.id: f for f in project.elements if isinstance(f, Foundation)}
    runs = {r.foundation_id: r for r in footing_runs(project, code)}
    groups: dict[object, _Footing | Refused] = {}
    for f in sorted(kinds.values(), key=lambda e: natural(e.id)):
        try:
            found = runs.get(f.id)
            if found is None:
                raise DesignInputError(f"{f.id} has no stored design: run Design first")
            footing = _Footing(project, code, marks, f, found, cache)
        except DesignInputError as error:
            groups[f.id] = Refused(
                DrawingHead(
                    f"foundation:{f.id}", "foundation", f.id, (f.id,), False, marks.provisional,
                    str(error),
                )
            )  # fmt: skip
            continue
        group = groups.setdefault(footing.signature(), footing)
        assert isinstance(group, _Footing)
        group.ids.append(f.id)
    return list(groups.values())


@dataclass(frozen=True)
class _Bar:
    key: str  # "{segment}:{role}:{axis}:{n}"
    run: FootingBarRun
    mark: str

    @property
    def label(self) -> str:
        r = self.run
        text = f"{r.count}{r.letter}{r.shape.bar_mm:g}-{self.mark}"
        text += f"-{r.spacing_mm:g}" if r.spacing_mm else ""
        return text if r.layer in ("L", "S") else f"{text} {r.layer}"

    @property
    def direction(self) -> str:
        return bars_way(self.run.role, self.run.axis)


@dataclass(frozen=True)
class _Block:
    """A piece of concrete on the footing's underside: x0..x1, y0..y1 in plan, h deep."""

    key: str  # "" the footing; a strap's "boundary", "beam", "interior"
    x: tuple[float, float]
    y: tuple[float, float]
    h: float

    def span(self, way: str) -> tuple[float, float]:
        return self.x if way == "x" else self.y


@dataclass(frozen=True)
class _Support:
    name: str
    centre: Point
    size: tuple[float, float]  # along x, along y
    starters: tuple[tuple[ColumnBarRun, str], ...] = ()


class _Footing:
    def __init__(
        self,
        project: Project,
        code: DesignCode,
        marks: BarMarks,
        f: Foundation,
        found: FootingRuns,
        cache: ColumnRunCache,
    ) -> None:
        self.project, self.code, self.f, self.found, self.marks = project, code, f, found, marks
        self.cache = cache
        self.ids: list[str] = []  # every footing of the group (this one first)
        self.key: dict[str, str] = {}  # mark-only label -> full label (the bar key)
        self.layout_warnings: list[str] = []  # labels past the leader cap or clashing
        design = next(r.data.get("design") for r in project.results if r.element_id == f.id)
        assert isinstance(design, dict)
        self.design = design
        self.size = {k: _num(design, k) for k in ("length_mm", "width_mm", "thickness_mm")}
        self.cover = project.settings.covers.foundation_mm
        counted: dict[str, int] = {}
        self.bars: list[_Bar] = []
        for run in found.runs:
            if not run.layer or run.along_mm is None or not run.bands_mm:
                raise DesignInputError(f"{f.id} {run.role} {run.axis}: bar run has no position")
            base = f"{run.segment}:{run.role}:{run.axis}"
            counted[base] = counted.get(base, 0) + 1
            mark = marks.of("foundation", run.letter, run.shape)
            self.bars.append(_Bar(f"{base}:{counted[base]}", run, mark))
        soil = next(s for s in project.soils if s.id == f.soil_ref)
        if soil.founding_depth_mm is None:
            raise DesignInputError(f"{f.id}: {soil.id} has no founding depth")
        self.underside = project.settings.base_level_mm - soil.founding_depth_mm
        self.blocks, self.supports = self._layout()
        self.cut: list[_Block] = []  # the blocks of the section being drawn
        self.turned_in = False  # a starter foot turned inwards (flush with the footing's end)
        self.scales: Mapping[str, int] = NO_SCALES  # chosen view scales (6.5a)

    def _layout(self) -> tuple[list[_Block], list[_Support]]:
        length, width, h = self.size["length_mm"], self.size["width_mm"], self.size["thickness_mm"]
        kind = self.f.foundation_type
        if kind == "strip":
            return [_Block("", (-length / 2, length / 2), (-width / 2, width / 2), h)], []
        columns = [self._column(n) for n in range(len(self.f.supports))]
        if kind == "pad":
            c = columns[0]
            return [_Block("", (-length / 2, length / 2), (-width / 2, width / 2), h)], [
                self._support(c, (0.0, 0.0), (c.b_mm, c.h_mm))
            ]
        u = self.design["u"]
        assert isinstance(u, list)
        axis = (float(u[0]), float(u[1]))  # type: ignore[arg-type]
        spacing = _num(self.design, "spacing_mm") if kind == "strap" else self._spacing()
        supports = [
            self._support(c, (n * spacing, 0.0), column_extent(c, axis))
            for n, c in enumerate(columns)
        ]
        if kind == "combined":
            left = _num(self.design, "start_mm")
            return [_Block("", (left, left + length), (-width / 2, width / 2), h)], supports
        pads, beam = self.design["pads"], self.design["beam_mm"]
        assert isinstance(pads, list) and isinstance(beam, list)
        (l1, b1, h1), (l2, b2, h2) = ([float(v) for v in p] for p in pads)  # type: ignore[union-attr, arg-type]
        x1, far = _num(self.design, "x1_mm"), spacing + supports[1].size[0] / 2
        b, hb = float(beam[0]), float(beam[1])  # type: ignore[arg-type]
        return [
            _Block("boundary", (-x1, l1 - x1), (-b1 / 2, b1 / 2), h1),
            _Block("beam", (-x1, far), (-b / 2, b / 2), hb),
            _Block("interior", (spacing - l2 / 2, spacing + l2 / 2), (-b2 / 2, b2 / 2), h2),
        ], supports

    def _column(self, n: int) -> Column:
        sid = self.f.supports[n]
        return next(e for e in self.project.elements if isinstance(e, Column) and e.id == sid)

    def _spacing(self) -> float:
        nodes = {n.id: n for n in self.project.nodes}
        a, b = (nodes[self._column(n).node] for n in (0, 1))
        return math.hypot(b.x_mm - a.x_mm, b.y_mm - a.y_mm)

    def _support(self, column: Column, centre: Point, size: tuple[float, float]) -> _Support:
        starters = tuple(
            (r, self.marks.of("column", r.letter, r.shape))
            for r in self.cache.runs(column).runs
            if r.role == "starter"
        )
        return _Support(column.id, centre, size, starters)

    def signature(self) -> tuple[object, ...]:
        supports = tuple(
            (
                s.centre,
                s.size,
                tuple(
                    (
                        r.count,
                        r.shape.code,
                        tuple(r.shape.dims.items()),
                        round(r.z_start_mm - self.underside, 1),
                    )
                    for r, _ in s.starters
                ),
            )
            for s in self.supports
        )
        walls = self._wall_sizes() if self.f.foundation_type == "strip" else ()
        return (
            self.f.foundation_type,
            tuple(self.blocks),
            supports,
            walls,
            tuple(_run_key(b.run) for b in self.bars),
        )

    def _wall_sizes(self) -> tuple[object, ...]:
        walls = [
            w for w in self.project.elements if isinstance(w, Wall) and w.id in self.f.supports
        ]
        return tuple((w.thickness_mm, *self._segments(w)) for w in walls)

    def _segments(self, wall: Wall) -> list[float]:
        nodes = {n.id: n for n in self.project.nodes}
        pairs = zip(wall.polyline, wall.polyline[1:], strict=False)
        return [
            math.dist((nodes[a].x_mm, nodes[a].y_mm), (nodes[b].x_mm, nodes[b].y_mm))
            for a, b in pairs
        ]

    def head(self) -> DrawingHead:
        ids = self.ids
        stale = any(r.status == "out_of_date" for r in self.project.results if r.element_id in ids)
        return DrawingHead(
            f"foundation:{ids[0]}", "foundation", ", ".join(ids), tuple(ids), stale,
            self.marks.provisional,
        )  # fmt: skip

    def drawing(self, scales: Mapping[str, int] = NO_SCALES) -> Drawing:
        fresh = copy.copy(self)  # each layout starts afresh (6.5a: one per set of scales)
        fresh.scales, fresh.key, fresh.layout_warnings = scales, {}, []
        fresh.cut, fresh.turned_in = [], False
        return fresh._draw()

    def _draw(self) -> Drawing:
        kind = self.f.foundation_type
        views: list[View] = []
        if kind == "strip":
            views = self._strip_views()
        else:
            views.append(self._plan("plan", "Plan", 0, self.blocks, self.supports))
            if kind == "pad":
                views += [
                    self._section("section:x", "A–A (along x)", "x", 0.0),
                    self._section("section:y", "B–B (along y)", "y", 0.0),
                ]
            else:
                views.append(self._section("section:x", "A–A (along the footing)", "x", 0.0))
                for letter, s in zip("BC", self.supports, strict=False):
                    cut = f"{letter}–{letter} (across at {s.name})"
                    views.append(self._section(f"section:y:{s.name}", cut, "y", s.centre[0]))
        m = code_inputs(self.project, self.code).section_materials()
        notes: tuple[str, ...] = (
            "All dimensions in mm.",
            "DO NOT SCALE – use figured dimensions.",
            f"Nominal cover to the bottom mat: {self.cover:g} mm.",
            "Bottom mats: B1 outer (lowest) layer, B2 inner layer; T top bars; L links.",
            f"Concrete {m.grade_label(m.grade_MPa)}; "
            f"design to {self.project.settings.code_label()}.",
        )
        if any(b.run.layer.startswith("T") for b in self.bars):
            notes += ("In plan, top bars dashed.",)
        if self.turned_in:  # founder: a shape code carries no orientation
            notes += ("Starter feet at boundary columns turned inwards.",)
        warnings = tuple(dict.fromkeys((*self.found.warnings, *self.layout_warnings)))
        return Drawing.of(self.head(), tuple(views), notes, warnings, tuple(self.key.items()))

    def _strip_views(self) -> list[View]:
        wall = next(
            w for w in self.project.elements if isinstance(w, Wall) and w.id in self.f.supports
        )
        width, views = self.size["width_mm"], list[View]()
        seen: dict[object, int] = {}  # a segment's bars → its plan (one per distinct)
        for n, length in enumerate(self._segments(wall)):
            mine = [replace(b.run, segment=0) for b in self.bars if b.run.segment == n]
            key = (length, tuple(_run_key(r) for r in mine))
            if key in seen:
                first = views[seen[key]]
                typical = f"{first.title.split(' (')[0]} (typ. to segment {n + 1})"
                views[seen[key]] = replace(first, title=typical)
                continue
            seen[key] = len(views)
            block = _Block(
                "", (-(length + width) / 2, (length + width) / 2), (-width / 2, width / 2), 0.0
            )
            support = _Support(wall.id, (0.0, 0.0), (length, wall.thickness_mm))
            title = f"Plan, {wall.id} segment {n + 1}"
            views.append(
                self._plan(f"plan:{n + 1}", title, n, [block], [support], STRIP_PLAN_SCALE)
            )
        self.supports = [_Support(wall.id, (0.0, 0.0), (0.0, wall.thickness_mm))]
        views.append(self._section("section:y", f"A–A (across {wall.id})", "y", 0.0))
        return views

    # --- plan -------------------------------------------------------------------------------

    def _plan(
        self,
        view: str,
        title: str,
        segment: int,
        blocks: list[_Block],
        supports: list[_Support],
        scale: int | None = None,
    ) -> View:
        xs = [v for b in blocks for v in b.x]
        ys = [v for b in blocks for v in b.y]
        extent = max(max(xs) - min(xs), max(ys) - min(ys))
        scale = self.scales.get(view, scale or next(n for limit, n in SCALES if extent <= limit))
        k, one = 1 / scale, len(blocks) == 1
        items: list[Item] = []
        for b in blocks:
            name = "outline" if one else f"outline:{b.key}"
            corners = ((b.x[0], b.y[0]), (b.x[1], b.y[0]), (b.x[1], b.y[1]), (b.x[0], b.y[1]))
            items.append(Polyline(name, "concrete", _paper(corners, k), closed=True))
        for s in supports:
            (cx, cy), (sx, sy) = s.centre, s.size
            name = "support" if len(supports) == 1 else f"support:{s.name}"
            corners = (
                (cx - sx / 2, cy - sy / 2),
                (cx + sx / 2, cy - sy / 2),
                (cx + sx / 2, cy + sy / 2),
                (cx - sx / 2, cy + sy / 2),
            )
            items.append(Polyline(name, "outline", _paper(corners, k), closed=True))
        targets: list[Target] = []
        for bar in (b for b in self.bars if b.run.segment == segment):
            # ranges near the bars' start, labels aimed near their end
            a0, a1 = bar.run.along_mm or (0.0, 0.0)
            b0, b1 = bar.run.bands_mm[0]
            top = bar.run.layer.startswith("T")  # top bars dashed, offset (as slabs)
            across = b0 + (0.6 if top else 0.3) * (b1 - b0)
            at = a0 + (0.15 if bar.run.role == "distribution" else 0.25) * (a1 - a0)
            start, end = _xy(bar, a0, across, k), _xy(bar, a1, across, k)
            items.append(Polyline(f"bar:{bar.key}", "bar", (start, end), dashed=top))
            tick = _xy(bar, TICK_mm, 0.0, 1.0)
            for n, (lo, hi) in enumerate(bar.run.bands_mm):
                if hi - lo < _EPS:
                    continue  # one bar: no range
                p, q = _xy(bar, at, lo, k), _xy(bar, at, hi, k)
                items.append(Polyline(f"range:{bar.key}:{n + 1}", "dimension", (p, q)))
                for name, (x, y) in (("lo", p), ("hi", q)):
                    ends = ((x - tick[0], y - tick[1]), (x + tick[0], y + tick[1]))
                    items.append(Polyline(f"tick:{bar.key}:{n + 1}:{name}", "dimension", ends))
            aims = tuple(_xy(bar, a1 - f * (a1 - a0), across, k) for f in (0.06, 0.15, 0.3, 0.45))
            targets.append((bar.key, bar.label, aims))
        x0, y0 = min(xs) * k, min(ys) * k
        for i, b in enumerate(blocks):
            suffix, row = ("", 6.0) if one else (f":{b.key}", 8.0 + 6.0 * i)
            items += [
                Dimension(
                    f"dim:length{suffix}",
                    (b.x[0] * k, y0 - row),
                    (b.x[1] * k, y0 - row),
                    0.0,
                    f"{b.x[1] - b.x[0]:g}",
                ),
                Dimension(
                    f"dim:width{suffix}",
                    (x0 - row, b.y[1] * k),
                    (x0 - row, b.y[0] * k),
                    0.0,
                    f"{b.y[1] - b.y[0]:g}",
                ),
            ]
        items += _labels(items, targets, self.key, self.layout_warnings)
        return View(view, title, scale, tuple(replace(i, id=f"{view}:{i.id}") for i in items))

    # --- sections ---------------------------------------------------------------------------

    def _section(self, view: str, title: str, way: str, at: float) -> View:
        """The cut in direction `way` ("x" or "y") through `at` on the other axis."""
        other = "y" if way == "x" else "x"
        cut = [b for b in self.blocks if b.span(other)[0] - _EPS <= at <= b.span(other)[1] + _EPS]
        keys = {b.key for b in cut}
        lo_end, hi_end = min(b.span(way)[0] for b in cut), max(b.span(way)[1] for b in cut)
        default = next(n for limit, n in SCALES if hi_end - lo_end <= limit)
        scale = self.scales.get(view, default)
        k, one = 1 / scale, len(self.blocks) == 1
        items: list[Item] = []
        self.cut = cut
        for b in cut:
            items += self._outline(b, cut, way, "outline" if one else f"outline:{b.key}", k)
        bars = [b for b in self.bars if b.run.segment == 0 and b.run.block in keys]
        heights = {b.key: b.h for b in cut}
        targets: list[Target] = []
        lines: dict[tuple[str, str], tuple[Point, ...]] = {}  # (block, layer) → points on it
        inside: dict[str, tuple[float, float]] = {}  # dots stay inside bent bars' legs
        for bar in (b for b in bars if b.direction == way and b.run.role != "side"):
            r = bar.run
            if not any(
                lo - r.spacing_mm - _EPS <= at <= hi + r.spacing_mm + _EPS for lo, hi in r.bands_mm
            ):
                continue
            z = self._z(bar, bars, heights[r.block])
            if (r.block, r.layer) in lines:  # one line per layer: the bars overlap in the cut
                targets.append((bar.key, bar.label, lines[r.block, r.layer][::-1]))
                continue
            (a0, a1), legs = r.along_mm or (0.0, 0.0), _legs(r)
            up = -1.0 if r.layer.startswith("T") else 1.0  # top bars' legs point down
            points = [(a0, z + up * legs[0]), (a0, z), (a1, z), (a1, z + up * legs[1])]
            items.append(Polyline(f"bar:{bar.key}", "bar", _paper(points, k)))
            for end, leg in (("start", legs[0]), ("end", legs[1])):
                if not leg:
                    continue
                # the far leg beyond the whole cut, drawn downwards: its figure on the right
                n_legs = sum(1 for i in items if i.id.startswith("dim:leg:"))
                n_start = sum(1 for i in items if i.id.endswith(":start"))
                if end == "end":
                    x = hi_end * k + 3.0 + 4.0 * n_legs
                    first, second = sorted(
                        ((x, z * k), (x, (z + up * leg) * k)), key=lambda p: -p[1]
                    )
                else:  # outside the start, drawn upwards: its figure on the left
                    x = lo_end * k - 2.5 - 4.0 * n_start
                    first, second = sorted(
                        ((x, z * k), (x, (z + up * leg) * k)), key=lambda p: p[1]
                    )
                key = f"dim:leg:{bar.key}" + (":start" if end == "start" else "")
                items.append(Dimension(key, first, second, 0.0, f"{leg:.0f}"))
            if any(legs):
                lo_in, hi_in = inside.get(r.block, (-math.inf, math.inf))
                inside[r.block] = (max(lo_in, a0 + r.shape.bar_mm), min(hi_in, a1 - r.shape.bar_mm))
            lines[r.block, r.layer] = tuple(
                ((a0 + f * (a1 - a0)) * k, z * k) for f in (0.1, 0.2, 0.3, 0.4, 0.6, 0.7, 0.8, 0.9)
            )
            targets.append((bar.key, bar.label, lines[r.block, r.layer]))
        for bar in (b for b in bars if b.direction != way and b.run.role != "side"):
            items += self._dots(bar, bars, heights, at, inside, targets, k)
        shift = 4.0 * sum(1 for i in items if i.id.endswith(":start"))  # left of start legs
        items += self._starters(way, at, cut, targets, k, shift)
        h_top = max(b.h for b in cut)
        dims: list[Item] = [
            Dimension(
                "dim:span", (lo_end * k, -16.0), (hi_end * k, -16.0), 0.0, f"{hi_end - lo_end:g}"
            )
        ]
        for i, b in enumerate(sorted(cut, key=lambda block: -block.h)):
            x = lo_end * k - 10.0 - shift - 5.0 * i
            dims.append(
                Dimension(
                    "dim:h" if one else f"dim:h:{b.key}", (x, b.h * k), (x, 0.0), 0.0, f"{b.h:g}"
                )
            )
        left = lo_end * k - 13.0 - shift - 5.0 * (len(cut) - 1)
        dims += [
            Text(
                "level:top",
                level_text_m((self.underside + h_top) / 1000),
                (left, h_top * k),
                anchor="end",
            ),
            Text(
                "level:underside",
                level_text_m(self.underside / 1000),
                (left, -LABEL_HEIGHT_mm),
                anchor="end",
            ),
        ]
        items += dims
        items += _labels(items, targets, self.key, self.layout_warnings)
        return View(view, title, scale, tuple(replace(i, id=f"{view}:{i.id}") for i in items))

    def _outline(
        self, block: _Block, cut: list[_Block], way: str, name: str, k: float
    ) -> list[Item]:
        """A block's outline; a strap beam's only where it stands clear of the pads (one
        piece of concrete with them)."""
        a0, a1 = block.span(way)
        others = [o for o in cut if o is not block]
        if block.key != "beam" or not others:
            corners = ((a0, 0.0), (a1, 0.0), (a1, block.h), (a0, block.h))
            return [Polyline(name, "concrete", _paper(corners, k), closed=True)]

        def under(x: float) -> float:
            spans = (o for o in others if o.span(way)[0] - _EPS <= x <= o.span(way)[1] + _EPS)
            return max((o.h for o in spans), default=0.0)

        out: list[Item] = [
            Polyline(f"{name}:top", "concrete", _paper(((a0, block.h), (a1, block.h)), k))
        ]
        for end, x in (("start", a0), ("end", a1)):
            if under(x) < block.h - _EPS:
                points = ((x, under(x)), (x, block.h))
                out.append(Polyline(f"{name}:{end}", "concrete", _paper(points, k)))
        at, n = a0, 0
        for lo, hi in sorted(o.span(way) for o in others):  # the soffit between the pads
            if lo > at + _EPS:
                n += 1
                soffit = ((at, 0.0), (min(lo, a1), 0.0))
                out.append(Polyline(f"{name}:soffit:{n}", "concrete", _paper(soffit, k)))
            at = max(at, hi)
        return out

    def _z(self, bar: _Bar, bars: list[_Bar], h_mm: float) -> float:
        """Height of a bar's centre above the underside, by its layer."""
        r, c = bar.run, self.cover
        phi = r.shape.bar_mm
        link = self._beam_link() if r.block == "beam" else 0.0
        if r.layer.startswith("T"):
            above = 0.0
            if r.layer != "T1":
                t1 = [
                    b.run.shape.bar_mm
                    for b in bars
                    if b.run.block == r.block and b.run.layer == "T1"
                ]
                above = max(t1, default=0.0) + self.project.settings.beam_detailing.layer_gap_mm
            return h_mm - c - link - above - phi / 2
        below = 0.0
        if r.layer not in ("B1", "L"):
            b1 = [
                b.run.shape.bar_mm for b in bars if b.run.block == r.block and b.run.layer == "B1"
            ]
            below = max(b1, default=0.0)
            if r.block == "beam":
                below += self.project.settings.beam_detailing.layer_gap_mm
        return c + link + below + phi / 2

    def _beam_link(self) -> float:
        bars = self.design.get("strap_bars")
        link = bars.get("link_mm") if isinstance(bars, dict) else None
        return float(link) if isinstance(link, int | float) else 0.0

    def _dots(
        self,
        bar: _Bar,
        bars: list[_Bar],
        heights: dict[str, float],
        at: float,
        inside: dict[str, tuple[float, float]],
        targets: list[Target],
        k: float,
    ) -> list[Item]:
        """Bars across the cut: dots at their positions (inside the legs of bent bars); links
        as their legs, from the bottom bars to the top bars."""
        r = bar.run
        a0, a1 = r.along_mm or (0.0, 0.0)
        if not a0 - _EPS <= at <= a1 + _EPS:
            return []
        h = heights[r.block]
        counts = r.band_counts or (r.count // len(r.bands_mm),) * len(r.bands_mm)
        lo_in, hi_in = inside.get(r.block, (-math.inf, math.inf))
        out: list[Item] = []
        points: list[Point] = []
        for n, ((lo, hi), count) in enumerate(zip(r.bands_mm, counts, strict=True)):
            step = (hi - lo) / (count - 1) if count > 1 else 0.0
            for i in range(count):
                x = lo + i * step
                if r.role == "link":
                    low = [
                        self._z(b, bars, h)
                        for b in bars
                        if b.run.block == r.block and b.run.layer.startswith("B")
                    ]
                    top = [
                        self._z(b, bars, h)
                        for b in bars
                        if b.run.block == r.block and b.run.layer.startswith("T")
                    ]
                    z0, z1 = min(low, default=self.cover), max(top, default=h - self.cover)
                    for pad in (o for o in self.cut if o.key != r.block):  # over a pad's mat
                        if pad.x[0] - _EPS <= x <= pad.x[1] + _EPS:
                            mat = [
                                self._z(b, bars, pad.h) + b.run.shape.bar_mm / 2
                                for b in bars
                                if b.run.block == pad.key and b.run.layer.startswith("B")
                            ]
                            z0 = max(z0, max(mat, default=0.0) + 2.0)
                    out.append(
                        Polyline(
                            f"leg:{bar.key}:{n + 1}:{i + 1}",
                            "link",
                            ((x * k, z0 * k), (x * k, z1 * k)),
                        )
                    )
                    points.append((x * k, (z0 + 0.5 * (z1 - z0)) * k))
                    continue
                reach_lo, reach_hi = lo_in + r.shape.bar_mm / 2, hi_in - r.shape.bar_mm / 2
                centre = (max(reach_lo, min(reach_hi, x)) * k, self._z(bar, bars, h) * k)
                out.append(
                    Circle(f"dot:{bar.key}:{n + 1}:{i + 1}", "bar", centre, r.shape.bar_mm / 2 * k)
                )
                lift = r.shape.bar_mm / 2 * k + 0.05  # its edge: a leader stops there
                points.append((centre[0], centre[1] + lift))
        targets.append((bar.key, bar.label, tuple(points)))
        return out

    def _starters(
        self,
        way: str,
        at: float,
        cut: list[_Block],
        targets: list[Target],
        k: float,
        shift: float = 0.0,
    ) -> list[Item]:
        """The cut supports: a stub above their block; their starters at the faces, the
        foot outwards on the mat; the first foot's height above the underside dimensioned."""
        s = self.project.settings
        axis = 0 if way == "x" else 1
        out: list[Item] = []
        foot_dim = False
        for sup in self.supports:
            c_other, size_other = sup.centre[1 - axis], sup.size[1 - axis]
            if not c_other - size_other / 2 - _EPS <= at <= c_other + size_other / 2 + _EPS:
                continue
            c, half = sup.centre[axis], sup.size[axis] / 2
            under = [b for b in cut if b.span(way)[0] - _EPS <= c <= b.span(way)[1] + _EPS]
            base = max((b.h for b in under), default=0.0)
            top = base + STUB_mm
            name = "support" if len(self.supports) == 1 else f"support:{sup.name}"
            stub = ((c - half, base), (c - half, top), (c + half, top), (c + half, base))
            out.append(Polyline(name, "outline", _paper(stub, k)))
            for n, (run, mark) in enumerate(sup.starters):
                phi, foot = run.shape.bar_mm, run.shape.dims.get("B", 0.0)
                x = half - s.covers.column_mm - s.column_detailing.link_mm - phi / 2
                z = run.z_start_mm - self.underside  # the foot's underside, on the mat
                zc = z + phi / 2  # drawn on its centreline
                key = (
                    f"starter:{n + 1}" if len(self.supports) == 1 else f"starter:{sup.name}:{n + 1}"
                )
                room = (min(b.span(way)[0] for b in under), max(b.span(way)[1] for b in under))
                for side, sign in (("left", -1), ("right", 1)):
                    end = c + sign * (x + foot)
                    if not room[0] + self.cover <= end <= room[1] - self.cover:
                        end = c + sign * (x - foot)  # no room outwards: the foot turns in
                        self.turned_in = True
                    points = ((end, zc), (c + sign * x, zc), (c + sign * x, top))
                    out.append(Polyline(f"{key}:{side}", "bar", _paper(points, k)))
                up = tuple(
                    ((c + x) * k, (z + f * (base + STUB_mm / 2 - z)) * k)
                    for f in (0.5, 0.7, 0.9, 0.3)
                )
                targets.append((key, f"{run.count}{run.letter}{phi:g}-{mark}", up))
                if not foot_dim:
                    foot_dim = True
                    at_x = min(b.span(way)[0] for b in cut) * k - 5.0 - shift
                    out.append(
                        Dimension("dim:starter_foot", (at_x, z * k), (at_x, 0.0), 0.0, f"{z:.0f}")
                    )
        return out


def _num(design: object, key: str) -> float:
    value = design.get(key) if isinstance(design, dict) else None
    if not isinstance(value, int | float):
        raise DesignInputError(f"stored footing design has no {key}")
    return float(value)


def _run_key(r: FootingBarRun) -> tuple[object, ...]:
    dims = tuple((k, round(v, 1)) for k, v in r.shape.dims.items())
    return (
        r.role,
        r.axis,
        r.count,
        r.letter,
        r.shape.code,
        r.shape.bar_mm,
        dims,
        r.layer,
        r.spacing_mm,
        r.along_mm,
        r.bands_mm,
        r.segment,
        r.block,
        r.band_counts,
    )


def _legs(run: FootingBarRun) -> tuple[float, float]:
    if run.legs_mm is not None:
        return run.legs_mm
    d = run.shape.dims
    if run.shape.code == "21":
        return d["A"], d["C"]
    if run.shape.code == "11":
        return 0.0, d["B"]
    return 0.0, 0.0


def _xy(bar: _Bar, along: float, across: float, k: float) -> Point:
    """A point `along` the bar and `across` its bands in the drawing frame (paper)."""
    return (along * k, across * k) if bar.direction == "x" else (across * k, along * k)


def _paper(points: Sequence[Point], k: float) -> tuple[Point, ...]:
    return tuple((x * k, y * k) for x, y in points)


def _labels(
    items: list[Item], targets: list[Target], bar_key: dict[str, str], warnings: list[str]
) -> list[Item]:
    """Each label at the first place around any of its targets (points on the bars it names)
    clear of every line and text, with a leader crossing no text; nearest first, outwards
    first. Never refuses the drawing: `place_label`'s chain (mark only, longer leader, clash)."""
    board = Board()
    for item in items:
        board.add(item)
    out: list[Item] = []
    for key, label, points in targets:

        def attempt(
            shown: str, cap: float | None, key: str = key, points: Sequence[Point] = points
        ) -> bool:
            width = text_width_mm(shown, LABEL_HEIGHT_mm)
            radii = _RADII_mm if cap is not None else _FAR_RADII_mm
            for r, target, turn in ((r, p, t) for r in radii for p in points for t in _outwards(p)):
                c, s = math.cos(2 * math.pi * turn / _TURNS), math.sin(2 * math.pi * turn / _TURNS)
                cx, cy = target[0] + r * c, target[1] + r * s
                x0 = cx if c >= -_EPS else cx - width
                box = (x0, cy - LABEL_HEIGHT_mm / 2, x0 + width, cy + LABEL_HEIGHT_mm / 2)
                foot = (x0 if c >= -_EPS else x0 + width, cy)
                if cap is not None and math.dist(foot, target) > cap:
                    continue
                if board.clear(box, (foot, target)):
                    _put(board, out, Text(f"label:{key}", shown, (x0, box[1])), (foot, target))
                    return True
            return False

        def force(shown: str, key: str = key, points: Sequence[Point] = points) -> None:
            x, y = points[0]
            text = Text(f"label:{key}", shown, (x, y - LABEL_HEIGHT_mm / 2), clash=True)
            _put(board, out, text, None)

        place_label(label, mark_only(label), attempt, force, bar_key, warnings)
    return out


def _put(board: Board, out: list[Item], text: Text, leader: tuple[Point, Point] | None) -> None:
    out.append(text)
    board.add(text)
    if leader is not None:
        drawn = Leader(text.id.replace("label:", "leader:", 1), leader)
        out.append(drawn)
        board.add(drawn)


def _outwards(target: Point) -> list[int]:
    out = 0 if target[0] >= 0 else _TURNS // 2
    return sorted(range(_TURNS), key=lambda t: min((t - out) % _TURNS, (out - t) % _TURNS))
