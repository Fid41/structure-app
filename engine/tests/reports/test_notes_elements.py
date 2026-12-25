"""Structural Notes, step 24a-1b (spec 24): element sections (a. description, b. materials,
c. loads, e. design checks) and Module 9 summary, on the designed 4-storey building on pads
with grid G1 (BS 8110 Amd 3). The design run is the Design job's own calls."""

import re
from io import BytesIO

import pytest
from pypdf import PdfReader

from detailing.test_column_runs import founded
from drawings.fixtures import GRID
from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import Designed, output_of, with_designs
from engine.analysis.takedown import takedown
from engine.calc_trace.schemas import DesignResultModel
from engine.codes import get_code
from engine.design.beam_designer import design_beams
from engine.design.column_designer import design_columns
from engine.design.foundation_designer import design_foundations
from engine.design.slab_designer import design_slabs
from engine.io.traces import StoredTrace, encode_trace
from engine.model.project import Project
from engine.reports.notes import Entry, NotesHeader, build_notes
from engine.reports.notes.coverage import stored
from engine.reports.sheet_content import utilisation_text

HEADER = NotesHeader(project="Building 4 storey", report_number="SN-01")
PRINTED = ("S1", "B1", "C5", "F1")


def designed_run() -> tuple[Project, dict[str, StoredTrace]]:
    """The designed 4-storey building on pads with grid G1, and its stored traces."""
    p = founded().model_copy(update={"grids": (GRID,)})
    code = get_code(p.settings.code, p.settings.code_settings())
    t = takedown(p, code)
    columns = design_columns(p, code, t)
    designs: list[Designed] = [
        *design_beams(p, code, t),
        *design_slabs(p, code),
        *columns,
        *design_foundations(p, code, columns, t),
    ]
    out = with_designs(output_of(p, t, input_hashes(p)), designs)
    traces = {k: encode_trace(out.hashes[k], v) for k, v in out.steps.items()}
    return p.model_copy(update={"results": out.results}), traces


ENTRIES = (
    *(Entry(x) for x in PRINTED),
    Entry("B13", typical_of="B1"),
    Entry("C9", excluded="out of date"),
    Entry("S2", excluded="not designed"),
)


def notes_book(run: tuple[Project, dict[str, StoredTrace]]) -> bytes:
    project, traces = run
    return build_notes(project, HEADER, entries=ENTRIES, traces=traces)


@pytest.fixture(scope="module")
def run() -> tuple[Project, dict[str, StoredTrace]]:
    return designed_run()


@pytest.fixture(scope="module")
def book(run: tuple[Project, dict[str, StoredTrace]]) -> bytes:
    return notes_book(run)


def texts(pdf: bytes) -> list[str]:
    return [page.extract_text() for page in PdfReader(BytesIO(pdf)).pages]


def flat(text: str) -> str:
    return " ".join(text.split())


HEADING = re.compile(r"^([SBCF]\d+ – |Module \d)")


def section(pages: list[str], title: str) -> str:
    """The flattened text of an element's section: from its heading to the next heading at
    the top of a page (each element starts a new page)."""
    start = next(i for i, t in enumerate(pages) if i > 1 and title in t.splitlines()[:2])
    end = next((i for i in range(start + 1, len(pages)) if HEADING.match(pages[i])), len(pages))
    return flat(" ".join(pages[start:end]))


def test_every_step_of_each_printed_element_is_in_its_section(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    project, traces = run
    pages = texts(book)
    titles = {
        "S1": "S1 – Slab, L1",
        "B1": "B1 – Beam, L1",
        "C5": "C5 – Column, L1 to L4",
        "F1": "F1 – Foundation, Foundations",
    }
    for element_id in PRINTED:
        text = section(pages, titles[element_id])
        result, _ = stored(project, traces, element_id)
        for step in DesignResultModel.from_domain(result).steps:
            assert flat(step.title) in text, (element_id, step.id)
            if step.value_text:
                assert step.value_text in text, (element_id, step.id)


def test_description_materials_and_loads(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    project, traces = run
    pages = texts(book)
    beam = section(pages, "B1 – Beam, L1")
    for value in (
        "a. Description",
        "Storey L1",
        "Between A/1 – B/1",
        "Section b × h 230 × 450 mm",
        "Typical of B13",
    ):
        assert value in beam, value
    for value in ("b. Materials", "fcu 30 N/mm²", "fy 460 N/mm², fyv 460 N/mm²", "Cover 30 mm"):
        assert value in beam, value
    result, _ = stored(project, traces, "B1")
    loads = [s for s in DesignResultModel.from_domain(result).steps if ".loads.span" in s.id]
    part_c = beam[beam.index("c. Loads") : beam.index("e. Design checks")]
    assert loads and all(f"{s.value_text} {s.unit_text}" in part_c for s in loads)
    # loads by type and value, never by load id (founder: "L1" reads as a storey)
    assert "Span 1: S1 superimposed dead 1.50 kN/m² (Gk)" in part_c
    assert "Span 1: S1 imposed 2.50 kN/m² (Qk)" in part_c
    assert not re.search(r"\bL\d+ \((Gk|Qk)\)", part_c)
    column = section(pages, "C5 – Column, L1 to L4")
    assert "Grid position B/2" in column and "Cover 40 mm" in column
    result, _ = stored(project, traces, "C5")
    gk = next(
        s for s in DesignResultModel.from_domain(result).steps if s.id.endswith("takedown.L1.gk")
    )
    # part c: one row per storey (founder, spec 24 step 24b-2); L1 row starts with its Gk
    assert f"L1 {gk.value_text} kN" in column[column.index("c. Loads") :]
    assert "Cover 50 mm" in section(pages, "F1 – Foundation, Foundations")


def test_beam_ends_off_grid_are_named_by_their_supports(
    run: tuple[Project, dict[str, StoredTrace]],
) -> None:
    project, traces = run
    plain = project.model_copy(update={"grids": ()})  # grids are never read by the design
    pages = texts(build_notes(plain, HEADER, ["beams"], [Entry("B1")], traces))
    assert "Between C1 – C4" in section(pages, "B1 – Beam, L1")


def test_contents_lists_modules_and_elements_on_their_pages(book: bytes) -> None:
    pages = texts(book)
    contents = [line.strip() for line in pages[1].splitlines()]
    for title in (
        "Module 3 – Slabs",
        "S1 – Slab, L1",
        "Module 4 – Beams",
        "B1 – Beam, L1",
        "C5 – Column, L1 to L4",
    ):
        number = int(contents[contents.index(title) - 1].split()[-1])  # printed before it
        assert title in pages[number - 1].splitlines()[:3], title


def test_summary_lists_every_entry_with_its_role_and_result(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    project, traces = run
    summary = flat(" ".join(t for t in texts(book) if "Module 9 – Summary" in t))
    for element_id in PRINTED:
        model = DesignResultModel.from_domain(stored(project, traces, element_id)[0])
        governing = next(s.title for s in model.steps if s.id == model.governing_step_id)
        assert flat(governing) in summary and utilisation_text(model.max_utilisation) in summary
    for text in ("typical of B1", "excluded – out of date", "excluded – not designed"):
        assert text in summary
    assert "C9 – Column" not in flat(" ".join(texts(book)))  # excluded: no section


def test_detail_standard_is_shorter_and_bytes_repeat(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    project, traces = run
    standard = build_notes(project, HEADER, entries=ENTRIES, traces=traces, detail="standard")
    assert len(texts(standard)) < len(texts(book))
    assert build_notes(project, HEADER, entries=ENTRIES, traces=traces) == book
