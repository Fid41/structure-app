"""Verification tests for the continuous-beam stiffness solver (spec 03 step 1, unit 2.1).

Reference values are the standard closed-form beam results tabulated in:
- Reynolds, Steedman & Threlfall, "Reinforced Concrete Designer's Handbook", 11th ed.,
  beam formulae and continuous-beam coefficient tables;
- "Steel Designers' Manual" (SCI), beam formulae tables (simple, propped, fixed,
  cantilever) and continuous-beam coefficients.
# VERIFY: table and page numbers for each case in the editions held by the founder.

Tolerance 0.5% (spec 03 step 1).
"""

import math

import pytest

from engine.analysis import (
    BeamModel,
    CaseResult,
    DistributedLoad,
    LoadCase,
    PointLoad,
    SupportType,
    solve,
)

P, X, F = SupportType.PINNED, SupportType.FIXED, SupportType.FREE

REL = 0.005
L_MM = 6000.0
W_N_PER_MM = 20.0  # 20 kN/m
P_N = 100e3  # 100 kN
EI_N_MM2 = 30_000.0 * 5.4e9  # E = 30 kN/mm², I of a 300 × 600 section


def approx(value: float) -> object:
    return pytest.approx(value, rel=REL)


def udl_case(model: BeamModel, w_N_per_mm: float = W_N_PER_MM) -> LoadCase:
    return LoadCase("udl", tuple(model.udl(s, w_N_per_mm) for s in range(model.span_count)))


def beam(spans: int, supports: tuple[SupportType, ...], span_mm: float = L_MM) -> BeamModel:
    return BeamModel((span_mm,) * spans, supports, EI_N_MM2)


def forces(result: CaseResult) -> list[float]:
    return [r.force_N for r in result.reactions]


# --- single spans ------------------------------------------------------------------------


def test_simply_supported_udl() -> None:
    # M = wL²/8 at midspan, δ = 5wL⁴/384EI, R = wL/2, V = ±wL/2 at the supports.
    model = beam(1, (P, P))
    r = solve(model, udl_case(model))
    span = r.spans[0]
    wl = W_N_PER_MM * L_MM
    assert span.moment_Nmm[10] == approx(wl * L_MM / 8)
    assert span.deflection_mm[10] == approx(5 * W_N_PER_MM * L_MM**4 / (384 * EI_N_MM2))
    assert forces(r) == [approx(wl / 2), approx(wl / 2)]
    assert span.shear_N[0] == approx(wl / 2)
    assert span.shear_N[-1] == approx(-wl / 2)
    assert span.moment_Nmm[0] == pytest.approx(0, abs=1e-6 * wl * L_MM)
    assert span.moment_Nmm[-1] == pytest.approx(0, abs=1e-6 * wl * L_MM)


def test_simply_supported_central_point_load() -> None:
    # M = PL/4, δ = PL³/48EI. The midspan station reports the shear just to the right.
    model = beam(1, (P, P))
    r = solve(model, LoadCase("pt", (PointLoad(0, L_MM / 2, P_N),)))
    span = r.spans[0]
    assert span.moment_Nmm[10] == approx(P_N * L_MM / 4)
    assert span.deflection_mm[10] == approx(P_N * L_MM**3 / (48 * EI_N_MM2))
    assert span.shear_N[9] == approx(P_N / 2)
    assert span.shear_N[10] == approx(-P_N / 2)


def test_simply_supported_off_centre_point_load() -> None:
    # R_left = P(L-a)/L, M under the load = Pa(L-a)/L, with a = 0.3L (a station).
    a = 0.3 * L_MM
    model = beam(1, (P, P))
    r = solve(model, LoadCase("pt", (PointLoad(0, a, P_N),)))
    assert forces(r) == [approx(P_N * (L_MM - a) / L_MM), approx(P_N * a / L_MM)]
    assert r.spans[0].moment_Nmm[6] == approx(P_N * a * (L_MM - a) / L_MM)


def test_simply_supported_triangular_load() -> None:
    # Load 0 → w left to right: R = wL/6 and wL/3. Triangle + mirrored triangle = UDL, so
    # by symmetry midspan M = wL²/16 and δ = 5wL⁴/768EI (half the UDL values).
    model = beam(1, (P, P))
    tri = DistributedLoad(0, 0.0, L_MM, 0.0, W_N_PER_MM)
    r = solve(model, LoadCase("tri", (tri,)))
    wl = W_N_PER_MM * L_MM
    assert forces(r) == [approx(wl / 6), approx(wl / 3)]
    assert r.spans[0].moment_Nmm[10] == approx(wl * L_MM / 16)
    assert r.spans[0].deflection_mm[10] == approx(5 * W_N_PER_MM * L_MM**4 / (768 * EI_N_MM2))
    # Mmax = wL²/(9√3) at x = L/√3, between stations: no station may exceed it.
    assert max(r.spans[0].moment_Nmm) <= wl * L_MM / (9 * math.sqrt(3)) * (1 + 1e-9)


def test_simply_supported_partial_udl() -> None:
    # UDL from a to b: R_left = w(b-a)(L - (a+b)/2)/L by statics; load ends off-station.
    a, b = 1234.0, 4321.0
    model = beam(1, (P, P))
    r = solve(model, LoadCase("part", (DistributedLoad(0, a, b, W_N_PER_MM, W_N_PER_MM),)))
    total = W_N_PER_MM * (b - a)
    r_left = total * (L_MM - (a + b) / 2) / L_MM
    assert forces(r) == [approx(r_left), approx(total - r_left)]
    # Midspan (inside the loaded length): M = R_left·L/2 - w(L/2 - a)²/2.
    assert r.spans[0].moment_Nmm[10] == approx(
        r_left * L_MM / 2 - W_N_PER_MM * (L_MM / 2 - a) ** 2 / 2
    )


def test_propped_cantilever_udl() -> None:
    # Pinned left, fixed right: M_fixed = -wL²/8, R_prop = 3wL/8, max sag 9wL²/128 at 3L/8.
    model = beam(1, (P, X))
    r = solve(model, udl_case(model), stations_per_span=41)
    span = r.spans[0]
    wl = W_N_PER_MM * L_MM
    assert span.moment_Nmm[-1] == approx(-wl * L_MM / 8)
    assert span.moment_Nmm[15] == approx(9 * wl * L_MM / 128)
    assert max(span.moment_Nmm) == approx(9 * wl * L_MM / 128)
    assert forces(r) == [approx(3 * wl / 8), approx(5 * wl / 8)]
    assert r.reactions[1].moment_Nmm == approx(-wl * L_MM / 8)


def test_fixed_fixed_udl() -> None:
    # M_support = -wL²/12, M_mid = +wL²/24, δ = wL⁴/384EI.
    model = beam(1, (X, X))
    r = solve(model, udl_case(model))
    span = r.spans[0]
    wl = W_N_PER_MM * L_MM
    assert span.moment_Nmm[0] == approx(-wl * L_MM / 12)
    assert span.moment_Nmm[-1] == approx(-wl * L_MM / 12)
    assert span.moment_Nmm[10] == approx(wl * L_MM / 24)
    assert span.deflection_mm[10] == approx(W_N_PER_MM * L_MM**4 / (384 * EI_N_MM2))
    # Reaction moments: anticlockwise at the left support, clockwise at the right.
    assert r.reactions[0].moment_Nmm == approx(wl * L_MM / 12)
    assert r.reactions[1].moment_Nmm == approx(-wl * L_MM / 12)


def test_fixed_fixed_central_point_load() -> None:
    # M = -PL/8 at the supports, +PL/8 at midspan, δ = PL³/192EI.
    model = beam(1, (X, X))
    r = solve(model, LoadCase("pt", (PointLoad(0, L_MM / 2, P_N),)))
    span = r.spans[0]
    assert span.moment_Nmm[0] == approx(-P_N * L_MM / 8)
    assert span.moment_Nmm[10] == approx(P_N * L_MM / 8)
    assert span.deflection_mm[10] == approx(P_N * L_MM**3 / (192 * EI_N_MM2))


def test_cantilever_point_load_at_tip() -> None:
    # Fixed left, free right: M_root = -PL, δ_tip = PL³/3EI, R = P, reaction moment +PL.
    model = beam(1, (X, F))
    r = solve(model, LoadCase("pt", (PointLoad(0, L_MM, P_N),)))
    span = r.spans[0]
    assert span.moment_Nmm[0] == approx(-P_N * L_MM)
    assert span.deflection_mm[-1] == approx(P_N * L_MM**3 / (3 * EI_N_MM2))
    assert span.shear_N[0] == approx(P_N)  # V = dM/dx: M rises from -PL to 0
    assert r.reactions[0].force_N == approx(P_N)
    assert r.reactions[0].moment_Nmm == approx(P_N * L_MM)
    assert r.reactions[1].force_N == 0.0


def test_free_end_next_to_fixed_support_udl() -> None:
    # Free left, fixed right: M_root = -wL²/2, δ_tip = wL⁴/8EI.
    model = beam(1, (F, X))
    r = solve(model, udl_case(model))
    span = r.spans[0]
    assert span.moment_Nmm[-1] == approx(-W_N_PER_MM * L_MM**2 / 2)
    assert span.deflection_mm[0] == approx(W_N_PER_MM * L_MM**4 / (8 * EI_N_MM2))
    assert span.moment_Nmm[0] == pytest.approx(0, abs=1e-3)


# --- continuous beams -------------------------------------------------------------------


def test_two_equal_spans_udl() -> None:
    # Support M = -wL²/8 (0.125), R = 0.375, 1.25, 0.375 wL, max sag 9wL²/128 at 0.375L.
    model = beam(2, (P, P, P))
    r = solve(model, udl_case(model), stations_per_span=41)
    wl = W_N_PER_MM * L_MM
    assert r.spans[0].moment_Nmm[-1] == approx(-0.125 * wl * L_MM)
    assert r.spans[1].moment_Nmm[0] == approx(-0.125 * wl * L_MM)
    assert r.spans[0].moment_Nmm[15] == approx(9 * wl * L_MM / 128)
    assert forces(r) == [approx(0.375 * wl), approx(1.25 * wl), approx(0.375 * wl)]
    # Interior support shears: 0.625wL either side.
    assert r.spans[0].shear_N[-1] == approx(-0.625 * wl)
    assert r.spans[1].shear_N[0] == approx(0.625 * wl)


def test_three_equal_spans_udl() -> None:
    # Supports -0.100wL²; sag 0.080wL² at 0.4L in end spans, 0.025wL² mid middle span;
    # R = 0.4, 1.1, 1.1, 0.4 wL.
    model = beam(3, (P, P, P, P))
    r = solve(model, udl_case(model))
    wl2 = W_N_PER_MM * L_MM**2
    wl = W_N_PER_MM * L_MM
    assert r.spans[0].moment_Nmm[-1] == approx(-0.100 * wl2)
    assert r.spans[2].moment_Nmm[0] == approx(-0.100 * wl2)
    assert r.spans[0].moment_Nmm[8] == approx(0.080 * wl2)
    assert r.spans[2].moment_Nmm[12] == approx(0.080 * wl2)
    assert r.spans[1].moment_Nmm[10] == approx(0.025 * wl2)
    assert forces(r) == [approx(0.4 * wl), approx(1.1 * wl), approx(1.1 * wl), approx(0.4 * wl)]


def test_interior_free_node_acts_as_one_span() -> None:
    # Two spans with no middle support = one simply supported span of 2L.
    model = beam(2, (P, F, P))
    r = solve(model, udl_case(model))
    assert r.spans[0].moment_Nmm[-1] == approx(W_N_PER_MM * (2 * L_MM) ** 2 / 8)
    assert r.reactions[1].force_N == 0.0


# --- properties and edge cases ----------------------------------------------------------


def test_equilibrium_with_mixed_loads() -> None:
    model = BeamModel((5000.0, 7000.0, 3000.0), (X, P, P, F), (2e14, 3e14, 1e14))
    loads = (
        model.udl(0, 15.0),
        DistributedLoad(1, 500.0, 6200.0, 5.0, 25.0),
        PointLoad(1, 3333.3, 80e3),
        PointLoad(2, 3000.0, 20e3),
        PointLoad(0, 0.0, 10e3),  # directly on a support
    )
    r = solve(model, LoadCase("mixed", loads))
    total = 15.0 * 5000.0 + (5.0 + 25.0) / 2 * 5700.0 + 80e3 + 20e3 + 10e3
    assert sum(forces(r)) == pytest.approx(total, rel=1e-9)


def test_zero_load_gives_zero_results() -> None:
    model = beam(2, (P, P, P))
    r = solve(model, LoadCase("none", ()))
    for span in r.spans:
        assert all(v == 0.0 for v in (*span.moment_Nmm, *span.shear_N, *span.deflection_mm))
    assert all(f == 0.0 for f in forces(r))


@pytest.mark.parametrize("span_mm", [100.0, 50_000.0])
def test_very_short_and_very_long_spans(span_mm: float) -> None:
    model = beam(1, (P, P), span_mm=span_mm)
    span = solve(model, udl_case(model)).spans[0]
    assert span.moment_Nmm[10] == approx(W_N_PER_MM * span_mm**2 / 8)
    assert span.deflection_mm[10] == approx(5 * W_N_PER_MM * span_mm**4 / (384 * EI_N_MM2))


def test_scaling_uniform_ei_changes_deflection_only() -> None:
    scalar = beam(3, (P, P, P, P))
    doubled = BeamModel((L_MM,) * 3, (P, P, P, P), (2 * EI_N_MM2,) * 3)
    a, b = solve(scalar, udl_case(scalar)), solve(doubled, udl_case(doubled))
    for sa, sb in zip(a.spans, b.spans, strict=True):
        assert sb.moment_Nmm == pytest.approx(sa.moment_Nmm, rel=1e-9, abs=1e-3)
        assert sb.deflection_mm == pytest.approx([d / 2 for d in sa.deflection_mm], rel=1e-9)


def test_stations_evenly_spaced_and_aligned_across_cases() -> None:
    model = beam(2, (P, P, P))
    a = solve(model, udl_case(model))
    b = solve(model, LoadCase("pt", (PointLoad(1, 1111.1, P_N),)))
    assert len(a.spans[0].x_mm) == 21
    assert a.spans[0].x_mm[1] == pytest.approx(L_MM / 20)
    assert [s.x_mm for s in a.spans] == [s.x_mm for s in b.spans]


def test_point_load_between_stations_matches_statics() -> None:
    # SS beam, P at a = 1111.1 mm (not a station). M at station x > a = P·a·(L - x)/L.
    a = 1111.1
    model = beam(1, (P, P))
    span = solve(model, LoadCase("pt", (PointLoad(0, a, P_N),))).spans[0]
    x = span.x_mm[10]
    assert span.moment_Nmm[10] == approx(P_N * a * (L_MM - x) / L_MM)
