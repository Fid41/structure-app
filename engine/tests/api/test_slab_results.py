"""Designed building slabs through the API (spec 19 step 3b-1): one slab's stored design, the
Slabs table and CSV, and the calc sheet. The back-span uplift check of a back slab is a row of
its own with its own status (founder): the top-steel section over the beam keeps its own."""

from collections.abc import Iterator
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from analysis.test_run_results import HEADERS, TOKEN, saved
from api.test_reports import squash
from design.test_cantilever_slab_design import back_id, cantilever_id, with_cantilever, with_tip
from design.test_slab_designer import designs, floor
from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import output_of, with_designs
from engine.analysis.takedown import takedown
from engine.api import create_app
from engine.api.v1.slab_results import _rows as rows_of
from engine.api.v1.slab_results import slabs_csv
from engine.codes.registry import get_code
from engine.design.slab_designer import design_slabs
from engine.io.session import ProjectSession
from engine.model import commands as cmd
from engine.model.elements import Slab
from engine.model.project import Project
from fixtures.building_4storey import build
from loads.test_self_weight import ok

Code = Literal["BS8110", "EC2"]


def uplifting(code: Code = "BS8110") -> Project:
    """1.5 m cantilever with a 3 kN/m dead tip load on a 2.5 m back span: the back slab lifts
    off its far support (BS 8110 R = -1.837 kN/m, hand check in test_cantilever_slab_design)."""
    return with_tip(with_cantilever(code, back_span_mm=2500.0))


def stored(project: Project) -> Project:
    code = get_code(project.settings.code, project.settings.code_settings())
    result = takedown(project, code)
    output = with_designs(
        output_of(project, result, input_hashes(project)), design_slabs(project, code)
    )
    return project.model_copy(update={"results": output.results})


def open_designed(tmp_path: Path, project: Project) -> TestClient:
    path = saved(tmp_path, project)
    c = TestClient(create_app(TOKEN))
    assert (
        c.post("/api/v1/project/open", json={"path": str(path)}, headers=HEADERS).status_code == 200
    )
    session: ProjectSession = c.app.state.project_session  # type: ignore[attr-defined]
    current = session.current().project
    code = get_code(current.settings.code, current.settings.code_settings())
    session.apply_run(
        with_designs(
            output_of(current, takedown(current, code), input_hashes(current)),
            design_slabs(current, code),
        )
    )
    return c


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    c = open_designed(tmp_path, uplifting())
    yield c
    c.post("/api/v1/project/close", headers=HEADERS)


def get(c: TestClient, url: str) -> Any:
    response = c.get(url, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("code", ["BS8110", "EC2"])
def test_slab_design_route_returns_the_stored_design(tmp_path: Path, code: Code) -> None:
    project = uplifting(code)
    c = open_designed(tmp_path, project)
    back = back_id(project)
    body = get(c, f"/api/v1/results/{back}/slab-design")
    expected = designs(project)[back]
    assert [s["id"] for s in body["design"]["steps"]] == [s.id for s in expected.result.steps]
    assert [s["value"] for s in body["design"]["steps"]] == [s.value for s in expected.result.steps]
    assert (body["method"], body["edges_text"], body["out_of_date"]) == (
        expected.method,
        expected.edges_text,
        False,
    )
    assert body["warnings"] == list(expected.warnings)
    assert [s["bars"] for s in body["sections"]] == [s.bars or "" for s in expected.sections]
    top = next(s for s in body["sections"] if s["location"].endswith("_cantilever"))
    uplift = next(s for s in body["sections"] if s["kind"] == "uplift")
    beam = top["location"].removeprefix("edge_").removesuffix("_cantilever")
    assert top["label"] == f"Edge {beam}, cantilever" and top["kind"] == "section"
    assert uplift["label"] == f"Back span uplift ({beam})"
    assert (uplift["d_text"], uplift["as_req_text"], uplift["bars"]) == ("", "", "")
    if code == "BS8110":  # R = -1.837 kN/m (hand check): uplift fails, top steel passes
        assert (top["status"], uplift["status"]) == ("pass", "fail")
        assert uplift["reaction_text"] == "R = -1.8 kN/m"
        assert uplift["moment_text"] == "22.4 kN·m/m"
    cantilever = get(c, f"/api/v1/results/{cantilever_id(project)}/slab-design")
    assert cantilever["method"] == "cantilever slab"
    assert cantilever["edges_text"] == f"Cantilever off {beam}"
    c.post("/api/v1/project/close", headers=HEADERS)


def test_beam_route_answers_404_for_a_slab_and_the_slab_route_for_others(
    client: TestClient,
) -> None:
    back = back_id(uplifting())
    response = client.get(f"/api/v1/results/{back}/design", headers=HEADERS)
    assert response.status_code == 404  # was a 500 (KeyError "line")
    assert response.json()["detail"] == f"{back} has no stored beam design"
    column = client.get("/api/v1/results/C1/slab-design", headers=HEADERS)
    assert column.status_code == 404


def test_edges_text_names_the_panel_case_and_the_one_way_ends() -> None:
    two_way = {d.slab_id: d.edges_text for d in design_slabs(build(), get_code("BS8110"))}
    assert "Case 4 — two adjacent edges discontinuous" in two_way.values()  # corner panels
    one_way = {k: d.edges_text for k, d in designs(floor(bays=3)).items()}
    assert sorted(one_way.values()) == [
        "One-way, continuous both ends",
        "One-way, continuous one end",
        "One-way, continuous one end",
    ]
    single = {k: d.edges_text for k, d in designs(floor(bays=1)).items()}
    assert list(single.values()) == ["One-way, simply supported both ends"]


def test_slabs_table_and_csv(client: TestClient) -> None:
    project = uplifting()
    back, cantilever = back_id(project), cantilever_id(project)
    rows = {r["element_id"]: r for r in get(client, "/api/v1/results/slabs")["rows"]}
    assert set(rows) == {back, cantilever}
    expected = designs(project)[back]
    b = rows[back]
    assert (b["method"], b["edges_text"], b["thickness_text"], b["storey_name"]) == (
        expected.method,
        expected.edges_text,
        "175",
        "L1",
    )
    assert (b["uplift_text"], b["uplift_status"], b["status"]) == (
        "R = -1.8 kN/m",
        "fail",
        "fail",
    )
    hogging = [s for s in expected.sections if s.face == "hogging"]
    assert b["top"] == " · ".join(
        f"{label}: {s.bars}"
        for label, s in zip(
            [
                "Edge " + s.location.removeprefix("edge_").replace("_cantilever", ", cantilever")
                for s in hogging
            ],
            hogging,
            strict=True,
        )
    )
    assert rows[cantilever]["uplift_text"] == "" and rows[cantilever]["uplift_status"] == ""
    # founder: the cantilever's size and its root support named after its beam
    beam = next(e for e in project.elements if e.id == cantilever and isinstance(e, Slab))
    support = beam.boundary[0]
    c = rows[cantilever]
    assert c["size_text"] == f"1500 projection × 10000 along {support}"
    bars = next(s.bars for s in designs(project)[cantilever].sections if s.face == "hogging")
    assert c["top"] == f"Support {support}: {bars}"
    sections = get(client, f"/api/v1/results/{cantilever}/slab-design")["sections"]
    assert f"Support {support}" in [x["label"] for x in sections]
    csv = client.get("/api/v1/results/slabs.csv", headers=HEADERS)
    assert csv.headers["content-type"] == "text/csv; charset=utf-8"
    assert csv.content.startswith(b"\xef\xbb\xbf")
    text = csv.content.decode("utf-8-sig")
    assert text.startswith("Slabs\r\nProject,")
    assert "Back span uplift,Uplift status" in text
    assert f"\r\n{back},L1,no," in text and "R = -1.8 kN/m,fail," in text


def test_two_way_rows_list_both_directions() -> None:
    project = stored(build())
    rows = [r for r in slabs_rows(project) if r.edges_text.startswith("Case")]
    assert rows
    assert all(r.bottom_x and r.bottom_y and r.size_text for r in rows)
    corner = next(r for r in rows if r.edges_text == "Case 4 — two adjacent edges discontinuous")
    assert corner.size_text == "4.50 × 6.00" and corner.uplift_text == ""


def slabs_rows(project: Project) -> list[Any]:
    return rows_of(project)


def test_csv_header_block() -> None:
    text = slabs_csv(stored(uplifting()), date(2026, 12, 8)).decode("utf-8-sig")
    assert text.startswith(
        "Slabs\r\nProject,Floor\r\nDesign code,BS 8110-1:1997 + Amd 3 (2007)\r\n"
        "Date,2026-12-08\r\nUnits,thickness mm; lx × ly m; bars per metre width\r\n\r\n"
        "Slab,Storey,Out of date,Method,Panel case / edges,"
    )


def test_calc_sheet_prints_the_panel_strings_the_uplift_row_and_the_banner(
    client: TestClient,
) -> None:
    project = uplifting()
    back = back_id(project)
    fresh = client.post(
        f"/api/v1/results/{back}/calc-sheet", json={"detail": "full"}, headers=HEADERS
    )
    assert fresh.status_code == 200 and fresh.content.startswith(b"%PDF")
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(fresh.content)).pages)
    flat = squash(text)
    body = get(client, f"/api/v1/results/{back}/slab-design")
    for step in body["design"]["steps"]:
        for part in (step["clause"], step["title"], step["formula"], step["substituted"]):
            assert squash(part) in flat, (step["id"], part)
        assert squash(f"={step['value_text']}{step['unit_text']}") in flat, step["id"]
    for section in body["sections"]:  # the section table, uplift a row of its own
        assert squash(section["label"]) in flat, section["label"]
    assert squash("R = -1.8 kN/m") in flat and squash("As,req (mm²/m)") in flat
    assert squash(body["edges_text"]) in flat and "OUT OF DATE" not in text
    # design basis loads (founder): 175 mm × 24 kN/m³ = 4.20; gk = 1.50 SDL + 4.20 = 5.70
    assert squash("gk 5.70 kN/m² (incl. self-weight 4.20) · qk 2.50 kN/m²") in flat
    session: ProjectSession = client.app.state.project_session  # type: ignore[attr-defined]
    current = session.current().project
    session.apply("Edit", ok(cmd.set_property(current, [back], "thickness_mm", 250)))
    assert get(client, f"/api/v1/results/{back}/slab-design")["out_of_date"] is True
    stale = client.post(f"/api/v1/results/{back}/calc-sheet", json={}, headers=HEADERS)
    pages = PdfReader(BytesIO(stale.content)).pages
    assert all("OUT OF DATE: inputs changed since this design" in p.extract_text() for p in pages)


def test_routes_need_a_project_and_the_token(tmp_path: Path) -> None:
    c = TestClient(create_app(TOKEN))
    for url in (
        "/api/v1/results/slabs",
        "/api/v1/results/slabs.csv",
        "/api/v1/results/S1/slab-design",
    ):
        assert c.get(url, headers=HEADERS).status_code == 409, url
        assert c.get(url).status_code == 401, url
    paths = c.get("/openapi.json", headers=HEADERS).json()["paths"]
    assert {"/api/v1/results/slabs", "/api/v1/results/{element_id}/slab-design"} <= set(paths)
