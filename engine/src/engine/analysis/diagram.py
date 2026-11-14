"""BMD/SFD plot data and peak labels (spec 05 step 3, moved here in spec 06 step 2b).

Plot series with x from the beam's left end, in kN·m / kN / m, and peak labels made by the
shared display formatter. One source for the calc panel diagrams (via the API, which only
converts these records) and the PDF calc sheet. Peaks come from `analysis.peaks`, the same
source as the analysis calc steps.
"""

from dataclasses import dataclass
from itertools import accumulate
from typing import Literal

from engine.analysis.calc_steps import support_label
from engine.analysis.patterns import PatternResult, SpanEnvelope
from engine.analysis.peaks import EndShear, end_shears, hogging_peaks, moment_scale, sagging_peak
from engine.calc_trace.display import value_text
from engine.units import mm_to_m, n_to_kn, nmm_to_knm

PeakKind = Literal["moment", "shear"]
PeakUnit = Literal["kN·m", "kN"]


@dataclass(frozen=True)
class MomentPoint:
    """One BMD plot point; x from the beam's left end."""

    x_m: float
    moment_max_kNm: float
    moment_min_kNm: float


@dataclass(frozen=True)
class ShearPoint:
    """One SFD plot point (a station); x from the beam's left end."""

    x_m: float
    shear_max_kN: float
    shear_min_kN: float


@dataclass(frozen=True)
class Peak:
    """A labelled BMD/SFD peak; x from the beam's left end, `label` e.g.
    "168.5 kN·m @ 2.57 m". The same peaks as the analysis steps."""

    kind: PeakKind
    location: str
    x_m: float
    value: float
    unit: PeakUnit
    label: str


def span_starts_mm(spans_mm: list[float]) -> list[float]:
    """Position of each span's left support from the beam's left end."""
    return [0.0, *accumulate(spans_mm)][: len(spans_mm)]


def moment_plot(env: SpanEnvelope, start_mm: float) -> list[MomentPoint]:
    """Stations and critical points in x order, so the curve passes through every peak."""
    points = [
        *zip(env.x_mm, env.moment_max_Nmm, env.moment_min_Nmm, strict=True),
        *((p.x_mm, p.moment_max_Nmm, p.moment_min_Nmm) for p in env.critical_points),
    ]
    points.sort(key=lambda p: p[0])  # stable: a station stays before a coincident point
    return [
        MomentPoint(mm_to_m(start_mm + x), nmm_to_knm(m_max), nmm_to_knm(m_min))
        for x, m_max, m_min in points
    ]


def shear_plot(env: SpanEnvelope, start_mm: float) -> list[ShearPoint]:
    return [
        ShearPoint(mm_to_m(start_mm + x), n_to_kn(v_max), n_to_kn(v_min))
        for x, v_max, v_min in zip(env.x_mm, env.shear_max_N, env.shear_min_N, strict=True)
    ]


def _peak(kind: PeakKind, location: str, x_mm: float, value: float, unit: PeakUnit) -> Peak:
    x_m = mm_to_m(x_mm)
    label = f"{value_text(value, unit)} {unit} @ {value_text(x_m, 'm')} m"
    return Peak(kind=kind, location=location, x_m=x_m, value=value, unit=unit, label=label)


def peaks(result: PatternResult, spans_mm: list[float]) -> list[Peak]:
    """Peak sagging per span, peak hogging per support, largest |V| per support."""
    starts = span_starts_mm(spans_mm)
    supports_mm = [*starts, starts[-1] + spans_mm[-1]]
    scale = moment_scale(result)
    out: list[Peak] = []
    for env in result.spans:
        sag = sagging_peak(env, scale)
        if sag is not None:
            location = f"span{sag.span_index + 1}"
            x = starts[sag.span_index] + sag.x_mm
            out.append(_peak("moment", location, x, nmm_to_knm(sag.moment_Nmm), "kN·m"))
    for hog in hogging_peaks(result):
        location = f"support{support_label(hog.support_index)}"
        x = supports_mm[hog.support_index]
        out.append(_peak("moment", location, x, nmm_to_knm(hog.moment_Nmm), "kN·m"))
    by_support: dict[int, EndShear] = {}
    for shear in end_shears(result):  # ties keep the first (left) side
        best = by_support.get(shear.support_index)
        if best is None or shear.magnitude_N > best.magnitude_N:
            by_support[shear.support_index] = shear
    for index, shear in sorted(by_support.items()):
        location = f"support{support_label(index)}"
        out.append(_peak("shear", location, supports_mm[index], n_to_kn(shear.shear_N), "kN"))
    return out
