"""Column section N-M interaction (spec 20 step 1a, unit 5.3).

Second source: the founder's Excel sheet docs/verification/RC_Design_BS8110.xlsx, sheet
"Column Design", N-M table B80:J99 (300 × 400, 6T20 as 3 bars per b face, cover 40,
links 8, fcu 30, fy 460 at 0.95 fy, so "1997 original"). The sheet keeps the concrete
displaced by the compression bars and uses 0.95 fy (437 vs fy/1.05 = 438.1 N/mm²); with
those two assumptions the engine gives the sheet's numbers exactly (checked while building).
The engine takes the displaced concrete off: N is lower by about 12.7 kN (942 mm² × 13.5
N/mm²) where the compression bars lie inside the block, and M by up to 1.9 % at the same x.
Hand points below are worked here from the stress-block formulas, not by an engineer.
"""

import math
from dataclasses import replace

import pytest

from engine.codes.base import CodeSettings, StressBlock
from engine.codes.bs8110.code import BS8110
from engine.codes.ec2.code import EC2
from engine.codes.errors import DesignCodeError
from engine.design.column_section import ColumnSection
from engine.design.errors import DesignInputError
from engine.design.section_interaction import (
    moment_capacity,
    section_point,
    squash_load_N,
    strain_at,
    tension_limit_N,
)

ORIGINAL = BS8110(CodeSettings(edition="1997 original"))
AMD3 = BS8110()
EXCEL = ColumnSection(300.0, 400.0, 40.0, 8.0, 6, 20.0)

# x/D, N (kN), M (kN·m): cells B81:B99, I81:I99, J81:J99 of the saved sheet
EXCEL_ROWS = (
    (0.05, -750.8256, 13.9239),
    (0.10, -562.9433, 42.8631),
    (0.15, -171.1716, 99.4424),
    (0.20, 61.1642, 132.0695),
    (0.25, 229.7257, 154.3286),
    (0.30, 366.4000, 170.7474),
    (0.35, 484.8531, 183.2667),
    (0.40, 583.2000, 191.6186),
    (0.45, 656.1000, 195.0449),
    (0.50, 729.0000, 197.1590),
    (0.55, 847.9101, 191.4275),
    (0.60, 1006.2757, 178.7811),
    (0.65, 1151.4927, 166.6896),
    (0.70, 1286.3787, 154.7529),
    (0.75, 1413.0000, 142.6775),
    (0.80, 1532.9061, 130.2436),
    (0.85, 1647.2820, 117.2827),
    (0.90, 1757.0495, 103.6640),
    (0.95, 1862.9362, 89.2842),
)
EXCEL_NUZ_kN = 2418.2787  # E63: 0.45 fcu (Ac - Asc) + 0.95 fy Asc


@pytest.mark.parametrize(("ratio", "n_kN", "m_kNm"), EXCEL_ROWS)
def test_founder_excel_interaction_points(ratio: float, n_kN: float, m_kNm: float) -> None:
    """Same neutral axis depth: M within 2 %, N within 2 % of the squash load (N passes
    through zero near x/D 0.18, so a relative N difference means nothing there)."""
    block = ORIGINAL.column_stress_block(30.0, 460.0)
    point = section_point(EXCEL, "x", ratio * 400.0, block)
    assert point.M_Nmm / 1e6 == pytest.approx(m_kNm, rel=0.02)
    assert abs(point.N_N / 1e3 - n_kN) <= 0.02 * EXCEL_NUZ_kN


def test_founder_excel_squash_load() -> None:
    block = ORIGINAL.column_stress_block(30.0, 460.0)
    assert squash_load_N(EXCEL, block) / 1e3 == pytest.approx(EXCEL_NUZ_kN, rel=0.02)
    # the sheet's own formula with fy/1.05: 0.45 × 30 × (120000 - 1885) + 438.1 × 1885
    asc = 6 * math.pi * 20**2 / 4
    assert squash_load_N(EXCEL, block) == pytest.approx(
        0.45 * 30 * (120_000 - asc) + 460 / 1.05 * asc, rel=1e-12
    )


def test_founder_excel_design_point_moment_capacity() -> None:
    """Sheet E65: Mu 143.9 kN·m at N 1400 kN, interpolated from its table; the engine at
    1400 kN with displaced concrete taken off: about 2 % lower."""
    block = ORIGINAL.column_stress_block(30.0, 460.0)
    point = moment_capacity(EXCEL, "x", 1400e3, block)
    assert point is not None
    assert pytest.approx(1400e3, rel=1e-9) == point.N_N
    assert point.M_Nmm / 1e6 == pytest.approx(143.917, rel=0.025)


# --- 230 × 230, 4Y16, cover 30, links 8 (founder's test section) ---------------------

SMALL = ColumnSection(230.0, 230.0, 30.0, 8.0, 4, 16.0)
AS_BAR = math.pi * 16**2 / 4  # 201.06 mm²
FACE = 2 * AS_BAR  # two bars per face


def test_small_section_layout() -> None:
    assert SMALL.edge_mm == 46.0
    assert sorted(SMALL.bar_depths_mm("x")) == [46.0, 46.0, 184.0, 184.0]
    assert sorted(SMALL.bar_depths_mm("y")) == [46.0, 46.0, 184.0, 184.0]
    assert SMALL.steel_area_mm2 == pytest.approx(4 * AS_BAR)


def test_bs8110_hand_point_x_100() -> None:
    """fcu 30, fy 460, Amd 3: fyd 400. x = 100: block 90 mm; top bars ε 0.0035 × 54/100 =
    0.00189 → 378 N/mm² less 13.5 displaced; bottom ε -0.00294 → -400.
    N = 0.45·30·230·90 + 2A(378 - 13.5) - 2A·400; M about the centre."""
    block = AMD3.column_stress_block(30.0, 460.0)
    c = 0.45 * 30 * 230 * 90
    top = FACE * (200_000 * 0.0035 * 54 / 100 - 0.45 * 30)
    bottom = -FACE * 400.0
    point = section_point(SMALL, "x", 100.0, block)
    assert pytest.approx(c + top + bottom, rel=1e-12) == point.N_N
    assert point.M_Nmm == pytest.approx(c * (115 - 45) + top * (115 - 46) - bottom * 69, rel=1e-12)
    back = moment_capacity(SMALL, "x", point.N_N, block)
    assert back is not None
    assert back.x_mm == pytest.approx(100.0, rel=1e-9)
    assert back.M_Nmm == pytest.approx(point.M_Nmm, rel=1e-9)


def test_bs8110_squash_and_tension_limits() -> None:
    block = AMD3.column_stress_block(30.0, 460.0)
    asc = 4 * AS_BAR
    assert squash_load_N(SMALL, block) == pytest.approx(0.45 * 30 * (52_900 - asc) + 400 * asc)
    assert tension_limit_N(SMALL, block) == pytest.approx(-400 * asc)
    assert moment_capacity(SMALL, "x", squash_load_N(SMALL, block) * 1.001, block) is None
    assert moment_capacity(SMALL, "x", tension_limit_N(SMALL, block) * 1.001, block) is None
    near_squash = moment_capacity(SMALL, "x", squash_load_N(SMALL, block) * 0.9999, block)
    assert near_squash is not None
    assert abs(near_squash.M_Nmm) < 0.01e6


def test_edition_changes_the_steel_strength_only() -> None:
    amd3, original = AMD3.column_stress_block(30, 460), ORIGINAL.column_stress_block(30, 460)
    assert amd3.fyd_MPa == pytest.approx(400.0)
    assert original.fyd_MPa == pytest.approx(460 / 1.05)
    for name in ("concrete_stress_MPa", "depth_ratio", "ultimate_strain", "es_MPa"):
        assert getattr(original, name) == getattr(amd3, name)
    assert amd3.concrete_stress_MPa == pytest.approx(13.5)
    assert amd3.pivot_strain is None
    assert "cl. 3.8.4.1" in amd3.clause


def test_ec2_hand_point_beyond_the_section_pivots_about_eps_c2() -> None:
    """fck 30, fyk 500, UK NA: fcd = 0.85·30/1.5 = 17, λ 0.8, fyd 434.8. x = 300 > h 230:
    the strain pivots about εc2 0.002 at 230(1 - 0.002/0.0035) = 98.57 mm:
    ε(y) = 0.002 (300 - y)/(300 - 98.57); block 0.8·300 = 240 → whole section 230."""
    block = EC2().column_stress_block(30.0, 500.0)
    hinge = 230 * (1 - 0.002 / 0.0035)

    def eps(y: float) -> float:
        return 0.002 * (300 - y) / (300 - hinge)

    assert strain_at(hinge, 300.0, 230.0, block) == pytest.approx(0.002)
    top = FACE * (min(200_000 * eps(46), 500 / 1.15) - 17)
    bottom = FACE * (min(200_000 * eps(184), 500 / 1.15) - 17)
    c = 17 * 230 * 230
    point = section_point(SMALL, "x", 300.0, block)
    assert pytest.approx(c + top + bottom, rel=1e-12) == point.N_N
    assert point.M_Nmm == pytest.approx(top * 69 - bottom * 69, rel=1e-12)


def test_ec2_hand_point_inside_the_section() -> None:
    """x = 100 ≤ h: εcu3 at the face as BS 8110; block 0.8·100 = 80 mm, fcd 17."""
    block = EC2().column_stress_block(30.0, 500.0)
    c = 17 * 230 * 80
    top = FACE * (200_000 * 0.0035 * 54 / 100 - 17)
    bottom = -FACE * (500 / 1.15)
    point = section_point(SMALL, "x", 100.0, block)
    assert pytest.approx(c + top + bottom, rel=1e-12) == point.N_N
    assert point.M_Nmm == pytest.approx(c * (115 - 40) + top * 69 - bottom * 69, rel=1e-12)


def test_ec2_squash_load_at_eps_c2() -> None:
    """Uniform 0.002: steel 400 N/mm² < fyd 434.8, so Nmax = 17 (Ac - As) + 400 As."""
    block = EC2().column_stress_block(30.0, 500.0)
    asc = 4 * AS_BAR
    assert squash_load_N(SMALL, block) == pytest.approx(17 * (52_900 - asc) + 400 * asc)
    far = section_point(SMALL, "x", 1e6 * 230, block)
    assert pytest.approx(squash_load_N(SMALL, block), rel=1e-5) == far.N_N


def test_ec2_alpha_cc_follows_the_national_annex() -> None:
    cen = EC2(CodeSettings(edition="Recommended (CEN)")).column_stress_block(30.0, 500.0)
    assert cen.concrete_stress_MPa == pytest.approx(20.0)
    assert "EN 1992-1-1" in cen.clause
    with pytest.raises(DesignCodeError, match="above C50/60"):
        EC2().column_stress_block(55.0, 500.0)


def test_curve_is_continuous_at_x_equal_h_and_n_rises_with_x() -> None:
    block = EC2().column_stress_block(30.0, 500.0)
    below = section_point(EXCEL, "x", 400.0 - 1e-6, block)  # no bar at the block edge
    above = section_point(EXCEL, "x", 400.0 + 1e-6, block)
    assert pytest.approx(below.N_N, rel=1e-6) == above.N_N
    for blk in (block, AMD3.column_stress_block(30.0, 460.0)):
        ns = [section_point(EXCEL, "x", x, blk).N_N for x in (10, 50, 100, 200, 400, 800, 4000)]
        assert ns == sorted(ns)


def test_layouts_of_6_8_and_12_bars() -> None:
    six = ColumnSection(300.0, 400.0, 40.0, 8.0, 6, 20.0)
    assert sorted(six.bar_depths_mm("x")) == [58.0] * 3 + [342.0] * 3
    assert sorted(six.bar_depths_mm("y")) == [58.0, 58.0, 150.0, 150.0, 242.0, 242.0]
    eight = ColumnSection(400.0, 400.0, 40.0, 8.0, 8, 20.0)
    assert sorted(eight.bar_depths_mm("x")) == [58.0] * 3 + [200.0] * 2 + [342.0] * 3
    twelve = ColumnSection(400.0, 400.0, 40.0, 8.0, 12, 20.0)
    depths = sorted(round(y, 6) for y in twelve.bar_depths_mm("y"))
    assert depths == [58.0] * 4 + [152.666667] * 2 + [247.333333] * 2 + [342.0] * 4
    assert len(set(twelve.bars)) == 12


def test_bending_about_y_uses_b_as_the_depth() -> None:
    block = AMD3.column_stress_block(30.0, 460.0)
    turned = ColumnSection(400.0, 300.0, 40.0, 8.0, 4, 20.0)
    plain = ColumnSection(300.0, 400.0, 40.0, 8.0, 4, 20.0)
    a = section_point(turned, "y", 150.0, block)
    b = section_point(plain, "x", 150.0, block)
    assert (a.N_N, a.M_Nmm) == pytest.approx((b.N_N, b.M_Nmm))


@pytest.mark.parametrize(
    "changes",
    [
        {"bar_count": 5},
        {"bar_count": 10},
        {"b_mm": 0.0},
        {"bar_mm": -1.0},
        {"cover_mm": -1.0},
        {"cover_mm": 100.0},
    ],
)
def test_bad_sections_are_refused(changes: dict[str, float]) -> None:
    with pytest.raises(DesignInputError):
        replace(SMALL, **changes)  # type: ignore[arg-type]


def test_stress_block_rejects_bad_values() -> None:
    good = AMD3.column_stress_block(30.0, 460.0)
    for bad in ({"depth_ratio": 1.2}, {"fyd_MPa": 0.0}, {"pivot_strain": 0.004}):
        with pytest.raises(DesignCodeError):
            StressBlock(**{**good.__dict__, **bad})
    with pytest.raises(DesignCodeError):
        AMD3.column_stress_block(0.0, 460.0)
