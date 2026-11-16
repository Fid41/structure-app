"""POST /api/v1/quick/beam with code "EC2" (spec 07 step 4a, unit 2.9).

References:
- Founder three-moment reference (6/4/6 m pinned, gk 25, qk 10 kN/m), EC2 UK NA:
  M_B -142.19, end-span sagging 158.26 kN·m (tracker 2.2, 1 %).
- Founder flexure hand check (2026-11-14): b 300, d 550, fck 30, fyk 500, M 250 kN·m, UK NA:
  K 0.0918, z 501.1, As 1147. Reached by a simply supported 8 m beam with
  1.35 × 12.5 + 1.5 × 9.5833 = 31.25 kN/m, M = 31.25 × 8² / 8 = 250 kN·m; d = 600 - 30 - 10 -
  20/2 = 550 with the Y20 bars chosen.
- Founder quasi-permanent ratio hand check (2026-11-15, UK NA, 6.10, ψ2 0.3): gk 25, qk 10 →
  0.574; with self-weight 0.3 × 0.6 × 25 = 4.5 (gk 29.5) → 0.593.
- 6.10a/b: denominators 1.35 × 25 + 1.5 × 0.7 × 10 = 44.25 and 0.925 × 1.35 × 25 + 1.5 × 10
  = 46.22 → the larger: 28 / 46.22 = 0.6058 (hand calc).
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER

from .test_quick_beam import body as bs_body

TOKEN = "test-token-123"
URL = "/api/v1/quick/beam"
REQUEST_FIELDS = {"h_mm", "b_mm", "fck_MPa", "link_legs"}


def ec2(**changes: Any) -> dict[str, Any]:
    """The founder reference beam with EC2 materials (UK NA, Expr. 6.10 by default)."""
    base = bs_body()
    for name in ("fcu_MPa", "fy_MPa", "fyv_MPa", "exposure"):
        base.pop(name)
    base |= {"code": "EC2", "fck_MPa": 30, "fyk_MPa": 500, "fywk_MPa": 500}
    return base | changes


def post(payload: dict[str, Any]) -> Any:
    return TestClient(create_app(TOKEN)).post(URL, json=payload, headers={TOKEN_HEADER: TOKEN})


def ok(payload: dict[str, Any]) -> dict[str, Any]:
    response = post(payload)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def steps(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {s["id"]: s for s in result["design"]["steps"]}


def sections(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {s["location"]: s for s in result["sections"]}


def detail(message: Any) -> str:
    return str(message)


# --- references -----------------------------------------------------------------------


def test_reference_beam_ec2_uk_na() -> None:
    result = ok(ec2())
    assert result["code"] == "EC2"
    assert result["edition"] == "UK NA"
    assert result["combination_rule"] == "6.10"
    found = sections(result)
    assert found["span1"]["design_value"] == pytest.approx(158.26, rel=0.01)
    assert found["supportB"]["design_value"] == pytest.approx(142.19, rel=0.01)
    assert all(s["status"] == "pass" for s in result["sections"])


def test_founder_flexure_hand_check_through_the_api() -> None:
    result = ok(
        ec2(
            spans_m=[8],
            supports=["pinned", "pinned"],
            dead_udl_kN_per_m=[12.5],
            imposed_udl_kN_per_m=[31.25 / 1.5 - 12.5 * 1.35 / 1.5],
            tension_bars={"span1": "4Y20"},  # hand check d 550 is for φ20
        )
    )
    s = steps(result)
    assert s["beam.B1.geometry.span1.d"]["value"] == pytest.approx(550.0)
    assert s["beam.B1.flexure.span1.M"]["value"] == pytest.approx(250.0, rel=1e-6)
    assert s["beam.B1.flexure.span1.K"]["value"] == pytest.approx(0.0918, rel=0.02)
    assert s["beam.B1.flexure.span1.z"]["value"] == pytest.approx(501.1, rel=0.02)
    assert s["beam.B1.flexure.span1.As"]["value"] == pytest.approx(1147.0, rel=0.02)
    assert s["beam.B1.deflection.span1.K"]["value"] == 1.0  # one pinned-pinned span


def test_quasi_permanent_ratio_hand_check() -> None:
    s = steps(ok(ec2()))
    for span in (1, 2, 3):
        step = s[f"beam.B1.analysis.span{span}.quasi_permanent_ratio"]
        assert step["value"] == pytest.approx(0.574, rel=0.002)
        assert step["value_text"] == "0.574"


def test_quasi_permanent_ratio_includes_self_weight() -> None:
    s = steps(ok(ec2(include_self_weight=True)))
    assert s["beam.B1.analysis.span1.quasi_permanent_ratio"]["value"] == pytest.approx(
        0.593, rel=0.002
    )


def test_6_10ab_uses_the_larger_denominator() -> None:
    result = ok(ec2(combination_rule="6.10a/b"))
    assert result["combination_rule"] == "6.10a/b"
    step = steps(result)["beam.B1.analysis.span1.quasi_permanent_ratio"]
    assert step["value"] == pytest.approx(28 / (0.925 * 1.35 * 25 + 1.5 * 10), rel=1e-6)
    assert "6.10b" in step["clause"]


def test_support_section_uses_the_larger_span_ratio() -> None:
    # span 1 qk 10 (0.574), span 2 qk 0 (ratio 25/33.75 = 0.741): support B uses 0.741
    result = ok(
        ec2(
            spans_m=[6, 6],
            supports=["pinned"] * 3,
            dead_udl_kN_per_m=[25, 25],
            imposed_udl_kN_per_m=[10, 0],
        )
    )
    s = steps(result)
    assert s["beam.B1.analysis.span2.quasi_permanent_ratio"]["value"] == pytest.approx(
        25 / 33.75, rel=1e-6
    )
    sigma = s["beam.B1.detailing.supportB.sigma_s"]["substituted"]
    assert "× 0.7407 ×" in sigma


# --- Table 7.4N span classification ---------------------------------------------------


def _deflection_k(result: dict[str, Any], location: str) -> float:
    value = steps(result)[f"beam.B1.deflection.{location}.K"]["value"]
    assert isinstance(value, float)
    return value


def test_end_and_interior_spans() -> None:
    result = ok(ec2(spans_m=[6, 6, 6], dead_udl_kN_per_m=[25] * 3, imposed_udl_kN_per_m=[10] * 3))
    assert _deflection_k(result, "span1") == 1.3
    assert _deflection_k(result, "span2") == 1.5
    assert _deflection_k(result, "span3") == 1.3


def test_span_next_to_a_cantilever_is_an_end_span() -> None:
    # Founder: a cantilever overhang does not count as continuity (K 1.3)
    result = ok(
        ec2(
            spans_m=[6, 2],
            supports=["pinned", "pinned", "free"],
            dead_udl_kN_per_m=[25, 25],
            imposed_udl_kN_per_m=[10, 10],
        )
    )
    assert _deflection_k(result, "span1") == 1.3
    assert _deflection_k(result, "supportB") == 0.4


def test_span_between_a_span_and_a_cantilever_is_an_end_span() -> None:
    result = ok(
        ec2(
            spans_m=[6, 6, 2],
            supports=["pinned", "pinned", "pinned", "free"],
            dead_udl_kN_per_m=[25] * 3,
            imposed_udl_kN_per_m=[10] * 3,
        )
    )
    assert _deflection_k(result, "span2") == 1.3


def test_single_span_with_a_fixed_end_is_an_end_span() -> None:
    result = ok(
        ec2(
            spans_m=[6],
            supports=["fixed", "pinned"],
            dead_udl_kN_per_m=[25],
            imposed_udl_kN_per_m=[10],
        )
    )
    assert _deflection_k(result, "span1") == 1.3


# --- settings pass through ------------------------------------------------------------


def test_cen_annex_prints_its_clauses() -> None:
    result = ok(ec2(edition="Recommended (CEN)"))
    assert result["edition"] == "Recommended (CEN)"
    clauses = [s["clause"] for s in result["design"]["steps"] if "1992" in s["clause"]]
    assert clauses and all("recommended values" in c for c in clauses)


def test_deviation_and_partitions_reach_the_checks() -> None:
    result = ok(
        ec2(
            spans_m=[8],
            supports=["pinned", "pinned"],
            dead_udl_kN_per_m=[15],
            imposed_udl_kN_per_m=[5],
            delta_c_dev_mm=5,
            supports_brittle_partitions=False,
        )
    )
    s = steps(result)
    assert "+ 5" in s["beam.B1.detailing.span1.cover_bond"]["substituted"]
    assert "no partitions" in s["beam.B1.deflection.span1.span_factor"]["substituted"]


def test_bar_mark_h_labels_and_given_bars() -> None:
    result = ok(ec2(bar_mark="H", tension_bars={"span1": "4H20"}))
    found = sections(result)
    assert found["span1"]["reinforcement"] == "4H20"
    assert found["supportB"]["reinforcement"].count("H") == 1


def test_given_bars_must_use_the_bar_mark() -> None:
    response = post(ec2(bar_mark="H", tension_bars={"span1": "4Y20"}))
    assert response.status_code == 422
    assert "must use H" in detail(response.json()["detail"])


def test_bs8110_bar_mark_and_mild_steel() -> None:
    response = ok(bs_body(bar_mark="T"))
    assert sections(response)["span1"]["reinforcement"].count("T") == 1
    mild = post(bs_body(fy_MPa=250, tension_bars={"span1": "4T20"}))
    assert mild.status_code == 422
    assert "must use R" in detail(mild.json()["detail"])


def test_failing_ec2_suggestions_use_request_fields() -> None:
    result = ok(ec2(h_mm=300))
    suggestions = result["design"]["suggestions"]
    assert suggestions
    for s in suggestions:
        assert s["field"] in REQUEST_FIELDS or s["field"].startswith("tension_bars.")
    assert all(s["field"] != "fcu_MPa" for s in suggestions)


# --- request validation ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (ec2(fcu_MPa=30), "fcu_MPa not used by EC2"),
        (ec2(exposure="mild"), "exposure not used by EC2"),
        (ec2(edition="1997 original"), "not a EC2 edition"),
        ({k: v for k, v in ec2().items() if k != "fck_MPa"}, "EC2 needs fck_MPa"),
        (bs_body(fck_MPa=30), "fck_MPa not used by BS8110"),
        (bs_body(combination_rule="6.10"), "combination_rule not used by BS8110"),
        (bs_body(delta_c_dev_mm=10), "delta_c_dev_mm not used by BS8110"),
        (bs_body(edition="UK NA"), "not a BS8110 edition"),
        ({k: v for k, v in bs_body().items() if k != "exposure"}, "BS8110 needs exposure"),
        (ec2(bar_mark="B"), "bar_mark"),
    ],
)
def test_wrong_code_fields_return_422(payload: dict[str, Any], message: str) -> None:
    response = post(payload)
    assert response.status_code == 422
    assert message in detail(response.json()["detail"])


def test_bs8110_response_has_no_combination_rule() -> None:
    result = ok(bs_body())
    assert result["code"] == "BS8110"
    assert result["combination_rule"] is None
    assert not any("quasi_permanent" in s["id"] for s in result["design"]["steps"])


@pytest.mark.parametrize(
    ("payload", "label"),
    [
        ({}, "BS 8110 Amd 3"),
        ({"edition": "1997 original"}, "BS 8110 (1997)"),
        ({"ec2": True}, "EC2 UK NA"),
        ({"ec2": True, "edition": "Recommended (CEN)"}, "EC2 (CEN)"),
    ],
)
def test_response_code_label_is_the_calc_sheet_short_label(
    payload: dict[str, Any], label: str
) -> None:
    changes = {k: v for k, v in payload.items() if k != "ec2"}
    body = ec2(**changes) if payload.get("ec2") else bs_body() | changes
    assert ok(body)["code_label"] == label
