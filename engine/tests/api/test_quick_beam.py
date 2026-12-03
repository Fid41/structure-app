"""POST /api/v1/quick/beam (spec 05 step 1): boundary units, errors, token."""

import math
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER
from engine.api.v1.quick_beam_schemas import QuickBeamRequest, QuickBeamResponse

TOKEN = "test-token-123"
URL = "/api/v1/quick/beam"


def body(**changes: Any) -> dict[str, Any]:
    """Founder three-moment reference: spans 6/4/6 m, pinned, gk 25, qk 10 kN/m."""
    base: dict[str, Any] = {
        "element_id": "B1",
        "spans_m": [6, 4, 6],
        "supports": ["pinned"] * 4,
        "b_mm": 300,
        "h_mm": 600,
        "fcu_MPa": 30,
        "fy_MPa": 460,
        "fyv_MPa": 460,
        "cover_mm": 30,
        "link_diameter_mm": 10,
        "link_legs": 2,
        "aggregate_mm": 20,
        "exposure": "mild",
        "main_bar_diameter_mm": 20,
        "dead_udl_kN_per_m": [25, 25, 25],
        "imposed_udl_kN_per_m": [10, 10, 10],
        "include_self_weight": False,
    }
    return base | changes


def post(payload: dict[str, Any]) -> Any:
    client = TestClient(create_app(TOKEN))
    return client.post(URL, json=payload, headers={TOKEN_HEADER: TOKEN})


def test_reference_beam_returns_analysis_and_design_in_display_units() -> None:
    response = post(body())
    assert response.status_code == 200
    result = QuickBeamResponse.model_validate(response.json())
    assert result.code == "BS8110"
    assert result.edition == "1997 + Amd 3 (2007)"
    sections = {s.location: s for s in result.sections}
    assert sections["supportB"].design_value == pytest.approx(148.75, rel=0.01)
    assert sections["supportB"].unit == "kN·m"
    assert sections["span1"].design_value == pytest.approx(168.49, rel=0.01)
    assert sections["span1-right"].unit == "kN"
    reaction_b = result.analysis.reactions[1]
    assert reaction_b.support == "B"
    assert reaction_b.force_max_kN == pytest.approx(279.79, rel=0.01)
    span1 = result.analysis.spans[0]
    assert span1.length_m == 6 and span1.x_m[0] == 0 and span1.x_m[-1] == pytest.approx(6)
    assert min(span1.moment_min_kNm) == pytest.approx(-148.75, rel=0.01)
    peak = max(p.moment_max_kNm for p in span1.critical_points)
    assert peak == pytest.approx(168.49, rel=0.01)
    assert result.design.status == "pass"


def test_udl_is_converted_from_kn_per_m_at_the_boundary() -> None:
    steps = post(body()).json()["design"]["steps"]
    load = next(s for s in steps if s["id"] == "beam.B1.analysis.arrangement1.span1.load")
    assert load["unit"] == "kN/m"
    assert load["value"] == pytest.approx(1.4 * 25 + 1.6 * 10)


def self_weight(payload: dict[str, Any]) -> Any:
    steps = post(payload).json()["design"]["steps"]
    return next(s for s in steps if s["id"] == "beam.B1.analysis.self_weight")


def test_self_weight_defaults_on_with_the_bs8110_unit_weight_24() -> None:
    payload = body()
    del payload["include_self_weight"]
    weight = self_weight(payload)
    assert weight["value"] == pytest.approx(0.3 * 0.6 * 24)
    assert weight["substituted"] == "w_sw = 0.3 × 0.6 × 24"


def test_given_unit_weight_replaces_the_code_default() -> None:
    weight = self_weight(body(include_self_weight=True, concrete_unit_weight_kN_per_m3=25))
    assert weight["value"] == pytest.approx(0.3 * 0.6 * 25)


def test_original_edition_is_used() -> None:
    result = post(body(edition="1997 original")).json()
    assert result["edition"] == "1997 original"
    fyd = next(s for s in result["design"]["steps"] if s["id"] == "beam.B1.flexure.span1.fyd")
    assert fyd["value"] == pytest.approx(460 / 1.05)


def test_failing_beam_returns_failures_with_suggestions() -> None:
    payload = body(
        spans_m=[9],
        supports=["pinned", "pinned"],
        h_mm=450,
        dead_udl_kN_per_m=[30],
        imposed_udl_kN_per_m=[15],
    )
    design = post(payload).json()["design"]
    assert design["status"] == "fail"
    failing = {s["id"] for s in design["steps"] if s["check"] and s["check"]["status"] == "fail"}
    assert design["suggestions"]
    assert all(set(s["check_ids"]) <= failing for s in design["suggestions"])


def test_point_load_position_is_converted_from_m() -> None:
    payload = body(
        spans_m=[6],
        supports=["pinned", "pinned"],
        dead_udl_kN_per_m=[0],
        imposed_udl_kN_per_m=[0],
        point_loads=[{"span_index": 0, "position_m": 3, "dead_kN": 20, "imposed_kN": 10}],
    )
    sections = post(payload).json()["sections"]
    assert sections[0]["design_value"] == pytest.approx((1.4 * 20 + 1.6 * 10) * 6 / 4)


@pytest.mark.parametrize(
    "changes",
    [
        {"dead_udl_kN_per_m": [25, 25]},  # one per span
        {"supports": ["pinned"] * 3},  # spans + 1
        {"supports": ["free", "pinned", "free", "free"]},  # unstable
        {"point_loads": [{"span_index": 1, "position_m": 5, "dead_kN": 1}]},  # outside span
        {"fy_MPa": 500},  # detailing rejects fy 500 (unit 2.5b)
    ],
)
def test_beam_that_cannot_be_designed_returns_422_with_a_message(changes: dict[str, Any]) -> None:
    response = post(body(**changes))
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str) and response.json()["detail"]


@pytest.mark.parametrize(
    "changes",
    [{"code": "EC2"}, {"b_mm": 0}, {"link_legs": 1}, {"exposure": "wet"}, {"element_id": "B 1"}],
)
def test_invalid_request_fields_return_422(changes: dict[str, Any]) -> None:
    assert post(body(**changes)).status_code == 422


def test_unknown_field_is_rejected() -> None:
    assert post(body(d_mm=550)).status_code == 422


def test_requires_token() -> None:
    assert TestClient(create_app(TOKEN)).post(URL, json=body()).status_code == 401


def test_route_is_in_exported_schema() -> None:
    assert URL in create_app(TOKEN).openapi()["paths"]


# --- engineer's tension bars and suggestion fields (spec 05 step 4a) -------------------


def test_given_tension_bars_are_used_and_checked() -> None:
    result = post(body(tension_bars={"span1": "3Y25"})).json()
    sections = {s["location"]: s for s in result["sections"]}
    assert sections["span1"]["reinforcement"] == "3Y25"
    assert sections["span3"]["reinforcement"] == "3Y20"  # not listed: automatic
    steps = {s["id"]: s for s in result["design"]["steps"]}
    bars = steps["beam.B1.detailing.span1.bars"]
    assert bars["formula"] == "engineer's arrangement, checked below"
    # d follows the given bar size: 600 - 30 - 10 - 25/2
    assert steps["beam.B1.geometry.span1.d"]["value"] == pytest.approx(547.5)


def test_given_two_layers_are_used_with_d_to_their_centroid() -> None:
    # 3Y25 / 2Y16, c 30, link 10, gap 25: y1 = 52.5, y2 = 40 + 25 + 25 + 8 = 98;
    # ȳ = (1472.6 × 52.5 + 402.1 × 98) / 1874.7 = 62.26, d = 600 - 62.26 = 537.74
    result = post(body(tension_bars={"span1": "3Y25/2Y16"})).json()
    sections = {s["location"]: s for s in result["sections"]}
    assert sections["span1"]["reinforcement"] == "3Y25 / 2Y16 (2 layers)"
    steps = {s["id"]: s for s in result["design"]["steps"]}
    a1, a2 = 3 * math.pi * 25**2 / 4, 2 * math.pi * 16**2 / 4
    y = (a1 * 52.5 + a2 * 98.0) / (a1 + a2)
    assert steps["beam.B1.geometry.span1.d"]["value"] == pytest.approx(600 - y)
    assert steps["beam.B1.detailing.span1.layer_gap"]["check"]["status"] == "pass"


def failing(design: dict[str, Any]) -> set[str]:
    return {s["id"] for s in design["steps"] if s["check"] and s["check"]["status"] == "fail"}


def test_too_few_given_bars_fail_with_a_tension_bars_suggestion_for_that_section() -> None:
    design = post(body(tension_bars={"span1": "2Y12"})).json()["design"]
    assert design["status"] == "fail"
    [suggestion] = design["suggestions"]
    assert suggestion["field"] == "tension_bars.span1"
    assert suggestion["proposed_value"] == "3Y20"
    assert set(suggestion["check_ids"]) <= failing(design)


WIDE_BEAM = body(
    spans_m=[4],
    supports=["pinned", "pinned"],
    b_mm=900,
    h_mm=500,
    dead_udl_kN_per_m=[25],
    imposed_udl_kN_per_m=[10],
)


def test_link_leg_suggestion_names_the_link_legs_request_field() -> None:
    design = post(WIDE_BEAM).json()["design"]
    legs = [s for s in design["suggestions"] if s["field"] == "link_legs"]
    assert [s["proposed_value"] for s in legs] == [3, 3]
    assert all(set(s["check_ids"]) <= failing(design) for s in legs)


@pytest.mark.parametrize(
    "payload",
    [
        WIDE_BEAM,
        body(tension_bars={"span1": "2Y12"}),
        body(
            spans_m=[9],
            supports=["pinned", "pinned"],
            h_mm=450,
            dead_udl_kN_per_m=[30],
            imposed_udl_kN_per_m=[15],
        ),
    ],
)
def test_every_suggestion_field_is_a_request_field(payload: dict[str, Any]) -> None:
    result = post(payload).json()
    designed = {s["location"] for s in result["sections"] if s["kind"] != "shear"}
    assert result["design"]["suggestions"]
    for suggestion in result["design"]["suggestions"]:
        name, _, location = suggestion["field"].partition(".")
        assert name in QuickBeamRequest.model_fields
        if name == "tension_bars":
            assert location in designed
        else:
            assert location == ""


@pytest.mark.parametrize(
    ("bars", "message"),
    [
        ({"span9": "3Y20"}, "not designed: span9"),
        ({"span1": "3R20"}, "must use Y (the bar mark"),
        ({"span1": "3Y14"}, "bar size 14"),
    ],
)
def test_invalid_given_bars_return_422_with_a_message(bars: dict[str, str], message: str) -> None:
    response = post(body(tension_bars=bars))
    assert response.status_code == 422
    assert message in response.json()["detail"]


@pytest.mark.parametrize(
    "bars", [{"span1": "3Y"}, {"span1": "Y20"}, {"span1": "1Y20x"}, {"span 1": "3Y20"}]
)
def test_malformed_given_bars_are_rejected(bars: dict[str, str]) -> None:
    assert post(body(tension_bars=bars)).status_code == 422


# --- Calc sheet checker fixes (founder, 2026-11-14) ------------------------------------


def bars_by_location(payload: dict[str, Any]) -> dict[str, str]:
    response = post(payload)
    assert response.status_code == 200, response.text
    return {s["location"]: s["reinforcement"] for s in response.json()["sections"]}


def test_main_bars_are_never_below_y12_by_default() -> None:
    # Span 2 of the reference beam needs only As,min 234 mm²: 3Y12 (339), not 3Y10 (236).
    bars = bars_by_location(body())
    assert bars["span2"] == "3Y12"
    for location, label in bars.items():
        if not location.startswith("span") or "-" not in location:
            size = int(label.split("Y")[1])
            assert size >= 12, (location, label)


def test_min_main_bar_setting_lowers_or_raises_the_smallest_size() -> None:
    assert bars_by_location(body(min_main_bar_mm=10))["span2"] == "3Y10"
    raised = bars_by_location(body(min_main_bar_mm=16))
    for location in ("span1", "span2", "span3", "supportB", "supportC"):
        assert int(raised[location].split("Y")[1]) >= 16, raised[location]


@pytest.mark.parametrize("value", [0, -12])
def test_min_main_bar_must_be_positive(value: float) -> None:
    assert post(body(min_main_bar_mm=value)).status_code == 422


def test_links_are_provided_at_25_mm_steps() -> None:
    bars = bars_by_location(body())
    # Support B 3Y20 (1.2 rule, was 4Y16) raises vc at span 1 right end: required 403
    # (strength; 0.75d 413) → 400; left end: 0.75d = 414 → 400.
    assert bars["span1-right"] == "φ10 2 legs @ 400"
    assert bars["span1-left"] == "φ10 2 legs @ 400"


def steps_by_id(payload: dict[str, Any]) -> dict[str, Any]:
    response = post(payload)
    assert response.status_code == 200, response.text
    return {s["id"]: s for s in response.json()["design"]["steps"]}


def test_top_bar_continuity_assumption_is_stated_when_there_is_hogging() -> None:
    step = steps_by_id(body())["beam.B1.analysis.assumption.top_bars"]
    assert step["formula"] == (
        "Top bars over supports assumed continuous across any span with hogging; "
        "curtailment not yet considered"
    )
    simply_supported = body(
        spans_m=[6],
        supports=["pinned", "pinned"],
        dead_udl_kN_per_m=[25],
        imposed_udl_kN_per_m=[10],
    )
    assert "beam.B1.analysis.assumption.top_bars" not in steps_by_id(simply_supported)


def test_design_moment_names_its_governing_arrangement() -> None:
    steps = steps_by_id(body())
    assert (
        steps["beam.B1.flexure.span1.M"]["formula"] == "M, governing: alternate spans 1, 3 loaded"
    )
    assert steps["beam.B1.flexure.supportB.M"]["formula"] == "M, governing: all spans loaded"
    assert steps["beam.B1.flexure.span1.M"]["value_text"] == "168.5"


def test_max_utilisation_is_the_governing_strength_check() -> None:
    design = post(body()).json()["design"]
    assert design["governing_step_id"] == "beam.B1.shear.span1-right.utilisation"
    assert design["max_utilisation_text"] == "0.99"  # 0.98 with 4Y16 at support B
    strength = {
        s["id"].rsplit(".", 1)[1] for s in design["steps"] if s["check"] and s["check"]["strength"]
    }
    assert strength == {"utilisation", "vmax"}
