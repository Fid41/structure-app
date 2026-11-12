"""Pattern loading and envelopes (spec 03 step 2, unit 2.2).

Coefficient checks use the standard three equal-span continuous-beam coefficients
(UDL, pinned supports) tabulated in Reynolds, Steedman & Threlfall, "Reinforced Concrete
Designer's Handbook", 11th ed., continuous-beam coefficient tables:
- all spans loaded: end-span sagging 0.080 wL², inner support -0.100 wL², middle span
  sagging 0.025 wL²;
- end spans 1 and 3 loaded: end-span sagging 0.101 wL², inner support -0.050 wL²;
- middle span loaded: middle span sagging 0.075 wL², inner support -0.050 wL²;
- spans 1 and 2 loaded: inner support B -0.117 wL².
# VERIFY: table and page numbers in the edition held by the founder.

Adding the per-pattern maxima is the hand-calculation method; the true maximum of the sum
is slightly lower and the envelope only sees stations (0.05L apart), so these checks use
the 2% pattern-loading tolerance (spec 03 step 2).
"""

import pytest

from engine.analysis import (
    AnalysisInputError,
    BeamModel,
    CriticalPoint,
    DistributedLoad,
    LoadCase,
    PatternResult,
    PointLoad,
    SupportType,
    analyse_patterns,
    combine,
    moment_at,
    solve,
)
from engine.analysis.patterns import SpanEnvelope
from engine.codes import CodeSettings, DesignCode, LoadArrangement
from engine.codes.bs8110 import BS8110
from engine.codes.ec2 import EC2, EC2NationalAnnex

P, F = SupportType.PINNED, SupportType.FREE

REL = 0.02  # spec 03 step 2: pattern-loading examples within 2%
L_MM = 6000.0
GK_N_PER_MM = 25.0  # 25 kN/m
QK_N_PER_MM = 10.0  # 10 kN/m
EI_N_MM2 = 30_000.0 * 5.4e9
MID = 10  # midspan station of 21


def approx(value: float) -> object:
    return pytest.approx(value, rel=REL)


def three_spans() -> BeamModel:
    return BeamModel((L_MM,) * 3, (P,) * 4, EI_N_MM2)


def udl_everywhere(model: BeamModel, name: str, w_N_per_mm: float) -> LoadCase:
    return LoadCase(name, tuple(model.udl(s, w_N_per_mm) for s in range(model.span_count)))


def run(model: BeamModel, code: DesignCode) -> PatternResult:
    dead = udl_everywhere(model, "dead", GK_N_PER_MM)
    imposed = udl_everywhere(model, "imposed", QK_N_PER_MM)
    return analyse_patterns(model, dead, imposed, code)


# --- BS 8110: 1.4Gk + 1.6Qk loaded, 1.0Gk unloaded -----------------------------------

G_MIN = 1.0 * GK_N_PER_MM
EXTRA = 0.4 * GK_N_PER_MM + 1.6 * QK_N_PER_MM  # loaded minus unloaded span load
W_MAX = 1.4 * GK_N_PER_MM + 1.6 * QK_N_PER_MM
L2 = L_MM**2


def test_bs8110_three_span_end_span_sagging() -> None:
    # Founder: M_end = 0.080(1.0Gk)L² + 0.101(0.4Gk + 1.6Qk)L², spans 1 and 3 loaded.
    r = run(three_spans(), BS8110())
    expected = (0.080 * G_MIN + 0.101 * EXTRA) * L2
    for s in (0, 2):
        assert max(r.spans[s].moment_max_Nmm) == approx(expected)
    k = r.spans[0].moment_max_Nmm.index(max(r.spans[0].moment_max_Nmm))
    assert r.spans[0].moment_max_case[k] == "alternate spans 1, 3 loaded"


def test_bs8110_three_span_support_hogging() -> None:
    # BS 8110 has no adjacent-spans arrangement: all spans loaded governs, -0.100 wL².
    r = run(three_spans(), BS8110())
    assert r.spans[0].moment_min_Nmm[-1] == approx(-0.100 * W_MAX * L2)
    assert r.spans[1].moment_min_Nmm[0] == approx(-0.100 * W_MAX * L2)
    assert r.spans[0].moment_min_case[-1] == "all spans loaded"


def test_bs8110_three_span_middle_span_sagging_and_hogging() -> None:
    r = run(three_spans(), BS8110())
    mid = r.spans[1]
    # Middle span loaded: 0.025(1.0Gk)L² + 0.075(0.4Gk + 1.6Qk)L².
    assert mid.moment_max_Nmm[MID] == approx((0.025 * G_MIN + 0.075 * EXTRA) * L2)
    assert mid.moment_max_case[MID] == "alternate span 2 loaded"
    # End spans loaded: 0.025(1.0Gk)L² - 0.050(0.4Gk + 1.6Qk)L², hogging at midspan.
    assert mid.moment_min_Nmm[MID] == approx((0.025 * G_MIN - 0.050 * EXTRA) * L2)
    assert mid.moment_min_Nmm[MID] < 0
    assert mid.moment_min_case[MID] == "alternate spans 1, 3 loaded"


# --- EC2 (Expr. 6.10): γG,sup Gk on every span, γQ Qk on loaded spans ------------------

G_EC2 = 1.35 * GK_N_PER_MM
Q_EC2 = 1.5 * QK_N_PER_MM


def ec2(na: EC2NationalAnnex) -> EC2:
    return EC2(CodeSettings(edition=na, combination_rule="6.10"))


@pytest.mark.parametrize("na", list(EC2NationalAnnex))
def test_ec2_three_span_end_span_sagging(na: EC2NationalAnnex) -> None:
    # Both NAs have alternate spans: 0.080(γG Gk)L² + 0.101(γQ Qk)L².
    r = run(three_spans(), ec2(na))
    assert max(r.spans[0].moment_max_Nmm) == approx((0.080 * G_EC2 + 0.101 * Q_EC2) * L2)


def test_ec2_uk_na_support_hogging_from_all_spans() -> None:
    r = run(three_spans(), ec2(EC2NationalAnnex.UK_NA))
    assert r.spans[0].moment_min_Nmm[-1] == approx(-0.100 * (G_EC2 + Q_EC2) * L2)
    assert r.spans[0].moment_min_case[-1] == "6.10: all spans loaded"


def test_ec2_cen_support_hogging_from_adjacent_spans() -> None:
    # Spans 1 and 2 loaded: -0.100(γG Gk)L² - 0.117(γQ Qk)L² at support B.
    r = run(three_spans(), ec2(EC2NationalAnnex.CEN))
    assert r.spans[0].moment_min_Nmm[-1] == approx(-(0.100 * G_EC2 + 0.117 * Q_EC2) * L2)
    assert r.spans[0].moment_min_case[-1] == "6.10: adjacent spans 1, 2 loaded"


# --- Unequal spans: independent three-moment reference --------------------------------
# Reference: founder's hand calculation by Clapeyron's three-moment theorem (independent
# of the stiffness solver), 2026-11-12. Pinned supports, constant EI, spans 6.0 / 4.0 /
# 6.0 m, Gk = 25 kN/m, Qk = 10 kN/m. Re-checked with a separate three-moment script
# before these tests were written. No published pattern-loading example was available.
# Tolerance 1% (founder): the envelope reads stations 0.3 m apart in the 6 m spans, so the
# end-span sagging peak (between stations) is up to ~0.35% low.

REF_REL = 0.01
KNM = 1e6  # N·mm per kN·m
KN = 1e3  # N per kN


def ref(value: float) -> object:
    return pytest.approx(value, rel=REF_REL)


def unequal_spans() -> BeamModel:
    return BeamModel((6000.0, 4000.0, 6000.0), (P,) * 4, EI_N_MM2)


def test_reference_bs8110_unequal_spans() -> None:
    r = run(unequal_spans(), BS8110())
    assert min(r.spans[0].moment_min_Nmm) == ref(-148.8 * KNM)  # support B
    assert r.spans[0].moment_min_case[-1] == "all spans loaded"
    assert max(r.spans[0].moment_max_Nmm) == ref(168.5 * KNM)
    assert max(r.spans[2].moment_max_Nmm) == ref(168.5 * KNM)
    assert max(r.spans[1].moment_max_Nmm) == ref(11.8 * KNM)
    assert r.spans[1].moment_max_case[MID] == "alternate span 2 loaded"
    assert r.reactions[1].force_max_N == ref(279.8 * KN)
    assert r.reactions[2].force_max_N == ref(279.8 * KN)


def test_reference_ec2_uk_na_unequal_spans() -> None:
    r = run(unequal_spans(), ec2(EC2NationalAnnex.UK_NA))
    assert min(r.spans[0].moment_min_Nmm) == ref(-142.2 * KNM)
    assert max(r.spans[0].moment_max_Nmm) == ref(158.3 * KNM)
    assert max(r.spans[1].moment_max_Nmm) <= 0  # middle span never sags


def test_reference_ec2_cen_unequal_spans() -> None:
    r = run(unequal_spans(), ec2(EC2NationalAnnex.CEN))
    assert r.spans[0].moment_min_Nmm[-1] == ref(-150.6 * KNM)
    assert r.spans[0].moment_min_case[-1] == "6.10: adjacent spans 1, 2 loaded"
    assert r.spans[2].moment_min_Nmm[0] == ref(-150.6 * KNM)
    assert r.spans[2].moment_min_case[0] == "6.10: adjacent spans 2, 3 loaded"


# --- Critical points: true extrema between stations ------------------------------------
# Same three-moment reference as above (exact: BS 168.49, EC2 UK NA 158.26 kNm); the
# critical points must capture the peak, so the tolerance is 0.1% (founder).

EXACT_REL = 0.001


def peak_sagging(env: SpanEnvelope) -> float:
    return max(max(env.moment_max_Nmm), *(p.moment_max_Nmm for p in env.critical_points))


def test_critical_points_give_exact_bs8110_end_span_sagging() -> None:
    r = run(unequal_spans(), BS8110())
    for s in (0, 2):
        assert peak_sagging(r.spans[s]) == pytest.approx(168.5 * KNM, rel=EXACT_REL)
    best = max(r.spans[0].critical_points, key=lambda p: p.moment_max_Nmm)
    assert best.moment_max_case == "alternate spans 1, 3 loaded"
    assert "zero shear: alternate spans 1, 3 loaded" in best.sources
    # R_A = 131.10 kN, w = 51 kN/m → x = 2.5706 m (between the 2.4 and 2.7 m stations).
    assert best.x_mm == pytest.approx(2570.6, rel=EXACT_REL)


def test_critical_points_give_exact_ec2_end_span_sagging() -> None:
    r = run(unequal_spans(), ec2(EC2NationalAnnex.UK_NA))
    assert peak_sagging(r.spans[0]) == pytest.approx(158.3 * KNM, rel=EXACT_REL)


def test_point_load_between_stations_gives_exact_moment_under_it() -> None:
    # Simply supported, P at a = 1234 mm (stations are 300 mm apart): M = Pa(L-a)/L.
    a_mm, p_N = 1234.0, 100e3
    model = BeamModel((L_MM,), (P, P), EI_N_MM2)
    dead = LoadCase("dead", (PointLoad(0, a_mm, p_N),))
    r = analyse_patterns(model, dead, LoadCase("imposed", ()), BS8110())
    (point,) = [p for p in r.spans[0].critical_points if p.x_mm == a_mm]
    assert "point load" in point.sources
    expected = 1.4 * p_N * a_mm * (L_MM - a_mm) / L_MM
    assert point.moment_max_Nmm == pytest.approx(expected, rel=1e-9)
    assert peak_sagging(r.spans[0]) == pytest.approx(expected, rel=1e-9)
    assert max(r.spans[0].moment_max_Nmm) < expected  # stations alone miss it


def test_every_case_lies_within_the_critical_point_envelope() -> None:
    model = BeamModel((L_MM, 4000.0, 7000.0), (P,) * 4, EI_N_MM2)
    dead = LoadCase(
        "dead",
        (
            *(model.udl(s, GK_N_PER_MM) for s in range(3)),
            PointLoad(1, 1111.0, 50e3),
            DistributedLoad(2, 500.0, 3300.0, 0.0, 12.0),
        ),
    )
    imposed = udl_everywhere(model, "imposed", QK_N_PER_MM)
    r = analyse_patterns(model, dead, imposed, ec2(EC2NationalAnnex.CEN))
    for s, env in enumerate(r.spans):
        xs = [p.x_mm for p in env.critical_points]
        assert xs == sorted(xs)
        assert len(set(xs)) == len(xs)
        for point in env.critical_points:
            assert point.sources
            for case in r.cases:
                m = moment_at(case.spans[s].segments, point.x_mm)
                assert point.moment_min_Nmm <= m <= point.moment_max_Nmm


def test_coincident_critical_points_are_merged() -> None:
    # Symmetric 1-span UDL plus a midspan point load: zero shear and the point load both
    # fall at L/2, reported once with both sources.
    model = BeamModel((L_MM,), (P, P), EI_N_MM2)
    dead = LoadCase("dead", (model.udl(0, GK_N_PER_MM), PointLoad(0, L_MM / 2, 10e3)))
    r = analyse_patterns(model, dead, LoadCase("imposed", ()), BS8110())
    (point,) = r.spans[0].critical_points
    assert isinstance(point, CriticalPoint)
    assert point.x_mm == pytest.approx(L_MM / 2)
    assert set(point.sources) == {"point load", "zero shear: all spans loaded"}


# --- Cantilever ------------------------------------------------------------------------


def test_cantilever_loaded_with_back_span_at_min_dead_gives_uplift_and_hogging() -> None:
    # Back span 5 m (pinned-pinned), cantilever 4 m beyond support B. Statics:
    # R_A = w_back L/2 - w_cant a²/(2L), M_B = -w_cant a²/2.
    back_mm, cant_mm = 5000.0, 4000.0
    model = BeamModel((back_mm, cant_mm), (P, P, F), EI_N_MM2)
    r = run(model, BS8110())
    uplift_N = G_MIN * back_mm / 2 - W_MAX * cant_mm**2 / (2 * back_mm)
    assert uplift_N < 0
    assert r.reactions[0].force_min_N == pytest.approx(uplift_N, rel=0.005)
    assert r.reactions[0].force_min_case == "alternate span 2 loaded"
    hogging_Nmm = -W_MAX * cant_mm**2 / 2
    assert r.spans[0].moment_min_Nmm[-1] == pytest.approx(hogging_Nmm, rel=0.005)
    assert r.spans[1].moment_min_Nmm[0] == pytest.approx(hogging_Nmm, rel=0.005)
    # The back span alone loaded gives the largest R_A.
    assert r.reactions[0].force_max_case == "alternate span 1 loaded"


# --- Test-only codes: BS 8110 with altered arrangement lists ----------------------


class _AllSpansOnly(BS8110):
    def beam_load_arrangements(self, span_count: int) -> tuple[LoadArrangement, ...]:
        return super().beam_load_arrangements(span_count)[:1]


class _WrongSpanCount(BS8110):
    def beam_load_arrangements(self, span_count: int) -> tuple[LoadArrangement, ...]:
        return super().beam_load_arrangements(span_count + 1)


class _NoArrangements(BS8110):
    def beam_load_arrangements(self, span_count: int) -> tuple[LoadArrangement, ...]:
        return ()


# --- Envelope properties ---------------------------------------------------------------


@pytest.mark.parametrize(
    "code",
    [BS8110(), ec2(EC2NationalAnnex.UK_NA), ec2(EC2NationalAnnex.CEN)],
    ids=["BS8110", "EC2-UK-NA", "EC2-CEN"],
)
def test_envelope_bounds_every_case(code: DesignCode) -> None:
    model = BeamModel((L_MM, 4000.0, 7000.0, 5000.0), (P,) * 5, EI_N_MM2)
    r = run(model, code)
    assert len(r.cases) == len(r.arrangements)
    for s, env in enumerate(r.spans):
        for case in r.cases:
            span = case.spans[s]
            assert span.x_mm == env.x_mm
            for k in range(len(env.x_mm)):
                assert env.moment_min_Nmm[k] <= span.moment_Nmm[k] <= env.moment_max_Nmm[k]
                assert env.shear_min_N[k] <= span.shear_N[k] <= env.shear_max_N[k]
    for i, env_r in enumerate(r.reactions):
        for case in r.cases:
            assert env_r.force_min_N <= case.reactions[i].force_N <= env_r.force_max_N


@pytest.mark.parametrize(
    "code",
    [BS8110(), ec2(EC2NationalAnnex.UK_NA), ec2(EC2NationalAnnex.CEN)],
    ids=["BS8110", "EC2-UK-NA", "EC2-CEN"],
)
def test_envelope_has_hogging_and_sagging(code: DesignCode) -> None:
    r = run(three_spans(), code)
    for env in r.spans:
        assert max(env.moment_max_Nmm) > 0
        assert min(env.moment_min_Nmm) < 0


def test_envelope_values_name_a_case_that_produces_them() -> None:
    r = run(three_spans(), BS8110())
    results = {case.case_name: case for case in r.cases}
    for s, env in enumerate(r.spans):
        for k in range(len(env.x_mm)):
            assert results[env.moment_max_case[k]].spans[s].moment_Nmm[k] == env.moment_max_Nmm[k]
            assert results[env.shear_min_case[k]].spans[s].shear_N[k] == env.shear_min_N[k]
    for i, env_r in enumerate(r.reactions):
        assert results[env_r.force_max_case].reactions[i].force_N == env_r.force_max_N


def test_single_arrangement_envelope_equals_its_case() -> None:
    model = three_spans()
    r = run(model, _AllSpansOnly())
    (case,) = r.cases
    for s, env in enumerate(r.spans):
        assert env.moment_max_Nmm == env.moment_min_Nmm == case.spans[s].moment_Nmm
        assert env.shear_max_N == env.shear_min_N == case.spans[s].shear_N


def test_zero_load_gives_zero_envelope() -> None:
    model = three_spans()
    r = analyse_patterns(model, LoadCase("dead", ()), LoadCase("imposed", ()), BS8110())
    for env in r.spans:
        assert set(env.moment_max_Nmm) | set(env.moment_min_Nmm) <= {0.0}
    assert all(env_r.force_max_N == 0 and env_r.force_min_N == 0 for env_r in r.reactions)


def test_stations_per_span_is_passed_to_the_solver() -> None:
    r = analyse_patterns(
        three_spans(), LoadCase("d", ()), LoadCase("i", ()), BS8110(), stations_per_span=41
    )
    assert all(len(env.x_mm) == 41 for env in r.spans)


# --- combine ---------------------------------------------------------------------------


def test_combine_scales_each_load_by_its_span_factor() -> None:
    arrangement = LoadArrangement("mixed", "cl. x", (1.4, 1.0), (1.6, 0.0))
    dead = LoadCase(
        "dead",
        (PointLoad(0, 1000.0, 10e3), DistributedLoad(1, 500.0, 2500.0, 2.0, 4.0)),
    )
    imposed = LoadCase(
        "imposed",
        (DistributedLoad(0, 0.0, 3000.0, 0.0, 5.0), PointLoad(1, 100.0, 20e3)),
    )
    case = combine(dead, imposed, arrangement)
    assert case.name == "mixed"
    assert case.loads == (
        PointLoad(0, 1000.0, pytest.approx(14e3)),  # type: ignore[arg-type]
        DistributedLoad(1, 500.0, 2500.0, 2.0, 4.0),
        DistributedLoad(0, 0.0, 3000.0, 0.0, pytest.approx(8.0)),  # type: ignore[arg-type]
    )  # the imposed point load on span 2 is factored to zero and dropped


def test_patterns_match_solving_the_combined_case() -> None:
    model = three_spans()
    dead = udl_everywhere(model, "dead", GK_N_PER_MM)
    imposed = udl_everywhere(model, "imposed", QK_N_PER_MM)
    r = analyse_patterns(model, dead, imposed, BS8110())
    for arrangement, case in zip(r.arrangements, r.cases, strict=True):
        assert case == solve(model, combine(dead, imposed, arrangement))


# --- Errors ----------------------------------------------------------------------------


def test_load_outside_the_beam_is_rejected() -> None:
    model = three_spans()
    bad = LoadCase("dead", (model.udl(0, 1.0), PointLoad(5, 0.0, 1.0)))
    with pytest.raises(AnalysisInputError):
        analyse_patterns(model, bad, LoadCase("imposed", ()), BS8110())


@pytest.mark.parametrize(
    "code", [_WrongSpanCount(), _NoArrangements()], ids=["wrong-span-count", "none"]
)
def test_bad_code_arrangements_are_rejected(code: DesignCode) -> None:
    with pytest.raises(AnalysisInputError):
        run(three_spans(), code)
