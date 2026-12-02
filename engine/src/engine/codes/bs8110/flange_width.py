"""BS 8110 effective flange width of a beam in sagging (spec 18 step 1a).

BS 8110-1 cl. 3.4.1.5 (VERIFY): T-beam bw + lz/5, L-beam bw + lz/10, or the actual flange
width if less; lz is the distance between points of zero moment, taken as the effective span
for a simply supported beam and 0.7 × the effective span for a continuous beam (VERIFY).
"""

from engine.calc_trace import CalcStep, trace
from engine.codes.base import FlangeWidth, FlangeWidthInput

# VERIFY: BS 8110-1 cl. 3.4.1.5, lz = 0.7 × effective span for continuous beams
LZ_CONTINUOUS_RATIO = 0.7
T_BEAM_DIVISOR = 5.0  # VERIFY: cl. 3.4.1.5(a), bw + lz/5
L_BEAM_DIVISOR = 10.0  # VERIFY: cl. 3.4.1.5(b), bw + lz/10
GROUP = "geometry"


def flange_width(flange: FlangeWidthInput, clause: str) -> FlangeWidth:
    """`clause` is the code's printed cl. 3.4.1.5 (edition included)."""
    prefix = f"beam.{flange.element_id}.{GROUP}.{flange.location}"
    continuous = flange.span_type != "simply_supported"
    ratio = LZ_CONTINUOUS_RATIO if continuous else 1.0
    lz = ratio * flange.span_mm
    tee = len(flange.outstands_mm) == 2
    divisor = T_BEAM_DIVISOR if tee else L_BEAM_DIVISOR
    by_rule = flange.bw_mm + lz / divisor
    actual = flange.bw_mm + sum(flange.outstands_mm)
    bf = min(by_rule, actual)
    kind = "T" if tee else "L"
    outstands = " + ".join(f"{{b{i}}}" for i in range(len(flange.outstands_mm)))
    steps: list[CalcStep] = [
        trace.step(
            id=f"{prefix}.lz",
            group=GROUP,
            title="Distance between points of zero moment lz",
            clause=clause,
            formula="lz = 0.7 × L (continuous)" if continuous else "lz = L (simply supported)",
            template="lz = {r} × {L}" if continuous else "lz = {L}",
            values={"r": ratio, "L": flange.span_mm},
            value=lz,
            unit="mm",
        ),
        trace.step(
            id=f"{prefix}.bf_rule",
            group=GROUP,
            title=f"Flange width by rule ({kind}-beam)",
            clause=clause,
            formula=f"bf = bw + lz/{divisor:g}",
            template=f"bf = {{bw}} + {{lz}}/{divisor:g}",
            values={"bw": flange.bw_mm, "lz": lz},
            value=by_rule,
            unit="mm",
        ),
        trace.step(
            id=f"{prefix}.bf_actual",
            group=GROUP,
            title="Actual flange width (half the clear distance to the next beam each side)",
            clause=clause,
            formula="bf,actual = bw + Σ bi",
            template="bf,actual = {bw} + " + outstands,
            values={"bw": flange.bw_mm} | {f"b{i}": b for i, b in enumerate(flange.outstands_mm)},
            value=actual,
            unit="mm",
        ),
        trace.step(
            id=f"{prefix}.bf",
            group=GROUP,
            title="Effective flange width (sagging)",
            clause=clause,
            formula="bf = min(bf by rule, bf,actual)",
            template="bf = min({a}, {b})",
            values={"a": by_rule, "b": actual},
            value=bf,
            unit="mm",
        ),
    ]
    return FlangeWidth(bf, tuple(steps))
