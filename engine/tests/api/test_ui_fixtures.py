"""Recorded engine responses used by UI tests must match the current engine.

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixtures.py
"""

import json
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES = REPO_ROOT / "ui" / "src" / "api" / "generated" / "fixtures"

# structuralguide.com "Beam Design to BS 8110": M 250 kN·m, b 225, d 550, fcu 25, fy 460
# (published K 0.147, z 437.0). Simply supported 8 m, 1.4 × 12.5 + 1.6 × 8.59375 = 31.25
# kN/m → M = 250 kN·m; h = 550 + 25 + 10 + 25/2. Tension bars 3Y25 given: the published
# d 550 is for φ25 (the 1.2 bar rule alone picks 2Y32). The request is exactly what the UI
# form sends for these inputs.
STRUCTURALGUIDE_REQUEST: dict[str, Any] = {
    "element_id": "B1",
    "code": "BS8110",
    "edition": "1997 + Amd 3 (2007)",
    "bar_mark": "Y",
    "spans_m": [8],
    "supports": ["pinned", "pinned"],
    "b_mm": 225,
    "h_mm": 597.5,
    "flange": None,
    "fcu_MPa": 25,
    "fy_MPa": 460,
    "fyv_MPa": 460,
    "cover_mm": 25,
    "link_diameter_mm": 10,
    "link_legs": 2,
    "aggregate_mm": 20,
    "exposure": "mild",
    "main_bar_diameter_mm": 25,
    "min_main_bar_mm": 12,
    "dead_udl_kN_per_m": [12.5],
    "imposed_udl_kN_per_m": [8.59375],
    "point_loads": [],
    "include_self_weight": False,
    "concrete_unit_weight_kN_per_m3": None,
    "tension_bars": {"span1": "3Y25"},
}

# A failing beam whose suggestions fill three different form fields: a 900 mm wide simply
# supported 4 m beam with 2-leg links (lateral leg spacing fails) and too few given bars.
WIDE_FAILING_REQUEST: dict[str, Any] = STRUCTURALGUIDE_REQUEST | {
    "spans_m": [4],
    "b_mm": 900,
    "h_mm": 500,
    "fcu_MPa": 30,
    "cover_mm": 30,
    "main_bar_diameter_mm": 20,
    "dead_udl_kN_per_m": [25],
    "imposed_udl_kN_per_m": [10],
    "tension_bars": {"span1": "2Y12"},
}

# EC2 (spec 07 step 4b): the form's "Load example" with design code EC2 (founder three-moment
# reference, 6/4/6 m, gk 25, qk 10 kN/m, UK NA, Expr. 6.10), exactly as the form sends it.
EC2_REFERENCE_REQUEST: dict[str, Any] = {
    "element_id": "B1",
    "code": "EC2",
    "edition": "UK NA",
    "bar_mark": "Y",
    "combination_rule": "6.10",
    "fck_MPa": 30,
    "fyk_MPa": 500,
    "fywk_MPa": 500,
    "delta_c_dev_mm": 10,
    "supports_brittle_partitions": True,
    "spans_m": [6, 4, 6],
    "supports": ["pinned", "pinned", "pinned", "pinned"],
    "b_mm": 300,
    "h_mm": 600,
    "flange": None,
    "cover_mm": 30,
    "link_diameter_mm": 10,
    "link_legs": 2,
    "aggregate_mm": 20,
    "main_bar_diameter_mm": 20,
    "min_main_bar_mm": 12,
    "dead_udl_kN_per_m": [25, 25, 25],
    "imposed_udl_kN_per_m": [10, 10, 10],
    "point_loads": [],
    "include_self_weight": False,
    "concrete_unit_weight_kN_per_m3": None,
    "tension_bars": {},
}

# EC2 beam crushing in shear (VEd > VRd,max at cot θ = 1): a short heavily loaded 2 m span,
# b 250, h 700, cover 40. Its suggestions fill h, b and the EC2 grade field fck_MPa.
EC2_CRUSHING_REQUEST: dict[str, Any] = EC2_REFERENCE_REQUEST | {
    "spans_m": [2],
    "supports": ["pinned", "pinned"],
    "b_mm": 250,
    "h_mm": 700,
    "cover_mm": 40,
    "main_bar_diameter_mm": 25,
    "dead_udl_kN_per_m": [380],
    "imposed_udl_kN_per_m": [190],
}

CASES = {
    "quick-beam-structuralguide.json": STRUCTURALGUIDE_REQUEST,
    "quick-beam-wide-failing.json": WIDE_FAILING_REQUEST,
    "quick-beam-ec2-reference.json": EC2_REFERENCE_REQUEST,
    "quick-beam-ec2-crushing.json": EC2_CRUSHING_REQUEST,
}


def _response(request: dict[str, Any]) -> Any:
    client = TestClient(create_app("fixture-token"))
    response = client.post(
        "/api/v1/quick/beam", json=request, headers={TOKEN_HEADER: "fixture-token"}
    )
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize("name", sorted(CASES))
def test_ui_fixture_matches_the_engine(name: str) -> None:
    current = {"request": CASES[name], "response": _response(CASES[name])}
    path = FIXTURES / name
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(current, indent=2, ensure_ascii=False) + "\n"
        path.write_text(text, encoding="utf-8")
    committed = json.loads(path.read_text(encoding="utf-8"))
    assert committed == current, f"Engine output changed: regenerate {name} (see docstring)"
