"""Structural Notes Module 2, the load path, and the column's part c table (spec 24 step 24b-2):
every number printed is the stored calc step's own text."""

import re
from typing import Any

import pytest

from engine.analysis.slab_distribution import METHOD_LABELS
from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.io.traces import StoredTrace
from engine.model.elements import Slab
from engine.model.project import Project
from engine.reports.notes import build_notes
from engine.reports.notes.coverage import stored
from reports.test_notes_elements import (
    ENTRIES,
    HEADER,
    designed_run,
    flat,
    notes_book,
    section,
    texts,
)

TOP_FIRST = ("L4", "L3", "L2", "L1")


@pytest.fixture(scope="module")
def run() -> tuple[Project, dict[str, StoredTrace]]:
    return designed_run()


@pytest.fixture(scope="module")
def book(run: tuple[Project, dict[str, StoredTrace]]) -> bytes:
    return notes_book(run)


def steps_of(run: tuple[Project, dict[str, StoredTrace]], element_id: str) -> dict[str, Any]:
    project, traces = run
    result, _ = stored(project, traces, element_id)
    return {s.id: s for s in DesignResultModel.from_domain(result).steps}


def text(step: CalcStepModel) -> str:
    return f"{step.value_text} {step.unit_text}".strip()


def module_2(pages: list[str]) -> str:
    start = next(i for i, t in enumerate(pages) if t.startswith("Module 2 – Load path"))
    end = next(i for i, t in enumerate(pages) if t.startswith("Module 3"))
    return flat(" ".join(pages[start:end]))


def test_column_part_c_is_one_row_per_storey_top_first(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    c5 = section(texts(book), "C5 – Column, L1 to L4")
    part_c = c5[c5.index("c. Loads") : c5.index("d. Analysis")]
    assert "Storey Gk Qk Qk,reduced Nmax Nmin" in part_c
    s = steps_of(run, "C5")
    p = "column.C5"
    for storey in TOP_FIRST:  # each row in order, every value the stored text
        row = " ".join(
            [storey]
            + [text(s[f"{p}.takedown.{storey}.{k}"]) for k in ("gk", "qk", "qk_reduced")]
            + [text(s[f"{p}.actions.{storey}.{k}"]) for k in ("Nmax", "Nmin")]
        )
        assert row in part_c, row
    assert part_c.index("L4 ") < part_c.index("L1 ")
    assert "Gk at the bottom of C5" not in part_c  # the repeated lines are gone


def test_module_2_lists_every_slab_with_its_book_mark(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    """Every slab on every floor, roof first, whatever the coverage (founder)."""
    project, _ = run
    m2 = module_2(texts(book))
    method = METHOD_LABELS["two_way"]
    names = {s.id: s.name for s in project.storeys}
    slabs = [e for e in project.elements if isinstance(e, Slab)]
    assert len(slabs) == 16
    marks = {"S1": "printed", "S2": "excluded – not designed"}
    positions = []
    for slab in slabs:
        s = steps_of(run, slab.id)
        values = (
            "– –"  # an excluded slab's values never print
            if slab.id == "S2"
            else f"{text(s[f'slab.{slab.id}.loads.gk'])} {text(s[f'slab.{slab.id}.loads.qk'])}"
        )
        row = f"{names[slab.storey_id]} {slab.id} {method} {values} " + marks.get(
            slab.id, "not in this book"
        )
        assert row in m2, row
        positions.append((slab.storey_id, m2.index(row)))
    order = [storey for storey, _ in sorted(positions, key=lambda x: x[1])]
    assert order == sorted(order, reverse=True)  # roof (L4) first
    assert "Columns not in this book (excluded): C9" in m2


def test_a_stale_slab_outside_the_book_prints_no_values(
    run: tuple[Project, dict[str, StoredTrace]],
) -> None:
    project, traces = run
    results = tuple(
        r.model_copy(update={"status": "out_of_date"}) if r.element_id == "S16" else r
        for r in project.results
    )
    stale = project.model_copy(update={"results": results})
    m2 = module_2(texts(build_notes(stale, HEADER, entries=ENTRIES, traces=traces)))
    assert f"L4 S16 {METHOD_LABELS['two_way']} – – out of date" in m2


def test_module_2_takedown_equals_the_stored_steps(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    m2 = module_2(texts(book))
    s = steps_of(run, "C5")
    p = "column.C5.takedown"
    assert "Take-down of C5" in m2
    for storey in TOP_FIRST:
        values = [
            text(s[f"{p}.{storey}.{k}"]) if f"{p}.{storey}.{k}" in s else "–"
            for k in ("gk", "qk", "floors", "reduction", "qk_reduced")
        ]
        assert f"{storey} {' '.join(values)}" in m2, storey
    base = ", ".join(
        f"{name} {text(s[f'{p}.L1.base.{k}'])}"
        for name, k in (("Gk", "gk"), ("Qk", "qk"), ("Qk,reduced", "qk_reduced"))
    )
    assert f"Base reaction on the foundation: {base}" in m2
    assert "L1 834.4 kN 291.8 kN 3 0.800 238.8 kN" in m2  # BS 6399-1 Table 2, 3 floors


def test_schematic_names_who_delivers_and_the_stored_totals(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    m2 = module_2(texts(book))
    s = steps_of(run, "C5")
    assert "Load path of C5" in m2
    for storey in TOP_FIRST:
        titles = [
            v.title
            for k, v in s.items()
            if re.search(rf"\.takedown\.{storey}\.(in\d+|above\.(gk|qk))$", k)
        ]
        names = []
        for t in titles:
            found = re.match(r"^From (above \((?P<a>[^)]+)\)|(?P<b>.+?)): ", t)
            assert found, t
            name = found["a"] or found["b"]
            if name not in names:
                names.append(name)
        assert f"{storey} From: {', '.join(names)}" in m2, storey
        gk, qk = (text(s[f"column.C5.takedown.{storey}.{k}"]) for k in ("gk", "qk"))
        assert f"At the bottom: Gk {gk}, Qk {qk}" in m2
    assert "C5 above" in m2 and "above (C5 above)" not in m2
    gk, qk_red = (text(s[f"column.C5.takedown.L1.base.{k}"]) for k in ("gk", "qk_reduced"))
    assert f"C5 to its foundation: Gk {gk}, Qk,reduced {qk_red}" in m2


def test_contents_lists_module_2_and_progress_counts_elements_only(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    contents = flat(texts(book)[1])
    assert contents.index("Module 2 – Load path") < contents.index("Module 3 – Slabs")
    assert "Take-down of C5" in contents
    project, traces = run
    seen: list[str] = []
    build_notes(
        project, HEADER, entries=ENTRIES, traces=traces, progress=lambda _, h: seen.append(h)
    )
    printed = sum(e.printed for e in ENTRIES)
    assert len(seen) == 2 * printed  # two layout passes, element headings only
    assert not any("Take-down" in h or "Slab loads" in h for h in seen)


def test_module_2_is_left_out_when_not_chosen(run: tuple[Project, dict[str, StoredTrace]]) -> None:
    project, traces = run
    pdf = build_notes(project, HEADER, modules=("basis", "slabs"), entries=ENTRIES, traces=traces)
    assert not any(t.startswith("Module 2") for t in texts(pdf))
