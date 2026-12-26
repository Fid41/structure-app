"""Structural Notes parts f and g and Module 8 (spec 24 step 24c-2): drawing views at a
stated scale, the element's bar schedule rows, and the schedule with its totals."""

import math
from io import BytesIO

import pytest
from pypdf import PdfReader
from reportlab.platypus import KeepTogether

from engine.codes import get_code
from engine.detailing.bbs import building_schedule
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.printing import shown
from engine.drawings.scene import Dimension, LABEL_HEIGHT_mm, Text
from engine.io.traces import StoredTrace
from engine.model.elements import Element
from engine.model.project import Project
from engine.reports.bbs_sheet import COLUMNS, PROVISIONAL_MARKS, row_cells, totals_rows
from engine.reports.fonts import SANS, SANS_BOLD, register_fonts
from engine.reports.notes import Entry, build_notes, detailing
from engine.reports.notes.detailing import (
    VIEW_BOX_mm,
    ViewFlowable,
    book_drawing,
    column_widths,
    detailing_part,
    drawing_of,
    fit,
)
from engine.reports.styles import CONTENT_WIDTH, para
from reports.test_notes_elements import (
    ENTRIES,
    HEADER,
    designed_run,
    flat,
    notes_book,
    section,
    texts,
)

MM = 72 / 25.4  # points per mm


@pytest.fixture(scope="module")
def run() -> tuple[Project, dict[str, StoredTrace]]:
    return designed_run()


@pytest.fixture(scope="module")
def book(run: tuple[Project, dict[str, StoredTrace]]) -> bytes:
    return notes_book(run)


def element(project: Project, element_id: str) -> Element:
    return next(e for e in project.elements if e.id == element_id)


def test_each_element_maps_to_its_member_drawing(
    run: tuple[Project, dict[str, StoredTrace]],
) -> None:
    project, _ = run
    catalog = DrawingCatalog(project)
    expected = {"B13": "beam:B1+B2", "B4": "beam:B3+B4", "S1": "slab:L1", "C8": "column:C2",
                "F9": "foundation:F1"}  # fmt: skip
    for element_id, drawing_id in expected.items():
        head = drawing_of(catalog, element(project, element_id))
        assert head is not None and head.id == drawing_id, element_id


def test_views_are_laid_out_again_at_the_book_scale(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    """Every view of B1's drawing prints whole, at its laid out size, at a scale no larger
    than drawn; the caption states that scale and the drawing's. The elevation is laid out
    again at 1:100: its spans are half as long on paper, its labels the normal height."""
    project, _ = run
    catalog = DrawingCatalog(project)
    drawn, _, _ = shown(catalog, project, "beam:B1+B2")
    drawing = book_drawing(catalog, project, drawn)
    part_f = section(texts(book), "B1 – Beam, L1")
    part_f = part_f[part_f.index("f. Detailing") : part_f.index("g. Bar schedule")]
    assert "Elevation – 1:100 (1:50 on drawing S-B-01)" in part_f
    for view, before in zip(drawing.views, drawn.views, strict=True):
        assert view.scale >= before.scale and fit(view, VIEW_BOX_mm) >= 1
        assert f"{view.title} – 1:{view.scale} (1:{before.scale} on drawing S-B-01)" in part_f
        x0, y0, x1, y1 = view.bounds()
        w, h = ViewFlowable(view).wrap(0, 0)
        assert (w, h) == pytest.approx(((x1 - x0) * MM, (y1 - y0) * MM))
    figures = {i.id: i for i in drawing.view("elevation").items if isinstance(i, Dimension)}
    lengths = [
        (math.dist(i.start, i.end), math.dist(figures[i.id].start, figures[i.id].end))
        for i in drawn.view("elevation").items
        if isinstance(i, Dimension) and i.id in figures
    ]
    assert lengths and all(new == pytest.approx(old / 2) for old, new in lengths)
    for mark, full in drawing.bar_key:  # mark-only labels are explained
        assert mark in part_f and full in part_f


def test_view_texts_print_at_the_normal_drawing_height(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    """The heights read back from the PDF: every text of B1's elevation in the book is printed
    at the height the drawing sheet prints it (labels 2.5 mm, figures 2.0 mm)."""
    project, _ = run
    catalog = DrawingCatalog(project)
    drawn, _, _ = shown(catalog, project, "beam:B1+B2")
    view = book_drawing(catalog, project, drawn).view("elevation")
    assert view.scale == 100
    normal = {i.height_mm for i in drawn.view("elevation").items if isinstance(i, Text)}
    assert LABEL_HEIGHT_mm in normal
    heights: dict[str, set[float]] = {}
    pages = PdfReader(BytesIO(book)).pages
    first = next(i for i, p in enumerate(pages) if "f. Detailing" in p.extract_text()
                 and "S-B-01" in p.extract_text())  # fmt: skip

    def visit(text: str, cm: list[float], tm: list[float], _: object, size: float) -> None:
        scale = math.hypot(tm[2], tm[3]) * math.hypot(cm[2], cm[3])
        heights.setdefault(text.strip(), set()).add(round(size * scale / MM, 2))

    for page in pages[first : first + 2]:
        page.extract_text(visitor_text=visit)
    checked = 0
    for item in view.items:
        if isinstance(item, Text | Dimension) and item.text in heights:
            assert item.height_mm in heights[item.text], item.text
            checked += isinstance(item, Text) and item.height_mm == LABEL_HEIGHT_mm
    assert checked >= 3


def test_a_view_no_standard_scale_fits_says_it_is_not_to_scale(
    run: tuple[Project, dict[str, StoredTrace]], monkeypatch: pytest.MonkeyPatch
) -> None:
    project, _ = run
    monkeypatch.setattr(detailing, "VIEW_BOX_mm", (15.0, 15.0))
    story = detailing_part(project, DrawingCatalog(project), element(project, "B1"))
    first = next(f for f in story if isinstance(f, KeepTogether))
    caption, printed = first._content
    assert caption.text.endswith("reduced, not to scale (1:50 on drawing S-B-01)")
    assert max(printed.size_mm) == pytest.approx(15.0)


def test_the_slab_plan_takes_a_landscape_page_at_its_drawn_scale(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    """203 mm wide at 1:100: too wide for a portrait page (1:200), so the plan has a landscape
    page of its own with the part's title; what follows is portrait again. The beam, column
    and footing views stay portrait."""
    pages = list(PdfReader(BytesIO(book)).pages)
    caption = "Plan – 1:100 (1:100 on drawing S-S-01)"
    i = next(n for n, p in enumerate(pages) if caption in p.extract_text())
    text = pages[i].extract_text()
    assert "f. Detailing" in text and "20Y10-S01-300 B1" in text
    assert pages[i].mediabox.width > pages[i].mediabox.height
    after = pages[i + 1]
    assert after.mediabox.width < after.mediabox.height
    assert "g. Bar schedule extract" in after.extract_text()
    for page in pages:
        if "f. Detailing" in page.extract_text() and page is not pages[i]:
            assert page.mediabox.width < page.mediabox.height


def test_schedule_columns_wrap_at_spaces_only(
    run: tuple[Project, dict[str, StoredTrace]],
) -> None:
    """Every word of every header and cell fits its column, and the table fills the page."""
    register_fonts()
    project, _ = run
    code = get_code(project.settings.code, project.settings.code_settings())
    rows = [row_cells(r) for r in building_schedule(project, code, 0).rows]
    widths = column_widths(rows)
    assert sum(widths) == pytest.approx(CONTENT_WIDTH)
    for i, header in enumerate(COLUMNS):
        cells = [(header, SANS_BOLD), *((row[i], SANS) for row in rows)]
        for text, font in cells:  # laid out as the table does, inside the cell's side padding
            cell = para(text, font, 6.5)
            cell.wrap(widths[i] - 12, 1000)
            printed = [
                word
                for line in cell.blPara.lines
                for word in (  # a mixed-font line holds fragments, a plain one its words
                    "".join(f.text for f in line.words).split()
                    if hasattr(line, "words")
                    else line[1]
                )
            ]
            assert printed == text.split(), (header, text)


def test_part_g_rows_are_the_schedule_rows_of_the_element(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    project, _ = run
    code = get_code(project.settings.code, project.settings.code_settings())
    schedule = building_schedule(project, code, project.settings.bbs_wastage_percent)
    pages = texts(book)
    for element_id, title in (("B1", "B1 – Beam, L1"), ("C5", "C5 – Column, L1 to L4")):
        text = section(pages, title)
        part_g = text[text.index("g. Bar schedule extract") :]
        rows = [r for r in schedule.rows if element_id in r.member_ids]
        assert rows, element_id
        for r in rows:
            cells = row_cells(r)
            assert f"{r.mark} {cells[2]} {cells[3]} {cells[4]} {cells[5]} {cells[6]}" in part_g
        others = {r.mark for r in schedule.rows if element_id not in r.member_ids}
        assert not any(f" {m} " in part_g for m in others if m not in {r.mark for r in rows})


def test_module_8_prints_the_schedule_and_its_totals(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    project, _ = run
    code = get_code(project.settings.code, project.settings.code_settings())
    schedule = building_schedule(project, code, project.settings.bbs_wastage_percent)
    pages = texts(book)
    start = next(i for i, t in enumerate(pages) if t.startswith("Module 8"))
    end = next(i for i, t in enumerate(pages) if t.startswith("Module 9"))
    text = flat(" ".join(pages[start:end]))
    assert len(schedule.rows) == 138 and not schedule.partial
    for r in schedule.rows:
        assert f"{r.mark} {row_cells(r)[2]}" in text, r.mark
    for name, value in totals_rows(schedule):
        assert f"{flat(name)} {flat(value)}" in text, name
    assert flat(schedule.rounding_rule) in text
    contents = flat(pages[1])
    assert contents.index("Module 8 – Bar bending schedule") < contents.index("Module 9")


def test_selected_coverage_takes_a_partial_schedule_with_provisional_marks(
    run: tuple[Project, dict[str, StoredTrace]],
) -> None:
    """Only C5 in the book: the schedule covers the columns of its storeys; an undesigned
    beam outside it leaves the marks provisional, said under the header of every page."""
    project, traces = run
    results = tuple(r for r in project.results if r.element_id != "B1")
    undesigned = project.model_copy(update={"results": results})
    pdf = build_notes(undesigned, HEADER, entries=(Entry("C5"),), traces=traces, selected=["C5"])
    pages = texts(pdf)
    module_8 = flat(next(t for t in pages if t.startswith("Module 8")))
    assert "Partial schedule: L1, L2, L3, L4 – columns" in module_8
    assert all(PROVISIONAL_MARKS in t for t in pages[1:])  # every page after the cover
    assert PROVISIONAL_MARKS not in pages[0]
    whole = texts(build_notes(project, HEADER, entries=ENTRIES, traces=traces))
    assert not any(PROVISIONAL_MARKS in t for t in whole)
