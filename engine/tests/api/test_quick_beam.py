"""POST /api/v1/quick/beam (spec 05 step 1): boundary units, errors, token."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER
from engine.api.v1.quick_beam_schemas import QuickBeamResponse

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
