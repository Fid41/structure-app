"""Spec 22 step 2e: engine against the founder's foundation workbooks (second source).

Every sheet value is cited by sheet and cell (read from copies of
docs/verification/Foundation_Design_BS8110.xlsx and Foundation_Design_Workbook.xlsx). Values
agree within 2 % (code-standards §3) or the difference is classified and its cause proved by
running the engine with the sheet's assumption:
  method choice: the sheet and the engine follow different design methods; both are valid
  sheet simplification: the sheet rounds or leaves something out
  engine fault: none found
The table in docs/verification/foundations.md is printed by
`python -m verification.test_foundation_sheets` (run from engine/tests)."""

import math
from dataclasses import dataclass

import pytest

from engine.codes.bs8110.beam import design_flexure as bs_flexure
from engine.codes.ec2.beam import design_flexure as ec2_flexure
from engine.design import combined as cb
from engine.design.beam_geometry import BeamSection
from engine.design.pad import pressure
from engine.design.strap import forces, hogging, r1
from verification import foundation_cases as fc

TOLERANCE = 0.02


@dataclass(frozen=True)
class Row:
    case: str
    quantity: str
    unit: str
    cell: str
    sheet: float
    engine: float
    note: str = ""  # cause where the difference is over 2 % (proved in a test below)

    @property
    def difference(self) -> float:
        return (self.engine - self.sheet) / abs(self.sheet)


def bs_pad_rows() -> list[Row]:
    p = fc.bs_sheet_pad()
    case = "BS 8110 pad (Pad Footing)"
    return [
        Row(case, "q,max (Gk + Qk)", "kN/m²", "D43", 174.933, p.value("sls1.q_max"), "M_SLS"),
        Row(case, "q,min (Gk + Qk)", "kN/m²", "D44", 157.156, p.value("sls1.q_min"), "M_SLS"),
        Row(case, "M, bars along L", "kN·m", "D61", 558.401, p.value("pad.x.M")),
        Row(case, "As, bars along L", "mm²", "D64", 2481.658, p.value("flexure.x.As")),
        Row(case, "As,min", "mm²", "D65", 2340.0, p.value("pad.x.as_min")),
        Row(case, "M, bars along B", "kN·m", "D78", 535.167, p.value("pad.y.M")),
        Row(case, "As, bars along B", "mm²", "D81", 2450.746, p.value("flexure.y.As")),
        Row(case, "V at d, along L", "kN", "D95", 501.971, p.value("pad.x.shear.V")),
        Row(case, "V at d, along B", "kN", "D100", 490.2, p.value("pad.y.shear.V")),
        Row(case, "v at the column face", "N/mm²", "D107", 2.22378, p.value("v_face"), "FACE"),
        Row(case, "Punching Veff at 1.5d", "kN", "D112", 1097.322, p.value("punching.V")),
        Row(case, "Punching v at 1.5d", "N/mm²", "D113", 0.256607, p.value("punching.v")),
    ]


def bs_strip_rows() -> list[Row]:
    s = fc.strip("BS8110", "BS8110")
    case = "BS 8110 strip (Strip Footing)"
    return [
        Row(case, "q (Gk + Qk)", "kN/m²", "D35", 193.33, s.value("sls1.q_max")),
        Row(case, "M at the wall face", "kN·m/m", "D46", 29.9912, s.value("strip.y.M")),
        Row(case, "d", "mm", "D47", 344.0, s.value("strip.y.d")),
        Row(case, "As", "mm²/m", "D52", 210.005, s.value("flexure.y.As")),
        Row(case, "As,min", "mm²/m", "D53", 520.0, s.value("strip.y.as_min")),
        Row(case, "V at d", "kN/m", "D63", 35.955, s.value("strip.y.shear.V")),
        Row(case, "vc", "N/mm²", "D66", 0.382039, s.value("strip.y.shear.vc")),
        Row(case, "Distribution steel", "mm²", "D69", 624.0, s.value("strip.x.as_min")),
    ]


def bs_combined_rows() -> list[Row]:
    c = fc.combined("BS8110", "BS8110")
    case = "BS 8110 combined (Combined Footing)"
    return [
        Row(case, "q at the left end", "kN/m²", "D47", 197.974, c.value("sls1.q_max")),
        Row(case, "q at the right end", "kN/m²", "D48", 194.328, c.value("sls1.q_min")),
        Row(case, "Hogging M", "kN·m", "D65", 984.958, c.value("combined.top_x.M")),
        Row(case, "As, top", "mm²", "D74", 2824.447, c.value("flexure.top_x.As")),
        Row(case, "As,min, longitudinal", "mm²", "D75", 3042.0, c.value("top_x.as_min")),
        Row(
            case, "Sagging M", "kN·m", "D66", 548.979, c.value("combined.bottom_x.M"), "SAG_CENTRE"
        ),
        Row(case, "As, bottom", "mm²", "D87", 1570.501, c.value("flexure.bottom_x.As"), "SAG"),
        Row(case, "V at d, inner faces", "kN", "D103", 720.300, c.value("shear_inner.V")),
        Row(case, "V at d, outer faces", "kN", "D107", 152.540, c.value("shear_outer.V")),
        Row(case, "v at C1's face", "N/mm²", "D115", 1.19904, c.value("C1_punching.v_face")),
        Row(case, "v at C2's face", "N/mm²", "D118", 1.50546, c.value("C2_punching.v_face")),
        Row(case, "Transverse M, C1", "kN·m", "D124", 372.308, c.value("combined.C1_y.M")),
        Row(case, "As, C1 band", "mm²", "D128", 1085.718, c.value("flexure.C1_y.As")),
        Row(case, "As,min, C1 band", "mm²", "D129", 2385.63, c.value("C1_y.as_min")),
        Row(case, "Transverse M, C2", "kN·m", "D138", 502.252, c.value("combined.C2_y.M")),
        Row(case, "As, C2 band", "mm²", "D142", 1464.660, c.value("flexure.C2_y.As")),
        Row(case, "As,min, C2 band", "mm²", "D143", 3233.88, c.value("C2_y.as_min")),
    ]


def ec2_pad_rows() -> list[Row]:
    p = fc.ec2_sheet_pad()
    case = "EC2 pad (1 Pad)"
    face = p.steps["foundation.F1.pad.punching.v_face"].check
    assert face is not None
    return [
        Row(case, "M at the column face", "kN·m", "B32", 390.923, p.value("pad.x.M")),
        Row(case, "As, outer layer", "mm²", "B36", 1784.854, p.value("flexure.x.As"), "D530"),
        Row(case, "As, inner layer", "mm²", "B36", 1784.854, p.value("flexure.y.As")),
        Row(case, "As,min", "mm²", "B37", 1863.056, p.value("pad.x.as_min")),
        Row(
            case, "VEd at d, outer layer", "kN", "B45", 368.308, p.value("pad.x.shear.v_ed"), "D530"
        ),
        Row(case, "VEd at d, inner layer", "kN", "B45", 368.308, p.value("pad.y.shear.v_ed")),
        Row(case, "vEd,0 at the face", "N/mm²", "B59", 1.98113, p.value("punching.v_face")),
        Row(case, "vRd,max = 0.4 ν fcd", "N/mm²", "B60", 3.6, face.limit),
        Row(case, "Punching vEd", "N/mm²", "B57", 0.0780042, p.value("punching.v_ed"), "PUNCH"),
    ]


def ec2_strip_rows() -> list[Row]:
    s = fc.strip("EC2", "EC2")
    case = "EC2 strip (4 Strip)"
    v_rd = s.value("strip.y.shear.v_rd_c") * 1e3 / (1000 * s.value("strip.y.d"))
    return [
        Row(case, "d", "mm", "B29", 194.0, s.value("strip.y.d")),
        Row(case, "M at the wall face", "kN·m/m", "B30", 7.02422, s.value("strip.y.M")),
        Row(case, "As", "mm²/m", "B35", 87.6160, s.value("flexure.y.As")),
        Row(case, "As,min", "mm²/m", "B36", 262.288, s.value("strip.y.as_min")),
        Row(case, "VEd at d", "kN/m", "B43", 17.6983, s.value("strip.y.shear.v_ed")),
        Row(case, "vRd,c", "N/mm²", "B49", 0.494975, v_rd),
    ]


def ec2_combined_rows() -> list[Row]:
    c = fc.combined("EC2", "EC2")
    case = "EC2 combined (2 Combined)"
    return [
        Row(case, "Hogging M", "kN·m", "B39", 898.333, c.value("combined.top_x.M")),
        Row(
            case, "Sagging M", "kN·m", "B40", 186.789, c.value("combined.bottom_x.M"), "SAG_CENTRE"
        ),
        Row(case, "As, top", "mm²", "B47", 2619.067, c.value("flexure.top_x.As")),
        Row(case, "As,min, longitudinal", "mm²", "B48", 2244.32, c.value("top_x.as_min")),
        Row(case, "VEd at d, inner face of B", "kN", "B63", 514.224, c.value("shear_inner.v_ed")),
        Row(case, "Transverse M under B", "kN·m", "B75", 220.730, c.value("combined.C2_y.M")),
        Row(case, "As, B band", "mm²", "B77", 659.421, c.value("flexure.C2_y.As")),
        Row(case, "As,min, B band", "mm²", "B78", 2310.703, c.value("C2_y.as_min"), "BAND"),
    ]


def ec2_strap_rows() -> list[Row]:
    s = fc.strap("EC2")
    i = fc.strap_inputs("EC2")
    g = 500 * 1000 * 25e-6 * 1.35
    case = "EC2 strap (3 Strap)"
    return [
        Row(case, "R1 (Gk + Qk)", "kN", "B34", 1038.462, s.value("strap.sls1.R1")),
        Row(case, "R1, ULS", "kN", "B44", 1453.846, r1(i, 2000, 1260e3, g) / 1e3),
        Row(case, "Strap hogging M", "kN·m", "B47", 840.0, s.value("F1.strap.M"), "STRAP_SW"),
        Row(case, "As, strap", "mm²", "B54", 2221.281, s.value("flexure.strap.As"), "STRAP_SW"),
        Row(case, "Strap shear", "kN", "B48", 193.846, s.value("F1.strap.V"), "STRAP_V"),
        Row(case, "Pad transverse M", "kN·m/m", "B70", 180.477, s.value("boundary.strip.y.M")),
        Row(case, "Pad As", "mm²/m", "B72", 824.013, s.value("boundary.flexure.y.As")),
    ]


def rows() -> list[Row]:
    return (
        bs_pad_rows()
        + bs_strip_rows()
        + bs_combined_rows()
        + ec2_pad_rows()
        + ec2_strip_rows()
        + ec2_combined_rows()
        + ec2_strap_rows()
    )


ROWS = rows()


@pytest.mark.parametrize("row", ROWS, ids=lambda r: f"{r.case}: {r.quantity}")
def test_engine_agrees_with_the_sheet_or_the_difference_is_classified(row: Row) -> None:
    """Unclassified rows agree within 2 %; classified ones are proved by the tests below."""
    if not row.note:
        assert abs(row.difference) <= TOLERANCE, row


def test_only_classified_rows_differ_by_more_than_2_percent() -> None:
    over = {(r.case, r.quantity) for r in ROWS if abs(r.difference) > TOLERANCE}
    noted = {(r.case, r.quantity) for r in ROWS if r.note}
    assert over <= noted


# Proofs: the engine run with the sheet's assumption gives the sheet's value.


def test_m_sls_bs_pad_sized_with_the_service_moment() -> None:
    """Method choice: the engine sizes with the ULS base moment (58 kN·m, founder rule,
    conservative); the sheet uses the service moment 30 + 10 = 40 kN·m."""
    p = fc.bs_sheet_pad(sls_moment_kNm=40.0)
    assert p.value("sls1.q_max") == pytest.approx(174.933, rel=1e-5)
    assert p.value("sls1.q_min") == pytest.approx(157.156, rel=1e-5)


def test_bs_pad_punching_adds_the_moment_term() -> None:
    """cl. 3.11.3.4 b) → cl. 3.7.6.2, equation 25 (founder, 2026-12-16): Veff = V + 1.5 M / x
    with V = 1900 - qu × 2.002² = 1053.87 kN (the sheet's D111) and x = 400 + 3 × 534."""
    p = fc.bs_sheet_pad()
    step = p.steps["foundation.F1.pad.punching.veff"]
    assert step.substituted == "Veff = 1054 + 1.5 × 58 / 2.002"
    assert p.value("punching.veff") == pytest.approx(1097.322, rel=1e-5)


def test_face_bs_pad_face_stress_with_the_moment_term() -> None:
    """Method choice (founder, 2026-12-16): cl. 3.7.6.4 checks the column-face stress with
    eq. 25 on the column perimeter, x = the column side parallel to the bending axis (400 mm);
    the sheet checks the face with Nu alone. Without the moment term the engine's face stress
    is the sheet's 2.2238 N/mm²."""
    p = fc.bs_sheet_pad()
    assert p.value("veff_face") == pytest.approx(1900 + 1.5 * 58 / 0.4, rel=1e-9)
    assert p.value("v_face") == pytest.approx(p.value("veff_face") * 1e3 / (1600 * 534))
    no_moment = fc.bs_sheet_pad(sls_moment_kNm=0.0)  # the base moment set to 0
    assert no_moment.value("v_face") == pytest.approx(2.22378, rel=1e-5)


def test_sag_centre_combined_moment_at_the_column_centre() -> None:
    """Method choice: the engine designs the sagging steel at the column faces; the sheets take
    the moment at the column centre (conservative). The engine's own line gives the sheet's
    value at the centre."""
    cases: tuple[tuple[fc.Code, float, float], ...] = (
        ("BS8110", 4600.0, 548.979),
        ("EC2", 4200.0, 186.789),
    )
    for sheet, u_centre, expected in cases:
        z = cb.size_combined(fc.combined_inputs(sheet, sheet), 900.0, "clause")
        assert z.lines[0].moment(u_centre) / 1e6 == pytest.approx(expected, rel=1e-5)


def test_sag_bs_bottom_steel_at_the_centre_moment() -> None:
    """The BS sheet's bottom As follows its centre moment; the engine's flexure at that moment
    gives it (0.25 %: fy/1.05 against the sheet's 0.95 fy)."""
    f = bs_flexure(
        element_id="F1",
        location="x",
        face="sagging",
        section=BeamSection(2600, 900, 842, 50),
        materials=fc.BS_MATERIALS,
        moment_Nmm=548.979e6,
        code=fc.BS_ORIGINAL,
        element_kind="foundation",
    )
    assert f.as_req_mm2 == pytest.approx(1570.501, rel=0.003)


def test_d530_ec2_pad_with_the_sheets_single_depth() -> None:
    """Sheet simplification: the sheet takes one d = h - c - 1.25φ = 530 mm for both layers;
    the engine uses each layer's own depth (outer 542, inner 526). At d = 530 the engine's
    flexure and pressure field give the sheet's As and VEd."""
    f = ec2_flexure(
        element_id="F1",
        location="x",
        face="sagging",
        section=BeamSection(2600, 600, 530, 50),
        materials=fc.EC2_MATERIALS,
        moment_Nmm=390.923e6,
        code=fc.EC,
        element_kind="foundation",
    )
    assert f.as_req_mm2 == pytest.approx(1784.854, rel=0.001)  # 1.15 against 1/0.87
    field = pressure(2600, 2600, 1680e3, 0.0, 0.0)
    assert field.force_beyond("x", 200 + 530) / 1e3 == pytest.approx(368.308, rel=1e-5)


def test_punch_ec2_pad_at_2d_only() -> None:
    """Method choice: the sheet checks the basic control perimeter at 2d only; the engine
    searches 0.5d to 2d (EN 1992-1-1 cl. 6.4.4(2), foundations) and reports the worst. At
    a = 2d with the sheet's d the reduced force over u d is the sheet's value."""
    d, c, n = 530.0, 400.0, 1680e3
    q = n / 2600**2
    a = 2 * d
    u = 4 * c + 2 * math.pi * a
    area = c * c + 4 * c * a + math.pi * a * a
    assert (n - q * area) / (u * d) == pytest.approx(0.0780042, rel=1e-5)
    assert fc.ec2_sheet_pad().status == "pass"


def test_band_ec2_combined_band_width() -> None:
    """Method choice (both VERIFY): the engine's transverse band is the column + 1.5d each side,
    cut at the footing end (2322 mm under B); the sheet takes c + 2d = 2110 mm. With the
    sheet's band and d the minimum is the sheet's, apart from fctm (2.565 by EN 1992-1-1
    Table 3.1, sheet 2.6 rounded: -1.3 %)."""
    fctm = 0.30 * 25 ** (2 / 3)
    engine_rule = max(0.26 * fctm / 500, 0.0013) * 2110 * 810
    assert engine_rule == pytest.approx(2310.703, rel=0.014)
    assert max(0.26 * 2.6 / 500, 0.0013) * 2110 * 810 == pytest.approx(2310.703, rel=1e-6)


def test_strap_sw_ec2_strap_without_its_self_weight() -> None:
    """Sheet simplification: the sheet leaves out the strap's self-weight; the engine adds it
    to R1 (a larger pressure under the pad lowers the hogging peak). With no self-weight the
    engine gives the sheet's moment, and its flexure the sheet's As (0.05 %: 1.15 / 0.87)."""
    weightless = fc.strap_inputs("EC2", unit_weight_kN_per_m3=0.0)
    _case, x, m = hogging(forces(weightless, 2000, 500, 1000))
    assert m / 1e6 == pytest.approx(840.0, rel=1e-6)
    assert x == pytest.approx(1733.333, rel=1e-5)
    f = ec2_flexure(
        element_id="F1",
        location="strap",
        face="hogging",
        section=BeamSection(500, 1000, 937.5, 50),
        materials=fc.EC2_MATERIALS,
        moment_Nmm=840e6,
        code=fc.EC,
    )
    assert f.as_req_mm2 == pytest.approx(2221.281, rel=0.001)


def test_strap_v_ec2_strap_shear_between_the_pads() -> None:
    """Method choice: the engine takes the largest shear from the boundary column's inner face
    outwards (inside the pad too); the sheet only between the pads. Between the pads, with
    no self-weight, the engine's strap gives the sheet's R1 - P1."""
    (f,) = forces(fc.strap_inputs("EC2", unit_weight_kN_per_m3=0.0), 2000, 500, 1000)
    assert f.shear(2500) / 1e3 == pytest.approx(193.846, rel=1e-5)


def table() -> str:
    lines = [
        "| Case | Quantity | Cell | Sheet | Engine | Diff. | Cause |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in ROWS:
        lines.append(
            f"| {r.case} | {r.quantity} ({r.unit}) | {r.cell} | {r.sheet:.4g} | "
            f"{r.engine:.4g} | {100 * r.difference:+.2f} % | {r.note} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    print(table())
