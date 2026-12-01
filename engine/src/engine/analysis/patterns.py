"""Pattern loading and envelopes for continuous beams (spec 03 §2, unit 2.2).

The design code supplies the load arrangements (`DesignCode.beam_load_arrangements`);
this module only applies them: it scales the dead and imposed load cases span by span,
solves each arrangement and takes the envelope at every station and support.

Stations alone can miss a peak that falls between them, so each span also has critical
points: every zero-shear point of every arrangement and every point load position. All
arrangements are evaluated exactly there (segments.py), so the largest and smallest
moments over stations and critical points are the true extremes of the envelope.

Signs follow `beam_solver`: sagging moment positive, hogging negative; reaction force
positive upward (a negative minimum is uplift).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from operator import gt, lt

from engine.analysis.beam_model import BeamModel, Load, LoadCase, PointLoad
from engine.analysis.beam_solver import (
    MERGE_TOLERANCE_RATIO,
    MIN_STATIONS_PER_SPAN,
    CaseResult,
    solve_many,
)
from engine.analysis.errors import AnalysisInputError
from engine.analysis.segments import moment_at, zero_shear_points
from engine.codes.base import DesignCode, LoadArrangement

POINT_LOAD_SOURCE = "point load"
ZERO_SHEAR_SOURCE = "zero shear"


@dataclass(frozen=True)
class CriticalPoint:
    """Envelope moment at a position where some arrangement may peak between stations.

    `sources` says why the point is here, e.g. "zero shear: all spans loaded" or
    "point load".
    """

    x_mm: float
    moment_max_Nmm: float
    moment_min_Nmm: float
    moment_max_case: str
    moment_min_case: str
    sources: tuple[str, ...]


@dataclass(frozen=True)
class SpanEnvelope:
    """Max and min moment and shear at each station of one span, with the governing
    arrangement name for each value."""

    span_index: int
    x_mm: tuple[float, ...]
    moment_max_Nmm: tuple[float, ...]
    moment_min_Nmm: tuple[float, ...]
    shear_max_N: tuple[float, ...]
    shear_min_N: tuple[float, ...]
    moment_max_case: tuple[str, ...]
    moment_min_case: tuple[str, ...]
    shear_max_case: tuple[str, ...]
    shear_min_case: tuple[str, ...]
    critical_points: tuple[CriticalPoint, ...]  # sorted by x


@dataclass(frozen=True)
class ReactionEnvelope:
    """Max and min vertical reaction at one support, with the governing arrangements."""

    support_index: int
    force_max_N: float
    force_min_N: float
    force_max_case: str
    force_min_case: str


@dataclass(frozen=True)
class PatternResult:
    """All arrangements, their results (same order) and the envelope over them."""

    arrangements: tuple[LoadArrangement, ...]
    cases: tuple[CaseResult, ...]
    spans: tuple[SpanEnvelope, ...]
    reactions: tuple[ReactionEnvelope, ...]


def analyse_patterns(
    model: BeamModel,
    dead: LoadCase,
    imposed: LoadCase,
    code: DesignCode,
    stations_per_span: int = MIN_STATIONS_PER_SPAN,
) -> PatternResult:
    """Solve every load arrangement the code requires and envelope the results.

    `dead` and `imposed` hold characteristic (unfactored) loads; the arrangement factors
    are applied per span.
    """
    model.check_case(dead)
    model.check_case(imposed)
    arrangements = code.beam_load_arrangements(model.span_count)
    if not arrangements:
        raise AnalysisInputError(f"{code.name} returned no load arrangements")
    for arrangement in arrangements:
        if arrangement.span_count != model.span_count:
            raise AnalysisInputError(
                f"arrangement {arrangement.name!r} has {arrangement.span_count} spans, "
                f"the beam has {model.span_count}"
            )
    combined = [combine(dead, imposed, arrangement) for arrangement in arrangements]
    cases = solve_many(model, combined, stations_per_span)
    return PatternResult(
        arrangements=arrangements,
        cases=cases,
        spans=tuple(
            _span_envelope(cases, s, _point_load_positions(s, dead, imposed))
            for s in range(model.span_count)
        ),
        reactions=tuple(_reaction_envelope(cases, i) for i in range(len(model.supports))),
    )


def combine(dead: LoadCase, imposed: LoadCase, arrangement: LoadArrangement) -> LoadCase:
    """One factored load case: every load times its span's factor in the arrangement."""
    loads = tuple(
        _scaled(item, arrangement.dead_factors[item.span_index]) for item in dead.loads
    ) + tuple(_scaled(item, arrangement.imposed_factors[item.span_index]) for item in imposed.loads)
    return LoadCase(arrangement.name, tuple(item for item in loads if not _is_zero(item)))


def _scaled(item: Load, factor: float) -> Load:
    if isinstance(item, PointLoad):
        return replace(item, force_N=item.force_N * factor)
    return replace(
        item,
        load_start_N_per_mm=item.load_start_N_per_mm * factor,
        load_end_N_per_mm=item.load_end_N_per_mm * factor,
    )


def _is_zero(item: Load) -> bool:
    if isinstance(item, PointLoad):
        return item.force_N == 0
    return item.load_start_N_per_mm == 0 and item.load_end_N_per_mm == 0


def _extreme(
    values: Sequence[tuple[float, str]], better: Callable[[float, float], bool]
) -> tuple[float, str]:
    """The extreme (value, case name); ties keep the earliest arrangement."""
    best = values[0]
    for candidate in values[1:]:
        if better(candidate[0], best[0]):
            best = candidate
    return best


def _station_extremes(
    columns: Sequence[Sequence[float]], names: Sequence[str], better: Callable[[float, float], bool]
) -> tuple[tuple[float, ...], tuple[str, ...]]:
    """Per station, the extreme over cases. `columns[c][k]` is case c at station k."""
    picks = [
        _extreme([(column[k], name) for column, name in zip(columns, names, strict=True)], better)
        for k in range(len(columns[0]))
    ]
    return tuple(v for v, _ in picks), tuple(n for _, n in picks)


def _point_load_positions(span_index: int, *cases: LoadCase) -> tuple[float, ...]:
    return tuple(
        item.position_mm
        for case in cases
        for item in case.loads
        if isinstance(item, PointLoad) and item.span_index == span_index
    )


def _critical_points(
    cases: tuple[CaseResult, ...], span_index: int, point_loads_mm: tuple[float, ...]
) -> tuple[CriticalPoint, ...]:
    candidates = [(x, POINT_LOAD_SOURCE) for x in point_loads_mm]
    for case in cases:
        source = f"{ZERO_SHEAR_SOURCE}: {case.case_name}"
        candidates += [(x, source) for x in zero_shear_points(case.spans[span_index].segments)]
    span_mm = cases[0].spans[span_index].x_mm[-1]
    tolerance_mm = MERGE_TOLERANCE_RATIO * span_mm
    merged: list[tuple[float, list[str]]] = []
    for x, source in sorted(candidates):
        if merged and x - merged[-1][0] <= tolerance_mm:
            if source not in merged[-1][1]:
                merged[-1][1].append(source)
        else:
            merged.append((x, [source]))
    points: list[CriticalPoint] = []
    for x, sources in merged:
        values = [(moment_at(case.spans[span_index].segments, x), case.case_name) for case in cases]
        m_max, max_case = _extreme(values, gt)
        m_min, min_case = _extreme(values, lt)
        points.append(CriticalPoint(x, m_max, m_min, max_case, min_case, tuple(sources)))
    return tuple(points)


def _span_envelope(
    cases: tuple[CaseResult, ...], span_index: int, point_loads_mm: tuple[float, ...]
) -> SpanEnvelope:
    # Stations are identical for every case (beam_solver), so values align by index.
    names = [case.case_name for case in cases]
    moments = [case.spans[span_index].moment_Nmm for case in cases]
    shears = [case.spans[span_index].shear_N for case in cases]
    m_max, m_max_case = _station_extremes(moments, names, gt)
    m_min, m_min_case = _station_extremes(moments, names, lt)
    v_max, v_max_case = _station_extremes(shears, names, gt)
    v_min, v_min_case = _station_extremes(shears, names, lt)
    return SpanEnvelope(
        span_index=span_index,
        x_mm=cases[0].spans[span_index].x_mm,
        moment_max_Nmm=m_max,
        moment_min_Nmm=m_min,
        shear_max_N=v_max,
        shear_min_N=v_min,
        moment_max_case=m_max_case,
        moment_min_case=m_min_case,
        shear_max_case=v_max_case,
        shear_min_case=v_min_case,
        critical_points=_critical_points(cases, span_index, point_loads_mm),
    )


def _reaction_envelope(cases: tuple[CaseResult, ...], support_index: int) -> ReactionEnvelope:
    values = [(case.reactions[support_index].force_N, case.case_name) for case in cases]
    force_max, max_case = _extreme(values, gt)
    force_min, min_case = _extreme(values, lt)
    return ReactionEnvelope(
        support_index=support_index,
        force_max_N=force_max,
        force_min_N=force_min,
        force_max_case=max_case,
        force_min_case=min_case,
    )
