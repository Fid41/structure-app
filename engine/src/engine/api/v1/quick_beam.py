"""POST /api/v1/quick/beam: analyse and design one beam (spec 05 step 1).

Display units (kN, kN·m, m) are converted to N and mm here and nowhere else.
"""

import re
from dataclasses import replace

from fastapi import APIRouter, HTTPException

from engine.analysis.calc_steps import support_label
from engine.analysis.errors import AnalysisInputError
from engine.analysis.patterns import PatternResult
from engine.calc_trace.errors import CalcTraceError
from engine.calc_trace.schemas import DesignResultModel
from engine.codes import get_code
from engine.codes.base import CodeSettings, DesignCode
from engine.codes.ec2 import EC2
from engine.codes.errors import DesignCodeError
from engine.design.beam_geometry import Flange
from engine.design.errors import DesignInputError
from engine.design.quick_beam import (
    QuickBeamInput,
    QuickBeamResult,
    QuickPointLoad,
    SectionSummary,
    design_quick_beam,
)
from engine.design.quick_beam_codes import BS8110BeamInputs, EC2BeamInputs, QuickBeamCode
from engine.detailing.bars import BAR_DIAMETERS_MM, BarArrangement
from engine.units import kn_per_m_to_n_per_mm, kn_to_n, m_to_mm, mm_to_m, n_to_kn, nmm_to_knm

from . import quick_beam_diagram as diagram
from .quick_beam_schemas import (
    AnalysisSummary,
    CriticalPointOut,
    QuickBeamRequest,
    QuickBeamResponse,
    ReactionOut,
    SectionOut,
    SpanEnvelopeOut,
)

router = APIRouter(prefix="/quick")

_BAR_LABEL = re.compile(r"([1-9][0-9]*)([RYHT])([1-9][0-9]*)")


@router.post("/beam", response_model=QuickBeamResponse)
def post_quick_beam(request: QuickBeamRequest) -> QuickBeamResponse:
    """Analyse the beam for the code's load arrangements and design it to BS 8110 or EC2.

    Returns 422 with a message when the beam cannot be analysed or designed as entered.
    """
    code, beam, result = run_quick_beam(request)
    _, code_short = beam.code_inputs.header_labels(code)
    return QuickBeamResponse(
        element_id=request.element_id,
        code=code.name,
        edition=code.edition,
        code_label=code_short,
        combination_rule=code.combination_rule if isinstance(code, EC2) else None,
        analysis=_analysis(result.analysis, request.spans_m),
        sections=[section_out(s) for s in result.sections],
        design=DesignResultModel.from_domain(result.design),
    )


def run_quick_beam(
    request: QuickBeamRequest,
) -> tuple[DesignCode, QuickBeamInput, QuickBeamResult]:
    """Design the beam as requested (shared by the calc sheet endpoint). Raises a 422
    HTTPException with the message when it cannot be analysed or designed as entered."""
    try:
        settings = CodeSettings(
            edition=None if request.edition is None else request.edition.value,
            combination_rule=(
                None if request.combination_rule is None else request.combination_rule.value
            ),
        )
        code = get_code(request.code, settings)
        beam = to_input(request, code)
        return code, beam, design_quick_beam(beam)
    except (AnalysisInputError, DesignInputError, CalcTraceError, DesignCodeError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def _code_inputs(request: QuickBeamRequest) -> QuickBeamCode:
    """The code's material fields (present: checked by `QuickBeamRequest`)."""
    if request.code == "EC2":
        assert request.fck_MPa and request.fyk_MPa and request.fywk_MPa
        inputs = EC2BeamInputs(request.fck_MPa, request.fyk_MPa, request.fywk_MPa)
        if request.delta_c_dev_mm is not None:
            inputs = replace(inputs, delta_c_dev_mm=request.delta_c_dev_mm)
        if request.supports_brittle_partitions is not None:
            inputs = replace(
                inputs, supports_brittle_partitions=request.supports_brittle_partitions
            )
        return inputs
    assert request.fcu_MPa and request.fy_MPa and request.fyv_MPa and request.exposure
    return BS8110BeamInputs(request.fcu_MPa, request.fy_MPa, request.fyv_MPa, request.exposure)


def to_input(request: QuickBeamRequest, code: DesignCode) -> QuickBeamInput:
    flange = request.flange
    code_inputs = _code_inputs(request)
    prefix = code_inputs.section_materials().bar_prefix(request.bar_mark)
    return QuickBeamInput(
        element_id=request.element_id,
        spans_mm=tuple(m_to_mm(s) for s in request.spans_m),
        supports=tuple(request.supports),
        b_mm=request.b_mm,
        h_mm=request.h_mm,
        flange=None if flange is None else Flange(flange.bf_mm, flange.hf_mm, flange.kind),
        cover_mm=request.cover_mm,
        link_diameter_mm=request.link_diameter_mm,
        link_legs=request.link_legs,
        aggregate_mm=request.aggregate_mm,
        main_bar_diameter_mm=request.main_bar_diameter_mm,
        dead_udl_N_per_mm=tuple(kn_per_m_to_n_per_mm(w) for w in request.dead_udl_kN_per_m),
        imposed_udl_N_per_mm=tuple(kn_per_m_to_n_per_mm(w) for w in request.imposed_udl_kN_per_m),
        point_loads=tuple(
            QuickPointLoad(
                p.span_index, m_to_mm(p.position_m), kn_to_n(p.dead_kN), kn_to_n(p.imposed_kN)
            )
            for p in request.point_loads
        ),
        include_self_weight=request.include_self_weight,
        concrete_unit_weight_kN_per_m3=(
            code.concrete_unit_weight_kN_per_m3
            if request.concrete_unit_weight_kN_per_m3 is None
            else request.concrete_unit_weight_kN_per_m3
        ),
        code=code,
        code_inputs=code_inputs,
        min_main_bar_mm=request.min_main_bar_mm,
        bar_mark=request.bar_mark,
        tension_bars={
            location: _bars(location, label, prefix)
            for location, label in request.tension_bars.items()
        },
    )


def _bars(location: str, label: str, expected_prefix: str) -> BarArrangement:
    """Parse "3Y25" into 3 bars of 25 mm; the letter must be the beam's bar label letter
    (the bar mark, or "R" for BS 8110 mild steel), the size a stock size."""
    match = _BAR_LABEL.fullmatch(label)
    if match is None:
        raise DesignInputError(f"tension_bars.{location}: {label!r} is not like '3Y25'")
    count, prefix, diameter = match.groups()
    if prefix != expected_prefix:
        raise DesignInputError(
            f"tension_bars.{location}: {label!r} must use {expected_prefix} "
            "(the bar mark; R only for BS 8110 mild steel)"
        )
    if float(diameter) not in BAR_DIAMETERS_MM:
        sizes = ", ".join(f"{d:g}" for d in BAR_DIAMETERS_MM)
        raise DesignInputError(f"tension_bars.{location}: bar size {diameter} not in {sizes}")
    return BarArrangement(int(count), float(diameter))


def _analysis(result: PatternResult, spans_m: list[float]) -> AnalysisSummary:
    spans_mm = [m_to_mm(span) for span in spans_m]
    starts_mm = diagram.span_starts_mm(spans_mm)
    return AnalysisSummary(
        arrangements=[a.name for a in result.arrangements],
        spans=[
            SpanEnvelopeOut(
                span_index=env.span_index,
                length_m=spans_m[env.span_index],
                x_start_m=mm_to_m(starts_mm[env.span_index]),
                x_m=[mm_to_m(x) for x in env.x_mm],
                moment_max_kNm=[nmm_to_knm(m) for m in env.moment_max_Nmm],
                moment_min_kNm=[nmm_to_knm(m) for m in env.moment_min_Nmm],
                shear_max_kN=[n_to_kn(v) for v in env.shear_max_N],
                shear_min_kN=[n_to_kn(v) for v in env.shear_min_N],
                critical_points=[
                    CriticalPointOut(
                        x_m=mm_to_m(p.x_mm),
                        moment_max_kNm=nmm_to_knm(p.moment_max_Nmm),
                        moment_min_kNm=nmm_to_knm(p.moment_min_Nmm),
                        moment_max_case=p.moment_max_case,
                        moment_min_case=p.moment_min_case,
                    )
                    for p in env.critical_points
                ],
                moment_plot=diagram.moment_plot(env, starts_mm[env.span_index]),
                shear_plot=diagram.shear_plot(env, starts_mm[env.span_index]),
            )
            for env in result.spans
        ],
        reactions=[
            ReactionOut(
                support=support_label(r.support_index),
                force_max_kN=n_to_kn(r.force_max_N),
                force_min_kN=n_to_kn(r.force_min_N),
                force_max_case=r.force_max_case,
                force_min_case=r.force_min_case,
            )
            for r in result.reactions
        ],
        peaks=diagram.peaks(result, spans_mm),
    )


def section_out(summary: SectionSummary) -> SectionOut:
    shear = summary.kind == "shear"
    value = n_to_kn(summary.design_value) if shear else nmm_to_knm(summary.design_value)
    return SectionOut(
        location=summary.location,
        kind=summary.kind,
        design_value=value,
        unit="kN" if shear else "kN·m",
        d_mm=summary.d_mm,
        reinforcement=summary.reinforcement,
        status=summary.status,
        nominal=summary.nominal,
    )
