"""Spec 18 step 3: three beams of the 4-storey building, BS 8110 and EC2, engine against an
independent hand calculation (`hand_calc.py`), within 2 % (code-standards §3). The table
in docs/verification/beams.md is printed by `python -m verification.test_beams_4storey`
(run from engine/tests)."""

import math
from dataclasses import dataclass

import pytest

from verification import hand_calc as hc
from verification.beams_4storey import (
    CANTILEVER_mm,
    CANTILEVER_QK_kN_per_m,
    CANTILEVER_SDL_kN_per_m,
    designed,
    project,
    steps,
    value,
)

TOLERANCE = 0.02  # code-standards §3
FLAG = 0.01  # marked for the founder in the document


@dataclass(frozen=True)
class Row:
    beam: str
    code: str
    quantity: str
    unit: str
    engine: float
    hand: float

    @property
    def difference(self) -> float:
        if self.hand == 0:
            return 0.0 if self.engine == 0 else math.inf
        return (self.engine - self.hand) / abs(self.hand)


def _bars(label: str) -> tuple[int, float] | None:
    """ "3Y20" → (3, 20); "" (no arrangement fits) → None."""
    if not label:
        return None
    count, phi = label.split(label.lstrip("0123456789")[0], 1)
    return int(count), float(phi)


BS = {"patterns": hc.BS_PATTERNS, "flex": hc.bs_flexure, "shear": hc.bs_shear}
EC2 = {"patterns": hc.EC2_PATTERNS, "flex": hc.ec2_flexure, "shear": hc.ec2_shear}
LARGEST_BAR_mm = 25.0  # the setting; d where no arrangement fits uses it (engine rule)


def continuous_rows(code: str, beam: str, sides: int) -> list[Row]:
    """Span 1 (sagging, flanged), support B (hogging, rectangular) and both span-1 ends."""
    d_eng = designed(project(code))[beam]
    st = steps(d_eng)
    sections = {x.location: x.reinforcement for x in d_eng.sections}
    env = hc.envelope(hc.LineLoads(sides), hc.BS_PATTERNS if code == "BS8110" else hc.EC2_PATTERNS)
    rows: list[Row] = []

    def add(q: str, unit: str, key: str, hand: float, sign: float = 1.0) -> None:
        rows.append(Row(beam, code, q, unit, sign * value(st, key), hand))

    add("M sagging, span 1", "kN·m", "analysis.span1.M_sag", env["M_sag"])
    add("M hogging, support B", "kN·m", "analysis.supportB.M_hog", -env["M_hog"], -1.0)
    add("V at A", "kN", "analysis.span1.V_left", env["V_left"])
    add("V at B (span 1)", "kN", "analysis.span1.V_right", env["V_right"])

    span_bars = _bars(sections["span1"])
    support_bars = _bars(sections["supportB"])
    assert span_bars is not None
    d_span = hc.depth(span_bars[1])
    d_sup = hc.depth(support_bars[1] if support_bars else LARGEST_BAR_mm)
    as_span_prov = hc.bar_area(*span_bars)
    if code == "BS8110":
        lz = 0.7 * hc.SPAN_m * 1000
        bf = hc.BW_mm + lz / (10 if sides == 1 else 5)  # cl. 3.4.1.5, L / T
    else:
        l0, bi = 0.85 * hc.SPAN_m * 1000, (hc.LX_m * 1000 - hc.BW_mm) / 2
        bf = hc.BW_mm + sides * min(0.2 * bi + 0.1 * l0, 0.2 * l0, bi)  # cl. 5.3.2.1
    add("Effective flange width bf", "mm", "geometry.span1.bf", bf)

    if code == "BS8110":
        k, z, as_span = hc.bs_flexure(env["M_sag"], bf, d_span, 0.0)
        d2 = value(st, "geometry.supportB.d2")  # the engine's compression bars
        ks, zs, as_sup = hc.bs_flexure(-env["M_hog"], hc.BW_mm, d_sup, d2)
    else:
        k, z, as_span = hc.ec2_flexure(env["M_sag"], bf, d_span)
        ks, zs, as_sup = hc.ec2_flexure(-env["M_hog"], hc.BW_mm, d_sup)
    add("K, span 1", "-", "flexure.span1.K", k)
    add("z, span 1", "mm", "flexure.span1.z", z)
    add("As req, span 1", "mm²", "flexure.span1.As", as_span)
    add("K, support B", "-", "flexure.supportB.K", ks)
    add("z, support B", "mm", "flexure.supportB.z", zs)
    add("As req, support B", "mm²", "flexure.supportB.As", as_sup)

    as_sup_used = hc.bar_area(*support_bars) if support_bars else as_sup  # none fits: As,req
    if code == "BS8110":
        v, vc, asv_sv, s = hc.bs_shear(env["V_right"], d_sup, as_sup_used)
        add("v at B", "N/mm²", "shear.span1-right.v", v)
        add("vc at B", "N/mm²", "shear.span1-right.vc", vc)
        add("Asv/sv required at B", "mm²/mm", "shear.span1-right.asv_sv", asv_sv)
        add("Link spacing at B", "mm", "shear.span1-right.sv_prov", s)
        as_min = 0.0018 * hc.BW_mm * hc.H_mm  # Table 3.25, flanged, web in tension, bw/b < 0.4
        mf, allowable = hc.bs_deflection(
            env["M_sag"],
            bf,
            d_span,
            max(as_span, as_min),
            as_span_prov,
            hc.bs_flanged_basic(hc.BW_mm / bf),
        )
        add("MF tension steel", "-", "deflection.span1.mft", mf)
    else:
        vrdc, asw_s, s = hc.ec2_shear(env["V_right"], d_sup, as_sup_used)
        add("VRd,c at B", "kN", "shear.span1-right.v_rd_c", vrdc)
        add("Asw/s required at B", "mm²/mm", "shear.span1-right.asw_s", asw_s)
        add("Link spacing at B", "mm", "shear.span1-right.s_prov", s)
        fctm = 0.30 * 30 ** (2 / 3)
        as_min = max(0.26 * fctm / 500, 0.0013) * hc.BW_mm * d_span  # Expr. 9.1N, bt = bw
        ac_ref = bf * hc.HF_mm + hc.BW_mm * (d_span - hc.HF_mm)
        basic, steel, allowable = hc.ec2_deflection(
            1.3, max(as_span, as_min), as_span_prov, ac_ref, bf / hc.BW_mm
        )
        add("Basic l/d", "-", "deflection.span1.basic", basic)
        add("310/σs factor", "-", "deflection.span1.steel_factor", steel)
    add("Allowable span/d, span 1", "-", "deflection.span1.allowable", allowable)
    return rows


def cantilever_rows(code: str) -> list[Row]:
    p = project(code, cantilever=True)
    beam = next(e.id for e in p.elements if e.id not in {x.id for x in project(code).elements})
    d_eng = designed(p)[beam]
    st = steps(d_eng)
    sections = {x.location: x.reinforcement for x in d_eng.sections}
    gg, gq = hc.BS_PATTERNS.loaded if code == "BS8110" else hc.EC2_PATTERNS.loaded
    length_m = CANTILEVER_mm / 1000
    w = gg * (hc.beam_self_weight(0) + CANTILEVER_SDL_kN_per_m) + gq * CANTILEVER_QK_kN_per_m
    m, v = w * length_m**2 / 2, w * length_m  # statics at the root
    bars = _bars(sections["supportC"])
    assert bars is not None
    d = hc.depth(bars[1])
    as_prov = hc.bar_area(*bars)
    name = f"{beam} (cantilever)"
    rows = [
        Row(
            name,
            code,
            "M hogging at the root (C)",
            "kN·m",
            -value(st, "analysis.supportC.M_hog"),
            m,
        ),
        Row(name, code, "V at the root", "kN", value(st, "analysis.span3.V_left"), v),
    ]

    def add(q: str, unit: str, key: str, hand: float) -> None:
        rows.append(Row(name, code, q, unit, value(st, key), hand))

    if code == "BS8110":
        k, z, as_req = hc.bs_flexure(m, hc.BW_mm, d, 0.0)
        vv, vc, _, s = hc.bs_shear(v, d, as_prov)
        mf, allowable = hc.bs_deflection(m, hc.BW_mm, d, as_req, as_prov, 7.0)  # Table 3.9
        add("K at the root", "-", "flexure.supportC.K", k)
        add("z at the root", "mm", "flexure.supportC.z", z)
        add("As req at the root", "mm²", "flexure.supportC.As", as_req)
        add("v at the root", "N/mm²", "shear.span3-left.v", vv)
        add("vc at the root", "N/mm²", "shear.span3-left.vc", vc)
        add("Link spacing", "mm", "shear.span3-left.sv_prov", s)
        add("MF tension steel", "-", "deflection.supportC.mft", mf)
    else:
        k, z, as_req = hc.ec2_flexure(m, hc.BW_mm, d)
        vrdc, _, s = hc.ec2_shear(v, d, as_prov)
        basic, steel, allowable = hc.ec2_deflection(0.4, as_req, as_prov, hc.BW_mm * d, None)
        add("K at the root", "-", "flexure.supportC.K", k)
        add("z at the root", "mm", "flexure.supportC.z", z)
        add("As req at the root", "mm²", "flexure.supportC.As", as_req)
        add("VRd,c at the root", "kN", "shear.span3-left.v_rd_c", vrdc)
        add("Link spacing", "mm", "shear.span3-left.s_prov", s)
        add("Basic l/d", "-", "deflection.supportC.basic", basic)
        add("310/σs factor", "-", "deflection.supportC.steel_factor", steel)
    add("Allowable span/d", "-", "deflection.supportC.allowable", allowable)
    return rows


def all_rows(code: str) -> list[Row]:
    return [
        *continuous_rows(code, "B3", 2),
        *continuous_rows(code, "B1", 1),
        *cantilever_rows(code),
    ]


@pytest.mark.parametrize("code", ["BS8110", "EC2"])
def test_engine_matches_the_hand_calculation_within_2_percent(code: str) -> None:
    rows = all_rows(code)
    assert len(rows) >= 40
    off = [(r.beam, r.quantity, r.engine, r.hand) for r in rows if abs(r.difference) > TOLERANCE]
    assert not off


def table(code: str) -> str:
    lines = ["| Beam | Quantity | Unit | Engine | Hand | Diff. |", "|---|---|---|---|---|---|"]
    for r in all_rows(code):
        mark = " ⚑" if abs(r.difference) > FLAG else ""
        lines.append(
            f"| {r.beam} | {r.quantity} | {r.unit} | {r.engine:.4g} | {r.hand:.4g} "
            f"| {100 * r.difference:+.3f} %{mark} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    for c in ("BS8110", "EC2"):
        print(f"\n### {c}\n\n{table(c)}")
