"""Beam lines solved and their reactions passed down (spec 15 step 2, unit 4.2).

Loads on a line, each a separate source (never added across load types, founder): beam
self-weight, slab shares (step 1, per slab and slab source), beam line and point loads, and
the reactions of lines resting on it (keeping their original source). Each source is solved
on its own (characteristic, all spans loaded) and with every span simply supported; the
reaction passed down per support and source is the larger of the two (founder; VERIFY BS 8110
cl. 3.8.2.3, EC2 practice), and the trace shows both. Patterns (spec 03) are kept for beam
design (spec 18): dead = Σ permanent sources, imposed = Σ variable sources.
Lines resting on other lines are solved first (`beam_lines` order).
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from engine.analysis.beam_lines import BeamLine, SupportPoint, beam_lines, crossings
from engine.analysis.beam_model import (
    BeamModel,
    DistributedLoad,
    Load,
    LoadCase,
    PointLoad,
    SupportType,
)
from engine.analysis.beam_solver import reactions_many
from engine.analysis.calc_steps import analysis_steps, support_label
from engine.analysis.patterns import PatternResult, analyse_patterns
from engine.analysis.slab_distribution import SlabDistribution, distribute_slabs
from engine.calc_trace import CalcStep, trace
from engine.codes.base import DesignCode
from engine.loads.self_weight import SelfWeights, self_weights, unit_weight_kN_per_m3
from engine.model.elements import Slab
from engine.model.loads import CODE_ACTION, LineLoad, ProjectLoadType
from engine.model.loads import PointLoad as AppliedPointLoad
from engine.model.panels import detect_panels
from engine.model.project import Project
from engine.units import n_to_kn

GROUP = "loads"
# Any positive constant: reactions of a constant-EI beam do not depend on it.
RELATIVE_EI_N_MM2 = 1.0e12
SUM_ROUND_OFF = 1e-9  # share of the applied load taken as zero in the sum check


@dataclass(frozen=True)
class Source:
    key: str  # "S3.self_weight", "S3.L1", "B4.self_weight", "L7"
    load_type: ProjectLoadType
    text: str  # "S3 self-weight"
    storey_id: str  # where the load enters the structure (floors counted for reduction)

    @property
    def symbol(self) -> str:
        return "gk" if CODE_ACTION[self.load_type] == "dead" else "qk"


@dataclass(frozen=True)
class SourceReaction:
    source: Source
    continuous_N: float
    simple_N: float

    @property
    def design_N(self) -> float:
        return max(self.continuous_N, self.simple_N)


@dataclass(frozen=True)
class SupportReaction:
    support: SupportPoint
    by_source: tuple[SourceReaction, ...]


@dataclass(frozen=True)
class LineAnalysis:
    line: BeamLine
    model: BeamModel
    sources: tuple[Source, ...]
    loads: dict[str, tuple[Load, ...]]  # per source key, in span coordinates
    reactions: tuple[SupportReaction, ...]
    patterns: PatternResult
    steps: tuple[CalcStep, ...]


Arrival = tuple[float, Source, float]  # (position along the line, source, force N)


@dataclass(frozen=True)
class LineContext:
    """What every storey's beam lines need, worked out once per run."""

    beam_weight: dict[str, float]  # N/mm per beam
    slabs: tuple[SlabDistribution, ...]
    weights: SelfWeights


def line_context(project: Project, code: DesignCode) -> LineContext:
    """Panels and self-weights worked out once and shared (spec 17 step 2a)."""
    panels = {s.id: detect_panels(project, s.id) for s in project.storeys}
    weights = self_weights(project, unit_weight_kN_per_m3(project.settings, code), panels)
    beam_weight = {w.beam_id: w.line_N_per_mm for w in weights.beams}
    return LineContext(beam_weight, distribute_slabs(project, code, weights, panels), weights)


def analyse_storey(
    project: Project,
    code: DesignCode,
    storey_id: str,
    arrivals: Mapping[str, Sequence[Arrival]],
    context: LineContext,
) -> tuple[LineAnalysis, ...]:
    """The storey's beam lines, resting lines first. `arrivals` are point loads already known
    per line id (transfer columns and walls from the storey above, spec 15 step 3)."""
    known: dict[str, list[Arrival]] = defaultdict(list)
    for line_id, items in arrivals.items():
        known[line_id].extend(items)
    notes = crossings(project, storey_id)
    done: list[LineAnalysis] = []
    for line in beam_lines(project, storey_id):
        result = _analyse(
            project, code, line, context.beam_weight, context.slabs, known[line.id], notes
        )
        for reaction in result.reactions:
            holder = reaction.support.holder
            if holder.kind == "beam" and holder.element_id and holder.position_mm is not None:
                for r in reaction.by_source:
                    known[holder.element_id].append((holder.position_mm, r.source, r.design_N))
        done.append(result)
    return tuple(done)


# --- loads -------------------------------------------------------------------------------


class _Collector:
    """Loads by source in line coordinates, placed onto spans."""

    def __init__(self, line: BeamLine) -> None:
        self.xs = [s.x_mm for s in line.supports]
        self.sources: dict[str, Source] = {}
        self.loads: dict[str, list[Load]] = defaultdict(list)

    def _span(self, x_mm: float) -> tuple[int, float]:
        last = len(self.xs) - 2
        i = next((k for k in range(last, -1, -1) if self.xs[k] <= x_mm + 1e-6), 0)
        span = self.xs[i + 1] - self.xs[i]
        return i, min(max(x_mm - self.xs[i], 0.0), span)

    def point(self, source: Source, x_mm: float, force_N: float) -> None:
        self.sources.setdefault(source.key, source)
        i, a = self._span(x_mm)
        self.loads[source.key].append(PointLoad(i, a, force_N))

    def line(self, source: Source, x0: float, x1: float, w0: float, w1: float) -> None:
        if x1 < x0:
            x0, x1, w0, w1 = x1, x0, w1, w0
        if x1 - x0 <= 1e-6:
            return
        self.sources.setdefault(source.key, source)
        i, _ = self._span((x0 + x1) / 2)
        a, b = x0 - self.xs[i], x1 - self.xs[i]
        span = self.xs[i + 1] - self.xs[i]
        self.loads[source.key].append(DistributedLoad(i, max(a, 0.0), min(b, span), w0, w1))


def _collect(
    project: Project,
    line: BeamLine,
    beam_weight: dict[str, float],
    slabs: Sequence[SlabDistribution],
    arrivals: Sequence[Arrival],
) -> _Collector:
    c = _Collector(line)
    types = {k.id: k.load_type for k in project.loads.cases}
    on_line = {b.beam_id: b for b in line.beams}
    for b in line.beams:
        w = beam_weight[b.beam_id]
        c.line(
            Source(f"{b.beam_id}.self_weight", "dead", f"{b.beam_id} self-weight", line.storey_id),
            b.start_x_mm,
            b.end_x_mm,
            w,
            w,
        )
    for d in slabs:
        for share in (s for s in d.shares if s.member_id in on_line):
            b = on_line[share.member_id]
            for s in d.sources:
                text = "self-weight" if s.key == "self_weight" else s.key
                source = Source(
                    f"{d.slab_id}.{s.key}", s.load_type, f"{d.slab_id} {text}", line.storey_id
                )
                p = s.pressure_N_per_mm2
                for piece in share.pieces:
                    c.line(
                        source,
                        b.x_mm(piece.start_mm),
                        b.x_mm(piece.end_mm),
                        p * piece.width_start_mm,
                        p * piece.width_end_mm,
                    )
    # a line load on a cantilever slab runs along its free edge: to the slab's beam
    edge_of = {
        e.id: e.boundary[0] for e in project.elements if isinstance(e, Slab) and e.cantilever
    }
    for load in project.loads.applied:
        on_edge = isinstance(load, LineLoad) and load.target_id in edge_of
        target = on_line.get(edge_of[load.target_id] if on_edge else load.target_id)
        if target is None:
            continue
        text = f"{load.id} on {target.beam_id}"
        if on_edge:
            text = f"{load.id} on {load.target_id} free edge, to {target.beam_id}"
        source = Source(load.id, types[load.case_id], text, line.storey_id)
        if isinstance(load, LineLoad):
            w = load.value_N_per_mm
            c.line(source, target.start_x_mm, target.end_x_mm, w, w)
        elif isinstance(load, AppliedPointLoad) and load.position_mm is not None:
            c.point(source, target.x_mm(load.position_mm), load.value_N)
    for x_mm, source, force_N in arrivals:
        c.point(source, x_mm, force_N)
    return c


# --- reactions ---------------------------------------------------------------------------


def _simple(model: BeamModel, loads: Sequence[Load]) -> list[float]:
    """Reactions with every span simply supported (a span with a free end: all to its root)."""
    r = [0.0] * len(model.supports)
    for load in loads:
        i, span = load.span_index, model.spans_mm[load.span_index]
        if isinstance(load, PointLoad):
            total, at = load.force_N, load.position_mm
        else:
            w0, w1 = load.load_start_N_per_mm, load.load_end_N_per_mm
            total = (w0 + w1) / 2 * (load.end_mm - load.start_mm)
            if w0 + w1 == 0:
                continue
            at = load.start_mm + (load.end_mm - load.start_mm) * (w0 + 2 * w1) / (3 * (w0 + w1))
        if model.supports[i + 1] == SupportType.FREE:
            r[i] += total
        elif model.supports[i] == SupportType.FREE:
            r[i + 1] += total
        else:
            r[i + 1] += total * at / span
            r[i] += total * (span - at) / span
    return r


def _total_N(loads: Sequence[Load]) -> float:
    return sum(
        load.force_N
        if isinstance(load, PointLoad)
        else (load.load_start_N_per_mm + load.load_end_N_per_mm) / 2 * (load.end_mm - load.start_mm)
        for load in loads
    )


def _analyse(
    project: Project,
    code: DesignCode,
    line: BeamLine,
    beam_weight: dict[str, float],
    slabs: Sequence[SlabDistribution],
    arrivals: Sequence[Arrival],
    notes: Sequence[tuple[str, str, str]],
) -> LineAnalysis:
    c = _collect(project, line, beam_weight, slabs, arrivals)
    model = BeamModel(line.spans_mm, tuple(s.support for s in line.supports), RELATIVE_EI_N_MM2)
    sources = tuple(c.sources.values())
    loads = {k: tuple(v) for k, v in c.loads.items()}
    per_support: list[list[SourceReaction]] = [[] for _ in line.supports]
    solved = reactions_many(model, [LoadCase(s.key, loads[s.key]) for s in sources])
    for source, continuous in zip(sources, solved, strict=True):
        simple = _simple(model, loads[source.key])
        for i, reaction in enumerate(continuous):
            if line.supports[i].support != SupportType.FREE:
                per_support[i].append(SourceReaction(source, reaction.force_N, simple[i]))
    reactions = tuple(
        SupportReaction(s, tuple(rs)) for s, rs in zip(line.supports, per_support, strict=True)
    )
    dead = LoadCase("dead", tuple(x for s in sources if s.symbol == "gk" for x in loads[s.key]))
    imposed = LoadCase(
        "imposed", tuple(x for s in sources if s.symbol == "qk" for x in loads[s.key])
    )
    patterns = analyse_patterns(model, dead, imposed, code)
    beam_ids = {b.beam_id for b in line.beams}
    steps = (
        *_assumption_steps(line, code, [n for n in notes if beam_ids & {n[0], n[1]}]),
        *_load_steps(line, model, sources, loads),
        *_reaction_steps(line, reactions, code),
        *_sum_steps(line, sources, loads, reactions, code),
        *analysis_steps(line.id, model, dead, imposed, patterns, code),
    )
    return LineAnalysis(line, model, sources, loads, reactions, patterns, steps)


# --- calc steps --------------------------------------------------------------------------


def _id(line: BeamLine, key: str) -> str:
    return f"beam.{line.id}.{GROUP}.{key}"


def _statement(line: BeamLine, key: str, title: str, clause: str, text: str) -> CalcStep:
    return trace.step(
        id=_id(line, key),
        group=GROUP,
        title=title,
        clause=clause,
        formula=text,
        template="",
        values={},
        value=title,
        unit="-",
    )


def _holder_text(s: SupportPoint) -> str:
    h = s.holder
    return f"{h.kind} {h.element_id}" if h.element_id else h.kind


def _assumption_steps(
    line: BeamLine, code: DesignCode, notes: Sequence[tuple[str, str, str]]
) -> list[CalcStep]:
    clauses = code.analysis_clauses()
    held = ", ".join(
        f"{support_label(i)} on {_holder_text(s)}" for i, s in enumerate(line.supports)
    )
    steps = [
        _statement(
            line,
            "assumption.supports",
            "Supports",
            clauses.elastic_analysis,
            f"Pinned supports, no frame action; beam-on-beam supports simple: {held}",
        ),
        _statement(
            line,
            "assumption.reactions",
            "Reactions passed down",
            clauses.column_loads,
            "Per source: the larger of the continuous (all spans loaded) and the simply "
            "supported reaction",
        ),
    ]
    steps += [
        _statement(
            line,
            f"assumption.crossing.{node}",
            "Crossing beams",
            clauses.elastic_analysis,
            f"{a} and {b} cross at {node} with no column: analysed as independent",
        )
        for a, b, node in notes
    ]
    return steps


def _kn_step(
    line: BeamLine,
    key: str,
    title: str,
    clause: str,
    formula: str,
    template: str,
    values: dict[str, float],
    value_N: float,
) -> CalcStep:
    return trace.step(
        id=_id(line, key),
        group=GROUP,
        title=title,
        clause=clause,
        formula=formula,
        template=template,
        values=values,
        value=n_to_kn(value_N),
        unit="kN",
    )


def _load_steps(
    line: BeamLine, model: BeamModel, sources: Sequence[Source], loads: dict[str, tuple[Load, ...]]
) -> list[CalcStep]:
    steps = []
    clause = "Loads on the beam line (from the model)"
    for i in range(model.span_count):
        totals: dict[str, list[tuple[str, float]]] = {"gk": [], "qk": []}
        for s in sources:
            total = _total_N([x for x in loads[s.key] if x.span_index == i])
            if total == 0:
                continue
            totals[s.symbol].append((s.key, total))
            steps.append(
                _kn_step(
                    line,
                    f"span{i + 1}.{s.key}",
                    f"Span {i + 1}: {s.text} ({s.symbol.capitalize()})",
                    clause,
                    "F = load on the span",
                    "",
                    {},
                    total,
                )
            )
        for symbol, kind in (("gk", "permanent"), ("qk", "variable")):
            if totals[symbol]:
                terms = {f"F{k}": n_to_kn(v) for k, (_, v) in enumerate(totals[symbol])}
                steps.append(
                    _kn_step(
                        line,
                        f"span{i + 1}.{symbol}",
                        f"Span {i + 1}: {symbol.capitalize()} total",
                        clause,
                        f"{symbol} = Σ {kind} sources",
                        " + ".join("{" + k + "}" for k in terms),
                        terms,
                        sum(v for _, v in totals[symbol]),
                    )
                )
    return steps


def _reaction_steps(
    line: BeamLine, reactions: Sequence[SupportReaction], code: DesignCode
) -> list[CalcStep]:
    clause = code.analysis_clauses().column_loads
    steps = []
    for i, support in enumerate(reactions):
        for r in support.by_source:
            values = {"c": n_to_kn(r.continuous_N), "s": n_to_kn(r.simple_N)}
            steps.append(
                _kn_step(
                    line,
                    f"reaction.{support_label(i)}.{r.source.key}",
                    f"R at {support_label(i)} ({_holder_text(support.support)}) "
                    f"from {r.source.text} ({r.source.symbol.capitalize()})",
                    clause,
                    "R = max(R continuous, R simply supported)",
                    "max({c}, {s})",
                    values,
                    r.design_N,
                )
            )
    return steps


def _sum_steps(
    line: BeamLine,
    sources: Sequence[Source],
    loads: dict[str, tuple[Load, ...]],
    reactions: Sequence[SupportReaction],
    code: DesignCode,
) -> list[CalcStep]:
    steps = []
    for s in sources:
        applied = _total_N(loads[s.key])
        passed = sum(r.design_N for sr in reactions for r in sr.by_source if r.source.key == s.key)
        if abs(passed - applied) <= SUM_ROUND_OFF * abs(applied):
            passed = applied
        steps.append(
            trace.step(
                id=_id(line, f"sum.{s.key}"),
                group=GROUP,
                title=f"All of {s.text} ({s.symbol.capitalize()}) passed to the supports",
                clause=code.analysis_clauses().column_loads,
                formula="Σ R ≥ Σ F",
                template="{R} ≥ {F}; excess {E} kN",
                values={
                    "R": n_to_kn(passed),
                    "F": n_to_kn(applied),
                    "E": n_to_kn(passed - applied),
                },
                value=n_to_kn(passed),
                unit="kN",
                limit=n_to_kn(applied),
                comparator=">=",
            )
        )
    return steps
