"""POST /api/v1/reports/calc-sheet (spec 06 step 3): the PDF re-runs the design from the
quick beam request and prints exactly what the calc panel shows.

Snapshots of the extracted text live in tests/api/snapshots/. Regenerate after an intended
change to the sheet:
    UPDATE_SNAPSHOTS=1 pytest tests/api/test_reports.py
"""

import os
import re
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER
from engine.api.v1.quick_beam import run_quick_beam
from engine.api.v1.quick_beam_schemas import QuickBeamRequest
from engine.reports.beam_sheet import beam_element_summary

from .test_quick_beam import body

TOKEN = "test-token-123"
URL = "/api/v1/reports/calc-sheet"
SNAPSHOTS = Path(__file__).parent / "snapshots"
HEADER = {
    "job_number": "J-0001",
    "project": "Reference beam",
    "made_by": "A. Engineer",
    "date": "2026-11-14",
    "revision": "A",
}

# Beams covering the printed step kinds: founder three-moment reference, failing (shallow),
# flanged with self-weight, cantilever with a point load and engineer's bars.
BEAMS: dict[str, dict[str, Any]] = {
    "reference": body(),
    "shallow_failing": body(h_mm=250),
    "flanged": body(flange={"bf_mm": 1200, "hf_mm": 150}, include_self_weight=True),
    "cantilever_point": body(
        spans_m=[6, 2],
        supports=["pinned", "pinned", "free"],
        dead_udl_kN_per_m=[25, 25],
        imposed_udl_kN_per_m=[10, 10],
        point_loads=[{"span_index": 1, "position_m": 2, "dead_kN": 20, "imposed_kN": 10}],
        tension_bars={"span1": "3Y25"},
    ),
}


def client() -> TestClient:
    return TestClient(create_app(TOKEN))


def post(payload: dict[str, Any]) -> Any:
    return client().post(URL, json=payload, headers={TOKEN_HEADER: TOKEN})


def sheet(name: str, detail: str = "standard") -> bytes:
    response = post({"beam": BEAMS[name], "header": HEADER, "detail": detail})
    assert response.status_code == 200, response.text
    return bytes(response.content)


def text(pdf: bytes) -> str:
    pages = PdfReader(BytesIO(pdf)).pages
    return "\n".join(f"=== page {i} ===\n{p.extract_text()}" for i, p in enumerate(pages, 1))


def squash(value: str) -> str:
    return re.sub(r"\s+", "", value)


def test_returns_a_pdf_named_after_the_element() -> None:
    response = post({"beam": body(), "header": HEADER})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == 'attachment; filename="B1-calc-sheet.pdf"'
    assert response.content.startswith(b"%PDF-")


def test_same_request_gives_identical_bytes() -> None:
    assert sheet("reference") == sheet("reference")


@pytest.mark.parametrize("detail", ["standard", "full"])
def test_extracted_text_matches_the_snapshot(detail: str) -> None:
    actual = text(sheet("reference", detail))
    path = SNAPSHOTS / f"calc_sheet_reference_{detail}.txt"
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        path.parent.mkdir(exist_ok=True)
        path.write_text(actual, encoding="utf-8", newline="\n")
    assert path.exists(), f"missing snapshot {path.name}: run with UPDATE_SNAPSHOTS=1"
    assert actual == path.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", list(BEAMS))
def test_pdf_numbers_are_the_calc_panel_text(name: str) -> None:
    """Every string the calc panel shows for this beam (the /quick/beam response) is in the
    full PDF: clause, title, formula, substituted values, value + unit, check relation, BMD/SFD
    peak labels, section reinforcement."""
    panel = client().post("/api/v1/quick/beam", json=BEAMS[name], headers={TOKEN_HEADER: TOKEN})
    assert panel.status_code == 200
    response = panel.json()
    flat = squash(text(sheet(name, "full")))
    for step in response["design"]["steps"]:
        result = f"={step['value_text']}{step['unit_text']}"
        check = step["check"]
        relation = check["relation_text"] if check and check["status"] != "info" else ""
        for part in (step["clause"], step["title"], step["formula"], step["substituted"]):
            assert squash(part) in flat, (step["id"], part)
        assert squash(result) in flat, (step["id"], result)
        assert squash(relation) in flat, (step["id"], relation)
    for peak in response["analysis"]["peaks"]:
        assert squash(peak["label"]) in flat or all(
            squash(part) in flat for part in peak["label"].split(" @ ")
        ), peak["label"]
    for section in response["sections"]:
        assert squash(section["reinforcement"]) in flat, section


def test_header_fields_print_on_every_page() -> None:
    pages = PdfReader(BytesIO(sheet("reference"))).pages
    for number, page in enumerate(pages, start=1):
        flat = squash(page.extract_text())
        for value in (*HEADER.values(), "B1", f"{number}of{len(pages)}"):
            assert squash(value) in flat, (number, value)


@pytest.mark.parametrize(
    ("edition", "short"),
    [("1997 + Amd 3 (2007)", "BS 8110 Amd 3"), ("1997 original", "BS 8110 (1997)")],
)
def test_short_code_label_prints_once_on_every_page(edition: str, short: str) -> None:
    pdf = post({"beam": body(edition=edition)}).content
    pages = PdfReader(BytesIO(pdf)).pages
    assert len(pages) >= 2
    for number, page in enumerate(pages, start=1):
        assert page.extract_text().count(short) == 1, (number, short)


def test_header_defaults_to_blank_fields() -> None:
    response = post({"beam": body()})
    assert response.status_code == 200
    assert "Job No." in text(response.content)


def test_original_edition_prints_in_the_design_code_line() -> None:
    pdf = post({"beam": body(edition="1997 original")}).content
    assert "Design code: BS 8110-1:1997" in text(pdf)
    assert "Amd 3" not in text(pdf).split("\n")[2]


def design_basis(payload: dict[str, Any]) -> dict[str, str]:
    _, beam, _ = run_quick_beam(QuickBeamRequest.model_validate(payload))
    return dict(beam_element_summary(beam))


def test_design_basis_rows_echo_the_inputs() -> None:
    rows = design_basis(body())
    assert rows == {
        "Spans": "6, 4, 6 m",
        "Supports": "A pinned · B pinned · C pinned · D pinned",
        "Section": "b × h = 300 × 600 mm",
        "Concrete": "fcu = 30 N/mm²",
        "Steel": "fy = 460 N/mm², fyv = 460 N/mm²",
        "Cover": "30 mm (nominal, to links)",
        "Links": "φ10, 2 legs",
        "Main bar size assumed": "φ20",
        "Smallest main bar": "φ12",
        "Aggregate, exposure": "20 mm, mild",
        "Characteristic UDL": (
            "Span 1: gk 25, qk 10 kN/m; Span 2: gk 25, qk 10 kN/m; Span 3: gk 25, qk 10 kN/m"
        ),
    }


def test_design_basis_rows_for_flange_point_load_and_given_bars() -> None:
    rows = design_basis(BEAMS["cantilever_point"] | {"flange": {"bf_mm": 900, "hf_mm": 125}})
    assert rows["Flange"] == "T-beam, bf × hf = 900 × 125 mm"
    assert rows["Point load"] == "Span 2, 2 m from its left support: Gk 20 kN, Qk 10 kN"
    assert rows["Tension bars given by engineer"] == "Span 1 3Y25"
    assert rows["Supports"] == "A pinned · B pinned · C free"


def test_design_basis_prints_in_the_pdf() -> None:
    flat = squash(text(sheet("cantilever_point")))
    for key, value in design_basis(BEAMS["cantilever_point"]).items():
        assert squash(key + value) in flat, key


@pytest.mark.parametrize(
    "beam_changes",
    [
        {"supports": ["free", "pinned", "free", "free"]},  # unstable
        {"dead_udl_kN_per_m": [25, 25]},  # one per span
        {"point_loads": [{"span_index": 1, "position_m": 5, "dead_kN": 1}]},  # outside span
        {"fy_MPa": 500},
    ],
)
def test_beam_that_cannot_be_designed_returns_the_quick_beam_422(
    beam_changes: dict[str, Any],
) -> None:
    payload = body(**beam_changes)
    quick = client().post("/api/v1/quick/beam", json=payload, headers={TOKEN_HEADER: TOKEN})
    response = post({"beam": payload})
    assert response.status_code == quick.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert response.json() == quick.json()


@pytest.mark.parametrize(
    "payload",
    [
        {"beam": body(), "detail": "summary"},
        {"beam": body(), "header": {"engineer": "X"}},
        {"beam": body(), "extra": 1},
        {"beam": body(), "header": {"project": "x" * 201}},
        {"header": HEADER},
    ],
)
def test_invalid_requests_return_422(payload: dict[str, Any]) -> None:
    assert post(payload).status_code == 422


def test_requires_token() -> None:
    assert client().post(URL, json={"beam": body()}).status_code == 401


def test_route_is_in_exported_schema_as_pdf() -> None:
    operation = create_app(TOKEN).openapi()["paths"][URL]["post"]
    assert "application/pdf" in operation["responses"]["200"]["content"]
