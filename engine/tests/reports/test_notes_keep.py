"""Keep-with-next in the Structural Notes (spec 24): no heading ends a page."""

import re
from io import BytesIO

import pytest
from pypdf import PdfReader
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, KeepTogether, SimpleDocTemplate, Spacer, Table

from engine.calc_trace import trace
from engine.calc_trace.schemas import CalcStepModel
from engine.reports import sheet_body
from engine.reports.fonts import SANS, SANS_BOLD, register_fonts
from engine.reports.notes.keep import keep_with_next, lead_in
from engine.reports.styles import para
from reports.test_notes_elements import designed_run, notes_book

# Part titles, module and element titles, view and plan titles, and the titles inside a part.
TITLE = re.compile(
    r"^([a-g]\. [A-Z].*|Module \d – .*|[SBCF]\d+ – (Slab|Beam|Column|Foundation), .*"
    r"|.* – (1:\d+|reduced, not to scale)( \(1:\d+ on drawing .*\))?|Key plan – .*"
    r"|Drawing S-.*|Take-down of .*|Load path of .*|Slab loads per floor"
    r"|Calculations|Design checks|Sections|Summary|Bar key|Totals|Base schedule|Warnings"
    # group rows inside the calculation tables: the check group, then the location
    r"|Sizing|Geometry|Analysis|Loads|Flexure|Shear|Deflection|Detailing|Takedown|Actions|Column"
    r"|Pad|Distribution|Other failing checks|Assumptions|Arrangement \d+|Support \w+"
    r"|Span \d+(, (left|right) end)?|(Short|Long) span \(l[xy]\)|Edge [\w+]+(, cantilever)?"
    r"|Soil pressure .*|Design actions at .*|Axial load Nmax at .*|(Bending|Shear) .* envelope .*)$"
)


def _content(kind: str) -> list[Flowable]:
    rows = [["Head", ""], ["GROUP", ""], *([f"row{i}", "x"] for i in range(60))]
    table = Table(rows, repeatRows=1)
    if kind == "table":
        return [table]
    if kind == "titles":  # a title, a gap, an introducing line, then the table
        return [Spacer(0, 3 * mm), lead_in(para("intro", SANS, 9)), table]
    return [
        KeepTogether([para("caption", SANS_BOLD, 9), Spacer(0, 60 * mm), para("row0", SANS, 9)])
    ]


@pytest.mark.parametrize("kind", ["table", "titles", "view"])
def test_a_heading_moves_to_the_page_of_its_first_content(kind: str) -> None:
    """Wherever on the page the heading falls, it shares a page with the first real row (or
    the whole view), and never leaves an empty page behind."""
    register_fonts()
    for used_mm in range(150, 232, 4):
        story = [para("before", SANS, 9), Spacer(0, used_mm * mm)]
        story += [para("TITLE", SANS_BOLD, 10), *_content(kind)]
        buffer = BytesIO()
        SimpleDocTemplate(buffer, initialFontName=SANS).build(keep_with_next(story))
        pages = [p.extract_text() for p in PdfReader(buffer).pages]
        page = next(t for t in pages if "TITLE" in t)
        assert "row0" in page, (kind, used_mm)
        assert all(t.strip() for t in pages), (kind, used_mm)


def test_a_long_table_still_starts_under_its_heading() -> None:
    """Only the start of a table is kept with its heading: it is not pushed to a new page."""
    register_fonts()
    story = [para("before", SANS, 9), Spacer(0, 150 * mm), para("TITLE", SANS_BOLD, 10)]
    buffer = BytesIO()
    SimpleDocTemplate(buffer, initialFontName=SANS).build(
        keep_with_next([*story, *_content("table")])
    )
    first = PdfReader(buffer).pages[0].extract_text()
    assert "before" in first and "TITLE" in first and "row0" in first


def test_group_rows_stay_with_their_first_step_wherever_the_table_splits() -> None:
    """ "Flexure" and "Span 1" above the first step row: the three share a page, and so do a
    step and its explanation."""
    register_fonts()
    step = CalcStepModel.from_domain(
        trace.step(
            id="beam.B1.flexure.span1.K",
            title="STEP",
            clause="clause",
            formula="K",
            template="",
            values={},
            value=0.1,
            unit="-",
            group="flexure",
        )
    )
    for used_mm in range(100, 232, 3):
        rows = sheet_body._Rows(("Reference", "Calculation", "Output"), {step.id: "WHY"})
        rows.add([para("before", SANS, 9), "", ""])
        rows.heading("GROUP", 9, fill=True)
        rows.steps([step], locations=True)
        for _ in range(30):
            rows.add([para("after", SANS, 9), "", ""])
        buffer = BytesIO()
        SimpleDocTemplate(buffer, initialFontName=SANS).build(
            [Spacer(0, used_mm * mm), rows.table(sheet_body.STEP_COLUMNS)]
        )
        pages = [p.extract_text() for p in PdfReader(buffer).pages]
        page = next(t for t in pages if "GROUP" in t)
        assert all(x in page for x in ("Span 1", "STEP", "WHY")), used_mm


def test_no_page_of_the_book_ends_with_a_heading() -> None:
    """The last body line of every page after the contents is not a title."""
    pages = [p.extract_text() for p in PdfReader(BytesIO(notes_book(designed_run()))).pages]
    ended = []
    for number, text in enumerate(pages[2:], start=3):
        lines = [x.strip() for x in text.splitlines() if x.strip()]
        body = lines[: lines.index("Company")]  # the header and footer are drawn last
        assert body, number
        if TITLE.match(body[-1]):
            ended.append((number, body[-1]))
    assert ended == []
