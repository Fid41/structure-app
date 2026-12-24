"""Member drawings to PDF (spec 26 step 3, unit 6.5c-1) on the designed, gridded 4-storey
fixture: page sizes, the scale test (every figured dimension line printed at 1/scale of its
figure, read back from the PDF), title block and notes as text, embedded Inter only, black ink
only, identical bytes; the batch endpoint and its refusals."""

import math
import re
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from pypdf.generic import ContentStream

from analysis.test_run_results import HEADERS, TOKEN, saved
from drawings.fixtures import gridded_building
from engine.api import create_app
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.printing import PrintRefusedError, check_print, print_sheets
from engine.drawings.scene import Dimension
from engine.drawings.sheet import Paper
from engine.model.project import Project
from engine.reports.drawing_pdf import MM, build_drawings_pdf

URL = "/api/v1/results/drawings.pdf"
FIGURE = re.compile(r"^\d+$")
Segment = tuple[tuple[float, float], tuple[float, float]]


@pytest.fixture(scope="module")
def building() -> Project:
    return gridded_building()


@pytest.fixture(scope="module")
def catalog(building: Project) -> DrawingCatalog:
    return DrawingCatalog(building)


@pytest.fixture
def api(tmp_path: Path, building: Project) -> Iterator[TestClient]:
    with TestClient(create_app(TOKEN)) as c:
        path = str(saved(tmp_path, building))
        assert c.post("/api/v1/project/open", json={"path": path}, headers=HEADERS).is_success
        yield c


def _multiply(m: list[float], n: list[float]) -> list[float]:
    """m × n for PDF matrices [a b c d e f]."""
    a, b, c, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return [
        a * a2 + b * c2, a * b2 + b * d2, c * a2 + d * c2, c * b2 + d * d2,
        e * a2 + f * c2 + e2, e * b2 + f * d2 + f2,
    ]  # fmt: skip


def segments_mm(page: object, reader: PdfReader) -> list[Segment]:
    """Every straight path segment on the page, in page mm (the content stream replayed)."""
    ops = ContentStream(page.get_contents(), reader).operations  # type: ignore[attr-defined]
    ctm, stack = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0], []
    out: list[Segment] = []
    cur = start = (0.0, 0.0)

    def at(x: float, y: float) -> tuple[float, float]:
        a, b, c, d, e, f = ctm
        return ((a * x + c * y + e) / MM, (b * x + d * y + f) / MM)

    for operands, op in ops:
        name = op.decode() if isinstance(op, bytes) else str(op)
        args = [float(v) for v in operands if isinstance(v, int | float) or hasattr(v, "real")]
        if name == "q":
            stack.append(ctm)
        elif name == "Q":
            ctm = stack.pop()
        elif name == "cm":
            ctm = _multiply(args, ctm)
        elif name == "m":
            cur = start = at(*args[:2])
        elif name == "l":
            p = at(*args[:2])
            out.append((cur, p))
            cur = p
        elif name == "h":
            out.append((cur, start))
            cur = start
    return out


def _pdf(catalog: DrawingCatalog, building: Project, ids: list[str], paper: str = "A3") -> bytes:
    pages = print_sheets(catalog, building, ids, paper)  # type: ignore[arg-type]
    return build_drawings_pdf(pages, "test")


def test_pages_are_landscape_a3_or_a4(catalog: DrawingCatalog, building: Project) -> None:
    for paper, size in (("A3", (420, 297)), ("A4", (297, 210))):
        reader = PdfReader(BytesIO(_pdf(catalog, building, ["beam:B1+B2"], paper)))
        for page in reader.pages:
            box = page.mediabox
            assert (float(box.width) / MM, float(box.height) / MM) == pytest.approx(size, abs=0.01)


@pytest.mark.parametrize("drawing_id", ["beam:B1+B2", "column:C2", "slab:L1", "foundation:F1"])
def test_every_dimension_prints_at_its_scale(
    catalog: DrawingCatalog, building: Project, drawing_id: str
) -> None:
    """The scale test: each figured dimension line is on the page at the view's offset, and
    its printed length × scale is its figure (whole views)."""
    pages = print_sheets(catalog, building, [drawing_id], "A3")
    reader = PdfReader(BytesIO(build_drawings_pdf(pages, "test")))
    checked = 0
    for (drawing, sheet), page in zip(pages, reader.pages, strict=True):
        printed = segments_mm(page, reader)
        for placed in sheet.views:
            if placed.window is not None:
                continue
            view = drawing.view(placed.view_id)
            ox, oy = placed.offset
            for item in view.items:
                if not (isinstance(item, Dimension) and FIGURE.match(item.text)):
                    continue
                (ax, ay), (bx, by) = item.line()
                a, b = (ax + ox, ay + oy), (bx + ox, by + oy)
                found = [
                    s for s in printed
                    if (math.dist(s[0], a) < 0.01 and math.dist(s[1], b) < 0.01)
                    or (math.dist(s[0], b) < 0.01 and math.dist(s[1], a) < 0.01)
                ]  # fmt: skip
                assert found, (drawing_id, item.id)
                length = math.dist(*found[0])
                assert length * view.scale == pytest.approx(float(item.text), abs=0.5), item.id
                checked += 1
    assert checked >= 2


def test_title_block_notes_and_views_print_as_text(
    catalog: DrawingCatalog, building: Project
) -> None:
    reader = PdfReader(BytesIO(_pdf(catalog, building, ["beam:B1+B2"])))
    text = " ".join(p.extract_text() for p in reader.pages)
    for value in ("PRELIMINARY", "Elevation 1:50", "As shown", "1 of 1", "NOTES", "DO NOT SCALE"):
        assert value in text, value
    assert building.settings.code_label() in text


def test_only_embedded_inter_and_black_ink(catalog: DrawingCatalog, building: Project) -> None:
    data = _pdf(catalog, building, ["beam:B1+B2", "slab:L1"])
    reader = PdfReader(BytesIO(data))
    for page in reader.pages:
        resources: Any = page["/Resources"]
        fonts = resources["/Font"]
        for ref in fonts.values():
            font: Any = ref.get_object()
            assert "Inter" in str(font["/BaseFont"])
            fonts_of = [font, *(d.get_object() for d in font.get("/DescendantFonts", []))]
            described = [
                f["/FontDescriptor"].get_object() for f in fonts_of if "/FontDescriptor" in f
            ]
            assert any("/FontFile2" in d for d in described)  # embedded
        for operands, op in ContentStream(page.get_contents(), reader).operations:
            name = op.decode() if isinstance(op, bytes) else str(op)
            if name in ("rg", "RG", "g", "G", "k", "K"):
                assert all(float(v) == 0.0 for v in operands), (name, operands)


def test_identical_inputs_give_identical_bytes(catalog: DrawingCatalog, building: Project) -> None:
    assert _pdf(catalog, building, ["column:C2"]) == _pdf(catalog, building, ["column:C2"])


def test_a_cut_column_prints_every_part(catalog: DrawingCatalog, building: Project) -> None:
    drawing = catalog.drawing("column:C2", {"elevation": 20})
    assert drawing.view("elevation").scale == 20
    from engine.drawings.sheet import lay_out, sheet_title

    sheets = lay_out(drawing, sheet_title(building, drawing, None), "A3")
    reader = PdfReader(BytesIO(build_drawings_pdf([(drawing, s) for s in sheets], "test")))
    text = " ".join(p.extract_text() for p in reader.pages)
    assert len(reader.pages) == len(sheets)
    assert "MATCH LINE 1" in text


def test_the_endpoint_returns_the_pdf(api: TestClient) -> None:
    response = api.post(
        URL, json={"drawing_ids": ["beam:B1+B2", "column:C2", "slab:L1"]}, headers=HEADERS
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert "-drawings.pdf" in response.headers["content-disposition"]
    reader = PdfReader(BytesIO(response.content))
    assert len(reader.pages) >= 3


def _command(api: TestClient, body: dict[str, object]) -> None:
    response = api.post("/api/v1/commands", json=body, headers=HEADERS)
    assert response.is_success, response.text


def test_refusals_are_listed_together(api: TestClient) -> None:
    status = {"drawing_id": "beam:B1+B2", "status": "FOR CONSTRUCTION"}
    _command(api, {"type": "set_drawing_title", **status})
    _command(api, {"type": "set_property", "ids": ["B1"], "field": "h_mm", "value": 500})
    scale = {"drawing_id": "column:C2", "view_id": "elevation", "scale": 20}
    _command(api, {"type": "set_view_scale", **scale})
    response = api.post(
        URL, json={"drawing_ids": ["beam:B1+B2", "column:C2"], "paper": "A4"}, headers=HEADERS
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail.startswith("Cannot print: ")
    assert "out of date, so it cannot be printed FOR CONSTRUCTION" in detail
    # C2 is out of date too (B1 frames into it): its banner takes height, so 1:25 no longer fits
    assert "Elevation at 1:20" in detail and "does not fit on A4: use A3, or 1:50/1:100" in detail


def test_unknown_drawing_and_bad_requests(api: TestClient) -> None:
    assert api.post(URL, json={"drawing_ids": ["beam:X9"]}, headers=HEADERS).status_code == 404
    assert api.post(URL, json={"drawing_ids": []}, headers=HEADERS).status_code == 422
    bad = {"drawing_ids": ["beam:B1+B2"], "paper": "A0"}
    assert api.post(URL, json=bad, headers=HEADERS).status_code == 422
    assert api.post(URL, json={"drawing_ids": ["beam:B1+B2"]}).status_code == 401


CHECK = "/api/v1/results/drawings/print-check"


@pytest.mark.parametrize("paper", ["A3", "A4"])
def test_print_check_agrees_with_the_print(
    catalog: DrawingCatalog, building: Project, paper: Paper
) -> None:
    """Every drawing the check marks printable prints, on as many sheets as it says; every
    refusal is the print's own reason (founder, 6.5c-2)."""
    refused: list[str] = []
    for head in catalog.heads:
        check = check_print(catalog, building, head.id, paper)
        if check.reason is None:
            assert len(print_sheets(catalog, building, [head.id], paper)) == len(check.pages) > 0
        else:
            refused.append(head.id)
            with pytest.raises(PrintRefusedError) as error:
                print_sheets(catalog, building, [head.id], paper)
            assert str(error.value) == f"Cannot print: {check.reason}"
    slab_plans = [h.id for h in catalog.heads if h.kind == "slab"]
    assert refused == (slab_plans if paper == "A4" else [])  # slab plans need A3 (6.5b)
    assert slab_plans


def test_print_check_endpoint_gives_the_print_reasons(api: TestClient) -> None:
    status = {"drawing_id": "beam:B1+B2", "status": "FOR CONSTRUCTION"}
    _command(api, {"type": "set_drawing_title", **status})
    _command(api, {"type": "set_property", "ids": ["B1"], "field": "h_mm", "value": 500})
    scale = {"drawing_id": "column:C2", "view_id": "elevation", "scale": 20}
    _command(api, {"type": "set_view_scale", **scale})
    body = {"drawing_ids": ["beam:B1+B2", "column:C2", "slab:L1"], "paper": "A4"}
    check = api.post(CHECK, json=body, headers=HEADERS)
    assert check.status_code == 200, check.text
    rows = {r["drawing_id"]: r for r in check.json()["drawings"]}
    assert not rows["beam:B1+B2"]["printable"] and rows["beam:B1+B2"]["sheets"] == 0
    assert "cannot be printed FOR CONSTRUCTION" in rows["beam:B1+B2"]["reason"]
    assert not rows["column:C2"]["printable"]
    printed = api.post(URL, json=body, headers=HEADERS)
    assert printed.status_code == 422
    reasons = [r["reason"] for r in rows.values() if not r["printable"]]
    assert printed.json()["detail"] == "Cannot print: " + "; ".join(reasons)
    # nothing changed by the check: the same answer twice
    assert api.post(CHECK, json=body, headers=HEADERS).json() == check.json()
    assert api.post(CHECK, json={"drawing_ids": ["beam:X9"]}, headers=HEADERS).status_code == 404
    assert api.post(CHECK, json=body).status_code == 401
