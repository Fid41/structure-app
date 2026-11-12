"""Exact moment and shear between mesh nodes (spec 03 §2, unit 2.2).

Between two nodes a span carries only a linearly varying distributed load (point loads
sit on nodes), so statics from the left-end forces gives M and V exactly:

    q(ξ) = q_a + (q_b - q_a) ξ / l                      (downward +)
    V(ξ) = V_a - q_a ξ - (q_b - q_a) ξ² / (2 l)          (V = dM/dx, dV/dx = -q)
    M(ξ) = M_a + V_a ξ - q_a ξ² / 2 - (q_b - q_a) ξ³ / (6 l)

with ξ measured from the segment's left node. Signs follow `beam_solver`.
"""

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass

_ROOT_TOLERANCE_RATIO = 1e-12  # roots this close (× segment length) to a node are the node
_NEGLIGIBLE = 1e-12  # a polynomial term this small relative to the largest is dropped


@dataclass(frozen=True)
class Segment:
    """One mesh element of a span: left-end M and V and the load intensity at each end."""

    x_start_mm: float
    x_end_mm: float
    moment_start_Nmm: float
    shear_start_N: float
    load_start_N_per_mm: float
    load_end_N_per_mm: float

    @property
    def length_mm(self) -> float:
        return self.x_end_mm - self.x_start_mm

    def _slope(self) -> float:
        """dq/dx (N/mm per mm)."""
        return (self.load_end_N_per_mm - self.load_start_N_per_mm) / self.length_mm

    def moment_at(self, x_mm: float) -> float:
        xi = x_mm - self.x_start_mm
        qa, slope = self.load_start_N_per_mm, self._slope()
        return self.moment_start_Nmm + self.shear_start_N * xi - qa * xi**2 / 2 - slope * xi**3 / 6

    def shear_at(self, x_mm: float) -> float:
        xi = x_mm - self.x_start_mm
        qa, slope = self.load_start_N_per_mm, self._slope()
        return self.shear_start_N - qa * xi - slope * xi**2 / 2

    def zero_shear_mm(self) -> tuple[float, ...]:
        """Positions strictly inside the segment where V = 0 (exact roots of V(ξ))."""
        roots = _quadratic_roots(
            (-self._slope() / 2, -self.load_start_N_per_mm, self.shear_start_N), self.length_mm
        )
        tolerance = _ROOT_TOLERANCE_RATIO * self.length_mm
        return tuple(
            self.x_start_mm + xi for xi in roots if tolerance < xi < self.length_mm - tolerance
        )


def _quadratic_roots(
    coefficients: tuple[float, float, float], length_mm: float
) -> tuple[float, ...]:
    """Real roots of c2 ξ² + c1 ξ + c0 = 0, with each term judged at ξ = segment length."""
    c2, c1, c0 = coefficients
    size = max(abs(c2) * length_mm**2, abs(c1) * length_mm, abs(c0))
    if size == 0:
        return ()  # V ≡ 0: M is constant, node values already give it
    if abs(c2) * length_mm**2 <= _NEGLIGIBLE * size:
        if abs(c1) * length_mm <= _NEGLIGIBLE * size:
            return ()
        return (-c0 / c1,)
    disc = c1 * c1 - 4 * c2 * c0
    if disc < 0:
        return ()
    # Numerically stable form (avoids cancellation).
    q = -(c1 + math.copysign(math.sqrt(disc), c1)) / 2
    roots = [q / c2]
    if q != 0:
        roots.append(c0 / q)
    return tuple(sorted(set(roots)))


def segment_at(segments: Sequence[Segment], x_mm: float) -> Segment:
    """The segment containing x (the right-hand one at an inner node)."""
    starts = [seg.x_start_mm for seg in segments]
    i = max(bisect.bisect_right(starts, x_mm) - 1, 0)
    return segments[i]


def moment_at(segments: Sequence[Segment], x_mm: float) -> float:
    """Exact moment at x along a span (M is continuous, so the side does not matter)."""
    return segment_at(segments, x_mm).moment_at(x_mm)


def zero_shear_points(segments: Sequence[Segment]) -> tuple[float, ...]:
    """Every x where V changes sign: roots inside segments, and inner nodes where V jumps
    through zero (e.g. under a point load)."""
    points: list[float] = []
    for k, seg in enumerate(segments):
        if k > 0:
            left = segments[k - 1]
            v_left = left.shear_at(left.x_end_mm)
            v_right = seg.shear_start_N
            if v_left * v_right <= 0 and (v_left, v_right) != (0.0, 0.0):
                points.append(seg.x_start_mm)
        points += seg.zero_shear_mm()
    return tuple(points)
