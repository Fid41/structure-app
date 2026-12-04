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
from engine.analysis.peaks import (
    end_shears,
    hogging_peaks,
    is_zero,
    moment_scale,
    sagging_peak,
)
from engine.calc_trace import CalcStep, trace
from engine.calc_trace.format import format_number
from engine.codes.base import DesignCode
from engine.units import mm_to_m, n_per_mm_to_kn_per_m, n_to_kn, nmm_to_knm

GROUP = "analysis"


def analysis_steps(
    element_id: str,
    model: BeamModel,
    dead: LoadCase,
    imposed: LoadCase,
    result: PatternResult,
    code: DesignCode,
    element_kind: str = "beam",
) -> tuple[CalcStep, ...]:
    """Calc steps for one beam's analysis. `dead` and `imposed` are the characteristic
    load cases that `result` was analysed with (`analyse_patterns`)."""
    if not element_id.strip():
        raise AnalysisInputError("element_id must not be empty")
    if len(result.spans) != model.span_count or len(result.reactions) != len(model.supports):
        raise AnalysisInputError("pattern result does not match the beam model")
    prefix = f"{element_kind}.{element_id}.{GROUP}"
    clauses = {a.name: a.clause for a in result.arrangements}
    return (
        *_assumption_steps(prefix, model, code),
        *_load_steps(prefix, model, dead, imposed, result),
        *(_sagging_step(prefix, env, clauses, moment_scale(result)) for env in result.spans),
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


def _sagging_step(
    prefix: str, env: SpanEnvelope, clauses: dict[str, str], scale: float
) -> CalcStep:
    peak = sagging_peak(env, scale)
    span = env.span_index + 1
    if peak is None:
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
        clause=clauses[peak.case],
        formula="M_sag = max M(x) over all arrangements",
        template=f"at x = {{x}} m from the left support; governing: {_literal(peak.case)}",
        values={"x": mm_to_m(peak.x_mm)},
        value=nmm_to_knm(peak.moment_Nmm),
        unit="kN·m",
    )


def _hogging_steps(
    prefix: str, model: BeamModel, result: PatternResult, clauses: dict[str, str]
) -> tuple[CalcStep, ...]:
    steps: list[CalcStep] = []
    for peak in hogging_peaks(result):
        label = support_label(peak.support_index)
        steps.append(
            trace.step(
                id=f"{prefix}.support{label}.M_hog",
                group=GROUP,
                title=f"Maximum hogging moment at support {label}",
                clause=clauses[peak.case],
                formula="M_hog = min M over all arrangements (hogging negative)",
                template=f"governing: {_literal(peak.case)}",
                values={},
                value=nmm_to_knm(peak.moment_Nmm),
                unit="kN·m",
            )
        )
    return tuple(steps)


def _shear_steps(
    prefix: str, model: BeamModel, result: PatternResult, clauses: dict[str, str]
) -> tuple[CalcStep, ...]:
    steps: list[CalcStep] = []
    for shear in end_shears(result):
        span = shear.span_index + 1
        label = support_label(shear.support_index)
        steps.append(
            trace.step(
                id=f"{prefix}.span{span}.V_{shear.end}",
                group=GROUP,
                title=f"Maximum shear, span {span} at support {label}",
                clause=clauses[shear.case],
                formula="V = max |V| over all arrangements",
                template=f"governing: {_literal(shear.case)}",
                values={},
                value=n_to_kn(shear.magnitude_N),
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
        if env.force_min_N < 0 and not is_zero(env.force_min_N, scale):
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
