"""Independent hand calculation of strip, combined and strap footings (spec 22 step 2e).

Written by Claude from the code formulas, not from the engine: it imports nothing from
`engine`. Units N, mm, N/mm² (MPa). The only inputs taken from the engine are the bar sizes
it chose (they set d) and the steel it provided (it sets vc / VRd,c).

BS 8110-1 (Amd 3 γms 1.15, or 1.05 for "1997 original"):
  K = M / (b d² fcu); z = min(d [0.5 + √(0.25 - K/0.9)], 0.95d); As = M / (fy/γms × z)
  vc = 0.79 (100As/bd)^⅓ (400/d)^¼ / 1.25 × (fcu/25)^⅓, (400/d)^¼ ≥ 0.67 (no links)
EN 1992-1-1 (UK NA αcc 0.85):
  K = M / (b d² fck); z = min(d [0.5 + √(0.25 - K/(2 × 0.85/1.5))], 0.95d); As = M/(fyk/1.15 z)
  VRd,c = max(0.12 k (100 ρ fck)^⅓, 0.035 k^1.5 √fck) b d, k = 1 + √(200/d) ≤ 2, ρ ≤ 0.02
"""

import math
from collections.abc import Callable
from dataclasses import dataclass


def bs_as(m_nmm: float, b: float, d: float, fcu: float, fy: float, gamma_s: float) -> float:
    k = m_nmm / (b * d * d * fcu)
    z = min(d * (0.5 + math.sqrt(0.25 - k / 0.9)), 0.95 * d)
    return m_nmm / (fy / gamma_s * z)


def ec2_as(m_nmm: float, b: float, d: float, fck: float, fyk: float) -> float:
    k = m_nmm / (b * d * d * fck)
    z = min(d * (0.5 + math.sqrt(0.25 - k / (2 * 0.85 / 1.5))), 0.95 * d)
    return m_nmm / (fyk / 1.15 * z)


def bs_vc(as_mm2: float, b: float, d: float, fcu: float) -> float:
    rho = min(100 * as_mm2 / (b * d), 3.0)
    depth: float = max((400 / d) ** 0.25, 0.67)
    grade: float = (min(fcu, 40.0) / 25) ** (1 / 3)
    vc: float = 0.79 * rho ** (1 / 3) * depth / 1.25 * grade
    return vc


def ec2_vrdc(as_mm2: float, b: float, d: float, fck: float) -> float:
    """VRd,c in N."""
    k = min(1 + math.sqrt(200 / d), 2.0)
    rho = min(as_mm2 / (b * d), 0.02)
    v: float = max(0.12 * k * (100 * rho * fck) ** (1 / 3), 0.035 * k**1.5 * math.sqrt(fck))
    return v * b * d


def strip_actions(nu_n_per_m: float, b: float, t: float, d: float) -> tuple[float, float]:
    """(M, V) per metre run: q = Nu/B, cantilever a = (B - t)/2 from the wall face,
    M = q a²/2, V at d from the face = q (a - d)."""
    q = nu_n_per_m / 1000 / b  # N/mm² over a 1000 mm run
    a = (b - t) / 2
    return q * 1000 * a * a / 2, max(q * 1000 * (a - d), 0.0)


@dataclass(frozen=True)
class Beam1D:
    """A footing as a beam on a linear net pressure: column loads N_i at u_i from the left end;
    the soil line load w(u) = P/L + 12 P e (u - L/2) / L³ with e the eccentricity of the load
    resultant from the footing centre (pressure from the actual resultant)."""

    length: float
    points: tuple[tuple[float, float], ...]  # (u, N)

    @property
    def total(self) -> float:
        return sum(n for _, n in self.points)

    @property
    def e(self) -> float:
        return sum(u * n for u, n in self.points) / self.total - self.length / 2

    def w(self, u: float) -> float:
        p, length = self.total, self.length
        return p / length + 12 * p * self.e * (u - length / 2) / length**3

    def shear(self, u: float) -> float:
        p, length = self.total, self.length
        c = 12 * p * self.e / length**3
        soil = p / length * u + c * (u * u / 2 - length / 2 * u)
        return soil - sum(n for ui, n in self.points if ui < u)

    def moment(self, u: float) -> float:
        """Sagging positive (soil pushing up beyond the columns)."""
        p, length = self.total, self.length
        c = 12 * p * self.e / length**3
        soil = p / length * u * u / 2 + c * (u**3 / 6 - length / 2 * u * u / 2)
        return soil - sum(n * (u - ui) for ui, n in self.points if ui < u)


def zero(f: Callable[[float], float], lo: float, hi: float) -> float:
    """Bisection root of f between lo and hi (signs differ)."""
    flo = f(lo)
    for _ in range(200):
        mid = (lo + hi) / 2
        if (f(mid) > 0) == (flo > 0):
            lo, flo = mid, f(mid)
        else:
            hi = mid
    return (lo + hi) / 2


def combined_actions(
    beam: Beam1D, sides: tuple[float, float], d_top: float, d_bottom: float
) -> dict[str, float]:
    """Hogging at zero shear between the columns, sagging at the column faces (largest), shear
    at d from the outer faces (bottom d) and the inner faces (top d)."""
    (u1, _), (u2, _) = beam.points
    c1, c2 = sides
    u0 = zero(beam.shear, u1 + 1e-6, u2 - 1e-6)
    faces = (u1 - c1 / 2, u1 + c1 / 2, u2 - c2 / 2, u2 + c2 / 2)
    outer = (u1 - c1 / 2 - d_bottom, u2 + c2 / 2 + d_bottom)
    inner = (u1 + c1 / 2 + d_top, u2 - c2 / 2 - d_top)
    return {
        "u0": u0,
        "hog": -beam.moment(u0),
        "sag": max(beam.moment(u) for u in faces),
        "v_outer": max((abs(beam.shear(u)) for u in outer if 0 < u < beam.length), default=0.0),
        "v_inner": max(abs(beam.shear(u)) for u in inner),
    }


def transverse_moment(n: float, b: float, c: float) -> float:
    """A column load spread across the width B, moment at the column face: N (B - c)² / (8B)."""
    return n * (b - c) ** 2 / (8 * b)


@dataclass(frozen=True)
class Strap:
    """Boundary column 1 (side c1, face on the boundary: centre at c1/2), interior column 2 at
    l from it, exterior pad L1 long with uniform pressure, strap b × h of unit weight γ (N/mm³)
    × γG from the exterior pad edge to column 2's face (no bearing on the soil)."""

    p1: float
    c1: float
    c2: float
    span: float
    l1: float
    g: float  # N/mm, factored strap self-weight

    @property
    def x1(self) -> float:
        return self.c1 / 2

    @property
    def r1(self) -> float:
        """Moments about column 2: R1 (l - e) = P1 l + g × Ls × arm."""
        e = self.l1 / 2 - self.x1
        x_end = self.x1 + self.span - self.c2 / 2
        strap_length = x_end - self.l1
        arm = self.x1 + self.span - (self.l1 + x_end) / 2
        return (self.p1 * self.span + self.g * strap_length * arm) / (self.span - e)

    def hogging(self) -> float:
        """Largest hogging moment: at zero shear inside the pad, x0 = P1 L1 / R1."""
        w = self.r1 / self.l1
        x0 = self.p1 / w
        return self.p1 * (x0 - self.x1) - w * x0 * x0 / 2

    def shear_at_column_face(self) -> float:
        w = self.r1 / self.l1
        return abs(w * (self.x1 + self.c1 / 2) - self.p1)

    def shear_between_pads(self) -> float:
        return abs(self.r1 - self.p1)
