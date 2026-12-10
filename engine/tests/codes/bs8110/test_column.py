"""BS 8110 braced column design (spec 20 step 1c-1, unit 5.3).

Sources:
- Founder's Excel "Column Design" sheet (docs/verification/RC_Design_BS8110.xlsx, "1997
  original", 0.95 fy), recalculated on copies in hidden Excel (2026-12-10):
  case 1 as saved (300 × 400, 6T20, cover 40, links 8, fcu 30, fy 460, lo 3 m, ends 1/1,
  N 1400 kN, M2 60, M1 30 kN·m about x): β 0.75, le 2.25 m, 5.625 / 7.5 short, M 60,
  Mu 143.917, utilisation 0.4169;
  case 2 h 300, b 400, lo 7 m: le 5.25 m, lex/h 17.5 slender, ley/b 13.125, au 45.9375 mm
  (K = 1), Madd 64.3125, Mi 48, M 112.3125, Mu 99.378;
  case 3 as case 1 with My 20: β 0.5462 (sheet's 1 - 1.167 N/bhfcu), Mx' 75.437.
  Known differences: the sheet takes K = 1 (the engine iterates K), approximates the Table
  3.22 β, keeps the concrete displaced by bars and uses 0.95 fy (Mu within 2.5 %, unit 20-1a).
- Hand calculations written here from the code text (founder's copy,
  docs/verification/bs8110-tables.md), by Claude, not by an engineer.
"""

import math

import pytest

from engine.codes import get_code
from engine.codes.base import CodeSettings
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.column import (
    BS8110ColumnDesign,
    CaseDesign,
    ColumnMaterials,
    biaxial_beta,
    design_column,
)
from engine.design.column_actions import AxialCase, AxisActions, ColumnActions, EndRestraint
from engine.design.column_section import ColumnSection

ORIGINAL = get_code("BS8110", CodeSettings(edition="1997 original"))
AMD3 = get_code("BS8110")
MAT = ColumnMaterials(30.0, 460.0)
ASC = 6 * math.pi * 20**2 / 4


def bs(code: object) -> BS8110:
    assert isinstance(code, BS8110)
    return code


def acts(
    n_kN: float,
    mx: tuple[float, float] = (0.0, 0.0),
    my: tuple[float, float] = (0.0, 0.0),
    lo: float = 3000.0,
    b: float = 300.0,
    h: float = 400.0,
    ends: tuple[int, int] = (1, 1),
    n_min_kN: float | None = None,
) -> ColumnActions:
    """Actions with top/bottom moments in kN·m (same sign = double curvature)."""

    def axis(name: str, depth: float, m: tuple[float, float]) -> AxisActions:
        top, bottom = (EndRestraint(c, "test", 0.0, 0.0) for c in ends)  # type: ignore[arg-type]
        return AxisActions(
            name,  # type: ignore[arg-type]
            depth,
            m[0] * 1e6,
            m[1] * 1e6,
            top,
            bottom,
            lo,
            AMD3.column_minimum_eccentricity(depth),
        )

    axial = [AxialCase("Nmax", "ULS 1", n_kN * 1e3, "")]
    if n_min_kN is not None:
        axial.append(AxialCase("Nmin", "ULS 1", n_min_kN * 1e3, ""))
    return ColumnActions(
        "C1", "L1", lo, tuple(axial), axis("x", h, mx), axis("y", b, my), (), True, False, ()
    )


def section(b: float = 300.0, h: float = 400.0, bars: int = 6, bar: float = 20.0) -> ColumnSection:
    return ColumnSection(b, h, 40.0, 8.0, bars, bar)


def case(design: BS8110ColumnDesign, name: str) -> CaseDesign:
    return next(c for c in design.cases if c.name == name)


def value(design: BS8110ColumnDesign, key: str) -> float | str:
    return next(s.value for s in design.steps if s.id.endswith(key))


# --- founder's Excel sheet ----------------------------------------------------------------


def test_excel_case_1_short_uniaxial() -> None:
    d = design_column(section(), MAT, acts(1400, mx=(60, -30)), bs(ORIGINAL))
    x, y = d.slenderness
    assert (x.beta, x.le_mm, x.ratio) == (0.75, 2250.0, 5.625)
    assert y.ratio == 7.5
    assert not d.is_slender
    c = case(d, "Nmax, emin about x")
    assert (c.axis, c.Mx_Nmm, c.My_Nmm) == ("x", 60e6, 0.0)  # max(M2 60, emin N 28)
    assert c.capacity_Nmm is not None
    assert pytest.approx(143.917, rel=0.025) == c.capacity_Nmm / 1e6
    assert pytest.approx(0.416906, rel=0.025) == c.utilisation
    squash = next(st for st in d.steps if st.id.endswith("nmax_x.squash")).check
    assert squash is not None
    assert pytest.approx(2418.279, rel=0.01) == squash.limit  # 2420.3: displaced concrete
    assert d.status == "pass"


def test_excel_case_2_slender_about_x() -> None:
    """Uniaxial, b' = smaller dimension 300 = the sheet's in-plane 300 here, so βa is the
    sheet's; the engine's K < 1 where the sheet takes K = 1."""
    d = design_column(section(b=400, h=300), MAT, acts(1400, mx=(60, -30), lo=7000), bs(ORIGINAL))
    x, y = d.slenderness
    assert (x.le_mm, x.ratio, y.ratio) == (5250.0, 17.5, 13.125)
    assert d.is_slender
    beta_a = 17.5**2 / 2000
    assert value(d, "nmax_x.x.beta_a") == pytest.approx(beta_a, rel=1e-12)
    assert beta_a * 300 == pytest.approx(45.9375)  # sheet au at K = 1
    nuz = 0.45 * 30 * 400 * 300 + ASC * 460 / 1.05
    nbal = 0.25 * 30 * 400 * (300 - 58)
    k = (nuz - 1400e3) / (nuz - nbal)
    assert value(d, "nmax_x.x.K") == pytest.approx(k, rel=1e-12)
    madd = 1400e3 * beta_a * k * 300
    m = max(60e6, 48e6 + madd, 30e6 + madd / 2, 15 * 1400e3)
    c = case(d, "Nmax, emin about x")
    assert c.Mx_Nmm == pytest.approx(m, rel=1e-12)
    assert 48e6 + 1400e3 * beta_a * 300 == pytest.approx(112.3125e6)  # the sheet's at K = 1
    assert c.capacity_Nmm is not None
    assert pytest.approx(99.378, rel=0.025) == c.capacity_Nmm / 1e6
    assert value(d, "additional_mode") == "uniaxial: b' = smaller dimension"


def test_excel_case_3_biaxial() -> None:
    """Table 3.22 β interpolated at N/(b h fcu) = 0.3889 (sheet 0.5462 from its formula)."""
    d = design_column(section(), MAT, acts(1400, mx=(60, -30), my=(20, -20)), bs(ORIGINAL))
    ratio = 1400e3 / (300 * 400 * 30)
    beta = 0.65 + (0.53 - 0.65) * (ratio - 0.3) / 0.1
    assert biaxial_beta(ratio) == pytest.approx(beta, rel=1e-12)
    c = case(d, "Nmax, emin about x")
    expected = 60 + beta * 342 / 242 * 20
    assert c.axis == "x"
    assert c.M_Nmm / 1e6 == pytest.approx(expected, rel=1e-12)
    assert pytest.approx(75.437, rel=0.005) == c.M_Nmm / 1e6  # β difference only


# --- hand calculations ---------------------------------------------------------------------


def test_biaxial_beta_table() -> None:
    assert biaxial_beta(0.0) == 1.0
    assert biaxial_beta(0.05) == pytest.approx(0.94)
    assert biaxial_beta(0.3) == pytest.approx(0.65)
    assert biaxial_beta(0.6) == pytest.approx(0.30)
    assert biaxial_beta(0.9) == 0.30


def test_effective_length_factors_from_table_3_19() -> None:
    for ends, beta in (((1, 2), 0.80), ((2, 2), 0.85), ((2, 3), 0.95), ((3, 3), 1.00)):
        d = design_column(section(), MAT, acts(1400, mx=(60, -30), ends=ends), bs(AMD3))
        assert d.slenderness[0].beta == beta
        assert d.slenderness[0].le_mm == pytest.approx(beta * 3000)


def test_double_curvature_makes_m1_negative() -> None:
    """Top 60, bottom 20 same sign: M1 = -20, Mi = max(0.4(-20) + 0.6 × 60, 0.4 × 60) = 28."""
    d = design_column(section(b=400, h=300), MAT, acts(1400, mx=(60, 20), lo=7000), bs(AMD3))
    madd = float(value(d, "nmax_x.x.Madd")) * 1e6
    c = case(d, "Nmax, emin about x")
    assert c.Mx_Nmm == pytest.approx(max(60e6, 28e6 + madd, -20e6 + madd / 2), rel=1e-9)


def test_short_column_with_no_moment_takes_emin_one_axis_at_a_time() -> None:
    """300 × 400, N 1400: emin x = 20 mm → 28 kN·m about x; emin y = 15 mm → 21 kN·m."""
    d = design_column(section(), MAT, acts(1400), bs(AMD3))
    cx, cy = case(d, "Nmax, emin about x"), case(d, "Nmax, emin about y")
    assert cx.Mx_Nmm == pytest.approx(28e6) and cx.My_Nmm == 0.0
    assert cy.Mx_Nmm == 0.0 and cy.My_Nmm == pytest.approx(21e6)


def test_emin_on_the_other_axis_is_uniaxial_when_it_has_no_real_moment() -> None:
    """Real Mx 60, My 0, N 1400 (cl. 3.8.2.4): case x Mx = max(60, 1400 × 20 mm = 28) = 60,
    My 0; case y uniaxial: Mx 0, My = 1400 × 15 mm = 21 kN·m."""
    d = design_column(section(), MAT, acts(1400, mx=(60, -30)), bs(AMD3))
    cx, cy = case(d, "Nmax, emin about x"), case(d, "Nmax, emin about y")
    assert (cx.axis, cx.Mx_Nmm, cx.My_Nmm) == ("x", 60e6, 0.0)
    assert cy.Mx_Nmm == 0.0 and cy.My_Nmm == pytest.approx(21e6)
    assert cy.axis == "y" and cy.M_Nmm == pytest.approx(21e6)
    assert not any(s.id.endswith("nmax_y.beta_biaxial") for s in d.steps)


def test_real_moments_on_both_axes_stay_biaxial_with_emin_one_axis_at_a_time() -> None:
    """Real Mx 60, My 10, N 1400: case y My = max(10, 21) = 21 with the real Mx 60."""
    d = design_column(section(), MAT, acts(1400, mx=(60, -30), my=(10, -5)), bs(AMD3))
    cy = case(d, "Nmax, emin about y")
    assert cy.Mx_Nmm == 60e6 and cy.My_Nmm == pytest.approx(21e6)
    assert any(s.id.endswith("nmax_y.beta_biaxial") for s in d.steps)


def test_bending_about_both_axes_adds_moments_both_ways_with_in_plane_b_dash() -> None:
    """Slender 300 × 300 with moments about both axes: βa = (le/h)²/2000 in each plane."""
    d = design_column(
        section(b=300, h=300, bars=4, bar=25),
        MAT,
        acts(800, mx=(40, -20), my=(30, -10), lo=6000, b=300, h=300),
        bs(AMD3),
    )
    assert str(value(d, "additional_mode")).startswith("both directions")
    le = 0.75 * 6000
    assert value(d, "nmax_x.x.beta_a") == pytest.approx((le / 300) ** 2 / 2000)
    assert value(d, "nmax_x.y.beta_a") == pytest.approx((le / 300) ** 2 / 2000)


def test_long_thin_section_uses_the_biaxial_method() -> None:
    """600 × 200 (longer/shorter 3): additional moments both ways (cl. 3.8.3.3-3.8.3.5)."""
    d = design_column(
        ColumnSection(200, 600, 40, 8, 8, 20),
        MAT,
        acts(900, mx=(80, -40), lo=4000, b=200, h=600),
        bs(AMD3),
    )
    assert d.is_slender  # ley/b = 0.75 × 4000/200 = 15
    assert str(value(d, "additional_mode")).startswith("both directions")
    b_dash_y = 200
    assert value(d, "nmax_x.y.beta_a") == pytest.approx((3000 / b_dash_y) ** 2 / 2000)


def test_k_is_one_below_nbal() -> None:
    d = design_column(section(b=400, h=300), MAT, acts(300, mx=(30, -10), lo=7000), bs(AMD3))
    assert value(d, "nmax_x.x.K") == 1.0


def test_height_limit_fails_beyond_60_thicknesses() -> None:
    d = design_column(
        section(b=200, h=200, bars=4, bar=16), MAT, acts(100, lo=12100, b=200, h=200), bs(AMD3)
    )
    step = next(s for s in d.steps if s.id.endswith(".height"))
    assert step.check is not None and step.check.status == "fail"


def test_axial_load_above_the_squash_load_fails_without_capacity() -> None:
    d = design_column(section(), MAT, acts(5000), bs(AMD3))
    c = case(d, "Nmax, emin about x")
    assert (c.capacity_Nmm, c.utilisation, d.status) == (None, None, "fail")
    assert d.utilisation is None


def test_warnings_for_shear_crack_and_framing() -> None:
    d = design_column(
        section(b=300, h=300, bars=4, bar=25),
        MAT,
        acts(200, mx=(80, -40), lo=9000, b=300, h=300, n_min_kN=150),
        bs(AMD3),
    )
    text = " | ".join(d.warnings)
    assert "check shear (cl. 3.4.5.12; not automated in v1)" in text  # M/N > 180 mm
    assert "0.2 fcu Ac = 540 kN" in text
    assert "le/h about x 22.5 > 20" in text
    assert d.status != "fail" or any(s.check and s.check.status == "fail" for s in d.steps)


def test_no_warnings_for_a_stocky_loaded_column() -> None:
    d = design_column(section(), MAT, acts(1400, mx=(60, -30)), bs(AMD3))
    assert d.warnings == ()


def test_steps_have_unique_ids_edition_clauses_and_the_braced_note() -> None:
    d = design_column(
        section(b=400, h=300),
        MAT,
        acts(1400, mx=(60, -30), my=(10, -5), lo=7000, n_min_kN=900),
        bs(AMD3),
    )
    ids = [s.id for s in d.steps]
    assert len(ids) == len(set(ids))
    assert all(s.clause.startswith("BS 8110-1:1997 + Amd 3 (2007)") for s in d.steps)
    assert all(s.group == "column" for s in d.steps)
    assert str(value(d, ".braced")).startswith("Braced")
    assert len(d.cases) == 4
    strength = [s for s in d.steps if s.check and s.check.strength]
    assert {s.id.rsplit(".", 1)[1] for s in strength} == {"squash", "utilisation"}


def test_edition_changes_nuz_through_fy_over_gamma() -> None:
    a = design_column(section(b=400, h=300), MAT, acts(1400, mx=(60, -30), lo=7000), bs(AMD3))
    o = design_column(section(b=400, h=300), MAT, acts(1400, mx=(60, -30), lo=7000), bs(ORIGINAL))
    nuz = 0.45 * 30 * 120000
    assert value(a, "nmax_x.x.nuz") == pytest.approx((nuz + ASC * 460 / 1.15) / 1e3)
    assert value(o, "nmax_x.x.nuz") == pytest.approx((nuz + ASC * 460 / 1.05) / 1e3)
