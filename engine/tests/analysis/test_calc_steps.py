"""Analysis calc steps (spec 03 step 3).

Moment, shear and reaction values come from the founder's three-moment reference used in
test_patterns.py (Clapeyron hand calculation, 2026-11-12: pinned supports, constant EI,
spans 6.0 / 4.0 / 6.0 m, Gk = 25 kN/m, Qk = 10 kN/m), tolerance 1% as there. Other
expected values are hand calculations shown beside each test.
"""

import pytest

from engine.analysis import (
    BeamModel,
    DistributedLoad,
    LoadCase,
    PointLoad,
    SupportType,
    analyse_patterns,
    analysis_steps,
)
from engine.analysis.calc_steps import support_label
from engine.analysis.errors import AnalysisInputError
from engine.calc_trace import CalcStep, DesignResult
from engine.calc_trace.schemas import CalcStepModel
from engine.codes import CodeSettings, DesignCode, LoadArrangement
from engine.codes.base import require_span_count
from engine.codes.bs8110 import BS8110
from engine.codes.ec2 import EC2, EC2NationalAnnex

P, F = SupportType.PINNED, SupportType.FREE
EI_N_MM2 = 30_000.0 * 5.4e9
REF_REL = 0.01
PREFIX = "beam.B1.analysis"


def ref(value: float) -> object:
    return pytest.approx(value, rel=REF_REL)


def udl_case(model: BeamModel, name: str, w_N_per_mm: float) -> LoadCase:
    return LoadCase(name, tuple(model.udl(s, w_N_per_mm) for s in range(model.span_count)))


def steps_for(
    model: BeamModel, dead: LoadCase, imposed: LoadCase, code: DesignCode
) -> dict[str, CalcStep]:
    result = analyse_patterns(model, dead, imposed, code)
    steps = analysis_steps("B1", model, dead, imposed, result, code)
    by_id = {s.id: s for s in steps}
    assert len(by_id) == len(steps), "step ids must be unique"
    return by_id


def reference_steps(code: DesignCode) -> dict[str, CalcStep]:
    model = BeamModel((6000.0, 4000.0, 6000.0), (P,) * 4, EI_N_MM2)
    return steps_for(model, udl_case(model, "dead", 25.0), udl_case(model, "imposed", 10.0), code)


def ec2(na: EC2NationalAnnex) -> EC2:
    return EC2(CodeSettings(edition=na, combination_rule="6.10"))


# --- Reference beam -----------------------------------------------------------------


def test_reference_bs8110_results() -> None:
    s = reference_steps(BS8110())
    assert s[f"{PREFIX}.supportB.M_hog"].value == ref(-148.75)
    assert s[f"{PREFIX}.supportC.M_hog"].value == ref(-148.75)
    assert s[f"{PREFIX}.span1.M_sag"].value == ref(168.49)
    assert s[f"{PREFIX}.span3.M_sag"].value == ref(168.49)
    assert s[f"{PREFIX}.span2.M_sag"].value == ref(11.75)
    assert s[f"{PREFIX}.supportB.R_max"].value == ref(279.79)
    assert s[f"{PREFIX}.supportA.R_max"].value == ref(131.10)  # R_A for x = 2.5706 m
    assert s[f"{PREFIX}.span1.V_left"].value == ref(131.10)
    assert all(step.unit == "kN·m" for k, step in s.items() if k.endswith(("M_sag", "M_hog")))


def test_reference_bs8110_sagging_names_position_and_governing_arrangement() -> None:
    sag = reference_steps(BS8110())[f"{PREFIX}.span1.M_sag"]
    assert sag.substituted == (
        "at x = 2.571 m from the left support; governing: alternate spans 1, 3 loaded"
    )
    assert sag.clause == "BS 8110-1:1997 + Amd 3 (2007) cl. 3.2.1.2.2"
    assert sag.group == "analysis"


def test_reference_ec2_uk_na_results() -> None:
    s = reference_steps(ec2(EC2NationalAnnex.UK_NA))
    assert s[f"{PREFIX}.supportB.M_hog"].value == ref(-142.19)
    assert s[f"{PREFIX}.span1.M_sag"].value == ref(158.26)
    middle = s[f"{PREFIX}.span2.M_sag"]
    assert middle.value == "none"  # middle span never sags (test_patterns.py)
    assert "cl. 5.1.3(1)P" in s[f"{PREFIX}.supportB.M_hog"].clause


def test_both_hogging_and_sagging_steps_are_present() -> None:
    s = reference_steps(BS8110())
    sagging = [step for k, step in s.items() if k.endswith("M_sag")]
    hogging = [step for k, step in s.items() if k.endswith("M_hog")]
    assert len(sagging) == 3
    assert len(hogging) == 2  # B and C; pinned ends A and D carry no moment
    assert all(isinstance(h.value, float) and h.value < 0 for h in hogging)
    assert all(isinstance(g.value, float) and g.value > 0 for g in sagging)


# --- Load steps -----------------------------------------------------------------------


def test_udl_spans_show_per_metre_load_for_every_arrangement() -> None:
    s = reference_steps(BS8110())
    loaded = s[f"{PREFIX}.arrangement1.span1.load"]  # all spans loaded
    assert loaded.formula == "w = γG × gk + γQ × qk"
    assert loaded.substituted == "w = 1.4 × 25 + 1.6 × 10"
    assert loaded.value == pytest.approx(51.0)  # 1.4 × 25 + 1.6 × 10
    assert loaded.unit == "kN/m"
    unloaded = s[f"{PREFIX}.arrangement2.span2.load"]  # alternate spans 1, 3 loaded
    assert unloaded.substituted == "w = 1 × 25 + 0 × 10"
    assert unloaded.value == pytest.approx(25.0)
    assert unloaded.clause == "BS 8110-1:1997 + Amd 3 (2007) cl. 3.2.1.2.2"
    assert len([k for k in s if k.endswith(".load")]) == 3 * 3  # 3 arrangements × 3 spans


def test_ec2_load_step_uses_its_partial_factors() -> None:
    s = reference_steps(ec2(EC2NationalAnnex.UK_NA))
    step = s[f"{PREFIX}.arrangement1.span1.load"]
    assert step.substituted == "w = 1.35 × 25 + 1.5 × 10"
    assert step.value == pytest.approx(48.75)  # 1.35 × 25 + 1.5 × 10


def test_point_and_partial_loads_show_total_load() -> None:
    # Gk: 100 kN point load at 2 m; Qk: 10 kN/m over 1..4 m = 30 kN.
    # All spans loaded: F = 1.4 × 100 + 1.6 × 30 = 188 kN.
    model = BeamModel((6000.0,), (P, P), EI_N_MM2)
    dead = LoadCase("dead", (PointLoad(0, 2000.0, 100e3),))
    imposed = LoadCase("imposed", (DistributedLoad(0, 1000.0, 4000.0, 10.0, 10.0),))
    step = steps_for(model, dead, imposed, BS8110())[f"{PREFIX}.arrangement1.span1.load"]
    assert step.formula == "F = γG × Gk + γQ × Qk"
    assert step.substituted == "F = 1.4 × 100 + 1.6 × 30"
    assert step.value == pytest.approx(188.0)
    assert step.unit == "kN"


def test_triangular_load_shows_total_load() -> None:
    # Gk: triangle 0 → 20 kN/m over 6 m = 60 kN; F = 1.4 × 60 = 84 kN.
    model = BeamModel((6000.0,), (P, P), EI_N_MM2)
    dead = LoadCase("dead", (DistributedLoad(0, 0.0, 6000.0, 0.0, 20.0),))
    step = steps_for(model, dead, LoadCase("imposed", ()), BS8110())[
        f"{PREFIX}.arrangement1.span1.load"
    ]
    assert step.substituted == "F = 1.4 × 60 + 1.6 × 0"
    assert step.value == pytest.approx(84.0)


# --- Assumptions ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "elastic", "redistribution"),
    [
        (BS8110(), "cl. 3.2.1.2 and cl. 2.5.2", "cl. 3.2.2.1"),
        (ec2(EC2NationalAnnex.UK_NA), "cl. 5.4", "cl. 5.5"),
        (ec2(EC2NationalAnnex.CEN), "cl. 5.4", "cl. 5.5"),
    ],
)
def test_assumption_steps_cite_the_code(
    code: DesignCode, elastic: str, redistribution: str
) -> None:
    s = reference_steps(code)
    method = s[f"{PREFIX}.assumption.method"]
    no_redistribution = s[f"{PREFIX}.assumption.redistribution"]
    stiffness = s[f"{PREFIX}.assumption.stiffness"]
    assert method.clause.endswith(elastic)
    assert no_redistribution.clause.endswith(redistribution)
    assert no_redistribution.value == "none"
    assert "No moment redistribution" in no_redistribution.formula
    assert stiffness.value == "constant EI"
    assert stiffness.formula == "EI constant along each span and the same for every span"
    assert s[f"{PREFIX}.assumption.supports"].value == "A pinned, B pinned, C pinned, D pinned"
    assert all(step.check is None for k, step in s.items() if ".assumption." in k)


def test_assumption_steps_come_first() -> None:
    model = BeamModel((6000.0,), (P, P), EI_N_MM2)
    result = analyse_patterns(model, udl_case(model, "dead", 25.0), LoadCase("q", ()), BS8110())
    steps = analysis_steps(
        "B1", model, udl_case(model, "dead", 25.0), LoadCase("q", ()), result, BS8110()
    )
    assert [s.id.split(".")[3] for s in steps[:4]] == ["assumption"] * 4


def test_per_span_ei_lists_relative_stiffness() -> None:
    model = BeamModel((6000.0, 4000.0, 6000.0), (P,) * 4, (2.0e14, 1.0e14, 2.0e14))
    s = steps_for(model, udl_case(model, "dead", 25.0), udl_case(model, "imposed", 10.0), BS8110())
    stiffness = s[f"{PREFIX}.assumption.stiffness"]
    assert stiffness.formula == "EI constant along each span; relative EI per span 1 : 0.5 : 1"
    assert stiffness.value == "constant EI per span"


# --- Supports, cantilevers and edge cases -------------------------------------------------


def cantilever_steps() -> dict[str, CalcStep]:
    # Back span 6 m on A, B; cantilever 3 m to free tip C. Gk 25 kN/m both spans,
    # Qk 50 kN/m on the cantilever only.
    model = BeamModel((6000.0, 3000.0), (P, P, F), EI_N_MM2)
    dead = udl_case(model, "dead", 25.0)
    imposed = LoadCase("imposed", (model.udl(1, 50.0),))
    return steps_for(model, dead, imposed, BS8110())


def test_cantilever_hogging_and_reactions() -> None:
    s = cantilever_steps()
    # Cantilever w = 1.4 × 25 + 1.6 × 50 = 115 kN/m: M_B = -115 × 3² / 2 = -517.5 kN·m.
    assert s[f"{PREFIX}.supportB.M_hog"].value == pytest.approx(-517.5, rel=1e-6)
    # All spans loaded (back span 1.4 × 25 = 35 kN/m):
    # R_B = 35 × 3 + 517.5 / 6 + 115 × 3 = 536.25 kN.
    assert s[f"{PREFIX}.supportB.R_max"].value == pytest.approx(536.25, rel=1e-6)
    # Back span at 1.0Gk = 25 kN/m: R_A = 25 × 3 - 517.5 / 6 = -11.25 kN (uplift).
    uplift = s[f"{PREFIX}.supportA.R_min"]
    assert uplift.value == pytest.approx(-11.25, rel=1e-6)
    assert uplift.substituted == "governing: alternate span 2 loaded"
    assert "uplift" in uplift.title


def test_free_tip_has_no_reaction_moment_or_shear_step() -> None:
    s = cantilever_steps()
    assert f"{PREFIX}.supportC.R_max" not in s
    assert f"{PREFIX}.supportC.M_hog" not in s
    assert f"{PREFIX}.span2.V_right" not in s  # V = 0 at the free tip
    assert s[f"{PREFIX}.span2.V_left"].value == pytest.approx(345.0, rel=1e-6)  # 115 × 3
    assert s[f"{PREFIX}.assumption.supports"].value == "A pinned, B pinned, C free"


def test_no_uplift_step_without_uplift() -> None:
    s = reference_steps(BS8110())
    assert not [k for k in s if k.endswith("R_min")]


def test_simply_supported_span_has_no_hogging_step() -> None:
    # w = 1.4 × 25 = 35 kN/m on 6 m: M = 35 × 6² / 8 = 157.5 kN·m at 3 m; R = 105 kN.
    model = BeamModel((6000.0,), (P, P), EI_N_MM2)
    s = steps_for(model, udl_case(model, "dead", 25.0), LoadCase("imposed", ()), BS8110())
    assert not [k for k in s if k.endswith("M_hog")]
    assert s[f"{PREFIX}.span1.M_sag"].value == pytest.approx(157.5, rel=1e-6)
    assert s[f"{PREFIX}.span1.M_sag"].substituted.startswith("at x = 3 m")
    assert s[f"{PREFIX}.supportA.R_max"].value == pytest.approx(105.0, rel=1e-6)


def test_zero_load_gives_no_sagging_and_zero_reactions() -> None:
    model = BeamModel((6000.0, 6000.0), (P, P, P), EI_N_MM2)
    s = steps_for(model, LoadCase("dead", ()), LoadCase("imposed", ()), BS8110())
    assert s[f"{PREFIX}.span1.M_sag"].value == "none"
    assert not [k for k in s if k.endswith(("M_hog", "R_min")) or ".V_" in k]
    assert s[f"{PREFIX}.supportB.R_max"].value == 0
    assert s[f"{PREFIX}.arrangement1.span1.load"].value == 0


# --- Records ----------------------------------------------------------------------------


@pytest.mark.parametrize("code", [BS8110(), ec2(EC2NationalAnnex.UK_NA), ec2(EC2NationalAnnex.CEN)])
def test_every_step_cites_a_clause_and_the_result_passes(code: DesignCode) -> None:
    steps = tuple(reference_steps(code).values())
    assert all(step.clause.strip() for step in steps)
    assert all(step.group == "analysis" for step in steps)
    assert DesignResult.from_steps(steps).status == "pass"


def test_steps_round_trip_through_the_api_schema() -> None:
    for step in reference_steps(BS8110()).values():
        model = CalcStepModel.model_validate_json(CalcStepModel.from_domain(step).model_dump_json())
        assert model.to_domain() == step


class BraceCode(BS8110):
    """Test-only arrangement whose name contains template braces (not a code rule)."""

    def beam_load_arrangements(self, span_count: int) -> tuple[LoadArrangement, ...]:
        require_span_count(span_count)
        return (
            LoadArrangement(
                name="case {1}",
                clause="test clause",
                dead_factors=(1.0,) * span_count,
                imposed_factors=(1.0,) * span_count,
            ),
        )


def test_arrangement_names_with_braces_are_printed_literally() -> None:
    s = reference_steps(BraceCode())
    assert s[f"{PREFIX}.supportB.M_hog"].substituted == "governing: case {1}"


def test_rejects_empty_element_id_and_mismatched_result() -> None:
    model = BeamModel((6000.0,), (P, P), EI_N_MM2)
    dead = udl_case(model, "dead", 25.0)
    result = analyse_patterns(model, dead, LoadCase("imposed", ()), BS8110())
    with pytest.raises(AnalysisInputError):
        analysis_steps(" ", model, dead, LoadCase("imposed", ()), result, BS8110())
    other = BeamModel((6000.0, 6000.0), (P, P, P), EI_N_MM2)
    with pytest.raises(AnalysisInputError):
        analysis_steps("B1", other, dead, LoadCase("imposed", ()), result, BS8110())


def test_support_labels() -> None:
    assert [support_label(i) for i in (0, 1, 25, 26)] == ["A", "B", "Z", "S27"]
