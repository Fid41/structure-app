"""BMD/SFD data for the quick beam response (spec 05 step 3).

The plot series and peak labels are made in `analysis.diagram` (shared with the PDF calc
sheet); this module only converts them into the API models.
"""

from engine.analysis import diagram
from engine.analysis.patterns import PatternResult, SpanEnvelope

from .quick_beam_schemas import MomentPointOut, PeakOut, ShearPointOut

span_starts_mm = diagram.span_starts_mm


def moment_plot(env: SpanEnvelope, start_mm: float) -> list[MomentPointOut]:
    return [
        MomentPointOut(x_m=p.x_m, moment_max_kNm=p.moment_max_kNm, moment_min_kNm=p.moment_min_kNm)
        for p in diagram.moment_plot(env, start_mm)
    ]


def shear_plot(env: SpanEnvelope, start_mm: float) -> list[ShearPointOut]:
    return [
        ShearPointOut(x_m=p.x_m, shear_max_kN=p.shear_max_kN, shear_min_kN=p.shear_min_kN)
        for p in diagram.shear_plot(env, start_mm)
    ]


def peaks(result: PatternResult, spans_mm: list[float]) -> list[PeakOut]:
    return [
        PeakOut(
            kind=p.kind, location=p.location, x_m=p.x_m, value=p.value, unit=p.unit, label=p.label
        )
        for p in diagram.peaks(result, spans_mm)
    ]
