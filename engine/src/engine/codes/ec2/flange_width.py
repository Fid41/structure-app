"""EC2 effective flange width of a beam in sagging (spec 18 step 1a).

EN 1992-1-1 cl. 5.3.2.1 (VERIFY): beff = Σ beff,i + bw ≤ b (Expr. 5.7), with
beff,i = 0.2 bi + 0.1 l0 ≤ 0.2 l0 (Expr. 5.7a) and beff,i ≤ bi (Expr. 5.7b); l0 from Fig. 5.2:
the span for a simply supported beam, 0.85 l1 for an end span, 0.7 l2 for an interior span
(VERIFY). bi is half the clear distance to the next beam.
"""

from engine.calc_trace import CalcStep, trace
from engine.codes.base import FlangeWidth, FlangeWidthInput, SpanType

# VERIFY: EN 1992-1-1 Fig. 5.2, l0 as a share of the span
L0_RATIO: dict[SpanType, float] = {"simply_supported": 1.0, "end": 0.85, "interior": 0.7}
BI_COEFFICIENT = 0.2  # VERIFY: Expr. (5.7a), 0.2 bi
L0_COEFFICIENT = 0.1  # VERIFY: Expr. (5.7a), 0.1 l0
L0_CAP_COEFFICIENT = 0.2  # VERIFY: Expr. (5.7a), beff,i ≤ 0.2 l0
GROUP = "geometry"


def flange_width(flange: FlangeWidthInput, clause: str) -> FlangeWidth:
    """`clause` is the code's printed cl. 5.3.2.1 (National Annex included)."""
    prefix = f"beam.{flange.element_id}.{GROUP}.{flange.location}"
    ratio = L0_RATIO[flange.span_type]
    l0 = ratio * flange.span_mm
    steps: list[CalcStep] = [
        trace.step(
            id=f"{prefix}.l0",
            group=GROUP,
            title=f"Distance between points of zero moment l0 ({flange.span_type} span)",
            clause=clause,
            formula=f"l0 = {ratio:g} × l",
            template="l0 = {r} × {l}",
            values={"r": ratio, "l": flange.span_mm},
            value=l0,
            unit="mm",
        )
    ]
    widths = []
    for i, bi in enumerate(flange.outstands_mm, start=1):
        rule = BI_COEFFICIENT * bi + L0_COEFFICIENT * l0
        beff_i = min(rule, L0_CAP_COEFFICIENT * l0, bi)
        widths.append(beff_i)
        steps.append(
            trace.step(
                id=f"{prefix}.beff_{i}",
                group=GROUP,
                title=f"Flange outstand beff,{i} (bi = half the clear distance to the next beam)",
                clause=clause,
                formula="beff,i = min(0.2 bi + 0.1 l0, 0.2 l0, bi)",
                template="beff,i = min(0.2 × {bi} + 0.1 × {l0}, 0.2 × {l0}, {bi})",
                values={"bi": bi, "l0": l0},
                value=beff_i,
                unit="mm",
            )
        )
    beff = flange.bw_mm + sum(widths)
    terms = " + ".join(f"{{e{i}}}" for i in range(len(widths)))
    steps.append(
        trace.step(
            id=f"{prefix}.bf",
            group=GROUP,
            title="Effective flange width (sagging)",
            clause=clause,
            formula="beff = bw + Σ beff,i ≤ b",
            template="beff = {bw} + " + terms,
            values={"bw": flange.bw_mm} | {f"e{i}": w for i, w in enumerate(widths)},
            value=beff,
            unit="mm",
        )
    )
    return FlangeWidth(beff, tuple(steps))
