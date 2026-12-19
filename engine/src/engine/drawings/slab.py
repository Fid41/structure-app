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

import math
from collections.abc import Callable, Sequence

from engine.codes.base import DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.errors import DesignInputError
from engine.detailing.bbs import BarMarks, bar_marks
from engine.detailing.slab_runs import XY, SlabBarRun, SlabRuns, storey_slab_runs
from engine.drawings.scene import (
    Anchor,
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
    overlaps,
    wrap,
)
from engine.model.cantilever_slabs import outline as cantilever_outline
from engine.model.element_geometry import element_plans, wall_plans
from engine.model.elements import Beam, Slab
from engine.model.grid_geometry import Point as PlanPoint
from engine.model.grid_geometry import grid_geometry
from engine.model.panels import label_point, slab_panel
from engine.model.project import Project

PLAN_SCALE = 100  # founder (1:50 an option in the editor)
TITLE_WIDTH_mm = 150.0
BUBBLE_mm = 3.0  # grid bubble radius on paper
TICK_mm = 1.0  # range line end ticks, each side
SPREAD = 0.12  # typical bars of one zone drawn this fraction of the band apart
LEADER_FROM_mm = 3.0  # a label further than this from its bar gets a leader
_RINGS_mm = (1.5, 3.0, 5.0, 8.0, 12.0, 17.0, 23.0, 30.0, 40.0, 55.0, 75.0, 100.0)


def slab_drawings(project: Project, code: DesignCode) -> tuple[Drawing, ...]:
    """Every floor whose slabs are all designed, grouped by identical reinforcement."""
    marks = bar_marks(project, code)
    groups: dict[tuple[object, ...], list[tuple[str, tuple[SlabRuns, ...]]]] = {}
    for storey in project.storeys:
        try:
            runs = storey_slab_runs(project, code, storey.id)
        except DesignInputError:
            continue
        if any(r.runs for r in runs):
            groups.setdefault(_signature(runs), []).append((storey.id, runs))
    return tuple(_Floor(project, code, marks, group).drawing() for group in groups.values())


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
        self.k = 1 / PLAN_SCALE
        self.items: list[Item] = []
        self.boxes: list[tuple[float, float, float, float]] = []  # every text placed

    def _p(self, x_mm: float, y_mm: float) -> Point:
        return x_mm * self.k, y_mm * self.k

    def drawing(self) -> Drawing:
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
        self._outlines()
        for slabs in self.slabs:
            self._runs(slabs)
        cover = self.project.settings.covers.slab_mm
        m = code_inputs(self.project, self.code).section_materials()
        notes = (
            "All dimensions in mm.",
            "DO NOT SCALE – use figured dimensions.",
            f"Nominal cover to slab bars: {cover:g} mm.",
            f"Concrete {m.grade_label(m.grade_MPa)}; "
            f"design to {self.project.settings.code_label()}.",
            "Bottom bars solid, top bars dashed. B1/B2: outer/inner bottom layer; "
            "T1/T2: outer/inner top layer.",
            "Top-bar zones dimensioned from the support face.",
        )
        warnings = tuple(w for s in self.slabs for w in s.warnings)
        view = View("plan", "Plan", PLAN_SCALE, tuple(self.items))
        return Drawing(
            f"slab:{self.storey_id}", "slab", title, wrap(title, TITLE_HEIGHT_mm, TITLE_WIDTH_mm),
            members, (view,), notes, stale, self.marks.provisional, warnings,
        )  # fmt: skip

    # --- background ---------------------------------------------------------------------

    def _text(self, text: Text) -> None:
        self.items.append(text)
        self.boxes.append(text.box())

    def _outlines(self) -> None:
        hidden = set(self.project.view.hidden_grid_ids)
        for grid in self.project.grids:
            if grid.id in hidden:
                continue
            for line in grid_geometry(grid).lines:
                a, b = (
                    self._p(line.start.x_mm, line.start.y_mm),
                    self._p(line.end.x_mm, line.end.y_mm),
                )
                key = f"{grid.id}:{line.label}"
                self.items.append(Polyline(f"grid:{key}", "grid", (a, b)))
                d = line.direction
                for end, p, sign in (("start", a, -1), ("end", b, 1)):
                    centre = (p[0] + sign * d.x * BUBBLE_mm, p[1] + sign * d.y * BUBBLE_mm)
                    base = (centre[0], centre[1] - LABEL_HEIGHT_mm / 2)
                    self._text(Text(f"grid-label:{key}:{end}", line.label, base, anchor="middle"))
        columns, beams = element_plans(self.project)
        for c in columns:
            if self.storey_id in c.storey_ids:
                points = tuple(self._p(q.x_mm, q.y_mm) for q in c.outline)
                self.items.append(Polyline(f"column:{c.column.id}", "outline", points, closed=True))
        for plan in beams:
            if plan.beam.storey_id == self.storey_id:
                points = tuple(self._p(q.x_mm, q.y_mm) for q in plan.outline)
                self.items.append(Polyline(f"beam:{plan.beam.id}", "outline", points, closed=True))
        for w in wall_plans(self.project):
            if self.storey_id in w.storey_ids:
                for n, ring in enumerate(w.outlines, start=1):
                    points = tuple(self._p(q.x_mm, q.y_mm) for q in ring)
                    self.items.append(
                        Polyline(f"wall:{w.wall.id}:{n}", "outline", points, closed=True)
                    )
        elements = {e.id: e for e in self.project.elements}
        for s in self.slabs:
            slab = elements[s.slab_id]
            assert isinstance(slab, Slab)
            polygon = self._polygon(slab)
            if polygon:
                tag = label_point(polygon)
                text = f"{slab.id} – {slab.thickness_mm:g} thk"
                at = self._p(tag.x_mm, tag.y_mm)
                self._text(
                    Text(
                        f"tag:{slab.id}",
                        text,
                        (at[0], at[1] - LABEL_HEIGHT_mm / 2),
                        anchor="middle",
                    )
                )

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
        for run in slabs.runs:
            base = f"{slabs.slab_id}:{run.location}:{run.role}"
            counted[base] = counted.get(base, 0) + 1
            self._run(f"{base}:{counted[base]}", run, counted[base] - 1)

    def _run(self, key: str, run: SlabBarRun, ordinal: int) -> None:
        (dx, dy), (b0, b1), spacing = placed(run)
        t = min(0.5 + SPREAD * ordinal, 0.95)
        base = (b0[0] + t * (b1[0] - b0[0]), b0[1] + t * (b1[1] - b0[1]))

        def at(x_mm: float, offset: XY = base) -> Point:
            return self._p(offset[0] + x_mm * dx, offset[1] + x_mm * dy)

        a, b = at(run.x_start_mm), at(run.x_end_mm)
        self.items.append(Polyline(f"bar:{key}", "bar", (a, b), dashed=run.role == "top"))
        middle = (run.x_start_mm + run.x_end_mm) / 2
        r0, r1 = at(middle, b0), at(middle, b1)
        self.items.append(Polyline(f"range:{key}", "dimension", (r0, r1)))
        tick = (dx * TICK_mm, dy * TICK_mm)
        for n, end in enumerate((r0, r1)):
            ends = ((end[0] - tick[0], end[1] - tick[1]), (end[0] + tick[0], end[1] + tick[1]))
            self.items.append(Polyline(f"range-tick:{key}:{n}", "dimension", ends))
        mark = self.marks.of("slab", run.letter, run.shape)
        label = f"{run.count}{run.letter}{run.shape.bar_mm:g}-{mark}-{spacing:g} {run.layer}"
        target = at(middle)
        text = self._free(f"label:{key}", label, target)
        x0, y0, x1, y1 = text.box()
        near = (min(max(target[0], x0), x1), min(max(target[1], y0), y1))
        if math.dist(near, target) > LEADER_FROM_mm:
            self.items.append(Leader(f"leader:{key}", (near, target)))
        if run.role == "top" and run.face_mm is not None:
            self._zones(key, run, at)

    def _zones(self, key: str, run: SlabBarRun, at: Callable[[float], Point]) -> None:
        """The top-bar zone from the support face to each bar end it passes (founder)."""
        assert run.face_mm is not None
        face = run.face_mm
        if run.x_end_mm > face:
            text = f"{run.x_end_mm - face:.0f}"
            self.items.append(Dimension(f"dim:{key}:far", at(face), at(run.x_end_mm), 1.5, text))
        if run.x_start_mm < -face:
            text = f"{-face - run.x_start_mm:.0f}"
            self.items.append(
                Dimension(f"dim:{key}:near", at(run.x_start_mm), at(-face), 1.5, text)
            )

    def _free(self, item_id: str, label: str, target: Point) -> Text:
        """The label at the first spot around `target` clear of every text placed."""
        probe = Text(item_id, label, (0.0, 0.0))
        for ring in _RINGS_mm:
            for step in range(8):
                angle = math.pi / 4 * step
                cx, cy = target[0] + ring * math.cos(angle), target[1] + ring * math.sin(angle)
                side = math.cos(angle)
                anchor: Anchor = "start" if side > 0.1 else "end" if side < -0.1 else "middle"
                base = (cx, cy if math.sin(angle) >= 0 else cy - LABEL_HEIGHT_mm)
                text = Text(item_id, label, base, anchor=anchor)
                box = text.box()
                if not any(overlaps(box, other, 0.5) for other in self.boxes):
                    self._text(text)
                    return text
        raise DesignInputError(f"no room for the label {label} ({probe.width_mm:.0f} mm wide)")
