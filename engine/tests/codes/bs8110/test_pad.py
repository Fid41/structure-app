"""BS 8110 pad footing (spec 22 step 1b).

Source of the rules: docs/verification/bs8110-tables.md (pad clauses, founder's copy). Hand
calculations written here by Claude, not by an engineer: a 300 × 300 column, Gk 600, Qk 200
kN, NEd 1.4 × 600 + 1.6 × 200 = 1160 kN, allowable 150 kN/m² gross, D 1.0 m, γs 18, γc 24,
cover 50, C30, fy 460 (Amd 3: fy/γms = 400). The pad sizes to 2500 × 2500 and the first
thickness that passes is 450 mm:
  q = 1160 / 2.5² = 185.6 kN/m²; face at 150 mm, cantilever t = 1100 mm
  M = q B t² / 2 = 185.6 × 2.5 × 1.1² / 2 = 280.72 kN·m (both ways)
  Y16 bars: d (outer, x) = 450 - 50 - 8 = 392; d (inner, y) = 450 - 50 - 16 - 8 = 376
  shear at d from the face: V = q B (1100 - d)
  punching at 1.5d, d = 384: side a = 300 + 3 × 384 = 1452; V = 1160 - q a²
  vc = 0.79 (100As/bd)^⅓ (400/d)^¼ / 1.25 × (fcu/25)^⅓, (400/d)^¼ ≥ 0.67 (Table 3.8)
"""

import pytest

from engine.calc_trace import CalcStep
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.pad import PadDesign, PadInputs, design_pad
from engine.design.errors import DesignInputError
from engine.design.pad import PadLoads, PadSoil
from engine.detailing.slab_bars import BarSpacing

BS = BS8110()
MAT = BeamMaterials(30.0, 460.0)
N_ED = 1.4 * 600e3 + 1.6 * 200e3
LOADS = PadLoads(600e3, 200e3, (("Nmax", N_ED), ("Nmin", 600e3)), 0.0, 0.0)
SOIL = PadSoil("SP1", "Laterite", 150.0, "gross", 18.0, 1000.0)
SIZES = (12.0, 16.0, 20.0, 25.0)
Q = N_ED / 2500.0**2  # N/mm²


def pad(
    column: tuple[float, float] = (300.0, 300.0),
    given: tuple[float | None, float | None, float | None] = (None, None, None),
    bars: tuple[BarSpacing | None, BarSpacing | None] = (None, None),
    loads: PadLoads = LOADS,
) -> PadDesign:
    inputs = PadInputs("F1", loads, SOIL, column, 24.0, 50.0, SIZES, "Y", given, bars)
    return design_pad(inputs, MAT, BS)


def step(d: PadDesign, key: str) -> CalcStep:
    return next(s for s in d.steps if s.id.endswith(key))


def num(d: PadDesign, key: str) -> float:
    value = step(d, key).value
    assert isinstance(value, float)
    return value


def vc(as_mm2: float, b: float, d: float) -> float:
    rho = min(100 * as_mm2 / (b * d), 3.0)
    depth: float = max((400 / d) ** 0.25, 0.67)
    return float(0.79 * rho ** (1 / 3) * depth / 1.25 * (30 / 25) ** (1 / 3))


def test_square_pad_hand_calc() -> None:
    d = pad()
    assert (d.sizing.length_mm, d.sizing.thickness_mm) == (2500.0, 450.0)
    assert d.status == "pass"
    assert num(d, "pad.x.M") == pytest.approx(Q * 2500 * 1100**2 / 2 / 1e6, rel=1e-9)
    assert num(d, "pad.x.d") == 392.0 and num(d, "pad.y.d") == 376.0
    for axis, dd in (("x", 392.0), ("y", 376.0)):
        assert num(d, f"pad.{axis}.shear.V") == pytest.approx(
            Q * 2500 * (1100 - dd) / 1e3, rel=1e-9
        )
        as_prov = num(d, f"pad.{axis}.as_prov")
        assert num(d, f"pad.{axis}.shear.vc") == pytest.approx(vc(as_prov, 2500, dd), rel=1e-9)
    a = 300 + 3 * 384.0
    assert num(d, "punching.V") == pytest.approx((N_ED - Q * a**2) / 1e3, rel=1e-9)
    assert num(d, "punching.v") == pytest.approx((N_ED - Q * a**2) / (4 * a * 384), rel=1e-9)
    assert num(d, "punching.v_face") == pytest.approx(N_ED / (1200 * 384), rel=1e-9)


def test_a_thinner_pad_fails_so_450_is_the_thinnest() -> None:
    thinner = pad(given=(2500.0, 2500.0, 400.0))
    assert thinner.status == "fail"
    assert pad().sizing.thickness_mm == 450.0


def test_lx_is_the_longer_side_and_its_bars_are_the_outer_layer() -> None:
    """cl. 3.11.1: for bases lx is the LONGER side (the opposite of slabs)."""
    d = pad(given=(2000.0, 3000.0, 600.0))
    assert step(d, "pad.lx").value == "lx = 3000 mm (along column y), ly = 2000 mm"
    assert "outer" in step(d, "pad.y.d").title and "inner" in step(d, "pad.x.d").title
    assert num(d, "pad.y.d") > num(d, "pad.x.d")
    square = pad()
    assert "outer" in step(square, "pad.x.d").title


def test_bars_concentrate_when_lc_exceeds_3c_over_4_plus_9d_over_4() -> None:
    """lc = 1250 > 0.75 × 300 + 2.25 × 392 = 1107: 2/3 of As within c + 3d = 1476 mm."""
    d = pad()
    assert step(d, "pad.x.lc").value == "concentrated"
    assert "in the middle 1476 mm" in d.bars[0]
    # 1500 × 1500 × 500 under 600 × 600: lc 750 < 0.75 × 600 + 2.25 × 442 = 1444.5
    wide_column = pad(column=(600.0, 600.0), given=(1500.0, 1500.0, 500.0))
    assert step(wide_column, "pad.x.lc").value == "uniform"
    assert "middle" not in wide_column.bars[0]


def test_engineers_bars_and_thickness_are_checked_not_replaced() -> None:
    light = BarSpacing(12.0, 300.0)
    d = pad(given=(2500.0, 2500.0, 450.0), bars=(light, None))
    assert d.sizing.thickness_mm == 450.0
    assert "engineer's bars" in step(d, "pad.x.bars").title
    check = step(d, "pad.x.as_prov").check
    assert check is not None and check.status == "fail"
    assert d.status == "fail"


def test_punching_perimeter_outside_a_small_pad_is_not_checked() -> None:
    small = PadLoads(80e3, 20e3, (("Nmax", 144e3),), 0.0, 0.0)
    d = pad(loads=small)
    assert "outside the pad" in str(step(d, "punching.perimeter").value)
    assert not any(s.id.endswith("punching.v_vc") for s in d.steps)


def test_steps_cite_bs8110_pad_clauses_with_the_edition() -> None:
    d = pad()
    ids = [s.id for s in d.steps]
    assert len(ids) == len(set(ids))
    assert all(s.clause for s in d.steps)
    assert "cl. 3.11.1" in step(d, "pad.lx").clause
    assert "cl. 3.7.7.3" in step(d, "punching.v").clause
    assert step(d, "pad.x.M").clause.startswith("BS 8110-1:1997 + Amd 3 (2007)")


def test_fy_500_is_refused() -> None:
    with pytest.raises(DesignInputError, match="250, 410 or 460"):
        design_pad(
            PadInputs("F1", LOADS, SOIL, (300.0, 300.0), 24.0, 50.0, SIZES, "Y"),
            BeamMaterials(30.0, 500.0),
            BS,
        )


def test_punching_adds_the_base_moment_about_the_worse_axis() -> None:
    """cl. 3.11.3.4 b) → cl. 3.7.6.2, eq. 25: Veff = V + 1.5 M / x, x the perimeter side
    parallel to the axis of bending, each axis on its own (founder 2026-12-16). Mx (about the
    column's x axis) uses the side along x, cx + 3d; My the side along y, cy + 3d."""
    moments = PadLoads(600e3, 200e3, (("Nmax", N_ED), ("Nmin", 600e3)), 30e6, 50e6)
    plain = pad(given=(2500.0, 2500.0, 450.0))
    d = pad(given=(2500.0, 2500.0, 450.0), loads=moments)
    v = num(plain, "punching.V")  # no moment: V = N - reaction inside the perimeter
    dd = (num(d, "pad.x.d") + num(d, "pad.y.d")) / 2
    side = 300 + 3 * dd
    assert num(d, "punching.veff") == pytest.approx(v + 1.5 * 50e3 / side, rel=1e-9)
    assert "about y governs" in step(d, "punching.veff").title
    assert num(d, "punching.V") == num(d, "punching.veff")
    u = 4 * side
    assert num(d, "punching.v") == pytest.approx(num(d, "punching.veff") * 1e3 / (u * dd))
    # cl. 3.7.6.4: the face stress with eq. 25 on the column perimeter, x = the column side
    # parallel to the bending axis (300 for both); My governs
    face = (N_ED + 1.5 * 50e6 / 300) / 1e3
    assert num(d, "punching.veff_face") == pytest.approx(face, rel=1e-9)
    assert num(d, "punching.v_face") == pytest.approx(face * 1e3 / (1200 * dd), rel=1e-9)


def test_punching_side_is_parallel_to_the_bending_axis() -> None:
    """300 × 600 column, My only: x is the side along y, 600 + 3d (not 300 + 3d)."""
    only_my = PadLoads(600e3, 200e3, (("Nmax", N_ED),), 0.0, 60e6)
    d = pad(column=(300.0, 600.0), given=(3000.0, 3000.0, 500.0), loads=only_my)
    dd = (num(d, "pad.x.d") + num(d, "pad.y.d")) / 2
    v = N_ED - N_ED / 3000**2 * (300 + 3 * dd) * (600 + 3 * dd)  # the moment adds no net reaction
    assert num(d, "punching.veff") == pytest.approx((v + 1.5 * 60e6 / (600 + 3 * dd)) / 1e3)


def test_no_moment_no_effective_shear_step() -> None:
    assert not any(s.id.endswith("punching.veff") for s in pad().steps)
