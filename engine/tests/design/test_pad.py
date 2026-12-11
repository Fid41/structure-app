"""Pad sizing and soil pressures (spec 22 step 1a).

Hand calculations written here (by Claude, not an engineer): Gk 600, Qk 200 kN, allowable
150 kN/m², founding depth 1.0 m, h 400 mm, γc 24, γs 18 kN/m³:
  w = 0.4 × 24 + 0.6 × 18 = 20.4 kN/m²
  gross: 800/A + 20.4 ≤ 150 → A ≥ 6.173 m² → 2.4846 m → 2500 (2450: 153.7 kN/m² fails)
  net (overburden 1.0 × 18 = 18): 800/A + 20.4 - 18 ≤ 150 → A ≥ 5.420 → 2328 → 2350
"""

import math

import pytest

from engine.calc_trace import CalcStep
from engine.design.errors import DesignInputError
from engine.design.pad import PadLoads, PadSizing, PadSoil, pressure, size_pad

LOADS = PadLoads(600e3, 200e3, (("Nmax", 1160e3), ("Nmin", 600e3)), 0.0, 0.0)
SOIL = PadSoil("SP1", "Laterite", 150.0, "gross", 18.0, 1000.0)
COLUMN = (300.0, 300.0)


def size(
    loads: PadLoads = LOADS,
    soil: PadSoil = SOIL,
    given: tuple[float | None, float | None] = (None, None),
) -> PadSizing:
    return size_pad("F1", loads, soil, COLUMN, 400.0, 24.0, given)


def step(s: PadSizing, key: str) -> CalcStep:
    return next(x for x in s.steps if x.id.endswith(key))


def test_gross_sizing_hand_calc() -> None:
    s = size()
    assert (s.length_mm, s.width_mm) == (2500.0, 2500.0)
    assert step(s, ".w").value == pytest.approx(20.4)
    assert step(s, "sls1.q_max").value == pytest.approx(800 / 6.25 + 20.4)
    assert s.status == "pass"
    tight = size(given=(2450.0, 2450.0))
    assert step(tight, "sls1.q_max").value == pytest.approx(800 / 2.45**2 + 20.4)
    assert tight.status == "fail"


def test_net_sizing_takes_off_the_overburden() -> None:
    s = size(soil=PadSoil("SP1", "Laterite", 150.0, "net", 18.0, 1000.0))
    assert s.length_mm == 2350.0
    assert step(s, "sls1.q_max").value == pytest.approx(800 / 2.35**2 + 20.4 - 18.0)
    assert "net" in str(step(s, ".soil").value)
    assert size_pad("F1", LOADS, SOIL, COLUMN, 400.0, 24.0, (2300.0, 2300.0)).status == "fail"


def test_moments_add_a_linear_pressure_hand_calc() -> None:
    """Mx 50 kN·m on 2.5 × 2.5 m, P = 800 + 20.4 × 6.25 = 927.5 kN:
    q = 927.5/6.25 ± 6 × 50/(2.5 × 2.5²) = 148.4 ± 19.2."""
    loads = PadLoads(600e3, 200e3, (("Nmax", 1160e3),), 50e6, 0.0)
    s = size(loads, given=(2500.0, 2500.0))
    assert step(s, "sls1.q_max").value == pytest.approx(148.4 + 19.2)
    assert step(s, "sls1.q_min").value == pytest.approx(148.4 - 19.2)
    assert s.status == "fail"  # 167.6 > 150
    # sizing: 800/s² + 300/s³ ≤ 129.6: 2.65 m gives 130.04 (fails), 2.70 m 124.98
    assert size(loads).length_mm == 2700.0


def test_tension_under_the_pad_fails() -> None:
    """Gk 100 kN, My 200 kN·m on 2 × 2 m: P = 100 + 20.4 × 4 = 181.6 kN; e = 1.10 m > L/6;
    q,min = 181.6/4 - 6 × 200/8 = 45.4 - 150 = -104.6 kN/m² (no tension fails)."""
    loads = PadLoads(100e3, 0.0, (("Nmax", 140e3),), 0.0, 200e6)
    s = size(loads, given=(2000.0, 2000.0))
    assert step(s, "sls1.q_min").value == pytest.approx(45.4 - 150.0)
    check = step(s, "sls1.q_min").check
    assert check is not None and check.status == "fail"


def test_no_founding_depth_and_shallow_founding_are_refused() -> None:
    with pytest.raises(DesignInputError, match="SP1 has no founding depth"):
        size(soil=PadSoil("SP1", "Laterite", 150.0, "gross", 18.0, None))
    with pytest.raises(DesignInputError, match="less than the pad thickness"):
        size(soil=PadSoil("SP1", "Laterite", 150.0, "gross", 18.0, 300.0))


def test_calc_names_the_soil_and_prints_the_assumptions() -> None:
    s = size()
    assert "SP1 (Laterite)" in step(s, ".soil").title
    assert "gross" in str(step(s, ".soil").value)
    assert "settlement is not checked" in str(step(s, ".soil_note").value)
    assert "groundwater" in str(step(s, ".soil_note").value)
    assert "ULS base moments" in str(step(s, ".moments").value)
    assert all(x.clause for x in s.steps)
    assert len({x.id for x in s.steps}) == len(s.steps)


def test_uls_pressure_comes_from_the_column_loads_alone() -> None:
    s = size()
    nmax = dict(s.uls)["Nmax"]
    assert nmax.q0_MPa == pytest.approx(1160e3 / 2500.0**2)
    assert nmax.q_max_MPa == pytest.approx(nmax.q0_MPa)


def test_pressure_integrals_match_a_numerical_integration() -> None:
    f = pressure(2400.0, 2000.0, 1500e3, 80e6, 120e6)
    c = 200.0
    n = 4000
    dx = (1200.0 - c) / n
    xs = [c + (i + 0.5) * dx for i in range(n)]
    force = sum((f.q0_MPa + f.ax * x) * dx for x in xs) * 2000.0
    moment = sum((f.q0_MPa + f.ax * x) * (x - c) * dx for x in xs) * 2000.0
    assert f.force_beyond("x", c) == pytest.approx(force, rel=1e-6)
    assert f.moment_beyond("x", c) == pytest.approx(moment, rel=1e-6)
    assert f.force_in(-1200, 1200, -1000, 1000) == pytest.approx(1500e3)
    assert f.q_max_MPa - f.q_min_MPa == pytest.approx(
        2 * (6 * 120e6 / (2000 * 2400**2) + 6 * 80e6 / (2400 * 2000**2))
    )
    assert math.isclose(f.at(0, 0), f.q0_MPa)
