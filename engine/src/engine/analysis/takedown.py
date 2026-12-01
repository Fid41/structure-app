"""Column and wall takedown (spec 15 step 3, unit 4.3).

Storeys are taken top-down. Before a storey's beam lines are solved, whatever comes down from
the storey above lands on it: on a column or wall at the same node, or, for a transfer
column or wall, on the beam line under the node as a point load. Then the storey's beam
lines are solved (step 2) and each column and wall section collects, per source (never
added across load types, founder): beam reactions, slab shares (walls), applied loads, its
self-weight and the loads from above. Characteristic loads only; ULS combinations come later.

A wall section's load is also given per metre of wall: point loads on it are taken as spread
evenly (VERIFY; local bearing in spec 21). A wall above that does not continue as a wall
passes its load to its nodes by half the length of each segment on either side (VERIFY).

Floor imposed load is reduced by the floors carried (`DesignCode.imposed_reduction`, project
setting); roof imposed never. Both Qk and Qk,reduced are kept: under EC2 the combination
step uses Qk,reduced only where imposed leads (EN 1991-1-1 cl. 6.2.2(2), VERIFY).
"""

import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from itertools import pairwise
from typing import Literal

from engine.analysis.beam_line_analysis import (
    Arrival,
    LineAnalysis,
    LineContext,
    Source,
    analyse_storey,
    line_context,
)
from engine.analysis.beam_lines import line_position
from engine.analysis.calc_steps import support_label
from engine.analysis.errors import AnalysisInputError
from engine.analysis.slab_distribution import SlabDistribution
from engine.calc_trace import CalcStep, trace
from engine.codes.base import DesignCode, ImposedReduction
from engine.model.elements import Column, Wall
from engine.model.geometry import Storey
from engine.model.loads import LineLoad
from engine.model.loads import PointLoad as AppliedPointLoad
from engine.model.project import Project
from engine.units import mm_to_m, n_to_kn

GROUP = "takedown"
Kind = Literal["column", "wall"]
ZERO_N = 1e-6  # contributions smaller than this are left out


@dataclass(frozen=True)
class Contribution:
    source: Source
    force_N: float
    via: str  # "B1+B2 support A", "self-weight", "applied", "C1 above"


@dataclass(frozen=True)
class Section:
    """A column or wall in one storey: the load at the bottom of that storey."""

    element_id: str
    kind: Kind
    storey_id: str
    length_mm: float | None  # walls
    entering: tuple[Contribution, ...]  # loads entering in this storey
    above: tuple[Contribution, ...]  # loads from the element above, per source
    floors: tuple[str, ...]  # storeys whose floor imposed load is counted (top first)
    factor: float  # imposed reduction factor (1 when off or no floors)
    is_base: bool  # lowest storey: the reaction on the foundation
    steps: tuple[CalcStep, ...]

    def carried(self) -> tuple[tuple[Source, float], ...]:
        """Every source carried, entering and from above added up per source."""
        return self._carried

    @cached_property
    def _carried(self) -> tuple[tuple[Source, float], ...]:
        return _merged([*self.entering, *self.above])

    def total_N(self, symbol: str, roof: bool | None = None) -> float:
        """Σ of the Gk ("gk") or Qk ("qk") sources; `roof` picks roof or floor imposed."""
        return sum(
            n
            for s, n in self.carried()
            if s.symbol == symbol and (roof is None or (s.load_type == "roof_imposed") == roof)
        )

    @property
    def gk_N(self) -> float:
        return self.total_N("gk")

    @property
    def qk_N(self) -> float:
        return self.total_N("qk")

    @property
    def qk_reduced_N(self) -> float:
        return self.factor * self.total_N("qk", roof=False) + self.total_N("qk", roof=True)


@dataclass(frozen=True)
class Takedown:
    lines: tuple[LineAnalysis, ...]  # top storey first
    sections: tuple[Section, ...]  # top storey first
    slabs: tuple[SlabDistribution, ...] = ()  # step 1 distributions, model order

    @property
    def bases(self) -> tuple[Section, ...]:
        """Base reactions per column and wall, for the foundations (spec 22)."""
        return tuple(s for s in self.sections if s.is_base)

    def section(self, element_id: str, storey_id: str) -> Section:
        return next(
            s for s in self.sections if s.element_id == element_id and s.storey_id == storey_id
        )


def takedown(
    project: Project,
    code: DesignCode,
    progress: Callable[[int, int, str], None] | None = None,
) -> Takedown:
    """`progress(done, total, storey name)` is called before each storey (spec 17 step 2b)."""
    context = line_context(project, code)
    weights = context.weights
    own_weight = {(w.column_id, w.storey_id): w.total_N for w in weights.columns}
    own_weight |= {(w.wall_id, w.storey_id): w.total_N for w in weights.walls}
    storeys = project.storeys
    order = {s.id: i for i, s in enumerate(storeys)}
    lines: list[LineAnalysis] = []
    sections: list[Section] = []
    to_nodes: dict[str, list[Contribution]] = defaultdict(list)
    to_walls: dict[str, list[Contribution]] = defaultdict(list)
    for index in reversed(range(len(storeys))):
        storey = storeys[index]
        if progress is not None:
            progress(len(storeys) - 1 - index, len(storeys), storey.name)
        here = [
            e for e in project.elements if isinstance(e, Column | Wall) and _spans(order, e, index)
        ]
        above, arrivals = _land(project, storey, here, to_nodes, to_walls)
        solved = analyse_storey(project, code, storey.id, arrivals, context)
        entering = _entering(project, storey, here, solved, context, own_weight)
        made = [
            _section(project, code, storey, e, entering[e.id], above[e.id], index == 0)
            for e in here
        ]
        lines += solved
        sections += made
        to_nodes, to_walls = _deliver(project, order, index - 1, made) if index else ({}, {})
    return Takedown(tuple(lines), tuple(sections), context.slabs)


# --- where loads go ----------------------------------------------------------------------


def _spans(order: dict[str, int], e: Column | Wall, index: int) -> bool:
    low, high = sorted((order[e.storey_from], order[e.storey_to]))
    return low <= index <= high


def _nodes(e: Column | Wall) -> tuple[str, ...]:
    return (e.node,) if isinstance(e, Column) else e.polyline


def _land(
    project: Project,
    storey: Storey,
    here: Sequence[Column | Wall],
    to_nodes: dict[str, list[Contribution]],
    to_walls: dict[str, list[Contribution]],
) -> tuple[dict[str, list[Contribution]], dict[str, list[Arrival]]]:
    """Loads from the storey above: onto a column or wall here, else onto a beam line."""
    above: dict[str, list[Contribution]] = defaultdict(list)
    arrivals: dict[str, list[Arrival]] = defaultdict(list)
    for wall_id, items in to_walls.items():
        above[wall_id] += items
    for node, items in to_nodes.items():
        holders: list[Column | Wall] = [e for e in here if isinstance(e, Column) and e.node == node]
        holders += [e for e in here if isinstance(e, Wall) and node in e.polyline]
        if holders:
            above[holders[0].id] += items
            continue
        found = line_position(project, storey.id, node)
        if found is None:
            raise AnalysisInputError(
                f"{items[0].via}: nothing below at {node} on {storey.name} to carry it"
            )
        line_id, x_mm = found
        arrivals[line_id] += [(x_mm, c.source, c.force_N) for c in items]
    return above, arrivals


def _deliver(
    project: Project, order: dict[str, int], below: int, made: Sequence[Section]
) -> tuple[dict[str, list[Contribution]], dict[str, list[Contribution]]]:
    """What each section passes to the storey below: a column to its node; a wall to the
    same (or a containing) wall, else to its nodes by half the adjacent segment lengths."""
    to_nodes: dict[str, list[Contribution]] = defaultdict(list)
    to_walls: dict[str, list[Contribution]] = defaultdict(list)
    elements = {e.id: e for e in project.elements if isinstance(e, Column | Wall)}
    walls_below = [e for e in elements.values() if isinstance(e, Wall) and _spans(order, e, below)]
    for section in made:
        e = elements[section.element_id]
        via = f"{e.id} above"
        items = [Contribution(s, n, via) for s, n in section.carried()]
        if isinstance(e, Column):
            to_nodes[e.node] += items
            continue
        under = [w for w in walls_below if set(e.polyline) <= set(w.polyline)]
        if under:
            target = e if e in under else under[0]
            to_walls[target.id] += items
            continue
        for node, share in _node_shares(project, e).items():
            to_nodes[node] += [Contribution(c.source, c.force_N * share, via) for c in items]
    return to_nodes, to_walls


def _node_shares(project: Project, wall: Wall) -> dict[str, float]:
    """Each node's share of the wall: half of each segment on either side, over the length."""
    lengths = [_length(project, a, b) for a, b in pairwise(wall.polyline)]
    shares: dict[str, float] = defaultdict(float)
    for (a, b), length in zip(pairwise(wall.polyline), lengths, strict=True):
        shares[a] += length / 2 / sum(lengths)
        shares[b] += length / 2 / sum(lengths)
    return dict(shares)


def _length(project: Project, start_node: str, end_node: str) -> float:
    xy = {n.id: (n.x_mm, n.y_mm) for n in project.nodes}
    return math.dist(xy[start_node], xy[end_node])


def _wall_length(project: Project, wall: Wall) -> float:
    return sum(_length(project, a, b) for a, b in pairwise(wall.polyline))


# --- what enters in a storey -------------------------------------------------------------


def _entering(
    project: Project,
    storey: Storey,
    here: Sequence[Column | Wall],
    solved: Sequence[LineAnalysis],
    context: LineContext,
    own_weight: dict[tuple[str, str], float],
) -> dict[str, list[Contribution]]:
    found: dict[str, list[Contribution]] = defaultdict(list)
    ids = {e.id for e in here}
    for result in solved:
        for i, support in enumerate(result.reactions):
            holder = support.support.holder
            if holder.kind in ("column", "wall") and holder.element_id in ids:
                via = f"{result.line.id} support {support_label(i)}"
                found[holder.element_id] += [
                    Contribution(r.source, r.design_N, via) for r in support.by_source
                ]
    slab_storey = {e.id: e.storey_id for e in project.elements if e.kind == "slab"}
    for d in context.slabs:
        if slab_storey[d.slab_id] != storey.id:
            continue
        for share in (s for s in d.shares if s.member_id in ids):
            for s in d.sources:
                text = "self-weight" if s.key == "self_weight" else s.key
                source = Source(
                    f"{d.slab_id}.{s.key}", s.load_type, f"{d.slab_id} {text}", storey.id
                )
                force = s.pressure_N_per_mm2 * share.area_mm2
                found[share.member_id].append(Contribution(source, force, f"{d.slab_id} share"))
    types = {k.id: k.load_type for k in project.loads.cases}
    walls = {e.id: e for e in here if isinstance(e, Wall)}
    order = {s.id: i for i, s in enumerate(project.storeys)}
    top = {e.id: max(e.storey_from, e.storey_to, key=order.__getitem__) for e in walls.values()}
    for load in project.loads.applied:
        source = Source(load.id, types[load.case_id], f"{load.id} on {load.target_id}", storey.id)
        if (
            isinstance(load, AppliedPointLoad)
            and load.storey_id == storey.id
            and load.target_id in ids
        ):
            found[load.target_id].append(Contribution(source, load.value_N, "applied"))
        elif isinstance(load, LineLoad) and top.get(load.target_id) == storey.id:
            length = _wall_length(project, walls[load.target_id])
            found[load.target_id].append(
                Contribution(source, load.value_N_per_mm * length, "applied")
            )
    for e in here:
        weight = own_weight.get((e.id, storey.id), 0.0)
        source = Source(f"{e.id}.{storey.id}.self_weight", "dead", f"{e.id} self-weight", storey.id)
        found[e.id].append(Contribution(source, weight, "self-weight"))
    return {k: [c for c in v if abs(c.force_N) > ZERO_N] for k, v in found.items()}


def _merged(items: Iterable[Contribution]) -> tuple[tuple[Source, float], ...]:
    total: dict[str, float] = defaultdict(float)
    sources: dict[str, Source] = {}
    for c in items:
        sources.setdefault(c.source.key, c.source)
        total[c.source.key] += c.force_N
    return tuple((sources[k], n) for k, n in total.items())


# --- sections and their calc steps -------------------------------------------------------


def _section(
    project: Project,
    code: DesignCode,
    storey: Storey,
    e: Column | Wall,
    entering: Sequence[Contribution],
    above: Sequence[Contribution],
    is_base: bool,
) -> Section:
    kind: Kind = "column" if isinstance(e, Column) else "wall"
    length = _wall_length(project, e) if isinstance(e, Wall) else None
    carried = _merged([*entering, *above])
    imposed = {s.storey_id for s, n in carried if s.load_type == "imposed" and abs(n) > ZERO_N}
    names = {s.id: s.name for s in project.storeys}
    floors = tuple(s.id for s in reversed(project.storeys) if s.id in imposed)
    reduction = (
        code.imposed_reduction(len(floors))
        if floors and project.settings.imposed_load_reduction
        else None
    )
    draft = Section(
        e.id,
        kind,
        storey.id,
        length,
        tuple(entering),
        _per_source(above),
        floors,
        reduction.factor if reduction else 1.0,
        is_base,
        (),
    )
    steps = _steps(project, code, storey, draft, [names[f] for f in floors], reduction)
    return replace(draft, steps=tuple(steps))


def _per_source(above: Sequence[Contribution]) -> tuple[Contribution, ...]:
    """Loads from above added up per source, keeping who passed them down."""
    via = " and ".join(dict.fromkeys(c.via for c in above))
    return tuple(Contribution(s, n, via) for s, n in _merged(above))


def _label(key: str) -> str:
    """ "gk" → "Gk", "qk_reduced" → "Qk,reduced"."""
    return key.capitalize().replace("_reduced", ",reduced")


def _literal(text: str) -> str:
    """Text used as a template with no placeholders."""
    return text.replace("{", "{{").replace("}", "}}")


def _steps(
    project: Project,
    code: DesignCode,
    storey: Storey,
    s: Section,
    floor_names: Sequence[str],
    reduction: ImposedReduction | None,
) -> list[CalcStep]:
    clause = code.analysis_clauses().column_loads
    prefix = f"{s.kind}.{s.element_id}.{GROUP}.{storey.id}"

    def make(
        key: str,
        title: str,
        formula: str,
        value: float | str,
        unit: str,
        template: str = "",
        values: dict[str, float] | None = None,
        step_clause: str = clause,
        decimals: int | None = None,
    ) -> CalcStep:
        return trace.step(
            id=f"{prefix}.{key}",
            group=GROUP,
            title=title,
            clause=step_clause,
            formula=formula,
            template=template,
            values=values or {},
            value=value,
            unit=unit,
            decimals=decimals,
        )

    def kn(
        key: str,
        title: str,
        formula: str,
        value_N: float,
        template: str = "",
        values: dict[str, float] | None = None,
    ) -> CalcStep:
        return make(key, title, formula, n_to_kn(value_N), "kN", template, values)

    def note(key: str, title: str, text: str) -> CalcStep:
        return make(key, title, _literal(text), title, "-")

    def symbol(src: Source) -> str:
        return src.symbol.capitalize()

    steps = [
        kn(f"in{i + 1}", f"From {c.via}: {c.source.text} ({symbol(c.source)})", "F", c.force_N)
        for i, c in enumerate(s.entering)
    ]
    sums: dict[str, tuple[float, float]] = {}
    for sym in ("gk", "qk"):
        here = sum(c.force_N for c in s.entering if c.source.symbol == sym)
        from_above = sum(c.force_N for c in s.above if c.source.symbol == sym)
        sums[sym] = (from_above, here)
        name = sym.capitalize()
        if s.above:
            steps.append(
                kn(f"above.{sym}", f"From above ({s.above[0].via}): {name}", name, from_above)
            )
    for sym in ("gk", "qk"):
        name = sym.capitalize()
        a, h = sums[sym]
        steps.append(
            kn(
                sym,
                f"{name} at the bottom of {s.element_id} in {storey.name}",
                f"{name} = {name} from above + Σ {name} entering",
                a + h,
                template="{a} + {h}",
                values={"a": n_to_kn(a), "h": n_to_kn(h)},
            )
        )
    floor_qk, roof_qk = s.total_N("qk", roof=False), s.total_N("qk", roof=True)
    if not project.settings.imposed_load_reduction:
        steps.append(note("reduction.off", "Imposed load reduction", "Off (project setting)"))
    elif reduction is None:
        steps.append(note("reduction.none", "Imposed load reduction", "No floor imposed load"))
    else:
        steps += [
            make(
                "floors",
                "Floors carried",
                "n = storeys whose floor imposed load (not roof imposed) reaches this section",
                value=float(len(floor_names)),
                unit="-",
                template=_literal(f"n = {len(floor_names)} ({', '.join(floor_names)})"),
                step_clause=reduction.clause,
                decimals=0,
            ),
            make(
                "reduction",
                "Imposed load reduction factor",
                reduction.formula,
                value=reduction.factor,
                unit="-",
                template=_literal(reduction.substituted),
                step_clause=reduction.clause,
            ),
            note("reduction.note", "Reduced imposed load in combinations", reduction.note),
        ]
    steps.append(
        kn(
            "qk_reduced",
            f"Qk,reduced at the bottom of {s.element_id} in {storey.name}",
            "Qk,reduced = factor × Qk,floors + Qk,roof (Qk kept as well)",
            s.qk_reduced_N,
            template="{f} × {q} + {r}",
            values={"f": s.factor, "q": n_to_kn(floor_qk), "r": n_to_kn(roof_qk)},
        )
    )
    totals = (("gk", s.gk_N), ("qk", s.qk_N), ("qk_reduced", s.qk_reduced_N))
    if s.length_mm is not None:
        length_m = mm_to_m(s.length_mm)
        steps += [
            make(
                f"{key}_per_m",
                f"{_label(key)} per metre of {s.element_id}",
                "w = F / L",
                template="{F} / {L}",
                values={"F": n_to_kn(total), "L": length_m},
                value=total / s.length_mm,  # N/mm = kN/m
                unit="kN/m",
            )
            for key, total in totals
        ]
    if s.is_base:
        steps += [
            kn(
                f"base.{key}",
                f"Base reaction on the foundation: {_label(key)}",
                f"{_label(key)} at the base",
                total,
            )
            for key, total in totals
        ]
    return steps
