"""Combined footings, BS 8110 (spec 22 step 2b-1). Hand calcs by Claude (not an engineer),
worked separately from the engine:

Case A (unequal loads): C1 Gk 600 / Qk 200, C2 Gk 900 / Qk 300 kN, 300 × 300 columns at
s = 4.0 m, soil 200 kN/m² gross, γs 18, D 1.5 m, γc 24, h 950 given.
  x̄ = 1200 × 4.0 / 2000 = 2.400 m from C1; L = 2 max(2.400 + 0.150, 4.150 - 2.400) = 5.100 m.
  w = 0.95 × 24 + 0.55 × 18 = 32.7 kN/m²; B ≥ 2000 / (5.1 × (200 - 32.7)) = 2.344 → 2.350 m.
  ULS 1.4Gk + 1.6Qk: N1 1160, N2 1740 kN; w = 2900 / 5.1 = 568.63 kN/m (no eccentricity).
  Zero shear u = 1160 / 568.63 = 2.040 m from the left end; M_hog = 568.63 × 2.040² / 2 -
  1160 × (2.040 - 0.150) = -1009.2 kN·m. Sagging at C2's outer face (u 4.300):
  568.63 × 4.3² / 2 - 1160 × 4.15 - 1740 × 0.15 = 181.96 kN·m.
  Transverse under C2: M = N (B - c)² / (8B) = 1740 × 2.05² / (8 × 2.35) = 388.96 kN·m.

Case B (end fixed flush at C1, heavier C1): C1 Gk 900 / Qk 300, C2 Gk 600 / Qk 200 kN,
B 2.5 m and h 600 given, allowable 350 kN/m².
  x̄ = 800 × 4.0 / 2000 = 1.600 m; left end -0.150 (flush): L = max(2 × 1.750, 4.300) = 4.300 m,
  centroid 2.000 m from C1: M = 1200 × (-2.0) + 800 × 2.0 = -800 kN·m.
  w = 0.6 × 24 + 0.9 × 18 = 30.6 kN/m², A = 10.75 m², P = 2000 + 328.95 = 2328.95 kN:
  q = 216.65 ± 6 × 800 / (2.5 × 4.3²) = 216.65 ± 103.84 → 320.49 / 112.81 kN/m² (trapezoidal).
  Gk: M = -600, P = 1828.95: q = 170.13 ± 77.88 → 248.02 / 92.25 kN/m².
"""

import math

import pytest

from engine.calc_trace import CalcStep
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.combined import design_combined
from engine.design import combined as cb
from engine.design.errors import DesignInputError
from engine.design.pad import PadLoads, PadSoil

CODE = BS8110()
MATERIALS = BeamMaterials(fcu_MPa=30, fy_MPa=460)
REL = 1e-3


def column(cid: str, gk_kN: float, qk_kN: float) -> cb.CombinedColumn:
    uls = (("1.4Gk + 1.6Qk", (1.4 * gk_kN + 1.6 * qk_kN) * 1e3),)
    return cb.CombinedColumn(cid, 300, 300, PadLoads(gk_kN * 1e3, qk_kN * 1e3, uls, 0, 0))


def inputs(
    loads: tuple[tuple[float, float], tuple[float, float]],
    allowable_kPa: float = 200,
    given: tuple[float | None, float | None, float | None] = (None, None, None),
    fixed_end: tuple[int, float] | None = None,
) -> cb.CombinedInputs:
    return cb.CombinedInputs(
        "F1",
        (column("C1", *loads[0]), column("C2", *loads[1])),
        4000,
        PadSoil("SP1", "Clay", allowable_kPa, "gross", 18, 1500),
        24,
        50,
        (12, 16, 20, 25),
        "Y",
        given_mm=given,
        fixed_end=fixed_end,
    )


CASE_A = inputs(((600, 200), (900, 300)), given=(None, None, 950))
CASE_B = inputs(((900, 300), (600, 200)), 350, (None, 2500, 600), fixed_end=(0, 150))


def step(design_steps: tuple[CalcStep, ...], step_id: str) -> CalcStep:
    return next(s for s in design_steps if s.id == step_id)


def test_unequal_loads_put_the_centroid_on_the_resultant() -> None:
    z = cb.size_combined(CASE_A, 950, "c")
    assert z.length_mm == 5100
    assert z.width_mm == 2350
    assert z.centres_mm == (150, 4150)
    assert step(z.steps, "foundation.F1.sizing.resultant").value == pytest.approx(2.4)
    for k in (1, 2):  # resultant at the centroid: no moment about it
        assert step(z.steps, f"foundation.F1.sizing.sls{k}.e").value == pytest.approx(0, abs=1e-9)
    assert z.lines[0].a == pytest.approx(2900e3 / 5100)
    assert cb.size_combined(CASE_A, 950, "c").width_mm - 50 < 2000e3 / (5100 * (0.2 - 32.7e-3))


def test_longitudinal_hogging_and_sagging_hand_calc() -> None:
    z = cb.size_combined(CASE_A, 950, "c")
    hog, sag = cb.hogging(z, CASE_A), cb.sagging(z, CASE_A)
    assert hog.u_mm == pytest.approx(2040, rel=REL)
    assert hog.value / 1e6 == pytest.approx(1009.2, rel=REL)
    assert sag.u_mm == 4300
    assert sag.value / 1e6 == pytest.approx(181.96, rel=REL)
    ln = z.lines[0]
    assert ln.shear(z.length_mm) == pytest.approx(0, abs=1e-3)  # equilibrium
    assert ln.moment(z.length_mm) == pytest.approx(0, abs=1)
    rows = cb.envelope(z)
    assert rows[0][0] == 0 and rows[-1][0] == 5100
    assert min(r[2] for r in rows) / 1e6 == pytest.approx(-1009, rel=0.01)


def test_top_bars_between_the_columns_from_the_hogging() -> None:
    d = design_combined(CASE_A, MATERIALS, CODE)
    m = step(d.steps, "foundation.F1.combined.top_x.M")
    assert m.value == pytest.approx(1009.2, rel=REL)
    assert step(d.steps, "foundation.F1.combined.top_x.bars").value == d.bars["top"]
    assert d.bars["top"] != "none"
    assert step(d.steps, "foundation.F1.combined.bottom_x.M").value == pytest.approx(
        181.96, rel=REL
    )
    assert d.status == "pass"


def test_transverse_moment_under_each_column() -> None:
    z = cb.size_combined(CASE_A, 950, "c")
    _, m, _ = cb.transverse(z, CASE_A, 1, 150 + 800)
    assert m / 1e6 == pytest.approx(1740 * 2.05**2 / (8 * 2.35), rel=REL)
    d = design_combined(CASE_A, MATERIALS, CODE)
    assert step(d.steps, "foundation.F1.combined.C2_y.M").value == pytest.approx(388.96, rel=REL)


def test_fixed_flush_end_leaves_a_trapezoidal_pressure_checked_for_no_tension() -> None:
    z = cb.size_combined(CASE_B, 600, "c")
    assert z.length_mm == 4300
    assert z.centres_mm == (150, 4150)
    # |M| about the centroid: the moment is taken in its worse sense (founder, 2d)
    expected = {1: (800, 320.49, 112.81), 2: (600, 248.02, 92.25)}
    for k, (m, q_max, q_min) in expected.items():
        assert step(z.steps, f"foundation.F1.sizing.sls{k}.e").value == pytest.approx(m, rel=REL)
        assert step(z.steps, f"foundation.F1.sizing.sls{k}.q_max").value == pytest.approx(
            q_max, rel=REL
        )
        q = step(z.steps, f"foundation.F1.sizing.sls{k}.q_min")
        assert q.value == pytest.approx(q_min, rel=REL)
        assert q.check is not None and q.check.status == "pass"


def test_a_resultant_far_off_the_centroid_fails_no_tension() -> None:
    i = inputs(((2000, 500), (200, 50)), 350, (None, 2500, 600), fixed_end=(0, 150))
    z = cb.size_combined(i, 600, "c")
    q = step(z.steps, "foundation.F1.sizing.sls1.q_min")
    assert q.check is not None and q.check.status == "fail"
    assert design_combined(i, MATERIALS, CODE).status == "fail"


def test_transverse_band_is_cut_at_the_footing_end_and_the_perimeter_opens() -> None:
    z = cb.size_combined(CASE_B, 600, "c")
    d = 500.0
    assert cb.band(z, CASE_B, 0, d) == pytest.approx(300 + 1.5 * d)  # flush end: one side only
    # L 4300 also ends at C2's outer face: its band is cut there too
    assert cb.band(z, CASE_B, 1, d) == pytest.approx(300 + 1.5 * d)
    t = 1.5 * d
    u, area, open_end = cb.perimeter(z, CASE_B, 0, t, rounded=False)  # type: ignore[misc]
    assert open_end
    assert u == pytest.approx(300 + 2 * t + 2 * (300 + 0 + t))
    assert area == pytest.approx((300 + 2 * t) * (300 + t))
    # L 6100 given, centred on x̄ 2.400: 500 mm beyond each outer face, so with d 300 the band
    # and the 1.5d perimeter (450 mm) are whole
    longer = inputs(((600, 200), (900, 300)), given=(6100, None, 950))
    zl = cb.size_combined(longer, 950, "c")
    assert zl.centres_mm == (650, 4650)
    assert cb.band(zl, longer, 0, 300) == pytest.approx(300 + 3 * 300)
    u2, _, open2 = cb.perimeter(zl, longer, 0, 450, rounded=False)  # type: ignore[misc]
    assert not open2 and u2 == pytest.approx(2 * (600 + 4 * 450))
    design = design_combined(CASE_B, MATERIALS, CODE)
    face = step(design.steps, "foundation.F1.combined.C1_punching.v_face")
    n1 = (1.4 * 900 + 1.6 * 300) * 1e3
    # u0 = 3 sides; flush end: Veff = 1.25 V (cl. 3.7.6.3, founder 2026-12-16; no base moment)
    assert face.value == pytest.approx(1.25 * n1 / (900 * face_d(design)), rel=REL)


def face_d(design) -> float:  # type: ignore[no-untyped-def]
    note = step(design.steps, "foundation.F1.combined.C1_punching.u")
    return float(str(note.value).split("d = ")[1].split(" mm")[0])


def test_steps_have_unique_ids_and_clauses() -> None:
    d = design_combined(CASE_A, MATERIALS, CODE)
    ids = [s.id for s in d.steps]
    assert len(ids) == len(set(ids))
    assert all(s.clause for s in d.steps)
    assert all(math.isfinite(s.value) for s in d.steps if isinstance(s.value, float))


def test_refusals() -> None:
    with pytest.raises(DesignInputError, match="does not cover both columns"):
        cb.size_combined(inputs(((600, 200), (900, 300)), given=(3000, None, 600)), 600, "c")
    soil = PadSoil("SP1", "Clay", 200, "gross", 18, None)
    with pytest.raises(DesignInputError, match="no founding depth"):
        cb.size_combined(cb.CombinedInputs(**{**CASE_A.__dict__, "soil": soil}), 600, "c")


def with_moment(my_kNm: float) -> cb.CombinedInputs:
    """Case A with a column moment along the footing on C1 (either sense)."""
    i = CASE_A
    c1 = i.columns[0]
    loads = PadLoads(c1.loads.gk_N, c1.loads.qk_N, c1.loads.uls, 0, my_kNm * 1e6)
    return cb.CombinedInputs(
        i.element_id,
        (cb.CombinedColumn("C1", 300, 300, loads), i.columns[1]),
        i.spacing_mm,
        i.soil,
        i.concrete_unit_weight_kN_per_m3,
        i.cover_mm,
        i.bar_sizes_mm,
        i.bar_mark,
        given_mm=(None, 2350, 950),
    )


def test_column_moments_do_not_move_the_footing_and_the_worse_sense_governs() -> None:
    """Founder (2d): placement on the axial resultant only. Case A, x̄ = 1200 × 4 / 2000 =
    2.400 m, L 5100, centroid on x̄ (Σ N (x - x̄c) = 0); My 150 kN·m on C1 of either sign:
    M = 0 + |150| = 150 kN·m, so q = P/A + 6 × 150 / (2.35 × 5.1²) for both signs."""
    plus, minus, none = (cb.size_combined(with_moment(m), 950, "c") for m in (150, -150, 0))
    assert plus.length_mm == minus.length_mm == none.length_mm == 5100
    assert plus.centres_mm == minus.centres_mm == none.centres_mm
    for k in (1, 2):
        m = [step(z.steps, f"foundation.F1.sizing.sls{k}.e").value for z in (plus, minus)]
        assert m == [pytest.approx(150, rel=REL)] * 2
        q = [step(z.steps, f"foundation.F1.sizing.sls{k}.q_max").value for z in (plus, minus)]
        q0 = step(none.steps, f"foundation.F1.sizing.sls{k}.q_max").value
        assert isinstance(q0, float) and q[0] == q[1]
        assert q[0] == pytest.approx(q0 + 6 * 150 / (2.35 * 5.1**2), rel=REL)


def test_punching_adds_the_column_moment_on_an_open_perimeter() -> None:
    """cl. 3.11.3.4 b) → cl. 3.7.6.3, eq. 26 at the free (flush) end: Veff = 1.25 V + 1.5 M / x.
    C1 of case B with Mx 40 kN·m across the footing: the axis of bending runs along the footing
    (perpendicular to the free edge), so x is the side along it, c + e + 1.5d = 300 + 0 + 1.5d.
    V is the column load less the reaction inside the perimeter (Mx does not change the line
    load). At the face (cl. 3.7.6.4) x is the column side along the footing, 300."""
    from dataclasses import replace

    c1 = CASE_B.columns[0]
    loads = replace(c1.loads, Mx_Nmm=40e6)
    with_mx = replace(CASE_B, columns=(replace(c1, loads=loads), CASE_B.columns[1]))
    d = design_combined(with_mx, MATERIALS, CODE)
    key = "foundation.F1.combined.C1_punching"
    t = 1.5 * face_d(d)
    z = cb.size_combined(with_mx, 600, "c")
    found = cb.perimeter(z, with_mx, 0, t, rounded=False)
    assert found is not None
    v = loads.uls[0][1] - cb.reaction_inside(z, 0, 0, found[1])
    veff = step(d.steps, f"{key}.veff")
    assert veff.value == pytest.approx((1.25 * v + 1.5 * 40e6 / (300 + t)) / 1e3, rel=1e-9)
    assert step(d.steps, f"{key}.V").value == veff.value
    n1 = loads.uls[0][1]
    face = step(d.steps, f"{key}.veff_face")
    assert face.value == pytest.approx((1.25 * n1 + 1.5 * 40e6 / 300) / 1e3, rel=1e-9)
    assert step(d.steps, f"{key}.v_face").value == pytest.approx(
        (1.25 * n1 + 1.5 * 40e6 / 300) / (900 * face_d(d)), rel=1e-9
    )


def test_free_end_bending_parallel_to_the_edge_is_1_25_v() -> None:
    """cl. 3.7.6.3: My (about the cross axis, parallel to the free edge) gives Veff = 1.25 V, no
    moment term; with no base moment the flush column also takes 1.25 V. A column away from
    the end (case A, perimeter whole) has no moment and no Veff step."""
    plain = design_combined(CASE_B, MATERIALS, CODE)
    key = "foundation.F1.combined.C1_punching"
    t = 1.5 * face_d(plain)
    z = cb.size_combined(CASE_B, 600, "c")
    found = cb.perimeter(z, CASE_B, 0, t, rounded=False)
    assert found is not None
    n1 = CASE_B.columns[0].loads.uls[0][1]
    v = n1 - cb.reaction_inside(z, 0, 0, found[1])
    veff = step(plain.steps, f"{key}.veff")
    assert veff.value == pytest.approx(1.25 * v / 1e3, rel=1e-3)  # d read to 0.1 mm from the note
    assert "no base moment" in veff.title
    longer = inputs(((600, 200), (900, 300)), given=(6100, None, 950))
    assert not any("veff" in s.id for s in design_combined(longer, MATERIALS, CODE).steps)
    flush_a = design_combined(CASE_A, MATERIALS, CODE)  # C1's face is at the left end
    assert any(s.id.endswith("C1_punching.veff_face") for s in flush_a.steps)
