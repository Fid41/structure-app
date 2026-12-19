"""Bar bending schedule endpoints (spec 25 step 3a) on the designed 4-storey fixture on pads
(`detailing.test_column_runs`): JSON, CSV and PDF from the same engine text; filters by storey
and member type (marks as in the full schedule, totals of the rows shown); wastage on the mass
only; "OUT OF DATE – NOT FOR CUTTING" when a scheduled element is stale."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pypdf import PdfReader

from analysis.test_run_results import HEADERS, TOKEN, saved
from detailing.test_column_runs import designed, founded
from engine.api import create_app
from engine.codes import get_code
from engine.detailing.bbs import building_schedule
from engine.model.elements import Beam
from engine.model.project import Project
from engine.model.settings import ProjectSettings, affects_design
from engine.reports.bbs_sheet import NOT_FOR_CUTTING, PROVISIONAL_MARKS, row_cells

URL = "/api/v1/results/bbs"


@pytest.fixture(scope="module")
def building() -> Project:
    return designed(founded())


@contextmanager
def client(tmp_path: Path, project: Project) -> Iterator[TestClient]:
    with TestClient(create_app(TOKEN)) as c:
        path = str(saved(tmp_path, project))
        assert c.post("/api/v1/project/open", json={"path": path}, headers=HEADERS).is_success
        yield c


@pytest.fixture
def api(tmp_path: Path, building: Project) -> Iterator[TestClient]:
    with client(tmp_path, building) as c:
        yield c


def with_settings(p: Project, **changes: object) -> Project:
    return p.model_copy(update={"settings": p.settings.model_copy(update=changes)})


def pdf_text(body: bytes) -> list[str]:
    return [page.extract_text() for page in PdfReader(BytesIO(body)).pages]


def test_the_whole_schedule_is_the_engine_schedule(api: TestClient, building: Project) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    s = building_schedule(building, code)
    out = api.get(URL, headers=HEADERS).json()
    assert [r["cells"] for r in out["rows"]] == [row_cells(r) for r in s.rows]
    assert out["partial"] == "" and out["out_of_date"] is False
    assert out["columns"][:3] == ["Member", "Bar mark", "Type & size"]
    totals = {t["label"]: t["value"] for t in out["totals"]}
    assert totals["Total (net)"] == f"{s.total_kg:.1f} kg"
    assert {r["member_type"] for r in out["rows"]} == {"beam", "slab", "column", "foundation"}


def test_a_filter_keeps_the_marks_and_totals_only_its_rows(
    api: TestClient, building: Project
) -> None:
    full = {r["cells"][1]: r["cells"] for r in api.get(URL, headers=HEADERS).json()["rows"]}
    l1 = building.storeys[0]
    params = {"storey": [l1.id], "member_type": ["beam"]}
    out = api.get(URL, params=params, headers=HEADERS).json()
    assert out["partial"] == f"Partial schedule: {l1.name} – beams"
    assert out["rows"] and all(r["member_type"] == "beam" for r in out["rows"])
    for r in out["rows"]:  # same mark, same bar as in the full schedule
        same = full[r["cells"][1]]
        assert r["cells"][2] == same[2] and r["cells"][6:13] == same[6:13]
    shown = sum(float(r["cells"][-1]) for r in out["rows"])
    total = {t["label"]: t["value"] for t in out["totals"]}["Total (net)"]
    assert float(total.split()[0]) == pytest.approx(shown, abs=0.05 * len(out["rows"]))
    foundations = api.get(URL, params={"storey": [""]}, headers=HEADERS).json()
    assert {r["member_type"] for r in foundations["rows"]} == {"foundation"}
    assert foundations["partial"] == "Partial schedule: Foundations – all members"
    assert api.get(URL, params={"storey": ["nope"]}, headers=HEADERS).status_code == 422


def test_wastage_changes_only_the_mass_totals(tmp_path: Path, building: Project) -> None:
    wasted = with_settings(building, bbs_wastage_percent=5.0)
    assert not affects_design(building.settings, wasted.settings)  # marks nothing stale
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    with client(tmp_path / "a", building) as a, client(tmp_path / "b", wasted) as b:
        plain = a.get(URL, headers=HEADERS).json()
        more = b.get(URL, headers=HEADERS).json()
    assert [r["cells"] for r in more["rows"]] == [r["cells"] for r in plain["rows"]]
    t0 = {t["label"]: t["value"] for t in plain["totals"]}
    t5 = {t["label"]: t["value"] for t in more["totals"]}
    assert t5["Total (net)"] == t0["Total (net)"]
    net_t = float(t0["Total (net)"].split()[0]) / 1000
    assert float(t5["Total with wastage"].split()[0]) == pytest.approx(net_t * 1.05, abs=1e-3)
    assert "5 % on the mass only" in t5["Wastage"]
    for bad in (-1.0, 15.1):
        with pytest.raises(ValidationError, match="bbs_wastage_percent"):
            ProjectSettings.model_validate(
                {**building.settings.model_dump(), "bbs_wastage_percent": bad}
            )


def test_csv_and_pdf(api: TestClient, building: Project) -> None:
    csv = api.get(f"{URL}.csv", headers=HEADERS)
    assert csv.content.startswith(b"\xef\xbb\xbf")
    lines = csv.content.decode("utf-8-sig").split("\r\n")
    assert lines[0] == "Bar bending schedule (BS 8666)" and NOT_FOR_CUTTING not in lines[0]
    assert PROVISIONAL_MARKS not in lines
    assert any(line.startswith("Member,Bar mark,Type & size") for line in lines)
    header = {
        "project": "Hotel, site A",
        "schedule_ref": "BBS-001",
        "drawing_ref": "S-201",
        "revision": "P1",
        "date": "2026-12-18",
        "checked_by": "Q",
    }
    pdf = api.post(f"{URL}.pdf", json={"header": header}, headers=HEADERS)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    pages = pdf_text(pdf.content)
    assert len(pages) > 1
    for k, text in enumerate(pages, 1):
        for value in ("Hotel, site A", "BBS-001", "S-201", "P1", "2026-12-18", "Q"):
            assert value in text
        assert f"{k} of {len(pages)}" in text and building.settings.engineer in text
        assert NOT_FOR_CUTTING not in text and PROVISIONAL_MARKS not in text
    page_totals = [float(x) for x in re.findall(r"Page total: ([\d.]+) kg", "\n".join(pages))]
    out = api.get(URL, headers=HEADERS).json()
    net = float({t["label"]: t["value"] for t in out["totals"]}["Total (net)"].split()[0])
    # a page total on every page of rows; the totals may take a last page of their own
    assert len(page_totals) in (len(pages), len(pages) - 1)
    assert sum(page_totals) == pytest.approx(net, abs=0.5)
    assert "Total (net)" in pages[-1] and "Total with wastage" in pages[-1]
    partial = api.post(f"{URL}.pdf", json={"member_types": ["column"]}, headers=HEADERS)
    assert all("Partial schedule: all storeys – columns" in t for t in pdf_text(partial.content))


def test_out_of_date_still_exports_marked_not_for_cutting(
    tmp_path: Path, building: Project
) -> None:
    beam = next(r for r in building.results if r.element_id == "B1")
    stale = building.model_copy(
        update={
            "results": tuple(
                r.model_copy(update={"status": "out_of_date"}) if r is beam else r
                for r in building.results
            )
        }
    )
    with client(tmp_path, stale) as api:
        stale_checks(api)


def stale_checks(api: TestClient) -> None:
    assert api.get(URL, headers=HEADERS).json()["out_of_date"] is True
    lines = api.get(f"{URL}.csv", headers=HEADERS).content.decode("utf-8-sig").split("\r\n")
    assert lines[0] == NOT_FOR_CUTTING
    pages = pdf_text(api.post(f"{URL}.pdf", json={}, headers=HEADERS).content)
    assert all(NOT_FOR_CUTTING in t for t in pages)
    # only the shown members count: the foundations alone are not stale
    only = api.get(URL, params={"member_type": ["foundation"]}, headers=HEADERS).json()
    assert only["out_of_date"] is False


def test_no_project_and_no_token(tmp_path: Path) -> None:
    with TestClient(create_app(TOKEN)) as c:
        assert c.get(URL, headers=HEADERS).status_code == 409
        assert c.get(URL).status_code == 401
        assert c.post(f"{URL}.pdf", json={"bad": 1}, headers=HEADERS).status_code == 422


def without_designs(p: Project, storey_index: int) -> Project:
    """The beams of one storey with their stored designs removed (as before Design)."""
    sid = p.storeys[storey_index].id
    beams = {e.id for e in p.elements if isinstance(e, Beam) and e.storey_id == sid}
    results = tuple(
        r.model_copy(update={"data": {k: v for k, v in r.data.items() if k != "design"}})
        if r.element_id in beams
        else r
        for r in p.results
    )
    return p.model_copy(update={"results": results})


def test_a_missing_design_refuses_only_inside_the_filter(tmp_path: Path, building: Project) -> None:
    undesigned = without_designs(building, 2)  # L3 beams
    l1, l3 = building.storeys[0], building.storeys[2]
    with client(tmp_path, undesigned) as api:
        whole = api.get(URL, headers=HEADERS)
        assert whole.status_code == 422 and "has no stored design" in whole.json()["detail"]
        assert api.get(f"{URL}.csv", headers=HEADERS).status_code == 422
        inside = {"storey": [l3.id], "member_type": ["beam"]}
        assert api.get(URL, params=inside, headers=HEADERS).status_code == 422
        works = api.get(URL, params={"storey": [l1.id], "member_type": ["beam"]}, headers=HEADERS)
        assert works.status_code == 200 and works.json()["rows"]
        warning = next(w for w in works.json()["warnings"] if w.startswith("Marks are provisional"))
        assert "has no stored design" in warning
        pdf = api.post(f"{URL}.pdf", json={"storey_ids": [l1.id]}, headers=HEADERS)
        assert pdf.status_code == 200  # L1, every member type: all designed
        # provisional marks: on every PDF page and as a CSV line where the stale banner goes
        pages = pdf_text(pdf.content)
        assert len(pages) > 1 and all(PROVISIONAL_MARKS in t for t in pages)
        assert not any(NOT_FOR_CUTTING in t for t in pages)
        lines = api.get(f"{URL}.csv", params=inside | {"storey": [l1.id]}, headers=HEADERS)
        assert lines.content.decode("utf-8-sig").split("\r\n")[0] == PROVISIONAL_MARKS


def test_stale_and_provisional_lines_both_print(tmp_path: Path, building: Project) -> None:
    undesigned = without_designs(building, 2)  # L3 beams
    b1 = next(r for r in undesigned.results if r.element_id == "B1")  # an L1 beam
    both = undesigned.model_copy(
        update={
            "results": tuple(
                r.model_copy(update={"status": "out_of_date"}) if r is b1 else r
                for r in undesigned.results
            )
        }
    )
    l1 = building.storeys[0].id
    with client(tmp_path, both) as api:
        csv = api.get(f"{URL}.csv", params={"storey": [l1]}, headers=HEADERS)
        lines = csv.content.decode("utf-8-sig").split("\r\n")
        assert lines[:2] == [NOT_FOR_CUTTING, PROVISIONAL_MARKS]
        pdf = api.post(f"{URL}.pdf", json={"storey_ids": [l1]}, headers=HEADERS)
        for text in pdf_text(pdf.content):
            assert NOT_FOR_CUTTING in text and PROVISIONAL_MARKS in text
            assert text.index(NOT_FOR_CUTTING) < text.index(PROVISIONAL_MARKS)


def test_rows_name_their_members(api: TestClient) -> None:
    row = api.get(URL, headers=HEADERS).json()["rows"][0]
    assert row["member_ids"] == ["F1", "F3", "F7", "F9"]  # "F1, F3, F7, F9 (Foundations)"
