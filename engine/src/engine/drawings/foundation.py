"""Pad and strip footing drawings (spec 26 step 1, unit 6.3b-3).

One drawing per group of identical footings (same size, mats and starters: the same marks),
titled "F1, F3, F7, F9", with:
- a plan (pads 1:25, 1:50 above 4 m; strips 1:50 per distinct wall segment) in the column's
  (wall's) own axes: outline, support, one typical bar of each run, its range across each
  band with end ticks, labels "13Y16-F02-200 B1" (B1 the outer, lowest layer) and the sizes;
- a section along each bar direction at 1:25 (strips: across the wall): the bars of that
  direction with their legs, the other layer as dots at their spacing, the starters with
  their foot on the mat (pads), the legs, starter foot height above the underside and the
  levels dimensioned.
Bars and marks come from the footing bar runs, the column bar runs and the building's bar
marks (`detailing.bbs`), as the bar bending schedule. Ids are semantic: "{segment}:{role}:
{axis}:{n}".
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from engine.calc_trace.display import level_text_m
from engine.codes.base import DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.errors import DesignInputError
from engine.detailing.bbs import BarMarks, bar_marks, natural
from engine.detailing.column_runs import ColumnBarRun, column_runs
from engine.detailing.footing_runs import FootingBarRun, FootingRuns, footing_runs
from engine.drawings.placement import Board
from engine.drawings.scene import (
    Circle,
    Dimension,
    Drawing,
    Item,
    LABEL_HEIGHT_mm,
    Leader,
    Point,
    Polyline,
    Text,
    TITLE_HEIGHT_mm,
    View,
    text_width_mm,
    wrap,
)
from engine.model.elements import Column, Foundation, Wall
from engine.model.project import Project

SECTION_SCALE = 25
PAD_PLAN_SCALES = ((4000.0, 25), (math.inf, 50))  # largest side up to → 1:n
STRIP_PLAN_SCALE = 50
STUB_mm = 600.0  # column / wall drawn this far above the footing (model mm)
TITLE_WIDTH_mm = 150.0
LEADER_CAP_mm = 25.0  # as slab plans (VERIFY)
TICK_mm = 1.0  # range line end ticks (paper)
_RADII_mm = tuple(3.0 + 1.5 * n for n in range(15))  # label tries around a target (paper)
_TURNS = 32
_EPS = 1e-6


def foundation_drawings(project: Project, code: DesignCode) -> tuple[Drawing, ...]:
    """Every designed pad and strip footing, grouped (combined and strap footings: 6.3b-4)."""
    marks = bar_marks(project, code)
    kinds = {f.id: f for f in project.elements if isinstance(f, Foundation)}
    groups: dict[tuple[object, ...], list[tuple[Foundation, FootingRuns]]] = {}
    for found in sorted(footing_runs(project, code), key=lambda r: natural(r.foundation_id)):
        f = kinds[found.foundation_id]
        if f.foundation_type not in ("pad", "strip"):
            continue
        footing = _Footing(project, code, marks, f, found)
        groups.setdefault(footing.signature(), []).append((f, found))
    return tuple(
        _Footing(project, code, marks, g[0][0], g[0][1]).drawing([f.id for f, _ in g])
        for g in groups.values()
    )


@dataclass(frozen=True)
class _Bar:
    key: str  # "{segment}:{role}:{axis}:{n}"
    run: FootingBarRun
    mark: str

    @property
    def label(self) -> str:
        r = self.run
        return f"{r.count}{r.letter}{r.shape.bar_mm:g}-{self.mark}-{r.spacing_mm:g} {r.layer}"

    @property
    def direction(self) -> str:
        """The bars' direction in the drawing frame: x, or y (across a wall)."""
        return {"x": "x", "y": "y", "across": "y", "along": "x"}[self.run.axis]


class _Footing:
    def __init__(
        self,
        project: Project,
        code: DesignCode,
        marks: BarMarks,
        f: Foundation,
        found: FootingRuns,
    ) -> None:
        self.project, self.code, self.f, self.found = project, code, f, found
        self.marks = marks
        design = next(r.data.get("design") for r in project.results if r.element_id == f.id)
        assert isinstance(design, dict)
        self.size = {k: float(design[k]) for k in ("length_mm", "width_mm", "thickness_mm")}  # type: ignore[arg-type]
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
        self.starters: list[tuple[ColumnBarRun, str]] = []
        self.column: Column | None = None
        if f.foundation_type == "pad":
            self.column = next(
                e for e in project.elements if isinstance(e, Column) and e.id == f.supports[0]
            )
            for col_run in column_runs(project, code, self.column).runs:
                if col_run.role == "starter":
                    mark = marks.of("column", col_run.letter, col_run.shape)
                    self.starters.append((col_run, mark))
        soil = next(s for s in project.soils if s.id == f.soil_ref)
        if soil.founding_depth_mm is None:
            raise DesignInputError(f"{f.id}: {soil.id} has no founding depth")
        self.underside = project.settings.base_level_mm - soil.founding_depth_mm

    def signature(self) -> tuple[object, ...]:
        starters = tuple(
            (
                r.count,
                r.shape.code,
                tuple(r.shape.dims.items()),
                round(r.z_start_mm - self.underside, 1),
            )
            for r, _ in self.starters
        )
        support = (self.column.b_mm, self.column.h_mm) if self.column else self._wall_sizes()
        return (
            self.f.foundation_type,
            tuple(self.size.values()),
            support,
            starters,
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

    def drawing(self, ids: Sequence[str]) -> Drawing:
        title = ", ".join(ids)
        stale = any(r.status == "out_of_date" for r in self.project.results if r.element_id in ids)
        views: list[View] = []
        if self.column is not None:
            c = self.column
            plan_scale = next(
                n
                for limit, n in PAD_PLAN_SCALES
                if max(self.size["length_mm"], self.size["width_mm"]) <= limit
            )
            views.append(
                self._plan(
                    "plan",
                    "Plan",
                    plan_scale,
                    0,
                    self.size["length_mm"],
                    self.size["width_mm"],
                    (c.b_mm, c.h_mm),
                )
            )
            views += [
                self._section("x", "A–A (along x)", c.b_mm),
                self._section("y", "B–B (along y)", c.h_mm),
            ]
        else:
            wall = next(
                w for w in self.project.elements if isinstance(w, Wall) and w.id in self.f.supports
            )
            width = self.size["width_mm"]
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
                title_n = f"Plan, {wall.id} segment {n + 1}"
                views.append(
                    self._plan(
                        f"plan:{n + 1}",
                        title_n,
                        STRIP_PLAN_SCALE,
                        n,
                        length + width,
                        width,
                        (length, wall.thickness_mm),
                    )
                )
            views.append(self._section("y", f"A–A (across {wall.id})", wall.thickness_mm))
        m = code_inputs(self.project, self.code).section_materials()
        notes = (
            "All dimensions in mm.",
            "DO NOT SCALE – use figured dimensions.",
            f"Nominal cover to the bottom mat: {self.cover:g} mm.",
            "Bottom mats: B1 outer (lowest) layer, B2 inner layer.",
            f"Concrete {m.grade_label(m.grade_MPa)}; "
            f"design to {self.project.settings.code_label()}.",
        )
        return Drawing(
            f"foundation:{ids[0]}",
            "foundation",
            title,
            wrap(title, TITLE_HEIGHT_mm, TITLE_WIDTH_mm),
            tuple(ids),
            tuple(views),
            notes,
            stale,
            self.marks.provisional,
            tuple(dict.fromkeys(self.found.warnings)),
        )

    # --- plan -------------------------------------------------------------------------------

    def _plan(
        self,
        view: str,
        title: str,
        scale: int,
        segment: int,
        length_mm: float,
        width_mm: float,
        support: tuple[float, float],
    ) -> View:
        k = 1 / scale
        items: list[Item] = [
            Polyline("outline", "concrete", _box(length_mm / 2 * k, width_mm / 2 * k), closed=True),
            Polyline(
                "support", "outline", _box(support[0] / 2 * k, support[1] / 2 * k), closed=True
            ),
        ]
        targets: list[tuple[_Bar, tuple[Point, ...]]] = []
        for bar in (b for b in self.bars if b.run.segment == segment):
            # ranges near the bars' start, labels aimed near their end: x bars labelled to
            # the right of the footing, y bars above it
            a0, a1 = bar.run.along_mm or (0.0, 0.0)
            b0, b1 = bar.run.bands_mm[0]
            across = b0 + 0.3 * (b1 - b0)
            at = a0 + (0.15 if bar.run.role == "distribution" else 0.25) * (a1 - a0)
            start, end = _xy(bar, a0, across, k), _xy(bar, a1, across, k)
            items.append(Polyline(f"bar:{bar.key}", "bar", (start, end)))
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
            targets.append((bar, aims))
        half_l, half_w = length_mm / 2 * k, width_mm / 2 * k
        items += [
            Dimension(
                "dim:length",
                (-half_l, -half_w - 6.0),
                (half_l, -half_w - 6.0),
                0.0,
                f"{length_mm:g}",
            ),
            Dimension(
                "dim:width", (-half_l - 6.0, half_w), (-half_l - 6.0, -half_w), 0.0, f"{width_mm:g}"
            ),
        ]
        items += _labels(items, [(b.key, b.label, points) for b, points in targets])
        return View(view, title, scale, tuple(replace(i, id=f"{view}:{i.id}") for i in items))

    # --- sections ---------------------------------------------------------------------------

    def _section(self, direction: str, title: str, support_mm: float) -> View:
        k = 1 / SECTION_SCALE
        span = self.size["length_mm"] if direction == "x" else self.size["width_mm"]
        h = self.size["thickness_mm"]
        half = span / 2
        items: list[Item] = [
            Polyline(
                "outline",
                "concrete",
                ((-half * k, 0.0), (half * k, 0.0), (half * k, h * k), (-half * k, h * k)),
                closed=True,
            ),
            Polyline(
                "support",
                "outline",
                (
                    (-support_mm / 2 * k, h * k),
                    (-support_mm / 2 * k, (h + STUB_mm) * k),
                    (support_mm / 2 * k, (h + STUB_mm) * k),
                    (support_mm / 2 * k, h * k),
                ),
            ),
        ]
        bars = [b for b in self.bars if b.run.segment == 0]
        outer = max((b.run.shape.bar_mm for b in bars if b.run.layer == "B1"), default=0.0)
        targets: list[tuple[str, str, tuple[Point, ...]]] = []
        on_line: dict[str, tuple[Point, ...]] = {}  # layer → points on its line
        drawn: set[str] = set()
        # the other layer's bars sit inside the legs of bent bars (drawn so)
        bent = [b for b in bars if b.direction == direction and any(_legs(b.run))]
        inside = min(
            (-(b.run.along_mm or (0.0, 0.0))[0] - b.run.shape.bar_mm for b in bent),
            default=math.inf,
        )
        for bar in bars:
            z = self.cover + (
                bar.run.shape.bar_mm / 2
                if bar.run.layer == "B1"
                else outer + bar.run.shape.bar_mm / 2
            )
            if bar.direction == direction:
                if bar.run.layer in drawn:  # one line per layer: the bars overlap in the cut
                    targets.append((bar.key, bar.label, on_line[bar.run.layer][::-1]))
                    continue
                drawn.add(bar.run.layer)
                a0, a1 = bar.run.along_mm or (0.0, 0.0)
                legs = _legs(bar.run)
                points = [
                    (a0 * k, (z + legs[0]) * k),
                    (a0 * k, z * k),
                    (a1 * k, z * k),
                    (a1 * k, (z + legs[1]) * k),
                ]
                items.append(Polyline(f"bar:{bar.key}", "bar", tuple(points)))
                if legs[1]:
                    items.append(
                        Dimension(
                            f"dim:leg:{bar.key}",
                            (a1 * k + 3.0 + 4.0 * len(drawn), z * k),
                            (a1 * k + 3.0 + 4.0 * len(drawn), (z + legs[1]) * k),
                            0.0,
                            f"{legs[1]:g}",
                        )
                    )
                on_line[bar.run.layer] = tuple(
                    ((a0 + f * (a1 - a0)) * k, z * k)
                    for f in (0.1, 0.2, 0.3, 0.4, 0.6, 0.7, 0.8, 0.9)
                )
                targets.append((bar.key, bar.label, on_line[bar.run.layer]))
                continue
            dots: list[Point] = []
            per_band = bar.run.count // len(bar.run.bands_mm)
            for n, (lo, hi) in enumerate(bar.run.bands_mm):
                step = (hi - lo) / (per_band - 1) if per_band > 1 else 0.0
                for i in range(per_band):
                    reach = inside - bar.run.shape.bar_mm / 2
                    centre = (max(-reach, min(reach, lo + i * step)) * k, z * k)
                    dots.append(centre)
                    items.append(
                        Circle(
                            f"dot:{bar.key}:{n + 1}:{i + 1}",
                            "bar",
                            centre,
                            bar.run.shape.bar_mm / 2 * k,
                        )
                    )
            lift = bar.run.shape.bar_mm / 2 * k + 0.05  # a dot's edge: a leader stops there
            targets.append((bar.key, bar.label, tuple((x, y + lift) for x, y in dots)))
        if self.column is not None:
            items += self._starters(direction, support_mm, targets)
        items += [
            # the span well below: a lane of labels under the footing
            Dimension("dim:span", (-half * k, -16.0), (half * k, -16.0), 0.0, f"{span:g}"),
            Dimension("dim:h", (-half * k - 10.0, h * k), (-half * k - 10.0, 0.0), 0.0, f"{h:g}"),
            Text(
                "level:top",
                level_text_m((self.underside + h) / 1000),
                (-half * k - 13.0, h * k),
                anchor="end",
            ),
            Text(
                "level:underside",
                level_text_m(self.underside / 1000),
                (-half * k - 13.0, -LABEL_HEIGHT_mm),
                anchor="end",
            ),
        ]
        items += _labels(items, targets)
        view = f"section:{direction}"
        return View(
            view, title, SECTION_SCALE, tuple(replace(i, id=f"{view}:{i.id}") for i in items)
        )

    def _starters(
        self, direction: str, support_mm: float, targets: list[tuple[str, str, tuple[Point, ...]]]
    ) -> list[Item]:
        """The starters at the support faces, the foot outwards on the mat; the foot's height
        above the underside dimensioned."""
        k, s = 1 / SECTION_SCALE, self.project.settings
        out: list[Item] = []
        top = (self.size["thickness_mm"] + STUB_mm) * k
        for n, (run, mark) in enumerate(self.starters):
            phi, foot = run.shape.bar_mm, run.shape.dims.get("B", 0.0)
            x = support_mm / 2 - s.covers.column_mm - s.column_detailing.link_mm - phi / 2
            z = run.z_start_mm - self.underside  # the foot's underside, on the mat
            zc = (z + phi / 2) * k  # drawn on its centreline
            for side, sign in (("left", -1), ("right", 1)):
                points = ((sign * (x + foot) * k, zc), (sign * x * k, zc), (sign * x * k, top))
                out.append(Polyline(f"starter:{n + 1}:{side}", "bar", points))
            label = f"{run.count}{run.letter}{phi:g}-{mark}"
            h = self.size["thickness_mm"]
            up = tuple((x * k, (z + f * (h + STUB_mm / 2 - z)) * k) for f in (0.5, 0.7, 0.9, 0.3))
            targets.append((f"starter:{n + 1}", label, up))
            if n == 0:
                at = -(self.size["length_mm" if direction == "x" else "width_mm"] / 2) * k - 5.0
                out.append(Dimension("dim:starter_foot", (at, z * k), (at, 0.0), 0.0, f"{z:.0f}"))
        return out


def _run_key(r: FootingBarRun) -> tuple[object, ...]:
    dims = tuple((k, round(v, 1)) for k, v in r.shape.dims.items())
    return (r.role, r.axis, r.count, r.letter, r.shape.code, r.shape.bar_mm, dims, r.layer,
            r.spacing_mm, r.along_mm, r.bands_mm, r.segment)  # fmt: skip


def _legs(run: FootingBarRun) -> tuple[float, float]:
    d = run.shape.dims
    if run.shape.code == "21":
        return d["A"], d["C"]
    if run.shape.code == "11":
        return 0.0, d["B"]
    return 0.0, 0.0


def _xy(bar: _Bar, along: float, across: float, k: float) -> Point:
    """A point `along` the bar and `across` its bands in the drawing frame (paper)."""
    return (along * k, across * k) if bar.direction == "x" else (across * k, along * k)


def _labels(items: list[Item], targets: list[tuple[str, str, tuple[Point, ...]]]) -> list[Item]:
    """Each label at the first place around any of its targets (points on the bars it names)
    clear of every line and text, with a leader (at most the cap) crossing no text; nearest
    first, outwards first."""
    board = Board()
    for item in items:
        board.add(item)
    out: list[Item] = []
    for key, label, points in targets:
        width = text_width_mm(label, LABEL_HEIGHT_mm)
        tries = ((r, p, t) for r in _RADII_mm for p in points for t in _outwards(p))
        for r, target, turn in tries:
            c, s = math.cos(2 * math.pi * turn / _TURNS), math.sin(2 * math.pi * turn / _TURNS)
            cx, cy = target[0] + r * c, target[1] + r * s
            x0 = cx if c >= -_EPS else cx - width
            box = (x0, cy - LABEL_HEIGHT_mm / 2, x0 + width, cy + LABEL_HEIGHT_mm / 2)
            foot = (x0 if c >= -_EPS else x0 + width, cy)
            if math.dist(foot, target) > LEADER_CAP_mm or not board.clear(box, (foot, target)):
                continue
            text = Text(f"label:{key}", label, (x0, box[1]))
            leader = Leader(f"leader:{key}", (foot, target))
            board.add(text)
            board.add(leader)
            out += [text, leader]
            break
        else:
            raise DesignInputError(f"no room for the label {label}")
    return out


def _outwards(target: Point) -> list[int]:
    out = 0 if target[0] >= 0 else _TURNS // 2
    return sorted(range(_TURNS), key=lambda t: min((t - out) % _TURNS, (out - t) % _TURNS))


def _box(half_x: float, half_y: float) -> tuple[Point, ...]:
    return ((-half_x, -half_y), (half_x, -half_y), (half_x, half_y), (-half_x, half_y))
