"""Display text for calc step results (spec 05 step 2a): fixed decimals by unit, zeros kept.

Rules (founder, 2026-11-13): kN·m, kN, kN/m 1 dp; N/mm² 2 dp; mm² 0 dp; mm 0 dp (z, x 1 dp);
mm²/mm 3 dp; m 2 dp; % and dimensionless 3 dp (K, d'/x, ρ, γ/ξ/ψ factors); span/d 1 dp;
MF 2 dp. MPa prints as N/mm². A check whose value and limit would print the same but differ
gets up to 2 more decimals on both. These are display rules, not engineering values.
"""

import re

import pytest

from engine.analysis.beam_model import SupportType
from engine.calc_trace import CalcStep, CalcTraceError, DesignResult, trace
from engine.calc_trace.display import (
    DEFAULT_DECIMALS,
    EXTRA_CHECK_DECIMALS,
    check_texts,
    decimals_for,
    format_fixed,
    relation_symbol,
    unit_text,
    utilisation,
    value_text,
)
from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.calc_trace.types import CheckStatus, Comparator
from engine.codes.bs8110 import BS8110
from engine.codes.bs8110.beam import BeamMaterials, BeamSection, design_flexure
from engine.codes.bs8110.beam_deflection import check_deflection
from engine.design.quick_beam import QuickBeamInput, design_quick_beam
from engine.design.quick_beam_codes import BS8110BeamInputs


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (185.0, "kN·m", "185.0"),
        (-148.7, "kN·m", "-148.7"),
        (279.79, "kN", "279.8"),
        (51.0, "kN/m", "51.0"),
        (0.5, "MPa", "0.50"),
        (2.1148, "MPa", "2.11"),
        (1309.4, "mm²", "1309"),
        (552.5, "mm", "553"),
        (0.3, "mm²/mm", "0.300"),
        (2.5705, "m", "2.57"),
        (0.2415, "%", "0.242"),
        (0.0705, "-", "0.071"),
        (1.15, "-", "1.150"),
    ],
)
def test_unit_defaults_keep_trailing_zeros(value: float, unit: str, expected: str) -> None:
    assert value_text(value, unit) == expected


def test_every_default_unit_has_decimals() -> None:
    assert set(DEFAULT_DECIMALS) == {
        "kN·m",
        "kN·m/m",  # slabs, per metre width (spec 24 step 24b)
        "kN",
        "kN/m",
        "kN/m²",  # area loads (spec 14 step 1b)
        "m²",  # tributary and slab areas (spec 15 step 1)
        "MPa",
        "mm²",
        "mm²/m",  # slab steel, per metre width (spec 24 step 24b)
        "mm",
        "mm²/mm",
        "m",
        "%",
        "-",
    }


@pytest.mark.parametrize(
    ("value", "decimals", "expected"),
    [
        (1.1475, 3, "1.148"),  # binary rounding gives 1.147 (open item 1.4)
        (2.675, 2, "2.68"),  # 2.675 is 2.67499… in binary
        (0.125, 2, "0.13"),
        (-0.125, 2, "-0.13"),
        (-0.04, 1, "0.0"),  # no negative zero
        (0.0, 1, "0.0"),
        (1234567.0, 0, "1234567"),  # no engineering notation in results
        (437.04, 1, "437.0"),
        (148.75, 1, "148.8"),
        (-148.75, 1, "-148.8"),  # away from zero, same digits as +148.75
        (-148.74999999986647, 1, "-148.8"),  # solver output for -148.75 (float noise)
        (148.74999999986647, 1, "148.8"),
        (-148.74, 1, "-148.7"),
        (-2.675, 2, "-2.68"),
        (-1.1475, 3, "-1.148"),
        (-0.05, 1, "-0.1"),
        (-0.0049, 2, "0.00"),  # rounds to zero: no negative zero
    ],
)
def test_rounding_is_half_away_from_zero_on_the_decimal_value(
    value: float, decimals: int, expected: str
) -> None:
    assert format_fixed(value, decimals) == expected


def test_step_decimals_override_the_unit_default() -> None:
    assert value_text(437.04, "mm", 1) == "437.0"
    assert value_text(1.0789, "-", 2) == "1.08"


@pytest.mark.parametrize(
    ("value", "limit", "expected"),
    [
        (21.63, 21.58, ("21.63", "21.58")),  # founder example: not "21.6 ≤ 21.6"
        (21.603, 21.598, ("21.603", "21.598")),  # needs both extra decimals
        (21.6001, 21.6002, ("21.600", "21.600")),  # stops after +2
        (21.6, 21.6, ("21.6", "21.6")),  # equal values keep the default
        (11.1, 21.6, ("11.1", "21.6")),  # already different
    ],
)
def test_check_texts_add_decimals_until_value_and_limit_differ(
    value: float, limit: float, expected: tuple[str, str]
) -> None:
    assert check_texts(value, limit, "-", 1) == expected


def test_checked_step_shows_value_and_limit_apart_in_the_api() -> None:
    step = trace.step(
        id="beam.B1.deflection.span1.actual",
        group="deflection",
        title="Actual span/effective depth",
        clause="c",
        formula="L / d ≤ allowable",
        template="",
        values={},
        value=21.63,
        unit="-",
        limit=21.58,
        comparator="<=",
        decimals=1,
    )
    model = CalcStepModel.from_domain(step)
    assert model.value_text == "21.63"
    assert model.check is not None and model.check.limit_text == "21.58"
    assert model.check.status == "fail"


@pytest.mark.parametrize(
    ("comparator", "passed", "failed"),
    [("<=", "≤", ">"), (">=", "≥", "<"), ("<", "<", "≥"), (">", ">", "≤"), ("==", "=", "≠")],
)
def test_failing_check_shows_the_relation_that_holds(
    comparator: Comparator, passed: str, failed: str
) -> None:
    assert relation_symbol(comparator, "pass") == passed
    assert relation_symbol(comparator, "info") == passed
    assert relation_symbol(comparator, "fail") == failed


def _checked(value: float, limit: float, comparator: Comparator, unit: str = "-") -> CalcStepModel:
    return CalcStepModel.from_domain(
        trace.step(
            id="beam.B1.deflection.span1.actual",
            group="deflection",
            title="t",
            clause="c",
            formula="f",
            template="",
            values={},
            value=value,
            unit=unit,
            limit=limit,
            comparator=comparator,
            decimals=1,
        )
    )


def test_relation_text_in_the_api() -> None:
    failing = _checked(21.63, 21.58, "<=").check
    assert failing is not None and failing.relation_text == "21.63 > 21.58"
    passing = _checked(11.1, 21.6, "<=").check
    assert passing is not None and passing.relation_text == "11.1 ≤ 21.6"
    with_unit = _checked(0.9259, 4.3818, "<=", unit="MPa").check
    assert with_unit is not None and with_unit.relation_text == "0.9 ≤ 4.4 N/mm²"
    lower = _checked(80.0, 25.0, ">=", unit="mm").check
    assert lower is not None and lower.relation_text == "80.0 ≥ 25.0 mm"


@pytest.mark.parametrize(
    ("value", "comparator", "status", "limit", "expected"),
    [
        (11.1, "<=", "pass", 21.6, 11.1 / 21.6),  # upper limit: value / limit
        (21.57, "<=", "fail", 21.52, 21.57 / 21.52),
        (942.0, ">=", "pass", 936.0, 936.0 / 942.0),  # lower limit: limit / value
        (80.0, ">", "pass", 25.0, 25.0 / 80.0),
        (20.0, "==", "pass", 20.0, None),
        (1.0, "<=", "info", 2.0, None),
        (0.0, ">=", "fail", 936.0, None),
        (5.0, "<=", "pass", 0.0, None),
    ],
)
def test_utilisation(
    value: float, comparator: Comparator, status: CheckStatus, limit: float, expected: float | None
) -> None:
    assert utilisation(value, comparator, status, limit) == (
        None if expected is None else pytest.approx(expected)
    )


def _rated(id: str, value: float, limit: float, *, strength: bool) -> CalcStep:
    return trace.step(
        id=id,
        group="g",
        title=id,
        clause="c",
        formula="f",
        template="",
        values={},
        value=value,
        unit="-",
        limit=limit,
        comparator="<=",
        is_strength=strength,
    )


def test_result_reports_the_largest_strength_utilisation_and_its_step() -> None:
    """Founder (2026-11-14): only strength checks are utilisations; a detailing check with a
    higher ratio (here 21.57 / 21.52) never governs."""
    steps = (
        _rated("links", 0.9, 1.0, strength=True),
        _rated("flexure", 0.95, 1.0, strength=True),
        _rated("spacing", 21.57, 21.52, strength=False),
        trace.step(
            id="bars",
            group="detailing",
            title="bars",
            clause="c",
            formula="f",
            template="",
            values={},
            value="3Y20",
            unit="",
        ),
    )
    model = DesignResultModel.from_domain(DesignResult.from_steps(steps))
    assert model.max_utilisation == pytest.approx(0.95)
    assert model.max_utilisation_text == "0.95"
    assert model.governing_step_id == "flexure"
    by_id = {s.id: s for s in model.steps}
    assert by_id["spacing"].check is not None and by_id["spacing"].check.strength is False
    assert by_id["spacing"].check.utilisation == pytest.approx(21.57 / 21.52)
    detailing_only = DesignResultModel.from_domain(DesignResult.from_steps(steps[2:]))
    assert (
        detailing_only.max_utilisation,
        detailing_only.max_utilisation_text,
        detailing_only.governing_step_id,
    ) == (None, "", None)


def test_strength_flag_needs_a_check() -> None:
    with pytest.raises(CalcTraceError, match="strength step needs a check"):
        trace.step(
            id="x",
            group="g",
            title="t",
            clause="c",
            formula="f",
            template="",
            values={},
            value=1.0,
            unit="-",
            is_strength=True,
        )


def test_text_values_pass_through() -> None:
    assert value_text("3Y20", "") == "3Y20"
    assert value_text("none", "kN·m") == "none"


def test_unit_text() -> None:
    assert unit_text("MPa") == "N/mm²"
    assert unit_text("-") == ""
    assert unit_text("kN·m") == "kN·m"


def test_unknown_unit_and_bad_decimals_raise() -> None:
    with pytest.raises(CalcTraceError):
        decimals_for("furlong")
    with pytest.raises(CalcTraceError):
        decimals_for("mm", -1)
    with pytest.raises(CalcTraceError):
        format_fixed(float("nan"), 1)


def _step(unit: str, value: float | str = 1.0, decimals: int | None = None) -> CalcStep:
    return trace.step(
        id="s",
        group="flexure",
        title="t",
        clause="c",
        formula="f",
        template="",
        values={},
        value=value,
        unit=unit,
        decimals=decimals,
    )


def test_trace_step_rejects_a_numeric_value_in_an_unknown_unit() -> None:
    with pytest.raises(CalcTraceError):
        _step("furlong")
    with pytest.raises(CalcTraceError):
        _step("mm", decimals=9)
    assert _step("", value="3Y20").unit == ""


def test_api_model_carries_display_text() -> None:
    step = trace.step(
        id="s",
        group="flexure",
        title="v",
        clause="c",
        formula="v",
        template="",
        values={},
        value=0.9259,
        unit="MPa",
        limit=4.3818,
        comparator="<=",
    )
    model = CalcStepModel.from_domain(step)
    assert (model.value_text, model.unit_text, model.decimals) == ("0.93", "N/mm²", None)
    assert model.check is not None and model.check.limit_text == "4.38"


def test_decimals_survive_the_json_round_trip() -> None:
    result = DesignResult.from_steps((_step("mm", 437.04, decimals=1),))
    text = DesignResultModel.from_domain(result).model_dump_json()
    restored = DesignResultModel.model_validate_json(text)
    assert restored.steps[0].value_text == "437.0"
    assert restored.to_domain() == result


# --- Engine steps print as a hand calc -------------------------------------------------


def _texts(steps: tuple[CalcStep, ...]) -> dict[str, str]:
    return {s.id.rsplit(".", 1)[1]: CalcStepModel.from_domain(s).value_text for s in steps}


def test_flexure_published_singly_example() -> None:
    # structuralguide.com "Beam Design to BS 8110": K 0.147, z 437.0; As 1430 (Amd 3, tracker 2.3).
    result = design_flexure(
        element_id="B1",
        location="span1",
        face="sagging",
        section=BeamSection(b_mm=225.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0),
        materials=BeamMaterials(fcu_MPa=25.0, fy_MPa=460.0),
        moment_Nmm=250.0e6,
        code=BS8110(),
    )
    texts = _texts(result.steps)
    assert texts["M"] == "250.0"
    assert texts["K"] == "0.147"
    assert texts["z"] == "437.0"
    assert texts["As"] == "1430"
    assert re.fullmatch(r"\d+\.\d", texts["x"])


def test_deflection_founder_hand_check() -> None:
    # Founder hand check (tracker 2.5a, Amd 3): M/bd² 2.115, fs 285.7, MF 1.079 → 1.08,
    # allowable 21.6, actual 11.1.
    result = check_deflection(
        element_id="B1",
        location="span1",
        support="simply_supported",
        span_mm=6000.0,
        section=BeamSection(b_mm=300.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0),
        materials=BeamMaterials(fcu_MPa=30.0, fy_MPa=460.0),
        moment_Nmm=185.0e6,
        as_req_mm2=936.0,
        as_prov_mm2=942.0,
        as2_prov_mm2=0.0,
        code=BS8110(),
    )
    texts = _texts(result.steps)
    assert texts["basic"] == "20.0"
    assert texts["fs"] == "285.67"
    assert texts["mft"] == "1.08"
    assert texts["mfc"] == "1.00"
    assert texts["allowable"] == "21.6"
    assert texts["actual"] == "11.1"
    actual = next(s for s in result.steps if s.id.endswith(".actual"))
    check = CalcStepModel.from_domain(actual).check
    assert check is not None and check.limit_text == "21.6"


def test_every_quick_beam_step_formats_and_substituted_has_no_e_notation() -> None:
    p = SupportType.PINNED
    beam = QuickBeamInput(
        element_id="B1",
        spans_mm=(6000.0, 4000.0, 6000.0),
        supports=(p, p, p, p),
        b_mm=300.0,
        h_mm=600.0,
        flange=None,
        cover_mm=30.0,
        link_diameter_mm=10.0,
        link_legs=2,
        aggregate_mm=20.0,
        main_bar_diameter_mm=20.0,
        dead_udl_N_per_mm=(25.0, 25.0, 25.0),
        imposed_udl_N_per_mm=(10.0, 10.0, 10.0),
        point_loads=(),
        include_self_weight=True,
        concrete_unit_weight_kN_per_m3=24.0,
        code=BS8110(),
        code_inputs=BS8110BeamInputs(30.0, 460.0, 460.0, "mild"),
    )
    model = DesignResultModel.from_domain(design_quick_beam(beam).design)
    assert model.steps
    for step in model.steps:
        assert step.value_text
        assert not re.search(r"\de-?\d", step.substituted), step.substituted
        if isinstance(step.value, float):
            decimals = decimals_for(step.unit, step.decimals)
            places = len(step.value_text.split(".")[1]) if "." in step.value_text else 0
            extra = EXTRA_CHECK_DECIMALS if step.check is not None else 0
            assert decimals <= places <= decimals + extra, (step.id, step.value_text)
