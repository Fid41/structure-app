"""Beam reinforcement drawings (spec 26 step 1, unit 6.3a).

One drawing per group of identical beam lines (same supports, sizes and bar runs: the same
marks), titled "B1+B2 (typ. L1–L3)", with:
- a longitudinal elevation at 1:50: beam outline, supports, every bar run at its extent with
  its legs, links at their spacing, labels "3Y20-B03" / "28Y10-B05-200" with leaders, the
  extent of every bar and the spans dimensioned;
- (cross-sections at mid-span and the supports follow in unit 6.3a-2).
Bars, marks and extents come from the bar runs and the building's bar marks (`detailing.bbs`),
the same as the bar bending schedule, so a drawing cannot show a bar the schedule does not.
Ids are semantic: a run is "{location}:{role}:{n}", n counting runs of that location and role.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from engine.analysis.beam_lines import BeamLine, beam_lines
from engine.analysis.calc_steps import support_label
from engine.codes.base import DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.errors import DesignInputError
from engine.detailing.bbs import BarMarks, bar_marks, natural
from engine.detailing.beam_runs import BarRun, LineRuns, LINK_FIRST_FROM_FACE_mm
from engine.detailing.beam_runs import line_bar_runs as runs_of
from engine.drawings.placement import Want, place_in_rows
from engine.drawings.scene import (
    Dimension,
    Drawing,
    Item,
    Leader,
    Point,
    Polyline,
    Text,
    View,
)
from engine.model.elements import Beam
from engine.model.project import Project

ELEVATION_SCALE = 50  # founder
STUB_mm = 600.0  # support drawn this far above and below the beam (model mm)
ROW_mm = 4.5  # paper pitch of label and dimension rows
BAR_STAGGER_mm = 0.8  # paper offset between bar runs drawn on one face
TOP_ROLES = ("top", "through", "hanger")
_SPACING = re.compile(r"@ (\d+(?:\.\d+)?)")
_EPS = 1e-6


def beam_drawings(project: Project, code: DesignCode) -> tuple[Drawing, ...]:
    """Every designed beam line, grouped; a line without a design is left out."""
    marks = bar_marks(project, code)
    found: dict[tuple[object, ...], list[tuple[BeamLine, LineRuns]]] = {}
    for storey in project.storeys:
        lines = beam_lines(project, storey.id)
        by_id = {x.id: x for x in lines}
        for line in sorted(lines, key=lambda x: natural(x.id)):
            try:
                runs = runs_of(project, code, line, by_id)
            except DesignInputError:
                continue
            found.setdefault(_signature(project, line, runs), []).append((line, runs))
    return tuple(_Beam(project, code, marks, group).drawing() for group in found.values())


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
        self.xs, self.widths = self.runs.support_x_mm, self.runs.support_width_mm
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
            + k * BAR_STAGGER_mm * ELEVATION_SCALE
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

    def drawing(self) -> Drawing:
        ids = [line.id for line, _ in self.group]
        storeys = {s.id: k for k, s in enumerate(self.project.storeys)}
        names = {s.id: s.name for s in self.project.storeys}
        at = sorted({line.storey_id for line, _ in self.group}, key=storeys.__getitem__)
        where = ", ".join(names[s] for s in at)
        if len(at) > 1 and [storeys[s] for s in at] == list(
            range(storeys[at[0]], storeys[at[-1]] + 1)
        ):
            where = f"{names[at[0]]}–{names[at[-1]]}"
        title = f"{ids[0]} ({'typ. ' if len(ids) > 1 else ''}{where})"
        beams = {b.beam_id for line, _ in self.group for b in line.beams}
        stale = any(
            r.status == "out_of_date" for r in self.project.results if r.element_id in beams
        )
        views = [self._elevation()]
        warnings = tuple(w for _, runs in self.group for w in runs.warnings)
        return Drawing(
            f"beam:{ids[0]}", "beam", title, tuple(ids), tuple(views), self._notes(),
            stale, self.marks.provisional, warnings,
        )  # fmt: skip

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

    def _elevation(self) -> View:
        k = 1 / ELEVATION_SCALE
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
            y0, y1 = -(h_max + STUB_mm) * k, STUB_mm * k
            box = ((x - w / 2, y0), (x + w / 2, y0), (x + w / 2, y1), (x - w / 2, y1))
            label = support_label(j)
            items.append(Polyline(f"support:{label}", "outline", box, closed=True))
            name = p.holder.element_id or label
            items.append(Text(f"support-name:{label}", name, (x, y1 + 1.5), anchor="middle"))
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
        top_y = STUB_mm * k + 6.0
        bottom_y = -(h_max + STUB_mm) * k - 6.0
        last_top = self._labels(items, top_labels, top_y, up=True)
        last_bottom = self._labels(items, bottom_labels, bottom_y, up=False)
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
        return View("elevation", "Elevation", ELEVATION_SCALE, tuple(items))

    def _links(self, item: _Run) -> list[Item]:
        """Each link as a line across the beam, outer links only (inner links share them)."""
        run = item.run
        if "inner link" in run.rule:
            return []
        k = 1 / ELEVATION_SCALE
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
        self, items: list[Item], labels: list[tuple[_Run, float, Point]], y0: float, up: bool
    ) -> float:
        """Labels in rows from `y0` outwards with leaders to their bars; the last row's y."""
        texts = {item.key: item.label for item, _, _ in labels}
        wants = []
        for item, x, _ in labels:
            width = Text("", texts[item.key], (0.0, 0.0)).width_mm
            wants.append(Want(item.key, x - width / 2, width))
        placed = place_in_rows(wants)
        last = y0
        for item, _, target in labels:
            start, row = placed[item.key]
            y = y0 + row * ROW_mm if up else y0 - row * ROW_mm
            last = max(last, y) if up else min(last, y)
            text = Text(f"label:{item.key}", texts[item.key], (start, y))
            items.append(text)
            x0, y_lo, x1, y_hi = text.box()
            items.append(
                Leader(f"leader:{item.key}", (((x0 + x1) / 2, y_lo if up else y_hi), target))
            )
        return last + (ROW_mm if up else -ROW_mm) if labels else y0

    def _extents(self, items: list[Item], bars: list[_Run], y0: float, sign: int) -> float:
        """Each bar run's extent dimensioned in rows beyond its labels; the last row's y."""
        k = 1 / ELEVATION_SCALE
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
