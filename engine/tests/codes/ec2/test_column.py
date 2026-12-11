"""EC2 braced column design (spec 20 step 1d-1, unit 5.3).

Independent hand calculations written here from the formulas in the plan (EN 1992-1-1
cl. 5.2, 5.8.3, 5.8.8, 5.8.9, 6.1(4); all VERIFY, founder to check against the code and the UK
NA), by Claude, not by an engineer. UK NA: αcc 0.85, γc 1.5, γs 1.15 → fcd 17.0, fyd 434.78
N/mm² for C30/37, fyk 500. Published example: JRC report EUR 26566 EN, column B2 (end of file).
"""

import math

import pytest

from engine.codes import get_code
from engine.codes.base import CodeSettings
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.codes.ec2.column import (
    EC2CaseDesign,
    EC2ColumnDesign,
    biaxial_exponent,
    design_column,
    effective_length_factor,
    end_moments,
)
from engine.design.column_actions import AxialCase, AxisActions, ColumnActions, EndRestraint
from engine.design.column_section import ColumnSection


def ec2(annex: str | None = None) -> EC2:
    code = get_code("EC2", CodeSettings(edition=annex) if annex else None)
    assert isinstance(code, EC2)
    return code


UK = ec2()
CEN = ec2("Recommended (CEN)")
MAT = EC2BeamMaterials(30.0, 500.0)
FCD, FYD, ES = 0.85 * 30 / 1.5, 500 / 1.15, 200_000.0
BEAM_K = 2 * 230 * 450**3 / 12 / 6000  # two 230 × 450 beams, 6 m, full I/l


def col_k(b: float, h: float, depth: float, lo: float) -> float:
    """Σ I/l of the two columns at a joint (bending across `depth`)."""
    other = b if depth == h else h
    return 2 * other * depth**3 / 12 / lo


def acts(
    n_kN: float,
    mx: tuple[float, float] = (0.0, 0.0),
    my: tuple[float, float] = (0.0, 0.0),
    lo: float = 3000.0,
    b: float = 300.0,
    h: float = 400.0,
    beam_k: float = BEAM_K,
    is_base: bool = False,
    is_transfer: bool = False,
) -> ColumnActions:
    def axis(name: str, depth: float, m: tuple[float, float]) -> AxisActions:
        k = col_k(b, h, depth, lo)
        end = EndRestraint(2, "test", k, beam_k)
        return AxisActions(
            name,  # type: ignore[arg-type]
            depth,
            m[0] * 1e6,
            m[1] * 1e6,
            end,
            end,
            lo,
            UK.column_minimum_eccentricity(depth),
        )

    axial = (AxialCase("Nmax", "ULS 1", n_kN * 1e3, ""),)
    return ColumnActions(
        "C1", "L1", lo, axial, axis("x", h, mx), axis("y", b, my), (), is_base, is_transfer, ()
    )


def section(b: float = 300.0, h: float = 400.0, bars: int = 6, bar: float = 20.0) -> ColumnSection:
    return ColumnSection(b, h, 40.0, 8.0, bars, bar)


def case(d: EC2ColumnDesign, floor: str) -> EC2CaseDesign:
    return next(c for c in d.cases if c.name.endswith(f"about {floor}"))


def value(d: EC2ColumnDesign, key: str) -> float | str:
    return next(s.value for s in d.steps if s.id.endswith(key))


def l0_by_hand(b: float, h: float, depth: float, lo: float, beam_k: float = BEAM_K) -> float:
    k = max(col_k(b, h, depth, lo) / (2 * beam_k), 0.1)
    return 0.5 * lo * (1 + k / (0.45 + k))


def lambda_lim(n: float, omega: float, rm: float, creep: float = 2.0) -> float:
    return 20 * (1 / (1 + 0.2 * creep)) * math.sqrt(1 + 2 * omega) * (1.7 - rm) / math.sqrt(n)


# --- short uniaxial ---------------------------------------------------------------------------


def test_short_uniaxial_hand_calc() -> None:
    """300 × 400, 6Y20, N 1400, Mx 60 / -30 (single curvature, rm +0.5, C 1.2), lo 3 m:
    θi = 1/200 (αh = 2/√3 capped at 1); l0 from k = Σ(EI/l)c / Σ2(EI/l)b; λx < λlim;
    MEd = max(60 + ei N, e0 N), e0 = max(400/30, 20) = 20 mm."""
    d = design_column(section(), MAT, acts(1400, mx=(60, -30)), UK)
    assert value(d, ".theta_i") == pytest.approx(1 / 200)
    l0 = l0_by_hand(300, 400, 400, 3000)
    x = d.axes[0]
    assert x.l0_mm == pytest.approx(l0, rel=1e-12)
    assert x.slenderness == pytest.approx(l0 / (400 / math.sqrt(12)), rel=1e-12)
    n = 1400e3 / (120_000 * FCD)
    omega = 6 * math.pi * 100 * FYD / (120_000 * FCD)
    assert value(d, "nmax_x.x.lambda_lim") == pytest.approx(lambda_lim(n, omega, 0.5), rel=1e-9)
    ei = l0 / 400
    c = case(d, "x")
    assert c.Mx_Nmm == pytest.approx(60e6 + ei * 1400e3, rel=1e-12)
    # slender about y (λy above λlim with C 0.7): the nominal M2 about y joins the case, with
    # no first-order moment there (imperfection about x only, cl. 5.8.9(2))
    assert c.My_Nmm == pytest.approx(float(value(d, "nmax_x.y.M2")) * 1e6, rel=1e-3)


def test_e0_one_axis_at_a_time_uniaxial_about_the_other_axis() -> None:
    """Real Mx only: the case about y is uniaxial, My = max(ei N, e0 N), e0 = 20 mm (300/30
    = 10 < 20); Mx 0."""
    d = design_column(section(), MAT, acts(1400, mx=(60, -30)), UK)
    c = case(d, "y")
    ei = d.axes[1].ei_mm
    assert c.Mx_Nmm == 0.0
    assert c.My_Nmm == pytest.approx(max(ei, 20.0) * 1400e3, rel=1e-12)


# --- slender, nominal curvature ---------------------------------------------------------------


def slender(mx: tuple[float, float]) -> tuple[EC2ColumnDesign, float]:
    """300 × 300, 4Y25, N 1500, lo 9 m, light beams (k large), bending about x."""
    beam_k = 230 * 300**3 / 12 / 6000
    d = design_column(
        section(300, 300, 4, 25), MAT, acts(1500, mx=mx, lo=9000, b=300, h=300, beam_k=beam_k), UK
    )
    return d, beam_k


@pytest.mark.parametrize(("mx", "rm"), [((40, -20), 0.5), ((40, 20), -0.5)])
def test_slender_nominal_curvature_hand_calc(mx: tuple[float, float], rm: float) -> None:
    """rm positive in single curvature (end moments of opposite sign in 20-1b's convention:
    tension on the same side), negative in double curvature (founder)."""
    d, beam_k = slender(mx)
    ac = 300 * 300
    asc = 4 * math.pi * 25**2 / 4
    n = 1500e3 / (ac * FCD)
    omega = asc * FYD / (ac * FCD)
    l0 = l0_by_hand(300, 300, 300, 9000, beam_k)
    lam = l0 / (300 / math.sqrt(12))
    lim = lambda_lim(n, omega, rm)
    assert value(d, "nmax_x.x.lambda_lim") == pytest.approx(lim, rel=1e-9)
    assert lam >= lim
    # imperfection: l = 9 m → αh = 2/√9 = 0.667 = the 2/3 limit, θi = (2/3)/200; ei = θi l0/2
    theta = (2 / 3) / 200
    ei = theta * l0 / 2
    # nominal curvature: d = h/2 + is, is = 300/2 - (40 + 8 + 12.5) = 89.5 (all bars at ±is)
    depth = 150 + 89.5
    kr = min(1.0, (1 + omega - n) / (1 + omega - 0.4))
    beta = 0.35 + 30 / 200 - lam / 150
    k_phi = max(1.0, 1 + beta * 2.0)
    e2 = kr * k_phi * (FYD / ES) / (0.45 * depth) * l0**2 / 10
    m2 = 1500e3 * e2
    m02 = 40e6 + ei * 1500e3
    m01 = (20e6 if rm > 0 else -20e6) + ei * 1500e3
    m0e = max(0.6 * m02 + 0.4 * m01, 0.4 * m02)
    expected = max(m02, m0e + m2, m01 + 0.5 * m2, 20 * 1500e3)
    assert value(d, "nmax_x.x.e2") == pytest.approx(e2, rel=1e-9)
    assert case(d, "x").Mx_Nmm == pytest.approx(expected, rel=1e-9)


def test_end_moment_sign_convention() -> None:
    def axis(top: float, bottom: float) -> AxisActions:
        return acts(100, mx=(top, bottom)).x

    assert end_moments(axis(60, -30)) == (30e6, 60e6)  # opposite signs: single curvature
    assert end_moments(axis(60, 30)) == (-30e6, 60e6)  # same sign: double curvature
    assert end_moments(axis(-20, 50)) == (20e6, 50e6)


def test_moments_only_from_imperfections_take_c_0_7() -> None:
    d = design_column(section(), MAT, acts(1400), UK)
    step = next(s for s in d.steps if s.id.endswith("nmax_x.x.lambda_lim"))
    assert "C 0.7" in step.substituted


# --- biaxial -----------------------------------------------------------------------------------


def test_biaxial_expression_5_39_hand_calc() -> None:
    """Short 300 × 400, 6Y20, N 1400, Mx 60, My 30 real: relative eccentricity (60/400)/(30/300)
    = 1.5 → Expr. 5.39 with a from NEd/NRd, NRd = Ac fcd + As fyd."""
    d = design_column(section(), MAT, acts(1400, mx=(60, -30), my=(30, -15)), UK)
    c = case(d, "x")
    assert c.method == "Expr. (5.39)"
    n_rd = 120_000 * FCD + 6 * math.pi * 100 * FYD
    ratio = 1400e3 / n_rd
    a = 1.0 + (1.5 - 1.0) * (ratio - 0.1) / 0.6
    assert biaxial_exponent(ratio) == pytest.approx(a)
    mrx = float(value(d, "nmax_x.MRd_x")) * 1e6
    mry = float(value(d, "nmax_x.MRd_y")) * 1e6
    expected = (c.Mx_Nmm / mrx) ** a + (c.My_Nmm / mry) ** a
    assert c.utilisation == pytest.approx(expected, rel=1e-3)  # MRd printed to 0.1 kN·m


def test_biaxial_exemption_checks_each_axis_separately() -> None:
    """Mx 120, My 5 real: relative eccentricity (ex/h)/(ey/b) far above 5, slenderness ratio
    400/300 < 2 → separate checks (cl. 5.8.9(3))."""
    d = design_column(section(), MAT, acts(1400, mx=(120, -60), my=(5, -2)), UK)
    c = case(d, "x")
    assert c.method == "separate (cl. 5.8.9(3))"
    assert value(d, "nmax_x.biaxial_exemption") == "separate checks"


def test_biaxial_exponent_table() -> None:
    assert biaxial_exponent(0.05) == 1.0
    assert biaxial_exponent(0.7) == pytest.approx(1.5)
    assert biaxial_exponent(0.85) == pytest.approx(1.75)
    assert biaxial_exponent(1.2) == 2.0


# --- effective length ends and imperfection ---------------------------------------------------


def test_effective_length_ends() -> None:
    assert effective_length_factor(math.inf, math.inf) == pytest.approx(1.0)
    assert effective_length_factor(0.1, 0.1) == pytest.approx(0.5 * (1 + 0.1 / 0.55))
    pad = design_column(section(), MAT, acts(1400, is_base=True), UK)
    assert "k2 0.100" in next(s.title for s in pad.steps if s.id.endswith("x.l0"))
    transfer = design_column(section(), MAT, acts(1400, is_transfer=True), UK)
    assert "k2 ∞ (pinned)" in next(s.title for s in transfer.steps if s.id.endswith("x.l0"))
    free = design_column(section(), MAT, acts(1400, beam_k=0.0), UK)
    assert free.axes[0].l0_mm == pytest.approx(3000.0)  # both ends pinned


def test_imperfection_alpha_h_limits() -> None:
    long_column = design_column(section(), MAT, acts(1400, lo=10_000), UK)
    assert value(long_column, ".theta_i") == pytest.approx((2 / 3) / 200)
    mid = design_column(section(), MAT, acts(1400, lo=5_000), UK)
    assert value(mid, ".theta_i") == pytest.approx((2 / math.sqrt(5)) / 200)


def test_cen_annex_uses_alpha_cc_1() -> None:
    """CEN αcc 1.0: fcd 20, so n and ω fall and λlim changes accordingly."""
    d = design_column(section(), MAT, acts(1400, mx=(60, -30)), CEN)
    fcd = 30 / 1.5
    n = 1400e3 / (120_000 * fcd)
    omega = 6 * math.pi * 100 * FYD / (120_000 * fcd)
    assert value(d, "nmax_x.x.lambda_lim") == pytest.approx(lambda_lim(n, omega, 0.5), rel=1e-9)


def test_creep_ratio_enters_a_and_k_phi() -> None:
    d0, _ = slender((40, -20))
    d3 = design_column(
        section(300, 300, 4, 25),
        MAT,
        acts(1500, mx=(40, -20), lo=9000, b=300, h=300, beam_k=230 * 300**3 / 12 / 6000),
        UK,
        creep_ratio=3.0,
    )
    assert float(value(d3, "nmax_x.x.lambda_lim")) < float(value(d0, "nmax_x.x.lambda_lim"))
    # λ ≈ 90: β = 0.35 + 30/200 - λ/150 < 0, so Kφ stays at its floor of 1 for any φef
    assert value(d3, "nmax_x.x.Kphi") == 1.0 == value(d0, "nmax_x.x.Kphi")


def test_squash_fails_without_utilisation() -> None:
    d = design_column(section(), MAT, acts(6000), UK)
    assert d.status == "fail" and d.utilisation is None


def test_steps_have_unique_ids_en1992_clauses_and_strength_checks() -> None:
    d = design_column(section(), MAT, acts(1400, mx=(60, -30), my=(30, -15)), UK)
    ids = [s.id for s in d.steps]
    assert len(ids) == len(set(ids))
    assert all("EN 1992-1-1" in s.clause and "BS 8110" not in s.clause for s in d.steps)
    strength = {s.id.rsplit(".", 1)[1] for s in d.steps if s.check and s.check.strength}
    assert strength == {"squash", "utilisation"}
    assert str(value(d, ".braced")).startswith("Braced")


def test_k_phi_above_its_floor_hand_calc() -> None:
    """300 × 300, 4Y25, N 1500, lo 6 m: λ ≈ 60, β = 0.35 + 30/200 - λ/150 > 0, Kφ = 1 + β φef."""
    beam_k = 230 * 300**3 / 12 / 6000
    d = design_column(
        section(300, 300, 4, 25),
        MAT,
        acts(1500, mx=(40, -20), lo=6000, b=300, h=300, beam_k=beam_k),
        UK,
    )
    lam = l0_by_hand(300, 300, 300, 6000, beam_k) / (300 / math.sqrt(12))
    beta = 0.35 + 30 / 200 - lam / 150
    assert beta > 0
    assert value(d, "nmax_x.x.Kphi") == pytest.approx(1 + beta * 2.0, rel=1e-9)


# --- JRC report EUR 26566 EN (2014), "Eurocode 2: Background & Applications - Design of
# Concrete Buildings - Worked Examples", Ch. 3, pp. 75-82, column B2: 500 × 500, C30/37,
# B500, l 4 m, k1 = k2 = 0.53 (p. 79), NEd 4384 kN, MEd 42 kN·m (rm 1, C 0.7), φef 0.4,
# CEN values (fcd 20). Matches within 2 %: l0, n, θi, Kφ, and Kr at the report's assumed 3 %
# steel. Differences over 2 % (tracker row 5.3): λ 22.5 (report arithmetic: 3.46 × 3.1/0.5 =
# 21.45), ei 10 mm (report uses l, EN 1992-1-1 Expr. 5.2 uses l0: 7.7 mm), λlim 11.5 (report's
# default A 0.7, B 1.1; engine from φef and ω), e2 14 mm (report substitutes 0.25d for 0.45d and
# l0 3.2 m), Mtot 214.8 kN·m (report e0 = b/20 = 25 mm plus ei on top; engine e0 = max(h/30,
# 20 mm) as a floor, cl. 6.1(4)), As 2299 mm² from a chart for αcc 0.85 (Zilch & Zehetmaier).

JRC_END = EndRestraint(2, "JRC k = 0.53", 43.0, 40.3)  # k = 43.0 / (2 × 40.3) = 0.534


def jrc_b2(bars: int, bar_mm: float) -> EC2ColumnDesign:
    def axis(name: str, m: tuple[float, float]) -> AxisActions:
        return AxisActions(
            name,  # type: ignore[arg-type]
            500.0,
            m[0] * 1e6,
            m[1] * 1e6,
            JRC_END,
            JRC_END,
            4000.0,
            CEN.column_minimum_eccentricity(500.0),
        )

    actions = ColumnActions(
        "B2",
        "L1",
        4000.0,
        (AxialCase("Nmax", "ULS", 4384e3, ""),),
        axis("x", (42.0, -42.0)),
        axis("y", (0.0, 0.0)),
        (),
        False,
        False,
        (),
    )
    sec = ColumnSection(500.0, 500.0, 30.0, 6.0, bars, bar_mm)
    return design_column(sec, MAT, actions, CEN, creep_ratio=0.4)


def test_published_jrc_column_b2_slenderness_and_curvature_factors() -> None:
    d = jrc_b2(8, 20.0)
    assert value(d, ".x.l0") == pytest.approx(3100.0, rel=0.02)  # p. 79: l0 3.1 m
    assert value(d, "L1.x.lambda") == pytest.approx(21.45, rel=0.02)  # 3.46 × 3.1 / 0.5
    assert value(d, ".theta_i") == pytest.approx(0.005, rel=1e-9)  # p. 81
    assert value(d, "nmax_x.x.Kphi") == pytest.approx(1.14, rel=0.02)  # p. 81
    lim = next(s for s in d.steps if s.id.endswith("nmax_x.x.lambda_lim"))
    assert "n 0.8768" in lim.substituted  # p. 79: n 0.88
    assert isinstance(lim.value, float) and lim.value < 21.45  # slender, as the report finds


def test_published_jrc_column_b2_kr_at_the_assumed_3_percent_steel() -> None:
    """p. 81: ρ 3 % → nu = 1 + ω = 1.65, Kr = (1.65 - 0.88)/(1.65 - 0.4) = 0.62. Twelve bars
    giving 7500 mm² (3 % of 500 × 500)."""
    d = jrc_b2(12, math.sqrt(7500.0 / 12 * 4 / math.pi))
    assert value(d, "nmax_x.x.Kr") == pytest.approx(0.62, rel=0.02)
