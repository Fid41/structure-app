"""Combined footings, EC2 UK NA (spec 22 step 2b-2). Hand calcs by Claude (not an engineer),
worked separately from the engine; inputs and SLS sizing as `test_combined.py` (BS 8110).

Case A (unequal loads, h 950 given): ULS 1.35Gk + 1.5Qk: N1 = 810 + 300 = 1110, N2 = 1215 +
450 = 1665 kN, w = 2775 / 5.1 = 544.12 kN/m. Zero shear u = 1110 / 544.12 = 2.040 m; M_hog =
544.12 × 2.040² / 2 - 1110 × 1.890 = -965.68 kN·m. Sagging at C2's outer face (u 4.300):
544.12 × 4.3² / 2 - 1110 × 4.15 - 1665 × 0.15 = 174.12 kN·m. Transverse under C2:
1665 × 2.05² / (8 × 2.35) = 372.18 kN·m.

Case B (flush at C1, h 600 and B 2500 given): the SLS pressures are the BS 8110 case B ones
(320.49 / 112.81 and 248.02 / 92.25 kN/m²). Column face at the flush C1: u0 = min(c2 + 3d,
c2 + 2c1), β = 1.4, NEd = 1.35 × 900 + 1.5 × 300 = 1665 kN.
"""

import pytest

from design.test_combined import inputs
from engine.calc_trace import CalcStep
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.codes.ec2.combined import design_combined
from engine.design import combined as cb

CODE = EC2()
MATERIALS = EC2BeamMaterials(fck_MPa=30, fyk_MPa=500)
REL = 1e-3
CASE_A = inputs(((600, 200), (900, 300)), given=(None, None, 950))
CASE_B = inputs(((900, 300), (600, 200)), 350, (None, 2500, 600), fixed_end=(0, 150))


def ec2(i: cb.CombinedInputs) -> cb.CombinedInputs:
    """The same footing with EC2 ULS loads (1.35Gk + 1.5Qk)."""
    cols = tuple(
        cb.CombinedColumn(
            c.column_id,
            c.along_mm,
            c.across_mm,
            type(c.loads)(
                c.loads.gk_N,
                c.loads.qk_N,
                (("6.10", 1.35 * c.loads.gk_N + 1.5 * c.loads.qk_N),),
                0,
                0,
            ),
        )
        for c in i.columns
    )
    return cb.CombinedInputs(**{**i.__dict__, "columns": cols})


def step(steps: tuple[CalcStep, ...], step_id: str) -> CalcStep:
    return next(s for s in steps if s.id == step_id)


def test_unequal_loads_hogging_top_bars_sagging_and_transverse() -> None:
    i = ec2(CASE_A)
    d = design_combined(i, MATERIALS, CODE)
    assert (d.sizing.length_mm, d.sizing.width_mm) == (5100, 2350)
    hog = cb.hogging(d.sizing, i)
    assert hog.u_mm == pytest.approx(2040, rel=REL)
    key = "foundation.F1.combined"
    assert step(d.steps, f"{key}.top_x.M").value == pytest.approx(965.68, rel=REL)
    assert d.bars["top"] != "none"
    assert step(d.steps, f"{key}.bottom_x.M").value == pytest.approx(174.12, rel=REL)
    assert step(d.steps, f"{key}.C2_y.M").value == pytest.approx(372.18, rel=REL)
    assert d.status == "pass"


def test_ec2_rules_minimum_steel_crack_control_and_beam_shear() -> None:
    d = design_combined(ec2(CASE_A), MATERIALS, CODE)
    key = "foundation.F1.combined.top_x"
    fctm = 0.30 * 30 ** (2 / 3)
    dx = step(d.steps, f"{key}.d").value
    assert isinstance(dx, float)
    assert step(d.steps, f"{key}.as_min").value == pytest.approx(
        max(0.26 * fctm / 500, 0.0013) * 2350 * dx, rel=REL
    )
    spacing = step(d.steps, f"{key}.spacing_max")
    assert "σs" in spacing.substituted  # h 950 > 200 mm: Table 7.3N applies
    assert spacing.check is not None and spacing.check.limit is not None
    assert spacing.check.limit <= 250
    shear = step(d.steps, "foundation.F1.combined.shear_inner.v_ed")
    assert shear.check is not None and shear.check.strength
    assert "VRd,c" in shear.title
    assert step(d.steps, "foundation.F1.combined.C1_punching.v_ed").check is not None


def test_flush_end_pressure_open_perimeter_and_face() -> None:
    i = ec2(CASE_B)
    d = design_combined(i, MATERIALS, CODE)
    expected = {1: (320.49, 112.81), 2: (248.02, 92.25)}
    for k, (q_max, q_min) in expected.items():
        assert step(d.steps, f"foundation.F1.sizing.sls{k}.q_max").value == pytest.approx(
            q_max, rel=REL
        )
        assert step(d.steps, f"foundation.F1.sizing.sls{k}.q_min").value == pytest.approx(
            q_min, rel=REL
        )
    dd = 400.0
    assert cb.band(d.sizing, i, 0, dd) == pytest.approx(300 + 1.5 * dd)
    a = 0.5 * dd
    u, area, open_end = cb.perimeter(d.sizing, i, 0, a, rounded=True)  # type: ignore[misc]
    assert open_end
    assert u == pytest.approx(300 + 2 * 300 + 3.141592653589793 * a)
    assert area == pytest.approx(300 * 300 + 2 * a * 300 + a * 300 + 3.141592653589793 * a**2 / 2)
    face = step(d.steps, "foundation.F1.combined.C1_punching.v_face")
    note = str(step(d.steps, "foundation.F1.combined.C1_punching.perimeter").value)
    d_mm = float(note.split("d = ")[1].split(" mm")[0])
    u0 = min(300 + 3 * d_mm, 300 + 2 * 300)
    assert face.value == pytest.approx(1.4 * 1665e3 / (u0 * d_mm), rel=REL)
    assert "open at the footing end" in note and "β = 1.400" in note
    assert face.check is not None and face.check.limit == pytest.approx(0.4 * 0.6 * 0.88 * 30 / 1.5)


def test_steps_have_unique_ids_and_en_clauses() -> None:
    d = design_combined(ec2(CASE_A), MATERIALS, CODE)
    ids = [s.id for s in d.steps]
    assert len(ids) == len(set(ids))
    assert all(s.clause for s in d.steps)
    assert not any("BS 8110" in s.clause for s in d.steps)
