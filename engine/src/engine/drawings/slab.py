"""Slab reinforcement plans (spec 26 step 1, unit 6.3b-1).

One plan per group of floors whose slabs and bar runs are identical, titled "Slab plan L1–L3
(typical)", at 1:100 (founder), with the grid, the beams, columns and walls in outline, a tag
"S1 – 150 thk" on each panel and every bar run drawn once (UK practice): one typical bar at its
full length (bottom bars solid, top bars dashed) and a range line across it with end ticks over
the width the bars are spread across, labelled "20Y12-S04-200 B1" (count, bar, mark from the
bar bending schedule, spacing, layer). Each top-bar zone is dimensioned from the support face.
Bar positions come only from the runs' plan fields: a run without them is an error, never a
bar drawn at a default origin (founder).
"""

import copy
import itertools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from engine.codes.base import DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.errors import DesignInputError
from engine.detailing.bbs import BarMarks, bar_marks
from engine.detailing.slab_runs import XY, SlabBarRun, SlabRuns, storey_slab_runs
from engine.drawings.placement import Board, LEADER_CAP_mm, place_label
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
    View,
    text_width_mm,
)
from engine.model.cantilever_slabs import outline as cantilever_outline
from engine.model.element_geometry import element_plans, wall_plans
from engine.model.elements import Beam, Slab
from engine.model.grid_geometry import Point as PlanPoint
from engine.model.grid_geometry import grid_geometry
from engine.model.panels import label_point, slab_panel
from engine.model.project import Project

PLAN_SCALE = 100  # founder (1:50 an option in the editor)
BUBBLE_mm = 3.0  # grid bubble radius on paper
TICK_mm = 1.0  # range line end ticks, each side
SPREAD = 0.12  # typical bars of one zone drawn this fraction of the band apart
BOTTOM_AT = 0.3  # span bars drawn this far along their band: off the panel centre (tag)
ACROSS_AT = 0.5  # top bars over an edge and torsion bars: the middle of their band
RANGE_AT = 0.6  # range line this far along the typical bar
TOP_RANGE_AT = 0.92  # top bars: near the end, clear of the zone's dimension figure
TARGETS_AT = (0.4, 0.8, 0.2, 0.5, 0.3, 0.7)  # other points a label may point at
RANGE_OTHERS = (0.08, 0.75, 0.25, 0.5, 0.85, 0.15)  # where else a range line may cross
BAR_OTHERS = (-0.1, 0.1, -0.2, 0.2, 0.35)  # where else a typical bar may lie on its band
LEADER_FROM_mm = 3.0  # a label further than this from its bar gets a leader
MAX_MARK_ONLY = 3  # more mark-only labels than this: 1:50 recommended (founder)
FIGURE_OFFSETS_mm = tuple(s * n / 2 for n in range(2, 13) for s in (1, -1))  # line off its bar
FIGURE_BEYOND_mm = (0.8, 2.0, 3.0)  # a figure past the end of its dimension line
FIGURE_GAP_mm = 0.1  # clear paper round a moved figure
TORSION_NOTE = "Torsion reinforcement at all discontinuous corners as typical detail."
_RINGS_mm = (1.5, 3.0, 5.0, 8.0, 12.0, 17.0, 23.0, 30.0, 40.0, 55.0, 75.0, 100.0, 130.0, 170.0)


def slab_drawings(project: Project, code: DesignCode) -> tuple[Drawing, ...]:
    """Every floor whose slabs are all designed, grouped by identical reinforcement."""
    return tuple(
        b.drawing()
        for b in slab_builders(project, code, bar_marks(project, code))
        if not isinstance(b, Refused)
    )


def slab_builders(project: Project, code: DesignCode, marks: BarMarks) -> list[DrawingBuilder]:
    """Floors grouped when identical; a floor with a slab it cannot draw is listed on its own
    with the reason."""
    groups: dict[object, list[tuple[str, tuple[SlabRuns, ...]]] | Refused] = {}
    for storey in project.storeys:
        try:
            runs = storey_slab_runs(project, code, storey.id)
        except DesignInputError as error:
            slabs = tuple(
                e.id for e in project.elements if isinstance(e, Slab) and e.storey_id == storey.id
            )
            groups[storey.id] = Refused(
                DrawingHead(
                    f"slab:{storey.id}", "slab", f"Slab plan {storey.name}", slabs, False,
                    marks.provisional, str(error),
                )
            )  # fmt: skip
            continue
        if any(r.runs for r in runs):
            group = groups.setdefault(_signature(runs), [])
            assert isinstance(group, list)
            group.append((storey.id, runs))
    return [
        g if isinstance(g, Refused) else _Floor(project, code, marks, g) for g in groups.values()
    ]


def placed(run: SlabBarRun) -> tuple[XY, tuple[XY, XY], float]:
    """A run's direction, band and spacing; an error when the run has no plan position."""
    if run.direction is None or run.band is None or run.spacing_mm is None or not run.layer:
        raise DesignInputError(
            f"{run.slab_id} {run.location}: bar run has no plan position (re-run the detailing)"
        )
    return run.direction, run.band, run.spacing_mm


def _signature(slabs: Sequence[SlabRuns]) -> tuple[object, ...]:
    def r(x: float) -> float:
        return round(x, 1)

    found = []
    for s in slabs:
        for x in s.runs:
            direction, band, spacing = placed(x)
            found.append(
                (x.role, x.count, x.letter, x.shape.code, x.shape.bar_mm,
                 tuple((k, r(v)) for k, v in x.shape.dims.items()), r(x.x_start_mm),
                 r(x.x_end_mm), tuple(round(v, 6) for v in direction),
                 tuple(r(v) for p in band for v in p), spacing, x.layer)
            )  # fmt: skip
    return tuple(sorted(found, key=repr))


@dataclass(frozen=True)
class _At:
    """Paper point of a model position `x_mm` along a run's bars from a point on its band."""

    k: float
    direction: XY
    base: XY

    def __call__(self, x_mm: float, offset: XY | None = None) -> Point:
        ox, oy = self.base if offset is None else offset
        return (ox + x_mm * self.direction[0]) * self.k, (oy + x_mm * self.direction[1]) * self.k


@dataclass(frozen=True)
class _Label:
    id: str
    text: str
    targets: tuple[Point, ...]  # points on the bar(s) it may point at, best first
    exact_first: bool = False  # a panel tag tries its own point before moving
    short: str = ""  # mark and layer only ("S07 B1"), when the full label finds no room


def _figure_places(item: Dimension) -> list[Dimension]:
    """Where a zone's figure may go, the least moved first."""
    length = math.dist(*item.line())
    width = text_width_mm(item.text, item.height_mm)
    ends = [(length + width) / 2 + gap for gap in FIGURE_BEYOND_mm]
    if length > width:
        ends.append((length - width) / 2)  # still over its line, at one end
    alongs = [0.0, *(sign * end for end in ends for sign in (1, -1))]
    places = sorted(
        itertools.product(FIGURE_OFFSETS_mm, alongs), key=lambda p: abs(p[0]) + abs(p[1]) / 2
    )
    return [replace(item, offset_mm=offset, along_mm=along) for offset, along in places]


def _figure_clear(board: Board, item: Dimension, gap_mm: float) -> bool:
    lines = (item.line(), *item.ticks())
    return board.clear(item.text_box(), gap_mm=gap_mm) and not any(map(board.crosses_area, lines))


class _Floor:
    def __init__(
        self,
        project: Project,
        code: DesignCode,
        marks: BarMarks,
        group: Sequence[tuple[str, tuple[SlabRuns, ...]]],
    ) -> None:
        self.project, self.code, self.marks, self.group = project, code, marks, group
        self.storey_id, self.slabs = group[0]
        self._fresh(PLAN_SCALE)

    def _fresh(self, scale: int) -> None:
        """The layout state, new for every drawing() (6.5a: one per scale)."""
        self.scale, self.k = scale, 1 / scale
        self.items: list[Item] = []
        self.board = Board()  # every line and text placed, for the labels to avoid
        self.labels: list[_Label] = []
        self.typical: set[frozenset[str]] = set()  # torsion mark sets already labelled
        self.key: dict[str, str] = {}  # mark-only label -> full label (the bar key)
        self.layout_warnings: list[str] = []  # labels placed past the leader cap or clashing

    def _p(self, x_mm: float, y_mm: float) -> Point:
        return x_mm * self.k, y_mm * self.k

    def _put(self, item: Item) -> None:
        self.items.append(item)
        self.board.add(item)

    def head(self) -> DrawingHead:
        storeys = list(self.project.storeys)
        index = {s.id: k for k, s in enumerate(storeys)}
        at = [sid for sid, _ in self.group]
        names = [storeys[index[sid]].name for sid in at]
        if len(at) == 1:
            title = f"Slab plan {names[0]}"
        elif [index[s] for s in at] == list(range(index[at[0]], index[at[-1]] + 1)):
            title = f"Slab plan {names[0]}–{names[-1]} (typical)"
        else:
            title = f"Slab plan {', '.join(names)} (typical)"
        members = tuple(s.slab_id for _, slabs in self.group for s in slabs)
        stale = any(
            r.status == "out_of_date" for r in self.project.results if r.element_id in members
        )
        head = DrawingHead(
            f"slab:{self.storey_id}", "slab", title, members, stale, self.marks.provisional
        )
        return head

    def drawing(self, scales: Mapping[str, int] = NO_SCALES) -> Drawing:
        fresh = copy.copy(self)
        fresh._fresh(scales.get("plan", PLAN_SCALE))
        return fresh._draw()

    def _draw(self) -> Drawing:
        head = self.head()
        self._outlines()
        for slabs in self.slabs:
            self._runs(slabs)
        for label in self.labels:
            self._place(label)
        self._clear_figures()
        cover = self.project.settings.covers.slab_mm
        m = code_inputs(self.project, self.code).section_materials()
        notes: tuple[str, ...] = (
            "All dimensions in mm.",
            "DO NOT SCALE – use figured dimensions.",
            f"Nominal cover to slab bars: {cover:g} mm.",
            f"Concrete {m.grade_label(m.grade_MPa)}; "
            f"design to {self.project.settings.code_label()}.",
            "Bottom bars solid, top bars dashed. B1/B2: outer/inner bottom layer; "
            "T1/T2: outer/inner top layer.",
            "Top-bar zones dimensioned from the support face.",
        )
        if self.typical:
            notes += (TORSION_NOTE,)
        warnings = tuple(w for s in self.slabs for w in s.warnings) + tuple(self.layout_warnings)
        if len(self.key) > MAX_MARK_ONLY:
            warnings += (
                f"{head.title}: {len(self.key)} labels shown as marks only (see the bar key): "
                "1:50 recommended",
            )
        view = View("plan", "Plan", self.scale, tuple(self.items))
        return Drawing.of(head, (view,), notes, warnings, tuple(self.key.items()))

    # --- background ---------------------------------------------------------------------

    def _outlines(self) -> None:
        hidden = set(self.project.view.hidden_grid_ids)
        for grid in self.project.grids:
            if grid.id in hidden:
                continue
            for line in grid_geometry(grid).lines:
                a = self._p(line.start.x_mm, line.start.y_mm)
                b = self._p(line.end.x_mm, line.end.y_mm)
                key = f"{grid.id}:{line.label}"
                self._put(Polyline(f"grid:{key}", "grid", (a, b)))
                d = line.direction
                for end, q, sign in (("start", a, -1), ("end", b, 1)):
                    centre = (q[0] + sign * d.x * BUBBLE_mm, q[1] + sign * d.y * BUBBLE_mm)
                    bubble = Circle(f"grid-bubble:{key}:{end}", "grid", centre, BUBBLE_mm, False)
                    base = (centre[0], centre[1] - LABEL_HEIGHT_mm / 2)
                    self._put(bubble)
                    self._put(Text(f"grid-label:{key}:{end}", line.label, base, anchor="middle"))
        columns, beams = element_plans(self.project)
        for c in columns:
            if self.storey_id in c.storey_ids:
                points = tuple(self._p(q.x_mm, q.y_mm) for q in c.outline)
                self._put(Polyline(f"column:{c.column.id}", "outline", points, closed=True))
        for plan in beams:
            if plan.beam.storey_id == self.storey_id:
                points = tuple(self._p(q.x_mm, q.y_mm) for q in plan.outline)
                self._put(Polyline(f"beam:{plan.beam.id}", "outline", points, closed=True))
        for w in wall_plans(self.project):
            if self.storey_id in w.storey_ids:
                for n, ring in enumerate(w.outlines, start=1):
                    points = tuple(self._p(q.x_mm, q.y_mm) for q in ring)
                    self._put(Polyline(f"wall:{w.wall.id}:{n}", "outline", points, closed=True))
        elements = {e.id: e for e in self.project.elements}
        for s in self.slabs:
            slab = elements[s.slab_id]
            assert isinstance(slab, Slab)
            polygon = self._polygon(slab)
            if polygon:
                tag = label_point(polygon)
                text = f"{slab.id} – {slab.thickness_mm:g} thk"
                at = self._p(tag.x_mm, tag.y_mm)
                self._place(_Label(f"tag:{slab.id}", text, (at,), exact_first=True))

    def _polygon(self, slab: Slab) -> tuple[PlanPoint, ...]:
        if slab.cantilever is not None:
            beam = next(e for e in self.project.elements if e.id == slab.boundary[0])
            assert isinstance(beam, Beam)
            return cantilever_outline(self.project, beam, slab.cantilever)
        panel = slab_panel(self.project, slab)
        return panel.polygon if panel else ()

    # --- bars ---------------------------------------------------------------------------

    def _runs(self, slabs: SlabRuns) -> None:
        counted: dict[str, int] = {}
        drawn: list[tuple[str, str, SlabBarRun, _At]] = []
        for run in slabs.runs:  # bars and zone dimensions first: the range lines avoid them
            base = f"{slabs.slab_id}:{run.location}:{run.role}"
            counted[base] = counted.get(base, 0) + 1
            key = f"{base}:{counted[base]}"
            drawn.append((base, key, run, self._bar(key, run, counted[base] - 1)))
        corners: dict[str, list[tuple[str, str, tuple[Point, ...]]]] = {}
        for base, key, run, at in drawn:
            text, short, targets = self._range(key, run, at)
            if run.role == "torsion":
                corners.setdefault(base, []).append((text, short, targets))
            else:
                self.labels.append(_Label(f"label:{key}", text, targets, short=short))
        for base, parts in corners.items():
            texts = list(dict.fromkeys(t for t, _, _ in parts))
            if frozenset(texts) in self.typical:
                continue  # one typical corner per torsion mark set (founder; general note)
            self.typical.add(frozenset(texts))
            shorts = " / ".join(dict.fromkeys(s for _, s, _ in parts))
            targets = tuple(p for _, _, points in parts for p in points)
            self.labels.append(_Label(f"label:{base}", " / ".join(texts), targets, short=shorts))

    def _bar(self, key: str, run: SlabBarRun, ordinal: int) -> "_At":
        """Draw a run's typical bar and its top-bar zones; where it lies."""
        (dx, dy), (b0, b1), _ = placed(run)
        start = BOTTOM_AT if run.role in ("bottom", "distribution") else ACROSS_AT
        first = min(start + SPREAD * ordinal, 0.95)
        for t in (first, *(min(first + d, 0.95) for d in BAR_OTHERS)):  # clear of the tags
            at = _At(self.k, (dx, dy), (b0[0] + t * (b1[0] - b0[0]), b0[1] + t * (b1[1] - b0[1])))
            a, b = at(run.x_start_mm), at(run.x_end_mm)
            if not self.board.crosses_area((a, b)):
                break
        self._put(Polyline(f"bar:{key}", "bar", (a, b), dashed=run.role == "top"))
        if run.role == "top" and run.face_mm is not None:
            self._zones(key, run, at)
        return at

    def _range(self, key: str, run: SlabBarRun, at: "_At") -> tuple[str, str, tuple[Point, ...]]:
        """The range line across the band where it crosses no figure; the label and the
        points on the bar it may point at."""
        (dx, dy), (b0, b1), spacing = placed(run)
        first = TOP_RANGE_AT if run.face_mm is not None else RANGE_AT
        for f in (first, *RANGE_OTHERS):
            cross = run.x_start_mm + f * (run.x_end_mm - run.x_start_mm)
            r0, r1 = at(cross, b0), at(cross, b1)
            if not self.board.crosses_area((r0, r1)):
                break
        self._put(Polyline(f"range:{key}", "dimension", (r0, r1)))
        tick = (dx * TICK_mm, dy * TICK_mm)
        for n, end in enumerate((r0, r1)):
            ends = ((end[0] - tick[0], end[1] - tick[1]), (end[0] + tick[0], end[1] + tick[1]))
            self._put(Polyline(f"range-tick:{key}:{n}", "dimension", ends))
        mark = self.marks.of("slab", run.letter, run.shape)
        label = f"{run.count}{run.letter}{run.shape.bar_mm:g}-{mark}-{spacing:g} {run.layer}"
        along = [run.x_start_mm + f * (run.x_end_mm - run.x_start_mm) for f in TARGETS_AT]
        return label, f"{mark} {run.layer}", (at(cross), *(at(x) for x in along))

    def _zones(self, key: str, run: SlabBarRun, at: Callable[[float], Point]) -> None:
        """The top-bar zone from the support face to each bar end it passes (founder)."""
        assert run.face_mm is not None
        face = run.face_mm
        if run.x_end_mm > face:
            text = f"{run.x_end_mm - face:.0f}"
            self._put(Dimension(f"dim:{key}:far", at(face), at(run.x_end_mm), 1.5, text))
        if run.x_start_mm < -face:
            text = f"{-face - run.x_start_mm:.0f}"
            self._put(Dimension(f"dim:{key}:near", at(run.x_start_mm), at(-face), 1.5, text))

    def _clear_figures(self) -> None:
        """Each zone figure on a line or a text (short zones, small scales) moves to the nearest
        clear place: along its dimension line or just beyond an end, the line closer to or
        further from the bar. Figures already clear stay; so does one without a clear place."""
        board, struck = Board(), []
        for item in self.items:
            if not isinstance(item, Dimension):
                board.add(item)
        for n, item in enumerate(self.items):
            if not isinstance(item, Dimension):
                continue
            if _figure_clear(board, item, 0.0):
                board.add(item)
            else:
                struck.append((n, item))
        for n, item in struck:
            places = _figure_places(item)
            clear = next((m for m in places if _figure_clear(board, m, FIGURE_GAP_mm)), item)
            self.items[n] = clear
            board.add(clear)

    def _place(self, label: _Label) -> None:
        """The label never refuses the plan: `place_label`'s chain (full, mark only, longer
        leader, clash at the bar)."""

        def force(text: str) -> None:
            self._put(Text(label.id, text, label.targets[0], clash=True))

        place_label(
            label.text,
            label.short,
            lambda text, cap: self._free(label, text, cap),
            force,
            self.key,
            self.layout_warnings,
        )

    def _free(self, label: _Label, text: str, cap: float | None = LEADER_CAP_mm) -> bool:
        """`text` at the first spot around a target clear of every line and text placed, with
        a leader (crossing no text, at most `cap`) when it sits away from it."""
        spots = [(label.targets[0], 0.0, math.pi / 2)] if label.exact_first else []
        spots += [
            (target, ring, math.pi / 8 * step)
            for ring in _RINGS_mm
            for target in label.targets
            for step in range(16)
        ]
        width = text_width_mm(text, LABEL_HEIGHT_mm)
        for target, ring, angle in spots:
            cx, cy = target[0] + ring * math.cos(angle), target[1] + ring * math.sin(angle)
            side = math.cos(angle) if ring else 0.0
            anchor: Anchor = "start" if side > 0.1 else "end" if side < -0.1 else "middle"
            low = math.sin(angle) < 0 or not ring
            base = (cx, cy - (LABEL_HEIGHT_mm if ring else LABEL_HEIGHT_mm / 2) * low)
            x0 = base[0] - {"start": 0.0, "middle": 0.5, "end": 1.0}[anchor] * width
            box = (x0, base[1], x0 + width, base[1] + LABEL_HEIGHT_mm)
            near = (min(max(target[0], box[0]), box[2]), min(max(target[1], box[1]), box[3]))
            length = math.dist(near, target)
            if cap is not None and length > cap:
                continue
            leader = (near, target) if length > LEADER_FROM_mm else None
            if self.board.clear(box, leader):
                self._put(Text(label.id, text, base, anchor=anchor))
                if leader:
                    own = label.id.replace("label:", "leader:", 1)
                    self._put(Leader(own if own != label.id else f"leader:{label.id}", leader))
                return True
        return False
