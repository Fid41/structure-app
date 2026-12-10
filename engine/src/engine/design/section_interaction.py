"""N-M interaction of a rectangular column section by strain compatibility (spec 20 step 1a).

Code-agnostic: the code gives its `StressBlock`. Compression is positive; moments are about
the section centre, positive when the compression face is the + face. Concrete displaced by
bars inside the stress block is taken off (the founder's sheet keeps it: 12.7 kN on its
300 × 400, 6T20 section).
Pure functions, no calc steps (the code's column design writes them, steps 1c/1d).
"""

import functools
from dataclasses import dataclass

from engine.codes.base import StressBlock
from engine.design.column_section import ColumnAxis, ColumnSection
from engine.design.errors import DesignInputError

# Bisection on the neutral axis depth x: from a sliver to far past the section (where the
# section is uniformly strained). Numerical settings, not code values.
X_MIN_RATIO = 1e-6
X_MAX_RATIO = 1e6
BISECTION_STEPS = 200  # upper bound; the search stops once x is known to X_TOLERANCE_RATIO
X_TOLERANCE_RATIO = 1e-9  # of the section depth (about 50 steps; spec 20 step 2a speed)


@dataclass(frozen=True)
class SectionPoint:
    x_mm: float  # neutral axis depth from the compression face
    N_N: float
    M_Nmm: float


def strain_at(depth_mm: float, x_mm: float, section_depth_mm: float, block: StressBlock) -> float:
    """Strain (compression +) at `depth_mm` from the compression face."""
    if x_mm <= 0:
        raise DesignInputError("neutral axis depth must be > 0")
    pivot = block.pivot_strain
    if pivot is None or x_mm <= section_depth_mm:
        return block.ultimate_strain * (x_mm - depth_mm) / x_mm
    hinge = section_depth_mm * (1 - pivot / block.ultimate_strain)  # EC2 cl. 6.1(5)
    return pivot * (x_mm - depth_mm) / (x_mm - hinge)


def steel_stress_MPa(strain: float, block: StressBlock) -> float:
    return max(-block.fyd_MPa, min(block.fyd_MPa, block.es_MPa * strain))


def section_point(
    section: ColumnSection, axis: ColumnAxis, x_mm: float, block: StressBlock
) -> SectionPoint:
    """Axial force and moment at neutral axis depth `x_mm`."""
    depth, width = section.depth_mm(axis), section.width_mm(axis)
    s = min(block.depth_ratio * x_mm, depth)
    n = block.concrete_stress_MPa * width * s
    m = n * (depth - s) / 2
    for y in _bar_depths(section, axis):
        stress = steel_stress_MPa(strain_at(y, x_mm, depth, block), block)
        if y < s:
            stress -= block.concrete_stress_MPa  # displaced concrete
        force = stress * section.bar_area_mm2
        n += force
        m += force * (depth / 2 - y)
    return SectionPoint(x_mm, n, m)


@functools.lru_cache(maxsize=4096)
def _bar_depths(section: ColumnSection, axis: ColumnAxis) -> tuple[float, ...]:
    return section.bar_depths_mm(axis)


def squash_load_N(section: ColumnSection, block: StressBlock) -> float:
    """N with the section uniformly strained (BS: εcu, EC2: εc2): the largest N."""
    strain = block.pivot_strain or block.ultimate_strain
    concrete = block.concrete_stress_MPa * (section.gross_area_mm2 - section.steel_area_mm2)
    return concrete + section.steel_area_mm2 * steel_stress_MPa(strain, block)


def tension_limit_N(section: ColumnSection, block: StressBlock) -> float:
    """N with every bar yielding in tension (no concrete): the smallest N."""
    return -section.steel_area_mm2 * block.fyd_MPa


def moment_capacity(
    section: ColumnSection, axis: ColumnAxis, N_N: float, block: StressBlock
) -> SectionPoint | None:
    """The section's moment resistance about `axis` at axial force `N_N` (the point on the
    interaction curve with that N); None outside the range of N the section can carry."""
    depth = section.depth_mm(axis)
    lo, hi = X_MIN_RATIO * depth, X_MAX_RATIO * depth
    if not section_point(section, axis, lo, block).N_N <= N_N <= squash_load_N(section, block):
        return None
    for _ in range(BISECTION_STEPS):
        if hi - lo <= X_TOLERANCE_RATIO * depth:
            break
        mid = (lo + hi) / 2
        if section_point(section, axis, mid, block).N_N < N_N:
            lo = mid
        else:
            hi = mid
    return section_point(section, axis, (lo + hi) / 2, block)
