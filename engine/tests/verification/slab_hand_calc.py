"""Independent hand calculation of the spec 19 step 3c verification slabs
(docs/verification/slabs.md). Nothing here calls the engine's analysis or design: the
Table 3.14/3.15 coefficients are typed again from docs/verification/bs8110-tables.md (the
founder's copy), one-way moments come from the three-moment equation with each code's pattern
loading, sections from the code formulas (`hand_calc.bs_flexure` / `ec2_flexure`, also
independent). The only inputs taken from the engine are its bar choices (they set d and
As,prov), stated as such in the document.

Units: kN, m for loads and moments (per metre width); N, mm for sections (b = 1000 mm).
"""

import math
from dataclasses import dataclass

from verification.hand_calc import bs_flexure, ec2_flexure

GAMMA_kN_per_m3 = 24.0
B_mm = 1000.0
COVER_mm = 25.0
BEAM_B_mm = 230.0  # supporting beams (project default size)

# --- BS 8110-1 Tables 3.14 / 3.15 (bs8110-tables.md), the cases used here ---------------
RATIOS = (1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.75, 2.0)
# case: (βsx at a continuous edge, βsx mid-span, βsy continuous edge, βsy mid-span)
T314 = {
    3: (
        (0.039, 0.049, 0.056, 0.062, 0.068, 0.073, 0.082, 0.089),
        (0.030, 0.036, 0.042, 0.047, 0.051, 0.055, 0.062, 0.067),
        0.037,
        0.028,
    ),
    4: (
        (0.047, 0.056, 0.063, 0.069, 0.074, 0.078, 0.087, 0.093),
        (0.036, 0.042, 0.047, 0.051, 0.055, 0.059, 0.065, 0.070),
        0.045,
        0.034,
    ),
}
# case: (βvx continuous, βvx discontinuous, βvy continuous, βvy discontinuous); None: no such edge
T315 = {
    3: (
        (0.36, 0.40, 0.44, 0.47, 0.49, 0.51, 0.55, 0.59),
        (0.24, 0.27, 0.29, 0.31, 0.32, 0.34, 0.36, 0.38),
        0.36,
        None,
    ),
    4: (
        (0.40, 0.44, 0.47, 0.50, 0.52, 0.54, 0.57, 0.60),
        (0.26, 0.29, 0.31, 0.33, 0.34, 0.35, 0.38, 0.40),
        0.40,
        0.26,
    ),
}


def interpolate(values: tuple[float, ...], ratio: float) -> float:
    """Linear in ly/lx between the table columns."""
    for (r0, v0), (r1, v1) in zip(
        zip(RATIOS, values, strict=True), zip(RATIOS[1:], values[1:], strict=True), strict=False
    ):
        if r0 <= ratio <= r1:
            return v0 + (v1 - v0) * (ratio - r0) / (r1 - r0)
    raise ValueError(ratio)


def n_bs(gk: float, qk: float) -> float:
    return 1.4 * gk + 1.6 * qk  # Table 2.1


def n_ec2(gk: float, qk: float) -> float:
    return 1.35 * gk + 1.5 * qk  # EN 1990 Expr. (6.10), UK NA


def gk_of(h_mm: float, finishes: float) -> float:
    return h_mm / 1000 * GAMMA_kN_per_m3 + finishes


# --- two-way panels -----------------------------------------------------------------------


@dataclass(frozen=True)
class Panel:
    case: int
    lx_m: float
    ly_m: float
    h_mm: float
    gk: float
    qk: float
    continuous_long_edges: int


def panel_moments(p: Panel, n: float) -> dict[str, float]:
    r = p.ly_m / p.lx_m
    edge_x, mid_x, edge_y, mid_y = T314[p.case]
    lx2 = p.lx_m**2
    return {
        "Msx": interpolate(mid_x, r) * n * lx2,
        "Msx,edge": interpolate(edge_x, r) * n * lx2,  # at a continuous long edge
        "Msy": mid_y * n * lx2,
        "Msy,edge": edge_y * n * lx2,  # at a continuous short edge
    }


def panel_shears(p: Panel, n: float) -> dict[str, float]:
    r = p.ly_m / p.lx_m
    vx_cont, vx_disc, vy_cont, vy_disc = T315[p.case]
    out = {"Vx,cont": interpolate(vx_cont, r) * n * p.lx_m}
    out["Vx,disc"] = interpolate(vx_disc, r) * n * p.lx_m
    out["Vy,cont"] = vy_cont * n * p.lx_m
    if vy_disc is not None:
        out["Vy,disc"] = vy_disc * n * p.lx_m
    return out


def outer_d(h: float, phi: float) -> float:
    return h - COVER_mm - phi / 2


def inner_d(h: float, phi_outer: float, phi: float) -> float:
    return h - COVER_mm - phi_outer - phi / 2


def bs_slab_vc(d: float, as_prov: float, fcu: float = 30) -> float:
    """Table 3.8 without links: depth factor not less than 0.67."""
    rho = min(100 * as_prov / (B_mm * d), 3)
    depth = max((400 / d) ** 0.25, 0.67)
    return float(0.79 * rho ** (1 / 3) * depth / 1.25 * (min(fcu, 40) / 25) ** (1 / 3))


def ec2_vrdc_kN(d: float, as_prov: float, fck: float = 30) -> float:
    """EN 1992-1-1 cl. 6.2.2(1): VRd,c per metre, k ≤ 2, ρl ≤ 0.02, vmin."""
    k = min(1 + math.sqrt(200 / d), 2)
    rho = min(as_prov / (B_mm * d), 0.02)
    vmin = 0.035 * k**1.5 * math.sqrt(fck)
    return float(max(0.18 / 1.5 * k * (100 * rho * fck) ** (1 / 3), vmin) * B_mm * d / 1e3)


def bs_allowable(
    m_kNm: float, d: float, as_req: float, as_prov: float, continuous: bool, fy: float = 460
) -> float:
    """Table 3.9 basic (20 simply supported, 26 continuous) × Table 3.10 MFt (Amd 3: 5/8)."""
    basic = 26.0 if continuous else 20.0
    fs = 5 / 8 * fy * as_req / as_prov
    mft = min(0.55 + (477 - fs) / (120 * (0.9 + m_kNm * 1e6 / (B_mm * d**2))), 2.0)
    return basic * mft


def ec2_allowable(
    as_req: float, d: float, as_prov: float, k_factor: float, fck: float = 30, fyk: float = 500
) -> float:
    """Expr. (7.16a/b) with ρ' = 0, × 310/σs = 500/(fyk As,req/As,prov) ≤ 1.5, ≤ 40K."""
    rho0, rho = math.sqrt(fck) * 1e-3, as_req / (B_mm * d)
    if rho <= rho0:
        basic = k_factor * (
            11 + 1.5 * math.sqrt(fck) * rho0 / rho + 3.2 * math.sqrt(fck) * (rho0 / rho - 1) ** 1.5
        )
    else:
        basic = k_factor * (11 + 1.5 * math.sqrt(fck) * rho0 / rho)
    steel = min(500 / (fyk * as_req / as_prov), 1.5)
    return float(min(basic * steel, 40 * k_factor))


def bs_as_min(h: float) -> float:
    return 0.0013 * B_mm * h  # Table 3.25, fy 460


def ec2_as_min(d: float, fck: float = 30, fyk: float = 500) -> float:
    fctm = 0.30 * fck ** (2 / 3)
    return float(max(0.26 * fctm / fyk, 0.0013) * B_mm * d)  # Expr. (9.1N)


def flexure(code: str, m_kNm: float, d: float) -> tuple[float, float, float]:
    if code == "BS8110":
        return bs_flexure(m_kNm, B_mm, d, 0.0)
    return ec2_flexure(m_kNm, B_mm, d)


# --- one-way chain: three spans, pinned, UDL per span (three-moment equation) ------------


def three_span_moments(spans: tuple[float, ...], w: tuple[float, ...]) -> tuple[float, float]:
    """Support moments MB, MC (hogging negative) of three pinned spans with UDLs."""
    l1, l2, l3 = spans
    a11, a12, b1 = 2 * (l1 + l2), l2, -(w[0] * l1**3 + w[1] * l2**3) / 4
    a21, a22, b2 = l2, 2 * (l2 + l3), -(w[1] * l2**3 + w[2] * l3**3) / 4
    det = a11 * a22 - a12 * a21
    return (b1 * a22 - a12 * b2) / det, (a11 * b2 - a21 * b1) / det


def span_actions(length: float, w: float, m_left: float, m_right: float) -> dict[str, float]:
    """Largest sagging moment and end shears of a span with end moments (statics)."""
    v_left = w * length / 2 + (m_right - m_left) / length
    x = v_left / w
    return {
        "M_sag": m_left + v_left * x - w * x**2 / 2,
        "V_left": v_left,
        "V_right": w * length - v_left,
    }


def chain_envelope(
    spans: tuple[float, ...], gk: tuple[float, ...], qk: tuple[float, ...], code: str
) -> dict[str, float]:
    """Pattern loading: BS 8110 cl. 3.2.1.2.2 (all spans 1.4G + 1.6Q; alternate spans loaded,
    others 1.0G); EC2 UK NA (all spans and alternate spans loaded 1.35G + 1.5Q, unloaded spans
    1.35G)."""
    g_full, q_full, g_off = (1.4, 1.6, 1.0) if code == "BS8110" else (1.35, 1.5, 1.35)
    patterns = ((1, 1, 1), (1, 0, 1), (0, 1, 0))
    out: dict[str, float] = {}
    for p in patterns:
        w = tuple(
            g_full * g + q_full * q if on else g_off * g for g, q, on in zip(gk, qk, p, strict=True)
        )
        mb, mc = three_span_moments(spans, w)
        ends = ((0.0, mb), (mb, mc), (mc, 0.0))
        found = {"M_B": -mb, "M_C": -mc}
        for i, (length, wi, (ml, mr)) in enumerate(zip(spans, w, ends, strict=True), start=1):
            for key, v in span_actions(length, wi, ml, mr).items():
                found[f"span{i}.{key}"] = v
        for key, v in found.items():
            out[key] = max(out.get(key, -math.inf), v)
    return out


# --- cantilever slab and its back span ----------------------------------------------------


def cantilever_leff(code: str, projection_mm: float, h_mm: float) -> float:
    """BS 8110 cl. 3.4.1.4: projection + b/2; EC2 cl. 5.3.2.2(1): ln + min(h/2, t/2)."""
    if code == "BS8110":
        return projection_mm + BEAM_B_mm / 2
    return projection_mm + min(h_mm / 2, BEAM_B_mm / 2)


def cantilever_root(code: str, leff_m: float, gk: float, qk: float, parapet_gk: float) -> float:
    """M = n leff²/2 + γG P leff (the parapet at the tip), kN·m/m."""
    g, q = (1.4, 1.6) if code == "BS8110" else (1.35, 1.5)
    return (g * gk + q * qk) * leff_m**2 / 2 + g * parapet_gk * leff_m


def back_span(m_root: float, back_gk: float, length_m: float) -> tuple[float, float]:
    """Back slab simply supported over L at its favourable dead load (γG,inf = 1.0, imposed
    0) with the cantilever moment at the beam: far reaction R and the length over which the
    back slab hogs (top steel), measured from the beam."""
    w = 1.0 * back_gk
    r = w * length_m / 2 - m_root / length_m
    return r, (length_m - 2 * r / w) if r > 0 else length_m
