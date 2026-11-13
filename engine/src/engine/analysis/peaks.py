"""Peak results of a pattern-loading envelope (spec 03 step 3, spec 05 step 3).

One source for the peaks that the analysis calc steps print and the BMD/SFD labels show, so
the two can never disagree: the maximum sagging moment per span (stations and critical
points), the maximum hogging moment per support, and the largest |V| at each supported span
end. Signs follow `beam_solver`: sagging positive, hogging negative, V = dM/dx.
"""

from dataclasses import dataclass
from typing import Literal

from engine.analysis.patterns import PatternResult, SpanEnvelope

# Numerical round-off, not an engineering limit: results smaller than this × the largest
# result of the same kind count as zero (e.g. -1e-10 N·mm at a pinned end).
ZERO_RATIO = 1e-9

SpanEnd = Literal["left", "right"]


@dataclass(frozen=True)
class SaggingPeak:
    """Largest sagging moment in a span; `x_mm` from the span's left support."""

    span_index: int
    x_mm: float
    moment_Nmm: float
    case: str


@dataclass(frozen=True)
class HoggingPeak:
    """Largest hogging moment (negative) over both sides of a support."""

    support_index: int
    moment_Nmm: float
    case: str


@dataclass(frozen=True)
class EndShear:
    """Largest |V| at one end of a span. `shear_N` keeps the envelope sign."""

    span_index: int
    end: SpanEnd
    support_index: int
    shear_N: float
    case: str

    @property
    def magnitude_N(self) -> float:
        return abs(self.shear_N)


def is_zero(value: float, scale: float) -> bool:
    return abs(value) <= ZERO_RATIO * scale


def moment_scale(result: PatternResult) -> float:
    return max(abs(m) for env in result.spans for m in (*env.moment_max_Nmm, *env.moment_min_Nmm))


def shear_scale(result: PatternResult) -> float:
    return max(abs(v) for env in result.spans for v in (*env.shear_max_N, *env.shear_min_N))


def sagging_peak(env: SpanEnvelope, scale: float) -> SaggingPeak | None:
    """The span's peak sagging moment, or None if the span never sags."""
    candidates = [
        *zip(env.moment_max_Nmm, env.x_mm, env.moment_max_case, strict=True),
        *((p.moment_max_Nmm, p.x_mm, p.moment_max_case) for p in env.critical_points),
    ]
    peak_Nmm, x_mm, case = max(candidates, key=lambda c: c[0])  # ties keep the first
    if peak_Nmm <= 0 or is_zero(peak_Nmm, scale):
        return None
    return SaggingPeak(env.span_index, x_mm, peak_Nmm, case)


def hogging_peaks(result: PatternResult) -> tuple[HoggingPeak, ...]:
    """Peak hogging moment at every support that hogs (none at a pinned end or free tip)."""
    peaks: list[HoggingPeak] = []
    scale = moment_scale(result)
    span_count = len(result.spans)
    for i in range(span_count + 1):
        sides = []
        if i > 0:
            left = result.spans[i - 1]
            sides.append((left.moment_min_Nmm[-1], left.moment_min_case[-1]))
        if i < span_count:
            right = result.spans[i]
            sides.append((right.moment_min_Nmm[0], right.moment_min_case[0]))
        hog_Nmm, case = min(sides, key=lambda c: c[0])
        if hog_Nmm < 0 and not is_zero(hog_Nmm, scale):
            peaks.append(HoggingPeak(i, hog_Nmm, case))
    return tuple(peaks)


def end_shears(result: PatternResult) -> tuple[EndShear, ...]:
    """Largest |V| at each span end, skipping zero-shear ends (a free cantilever tip)."""
    shears: list[EndShear] = []
    scale = shear_scale(result)
    for env in result.spans:
        ends: tuple[tuple[SpanEnd, int, int], ...] = (
            ("left", 0, env.span_index),
            ("right", -1, env.span_index + 1),
        )
        for end, k, support in ends:
            shear_N, case = max(
                (env.shear_max_N[k], env.shear_max_case[k]),
                (env.shear_min_N[k], env.shear_min_case[k]),
                key=lambda c: abs(c[0]),
            )
            if not is_zero(shear_N, scale):
                shears.append(EndShear(env.span_index, end, support, shear_N, case))
    return tuple(shears)
