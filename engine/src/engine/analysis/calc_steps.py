"""Analysis calc steps printed at the top of every beam calc sheet (spec 03 step 3).

Summarises a `PatternResult`: the analysis assumptions, the design load on each span in
each arrangement, the peak sagging moment per span, the peak hogging moment per support,
the end shears per span and the reactions. Results steps cite the clause of the
governing arrangement's pattern rule.

Values are shown in kN, kN·m and m (converted with `engine.units`); the envelope itself
stays in N and mm. Signs follow `beam_solver`: sagging positive, hogging negative.
"""

from string import ascii_uppercase

from engine.analysis.beam_model import (
    BeamModel,
    DistributedLoad,
    Load,
    LoadCase,
    PointLoad,
    SupportType,
)
from engine.analysis.errors import AnalysisInputError
from engine.analysis.patterns import PatternResult, SpanEnvelope
from engine.calc_trace import CalcStep, trace
from engine.calc_trace.format import format_number
from engine.codes.base import DesignCode
from engine.units import mm_to_m, n_per_mm_to_kn_per_m, n_to_kn, nmm_to_knm

GROUP = "analysis"
# Numerical round-off, not an engineering limit: results smaller than this × the largest
# result of the same kind count as zero (e.g. -1e-10 N·mm at a pinned end).
ZERO_RATIO = 1e-9


def analysis_steps(
    element_id: str,
    model: BeamModel,
    dead: LoadCase,
    imposed: LoadCase,
    result: PatternResult,
    code: DesignCode,
) -> tuple[CalcStep, ...]:
    """Calc steps for one beam's analysis. `dead` and `imposed` are the characteristic
    load cases that `result` was analysed with (`analyse_patterns`)."""
    if not element_id.strip():
        raise AnalysisInputError("element_id must not be empty")
    if len(result.spans) != model.span_count or len(result.reactions) != len(model.supports):
        raise AnalysisInputError("pattern result does not match the beam model")
    prefix = f"beam.{element_id}.{GROUP}"
    clauses = {a.name: a.clause for a in result.arrangements}
    return (
        *_assumption_steps(prefix, model, code),
        *_load_steps(prefix, model, dead, imposed, result),
        *(_sagging_step(prefix, env, clauses, _moment_scale(result)) for env in result.spans),
        *_hogging_steps(prefix, model, result, clauses),
        *_shear_steps(prefix, model, result, clauses),
        *_reaction_steps(prefix, model, result, clauses),
    )


def support_label(support_index: int) -> str:
    """A, B, C, ... then S27, S28, ... for very long beams."""
    if support_index < len(ascii_uppercase):
        return ascii_uppercase[support_index]
    return f"S{support_index + 1}"


def _literal(text: str) -> str:
    """Text that passes through a step template unchanged."""
    return text.replace("{", "{{").replace("}", "}}")


def _zero(value: float, scale: float) -> bool:
    return abs(value) <= ZERO_RATIO * scale


def _statement(prefix: str, key: str, title: str, clause: str, text: str, value: str) -> CalcStep:
    return trace.step(
        id=f"{prefix}.{key}",
        group=GROUP,
        title=title,
        clause=clause,
        formula=text,
        template="",
        values={},
        value=value,
        unit="-",
    )


def _assumption_steps(prefix: str, model: BeamModel, code: DesignCode) -> tuple[CalcStep, ...]:
    clauses = code.analysis_clauses()
    if isinstance(model.ei_N_mm2, tuple):
        largest = max(model.ei_N_mm2)
        ratios = " : ".join(format_number(ei / largest) for ei in model.ei_N_mm2)
        stiffness = f"EI constant along each span; relative EI per span {ratios}"
        stiffness_value = "constant EI per span"
    else:
        stiffness = "EI constant along each span and the same for every span"
        stiffness_value = "constant EI"
    supports = ", ".join(f"{support_label(i)} {s.value}" for i, s in enumerate(model.supports))
    return (
        _statement(
            prefix,
            "assumption.method",
            "Analysis method",
            clauses.elastic_analysis,
            "Linear elastic analysis of the continuous beam (direct stiffness method)",
            "linear elastic",
        ),
        _statement(
            prefix,
            "assumption.redistribution",
            "Moment redistribution",
            clauses.redistribution,
            "No moment redistribution: elastic moments are used for design",
            "none",
        ),
        _statement(
            prefix,
            "assumption.stiffness",
            "Flexural stiffness",
            clauses.elastic_analysis,
            stiffness,
            stiffness_value,
        ),
        _statement(
            prefix,
            "assumption.supports",
            "Support conditions",
            clauses.elastic_analysis,
            f"Supports: {supports}",
            supports,
        ),
    )


def _on_span(case: LoadCase, span_index: int) -> tuple[Load, ...]:
    return tuple(item for item in case.loads if item.span_index == span_index)


def _is_full_udl(item: Load, span_mm: float) -> bool:
    return (
        isinstance(item, DistributedLoad)
        and item.start_mm == 0
        and item.end_mm == span_mm
        and item.load_start_N_per_mm == item.load_end_N_per_mm
    )


def _resultant_N(item: Load) -> float:
    if isinstance(item, PointLoad):
        return item.force_N
    return 0.5 * (item.load_start_N_per_mm + item.load_end_N_per_mm) * (item.end_mm - item.start_mm)


def _load_steps(
    prefix: str, model: BeamModel, dead: LoadCase, imposed: LoadCase, result: PatternResult
) -> tuple[CalcStep, ...]:
    steps: list[CalcStep] = []
    for a, arrangement in enumerate(result.arrangements):
        for s, span_mm in enumerate(model.spans_mm):
            dead_on, imposed_on = _on_span(dead, s), _on_span(imposed, s)
            udl_only = all(_is_full_udl(item, span_mm) for item in dead_on + imposed_on)
            g_factor, q_factor = arrangement.dead_factors[s], arrangement.imposed_factors[s]
            if udl_only:
                gk = n_per_mm_to_kn_per_m(sum(_resultant_N(i) for i in dead_on) / span_mm)
                qk = n_per_mm_to_kn_per_m(sum(_resultant_N(i) for i in imposed_on) / span_mm)
                symbols, unit = ("w", "gk", "qk"), "kN/m"
            else:
                gk = n_to_kn(sum(_resultant_N(i) for i in dead_on))
                qk = n_to_kn(sum(_resultant_N(i) for i in imposed_on))
                symbols, unit = ("F", "Gk", "Qk"), "kN"
            total, g_sym, q_sym = symbols
            steps.append(
                trace.step(
                    id=f"{prefix}.arrangement{a + 1}.span{s + 1}.load",
                    group=GROUP,
                    title=f"Design load on span {s + 1}: {arrangement.name}",
                    clause=arrangement.clause,
                    formula=f"{total} = γG × {g_sym} + γQ × {q_sym}",
                    template=f"{total} = {{gG}} × {{gk}} + {{gQ}} × {{qk}}",
                    values={"gG": g_factor, "gk": gk, "gQ": q_factor, "qk": qk},
                    value=g_factor * gk + q_factor * qk,
                    unit=unit,
                )
            )
    return tuple(steps)


def _moment_scale(result: PatternResult) -> float:
    return max(abs(m) for env in result.spans for m in (*env.moment_max_Nmm, *env.moment_min_Nmm))


def _sagging_step(
    prefix: str, env: SpanEnvelope, clauses: dict[str, str], scale: float
) -> CalcStep:
    candidates = [
        *zip(env.moment_max_Nmm, env.x_mm, env.moment_max_case, strict=True),
        *((p.moment_max_Nmm, p.x_mm, p.moment_max_case) for p in env.critical_points),
    ]
    peak_Nmm, x_mm, case = max(candidates, key=lambda c: c[0])  # ties keep the first
    span = env.span_index + 1
    if peak_Nmm <= 0 or _zero(peak_Nmm, scale):
        return _statement(
            prefix,
            f"span{span}.M_sag",
            f"Maximum sagging moment, span {span}",
            next(iter(clauses.values())),
            "No sagging moment in any arrangement: the span hogs throughout",
            "none",
        )
    return trace.step(
        id=f"{prefix}.span{span}.M_sag",
        group=GROUP,
        title=f"Maximum sagging moment, span {span}",
        clause=clauses[case],
        formula="M_sag = max M(x) over all arrangements",
        template=f"at x = {{x}} m from the left support; governing: {_literal(case)}",
        values={"x": mm_to_m(x_mm)},
        value=nmm_to_knm(peak_Nmm),
        unit="kN·m",
    )


def _hogging_steps(
    prefix: str, model: BeamModel, result: PatternResult, clauses: dict[str, str]
) -> tuple[CalcStep, ...]:
    steps: list[CalcStep] = []
    scale = _moment_scale(result)
    for i in range(len(model.supports)):
        sides = []
        if i > 0:
            left = result.spans[i - 1]
            sides.append((left.moment_min_Nmm[-1], left.moment_min_case[-1]))
        if i < model.span_count:
            right = result.spans[i]
            sides.append((right.moment_min_Nmm[0], right.moment_min_case[0]))
        hog_Nmm, case = min(sides, key=lambda c: c[0])
        if hog_Nmm >= 0 or _zero(hog_Nmm, scale):
            continue  # no hogging here (pinned end support or free tip)
        label = support_label(i)
        steps.append(
            trace.step(
                id=f"{prefix}.support{label}.M_hog",
                group=GROUP,
                title=f"Maximum hogging moment at support {label}",
                clause=clauses[case],
                formula="M_hog = min M over all arrangements (hogging negative)",
                template=f"governing: {_literal(case)}",
                values={},
                value=nmm_to_knm(hog_Nmm),
                unit="kN·m",
            )
        )
    return tuple(steps)


def _shear_steps(
    prefix: str, model: BeamModel, result: PatternResult, clauses: dict[str, str]
) -> tuple[CalcStep, ...]:
    steps: list[CalcStep] = []
    scale = max(abs(v) for env in result.spans for v in (*env.shear_max_N, *env.shear_min_N))
    for env in result.spans:
        span = env.span_index + 1
        for end, k, support in (("left", 0, env.span_index), ("right", -1, env.span_index + 1)):
            largest_N, case = max(
                (abs(env.shear_max_N[k]), env.shear_max_case[k]),
                (abs(env.shear_min_N[k]), env.shear_min_case[k]),
                key=lambda c: c[0],
            )
            if _zero(largest_N, scale):
                continue  # free cantilever tip
            label = support_label(support)
            steps.append(
                trace.step(
                    id=f"{prefix}.span{span}.V_{end}",
                    group=GROUP,
                    title=f"Maximum shear, span {span} at support {label}",
                    clause=clauses[case],
                    formula="V = max |V| over all arrangements",
                    template=f"governing: {_literal(case)}",
                    values={},
                    value=n_to_kn(largest_N),
                    unit="kN",
                )
            )
    return tuple(steps)


def _reaction_steps(
    prefix: str, model: BeamModel, result: PatternResult, clauses: dict[str, str]
) -> tuple[CalcStep, ...]:
    steps: list[CalcStep] = []
    scale = max(abs(f) for env in result.reactions for f in (env.force_max_N, env.force_min_N))
    for env, support in zip(result.reactions, model.supports, strict=True):
        if support is SupportType.FREE:
            continue
        label = support_label(env.support_index)
        steps.append(
            trace.step(
                id=f"{prefix}.support{label}.R_max",
                group=GROUP,
                title=f"Maximum reaction at support {label}",
                clause=clauses[env.force_max_case],
                formula="R_max = max R over all arrangements (upward positive)",
                template=f"governing: {_literal(env.force_max_case)}",
                values={},
                value=n_to_kn(env.force_max_N),
                unit="kN",
            )
        )
        if env.force_min_N < 0 and not _zero(env.force_min_N, scale):
            steps.append(
                trace.step(
                    id=f"{prefix}.support{label}.R_min",
                    group=GROUP,
                    title=f"Minimum reaction at support {label} (uplift)",
                    clause=clauses[env.force_min_case],
                    formula="R_min = min R over all arrangements (negative is uplift)",
                    template=f"governing: {_literal(env.force_min_case)}",
                    values={},
                    value=n_to_kn(env.force_min_N),
                    unit="kN",
                )
            )
    return tuple(steps)
