"""EC2 pad footing (spec 22 step 1c).

Hand calculations written here by Claude, not by an engineer. UK NA (γc 1.5, γs 1.15, αcc
0.85 in flexure): 300 × 300 column, Gk 600, Qk 200 kN, NEd 1.35 × 600 + 1.5 × 200 = 1110 kN,
allowable 150 kN/m² gross, D 1.0 m, γs 18, γc 25, cover 50, C30/37, fyk 500. The pad sizes
to 2500 × 2500 and the first thickness that passes is 400 mm:
  q = 1110 / 2.5² = 177.6 kN/m²; face at 150 mm, cantilever t = 1100 mm
  M = q B t² / 2 = 268.62 kN·m; the x bars flip between Y12 and Y16 as d moves, so the pass
  with d for Y16 is kept (conservative, as slabs): d = 400 - 50 - 8 = 342, inner
  400 - 50 - 16 - 6 = 328 with Y12 bars
  shear at d from the face: VEd = q B (1100 - d); VRd,c per cl. 6.2.2(1)
  punching: perimeters a = 0.5d … 2d (0.25d steps), u = 4c + 2πa, VEd,red = NEd - q A(a),
  vRd = max(0.12 k (100 ρl fck)^⅓, 0.035 k^1.5 √fck) × 2d/a, ρl = √(ρx ρy)
Published: JRC EUR 26566 EN (2014) p. 109, footing B-2 (CEN): 2.0 × 2.0 m under NEd 5780.18
kN: σEd = 1445 kN/m². Its bar force comes from the cl. 9.8.2.2 tie model (As 3353 mm², p. 110),
not bending at the column face, so As is not comparable (tracker row 5.5).
"""

import math

import pytest

from engine.calc_trace import CalcStep
from engine.codes.base import CodeSettings
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.codes.ec2.pad import EC2PadDesign, EC2PadInputs, design_pad
from engine.design.pad import PadLoads, PadSoil
from engine.detailing.slab_bars import BarSpacing

UK = EC2()
CEN = EC2(CodeSettings(edition="Recommended (CEN)"))
MAT = EC2BeamMaterials(30.0, 500.0)
N_ED = 1.35 * 600e3 + 1.5 * 200e3
LOADS = PadLoads(600e3, 200e3, (("Nmax", N_ED),), 0.0, 0.0)
SOIL = PadSoil("SP1", "Laterite", 150.0, "gross", 18.0, 1000.0)
SIZES = (12.0, 16.0, 20.0, 25.0)


def pad(
    given: tuple[float | None, float | None, float | None] = (None, None, None),
    bars: tuple[BarSpacing | None, BarSpacing | None] = (None, None),
    loads: PadLoads = LOADS,
) -> EC2PadDesign:
    inputs = EC2PadInputs("F1", loads, SOIL, (300.0, 300.0), 25.0, 50.0, SIZES, "Y", given, bars)
    return design_pad(inputs, MAT, UK)


def step(d: EC2PadDesign, key: str) -> CalcStep:
    return next(s for s in d.steps if s.id.endswith(key))


def num(d: EC2PadDesign, key: str) -> float:
    value = step(d, key).value
    assert isinstance(value, float)
    return value


def test_square_pad_hand_calc() -> None:
    d = pad()
    assert (d.sizing.length_mm, d.sizing.thickness_mm) == (2500.0, 400.0)
    assert d.status == "pass"
    q = N_ED / 2500.0**2
    assert num(d, "pad.x.M") == pytest.approx(q * 2500 * 1100**2 / 2 / 1e6, rel=1e-9)
    dx, dy = num(d, "pad.x.d"), num(d, "pad.y.d")
    assert (dx, dy) == (342.0, 328.0)
    assert d.bars == ("Y12 @ 125", "Y12 @ 125")
    assert num(d, "pad.x.shear.v_ed") == pytest.approx(q * 2500 * (1100 - dx) / 1e3, rel=1e-9)
    fctm = 0.30 * 30 ** (2 / 3)
    assert num(d, "pad.x.as_min") == pytest.approx(
        max(0.26 * fctm / 500, 0.0013) * 2500 * dx, rel=1e-9
    )


def test_punching_takes_the_worst_perimeter_within_2d() -> None:
    d = pad()
    q = N_ED / 2500.0**2
    dx, dy = num(d, "pad.x.d"), num(d, "pad.y.d")
    dm = (dx + dy) / 2
    rho = math.sqrt(num(d, "pad.x.as_prov") / (2500 * dx) * num(d, "pad.y.as_prov") / (2500 * dy))
    k = min(1 + math.sqrt(200 / dm), 2.0)
    vc = max(0.18 / 1.5 * k * (100 * rho * 30) ** (1 / 3), 0.035 * k**1.5 * math.sqrt(30))
    worst = 0.0
    for i in range(7):
        a = (0.5 + 0.25 * i) * dm
        u = 1200 + 2 * math.pi * a
        area = 300**2 + 2 * a * 600 + math.pi * a**2
        worst = max(worst, (N_ED - q * area) / (u * dm) / (vc * 2 * dm / a))
    check = step(d, "punching.v_rd").check
    assert check is not None
    assert num(d, "punching.v_rd") / check.limit == pytest.approx(worst, rel=1e-9)
    nu = 0.6 * (1 - 30 / 250)
    face = step(d, "punching.v_face")
    assert face.check is not None
    assert face.check.limit == pytest.approx(0.4 * nu * 30 / 1.5, rel=1e-9)
    assert num(d, "punching.v_face") == pytest.approx(N_ED / (1200 * dm), rel=1e-9)


def test_moments_raise_beta_at_the_face() -> None:
    """β = 1 + 1.8 √((ey/cx)² + (ex/cy)²), ey = Mx/NEd: Mx 50 kN·m → ey 45.05 mm."""
    loads = PadLoads(600e3, 200e3, (("Nmax", N_ED),), 50e6, 0.0)
    d = pad(given=(2700.0, 2700.0, 450.0), loads=loads)
    beta = 1 + 1.8 * (50e6 / N_ED) / 300
    dm = (num(d, "pad.x.d") + num(d, "pad.y.d")) / 2
    assert num(d, "punching.v_face") == pytest.approx(beta * N_ED / (1200 * dm), rel=1e-9)


def test_crack_control_spacing_above_200_mm() -> None:
    d = pad()
    spacing = step(d, "pad.x.spacing_max")
    assert spacing.check is not None and spacing.check.status == "pass"
    assert spacing.check.limit <= 250.0
    assert "Table 7.3N" in spacing.clause


def test_engineers_thickness_and_bars_are_checked_not_replaced() -> None:
    d = pad(given=(2500.0, 2500.0, 300.0), bars=(BarSpacing(12.0, 300.0), None))
    assert d.sizing.thickness_mm == 300.0
    assert "engineer's bars" in step(d, "pad.x.bars").title
    assert d.status == "fail"


def test_published_jrc_footing_b2_pressure() -> None:
    """JRC EUR 26566 EN p. 109: σEd = NEd / (B L) = 5780.18 / 2.0² = 1445 kN/m²."""
    loads = PadLoads(4000e3, 300e3, (("Nmax", 5780.18e3),), 0.0, 0.0)
    soil = PadSoil("SP1", "soil", 2000.0, "gross", 18.0, 1200.0)
    inputs = EC2PadInputs(
        "B2",
        loads,
        soil,
        (500.0, 500.0),
        25.0,
        40.0,
        (16.0, 20.0, 25.0),
        "Y",
        (2000.0, 2000.0, 800.0),
    )
    d = design_pad(inputs, EC2BeamMaterials(25.0, 500.0), CEN)
    assert d.sizing.uls[0][1].q0_MPa * 1e3 == pytest.approx(1445.0, rel=0.02)
    assert num(d, "pad.x.M") == pytest.approx(1445.045 * 2.0 * 0.75**2 / 2, rel=1e-6)


def test_steps_cite_en1992_and_no_bs_terms() -> None:
    d = pad()
    ids = [s.id for s in d.steps]
    assert len(ids) == len(set(ids))
    for s in d.steps[d.sizing.steps.__len__() :]:
        assert s.clause
        assert "BS 8110" not in s.clause and "fcu" not in s.formula
    assert "cl. 6.4.4(2)" in step(d, "punching.v_rd").clause
