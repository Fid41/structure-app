"""Independent hand calculation of the spec 18 step 3 verification beams (docs/verification/
beams.md). Nothing here calls the engine's analysis or design: loads by hand from the slab
geometry, moments by the three-moment equation (Clapeyron) with each code's pattern
loading, sections from the code formulas written out again. The only inputs taken from the
engine are its detailing choices (the bars it chose, which set d and As,prov, and d' of the
compression bars), stated as such in the document.

Units: kN, m for loads and moments; N, mm for sections.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass

GAMMA_kN_per_m3 = 24.0  # the fixture's concrete unit weight
SLAB_m = 0.150
SDL_kN_per_m2 = 1.5
QK_kN_per_m2 = 2.5  # L1
SPAN_m = 6.0
LX_m = 4.5  # short side of every bay
BW_mm, H_mm, COVER_mm, LINK_mm, HF_mm = 230.0, 450.0, 30.0, 10.0, 150.0
STEPS = 6000  # 1 mm integration steps

# --- loads (kN/m) -------------------------------------------------------------------------


def slab_width_m(x_m: float) -> float:
    """45° dispersal: the long side of a 6 × 4.5 m bay takes a trapezoid of half-width 2.25."""
    return min(x_m, SPAN_m - x_m, LX_m / 2)


def beam_self_weight(slab_sides: int) -> float:
    """Net of the slab over the beam: b·h - b/2 × hf per side with a slab."""
    area_m2 = BW_mm * H_mm / 1e6 - slab_sides * (BW_mm / 2) * HF_mm / 1e6
    return area_m2 * GAMMA_kN_per_m3


@dataclass(frozen=True)
class LineLoads:
    """Characteristic loads on one 6 m span: gk(x), qk(x) in kN/m."""

    slab_sides: int

    def gk(self, x: float) -> float:
        slab = (SLAB_m * GAMMA_kN_per_m3 + SDL_kN_per_m2) * slab_width_m(x) * self.slab_sides
        return beam_self_weight(self.slab_sides) + slab

    def qk(self, x: float) -> float:
        return QK_kN_per_m2 * slab_width_m(x) * self.slab_sides


# --- three-moment analysis of two equal pinned spans -------------------------------------


Load = Callable[[float], float]


def _grid() -> list[float]:
    return [SPAN_m * i / STEPS for i in range(STEPS + 1)]


def _integral(values: list[float]) -> float:
    h = SPAN_m / STEPS
    return h * (sum(values) - (values[0] + values[-1]) / 2)


@dataclass(frozen=True)
class Span:
    """Simply supported span under w(x): free moments and left reaction."""

    w: Load

    def reaction_left(self) -> float:
        xs = _grid()
        return _integral([self.w(x) * (SPAN_m - x) for x in xs]) / SPAN_m

    def total(self) -> float:
        return _integral([self.w(x) for x in _grid()])

    def free_moments(self) -> list[float]:
        xs, h = _grid(), SPAN_m / STEPS
        r = self.reaction_left()
        out, load, first = [], 0.0, 0.0  # ∫w, ∫t·w from 0 to x
        for i, x in enumerate(xs):
            if i:
                a, b = xs[i - 1], x
                load += h * (self.w(a) + self.w(b)) / 2
                first += h * (a * self.w(a) + b * self.w(b)) / 2
            out.append(r * x - (x * load - first))
        return out


@dataclass(frozen=True)
class TwoSpans:
    """Spans AB and BC (6 m each), pinned at A, B, C; loads per span measured from A and C."""

    w1: Load
    w2: Load

    def support_moment(self) -> float:
        """Clapeyron: 2 M_B (L1 + L2) = -6 (A1 ā1 / L1 + A2 b̄2 / L2), hogging negative."""
        xs = _grid()
        a1 = _integral([m * x for m, x in zip(Span(self.w1).free_moments(), xs, strict=True)])
        a2 = _integral([m * x for m, x in zip(Span(self.w2).free_moments(), xs, strict=True)])
        return -6 * (a1 + a2) / SPAN_m / (4 * SPAN_m)

    def span1_sagging(self) -> float:
        mb, xs = self.support_moment(), _grid()
        free = Span(self.w1).free_moments()
        return max(m + mb * x / SPAN_m for m, x in zip(free, xs, strict=True))

    def end_shears(self) -> tuple[float, float]:
        """Span AB: shear at A, shear at B."""
        span = Span(self.w1)
        ra = span.reaction_left() + self.support_moment() / SPAN_m
        return ra, span.total() - ra


@dataclass(frozen=True)
class Arrangement:
    loaded: tuple[float, float]  # (γG, γQ) on a loaded span
    unloaded_gamma_g: float


BS_PATTERNS = Arrangement((1.4, 1.6), 1.0)  # BS 8110-1 cl. 3.2.1.2.2, Table 2.1
EC2_PATTERNS = Arrangement((1.35, 1.5), 1.35)  # EN 1990 Expr. 6.10, UK NA all + alternate


def envelope(loads: LineLoads, a: Arrangement) -> dict[str, float]:
    """All spans loaded, span 1 alone loaded, span 2 alone loaded."""
    gg, gq = a.loaded

    def loaded(x: float) -> float:
        return gg * loads.gk(x) + gq * loads.qk(x)

    def unloaded(x: float) -> float:
        return a.unloaded_gamma_g * loads.gk(x)

    cases = [TwoSpans(loaded, loaded), TwoSpans(loaded, unloaded), TwoSpans(unloaded, loaded)]
    return {
        "M_sag": max(c.span1_sagging() for c in cases),
        "M_hog": min(c.support_moment() for c in cases),
        "V_left": max(c.end_shears()[0] for c in cases),
        "V_right": max(c.end_shears()[1] for c in cases),
    }


# --- sections ---------------------------------------------------------------------------


def bar_area(count: int, phi: float) -> float:
    return count * math.pi * phi**2 / 4


def depth(phi: float) -> float:
    return H_mm - COVER_mm - LINK_mm - phi / 2


LAYER_GAP_mm = 25.0  # the Beam detailing setting (spec 18 step 4)


def layers(label: str) -> list[list[tuple[int, float]]]:
    """ "2Y25 / 2Y20 (2 layers)" → [[(2, 25)], [(2, 20)]]; "2Y25 + 1Y20" → [[(2, 25), (1, 20)]]."""
    out = []
    for layer in label.split(" (")[0].split(" / "):
        groups = []
        for group in layer.split(" + "):
            count, phi = group.split("Y")
            groups.append((int(count), float(phi)))
        out.append(groups)
    return out


def layered_area(label: str) -> float:
    return sum(bar_area(n, phi) for layer in layers(label) for n, phi in layer)


def layered_depth(label: str) -> float:
    """d to the centroid: each bar on the links; layer 2 on layer 1's corner bars + the gap."""
    first, *rest = layers(label)
    to_bars = COVER_mm + LINK_mm
    terms = [(n, phi, to_bars) for n, phi in first]
    for layer in rest:
        base = to_bars + first[0][1] + LAYER_GAP_mm
        terms += [(n, phi, base) for n, phi in layer]
    area = sum(bar_area(n, phi) for n, phi, _ in terms)
    return H_mm - sum(bar_area(n, phi) * (at + phi / 2) for n, phi, at in terms) / area


def bs_flexure(
    m_kNm: float, b: float, d: float, d2: float, fcu: float = 30, fy: float = 460
) -> tuple[float, float, float]:
    """BS 8110-1 cl. 3.4.4.4: K, z, As (and As' when K > K' = 0.156)."""
    m, fyd = m_kNm * 1e6, fy / 1.15
    k = m / (b * d**2 * fcu)
    if k <= 0.156:
        z = min(d * (0.5 + math.sqrt(0.25 - k / 0.9)), 0.95 * d)
        return k, z, m / (fyd * z)
    z = d * (0.5 + math.sqrt(0.25 - 0.156 / 0.9))
    as2 = (k - 0.156) * fcu * b * d**2 / (fyd * (d - d2))  # compression steel at yield
    return k, z, 0.156 * fcu * b * d**2 / (fyd * z) + as2


def ec2_flexure(
    m_kNm: float, b: float, d: float, fck: float = 30, fyk: float = 500
) -> tuple[float, float, float]:
    """EN 1992-1-1, UK NA (αcc 0.85, λ 0.8, η 1): z = d[0.5 + √(0.25 - K/1.134)] ≤ 0.95d."""
    m, fyd = m_kNm * 1e6, fyk / 1.15
    k = m / (b * d**2 * fck)
    z = min(d * (0.5 + math.sqrt(0.25 - k / (2 * 0.85 / 1.5))), 0.95 * d)
    return k, z, m / (fyd * z)


def bs_shear(
    v_kN: float, d: float, as_mm2: float, fcu: float = 30, fyv: float = 460
) -> tuple[float, float, float, float]:
    """BS 8110-1 Tables 3.7, 3.8; links 2 legs φ10, spacing ≤ 0.75d, rounded down to 25."""
    v = v_kN * 1e3 / (BW_mm * d)
    rho = min(100 * as_mm2 / (BW_mm * d), 3)
    vc = 0.79 * rho ** (1 / 3) * max((400 / d) ** 0.25, 1) / 1.25 * (min(fcu, 40) / 25) ** (1 / 3)
    fyvd = fyv / 1.15
    asv_sv = 0.4 * BW_mm / fyvd if v < vc + 0.4 else BW_mm * (v - vc) / fyvd
    spacing = min(bar_area(2, LINK_mm) / asv_sv, 0.75 * d)
    return v, vc, asv_sv, 25 * math.floor(spacing / 25)


def ec2_shear(
    v_kN: float, d: float, as_mm2: float, fck: float = 30, fyk: float = 500
) -> tuple[float, float, float]:
    """EN 1992-1-1 cl. 6.2.2, 6.2.3 (cot θ 2.5), 9.2.2: VRd,c, Asw/s, s."""
    k = min(1 + math.sqrt(200 / d), 2)
    rho = min(as_mm2 / (BW_mm * d), 0.02)
    vmin = 0.035 * k**1.5 * math.sqrt(fck)
    vrdc = max(0.18 / 1.5 * k * (100 * rho * fck) ** (1 / 3), vmin) * BW_mm * d / 1e3
    minimum = 0.08 * math.sqrt(fck) / fyk * BW_mm
    strength = v_kN * 1e3 / (0.9 * d * fyk / 1.15 * 2.5) if v_kN > vrdc else 0.0
    asw_s = max(strength, minimum)
    spacing = min(bar_area(2, LINK_mm) / asw_s, 0.75 * d)
    return vrdc, asw_s, 25 * math.floor(spacing / 25)


def bs_deflection(
    m_kNm: float, b: float, d: float, as_req: float, as_prov: float, basic: float, fy: float = 460
) -> tuple[float, float]:
    """BS 8110-1 Table 3.10 (Amd 3: fs = 5/8 fy As,req/As,prov): MF and allowable span/d."""
    fs = 5 / 8 * fy * as_req / as_prov
    mf = min(0.55 + (477 - fs) / (120 * (0.9 + m_kNm * 1e6 / (b * d**2))), 2)
    return mf, basic * mf


def bs_flanged_basic(bw_over_b: float) -> float:
    """Table 3.9, continuous: 20.8 at bw/b ≤ 0.3, 26 at 1, linear between."""
    return 20.8 if bw_over_b <= 0.3 else 20.8 + (26 - 20.8) * (bw_over_b - 0.3) / 0.7


def ec2_deflection(
    k_factor: float,
    as_req: float,
    as_prov: float,
    ac_ref: float,
    bf_over_bw: float | None,
    fck: float = 30,
    fyk: float = 500,
) -> tuple[float, float, float]:
    """EN 1992-1-1 Expr. 7.16a (ρ ≤ ρ0), 7.17 (≤ 1.5), flange factor, UK NA cap 40K."""
    rho0, rho = math.sqrt(fck) * 1e-3, as_req / ac_ref
    assert rho <= rho0  # every verification section is lightly reinforced (Expr. 7.16a)
    basic = k_factor * (
        11 + 1.5 * math.sqrt(fck) * rho0 / rho + 3.2 * math.sqrt(fck) * (rho0 / rho - 1) ** 1.5
    )
    steel = min(500 / (fyk * as_req / as_prov), 1.5)
    flange = 1.0 if bf_over_bw is None else max(1 - 0.1 * (bf_over_bw - 1), 0.8)
    return basic, steel, min(basic * steel * flange, 40 * k_factor)
