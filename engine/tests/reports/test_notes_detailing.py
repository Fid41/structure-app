"""Structural Notes parts f and g and Module 8 (spec 24 step 24c-2): drawing views at a
stated scale, the element's bar schedule rows, and the schedule with its totals."""

import pytest

from engine.codes import get_code
from engine.detailing.bbs import building_schedule
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.printing import shown
from engine.io.traces import StoredTrace
from engine.model.elements import Element
from engine.model.project import Project
from engine.reports.bbs_sheet import PROVISIONAL_MARKS, row_cells, totals_rows
from engine.reports.notes import Entry, build_notes
from engine.reports.notes.detailing import ViewFlowable, drawing_of, print_scale
from reports.test_notes_elements import (
    ENTRIES,
    HEADER,
    designed_run,
    flat,
    notes_book,
    section,
    texts,
)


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


def test_views_print_at_a_stated_reduced_scale(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    """Every view of B1's drawing: the caption states the scale on the page and on the
    drawing; the printed size is the drawn size × drawn scale / page scale."""
    project, _ = run
    catalog = DrawingCatalog(project)
    drawing, _, _ = shown(catalog, project, "beam:B1+B2")
    part_f = section(texts(book), "B1 – Beam, L1")
    part_f = part_f[part_f.index("f. Detailing") : part_f.index("g. Bar schedule")]
    assert "Elevation – 1:100 (1:50 on drawing S-B-01)" in part_f
    for view in drawing.views:
        n = print_scale(view)
        assert n >= view.scale
        assert f"{view.title} – 1:{n} (1:{view.scale} on drawing S-B-01)" in part_f
        x0, y0, x1, y1 = view.bounds()
        w, h = ViewFlowable(view, view.scale / n).wrap(0, 0)
        mm = 72 / 25.4
        assert w == pytest.approx((x1 - x0) * view.scale / n * mm)
        assert h == pytest.approx((y1 - y0) * view.scale / n * mm)
    for mark, full in drawing.bar_key:  # mark-only labels are explained
        assert mark in part_f and full in part_f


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
