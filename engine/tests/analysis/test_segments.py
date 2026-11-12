"""Exact moment and shear between mesh nodes (spec 03 step 2, unit 2.2).

Closed-form references: standard simply supported beam formulae (Reynolds, Steedman &
Threlfall, "Reinforced Concrete Designer's Handbook", 11th ed., beam formulae tables).
# VERIFY: table and page numbers in the edition held by the founder.
These are exact results, so the tolerance is tight (1e-9 relative).
"""

import itertools
import math

import pytest

from engine.analysis import (
    BeamModel,
    DistributedLoad,
    LoadCase,
    PointLoad,
    Segment,
    SupportType,
    moment_at,
    solve,
    zero_shear_points,
)

P = SupportType.PINNED
L_MM = 6000.0
W_N_PER_MM = 20.0
P_N = 100e3
EI_N_MM2 = 30_000.0 * 5.4e9
TIGHT = 1e-9


def exact(value: float) -> object:
    return pytest.approx(value, rel=TIGHT, abs=TIGHT * W_N_PER_MM * L_MM**2)


def simple() -> BeamModel:
    return BeamModel((L_MM,), (P, P), EI_N_MM2)


def test_segment_formulae() -> None:
    # q from 2 to 4 N/mm over 1000 mm, M_a = 10, V_a = 5000.
    seg = Segment(0.0, 1000.0, 10.0, 5000.0, 2.0, 4.0)
    xi = 400.0
    slope = 2.0 / 1000.0
    assert seg.shear_at(xi) == pytest.approx(5000.0 - 2.0 * xi - slope * xi**2 / 2)
    assert seg.moment_at(xi) == pytest.approx(
        10.0 + 5000.0 * xi - 2.0 * xi**2 / 2 - slope * xi**3 / 6
    )


def test_moment_at_matches_every_station() -> None:
    model = simple()
    case = LoadCase("tri", (DistributedLoad(0, 1234.0, 4321.0, 5.0, 25.0),))
    span = solve(model, case).spans[0]
    for x, m in zip(span.x_mm, span.moment_Nmm, strict=True):
        assert moment_at(span.segments, x) == exact(m)


def test_segments_cover_the_span_and_moment_is_continuous() -> None:
    model = simple()
    case = LoadCase("pt", (PointLoad(0, 1234.0, P_N), model.udl(0, W_N_PER_MM)))
    segments = solve(model, case).spans[0].segments
    assert segments[0].x_start_mm == 0.0
    assert segments[-1].x_end_mm == L_MM
    for left, right in itertools.pairwise(segments):
        assert left.x_end_mm == right.x_start_mm
        assert left.moment_at(left.x_end_mm) == exact(right.moment_start_Nmm)


def test_triangular_load_peak_is_exact() -> None:
    # Load 0 → w: Mmax = wL²/(9√3) at x = L/√3 (between stations).
    model = simple()
    span = solve(model, LoadCase("tri", (DistributedLoad(0, 0.0, L_MM, 0.0, W_N_PER_MM),)))
    points = zero_shear_points(span.spans[0].segments)
    assert len(points) == 1
    assert points[0] == pytest.approx(L_MM / math.sqrt(3), rel=TIGHT)
    assert moment_at(span.spans[0].segments, points[0]) == exact(
        W_N_PER_MM * L_MM**2 / (9 * math.sqrt(3))
    )


def test_partial_udl_zero_shear_inside_loaded_length() -> None:
    # UDL from a to b: R_left = w(b-a)(L-(a+b)/2)/L; V = 0 at x = a + R_left/w.
    a, b = 1234.0, 4321.0
    model = simple()
    case = LoadCase("part", (DistributedLoad(0, a, b, W_N_PER_MM, W_N_PER_MM),))
    segments = solve(model, case).spans[0].segments
    r_left = W_N_PER_MM * (b - a) * (L_MM - (a + b) / 2) / L_MM
    x0 = a + r_left / W_N_PER_MM
    points = zero_shear_points(segments)
    assert len(points) == 1
    assert points[0] == pytest.approx(x0, rel=TIGHT)
    m_max = r_left * x0 - W_N_PER_MM * (x0 - a) ** 2 / 2
    assert moment_at(segments, x0) == exact(m_max)


def test_point_load_shear_jump_is_a_zero_shear_point() -> None:
    # Point load at a = 1234 mm (off-station): V jumps from +P(L-a)/L to -Pa/L under it.
    a = 1234.0
    model = simple()
    segments = solve(model, LoadCase("pt", (PointLoad(0, a, P_N),))).spans[0].segments
    assert zero_shear_points(segments) == (a,)
    assert moment_at(segments, a) == pytest.approx(P_N * a * (L_MM - a) / L_MM, rel=TIGHT)


def test_no_load_has_no_zero_shear_points() -> None:
    segments = solve(simple(), LoadCase("none", ())).spans[0].segments
    assert zero_shear_points(segments) == ()


def test_root_on_a_node_is_not_reported_twice() -> None:
    # Symmetric UDL: V = 0 exactly at midspan, which is a station node.
    model = simple()
    segments = solve(model, LoadCase("udl", (model.udl(0, W_N_PER_MM),))).spans[0].segments
    points = zero_shear_points(segments)
    assert len(points) == 1
    assert points[0] == pytest.approx(L_MM / 2, rel=TIGHT)
