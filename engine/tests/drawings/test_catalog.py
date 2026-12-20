"""The drawing catalog (spec 26 step 2, unit 6.4a): the same drawings as the drawing builders,
the list made without laying out any drawing, the column runs worked out once, each drawing
laid out once, and one catalog per project state (path, model revision, stored results)."""

import time
from collections.abc import Callable

import pytest

from drawings.fixtures import gridded_building
from engine.codes import get_code
from engine.detailing import column_runs as column_runs_module
from engine.drawings import beam, column, foundation, slab
from engine.drawings.beam import beam_drawings
from engine.drawings.catalog import CatalogCache, DrawingCatalog, UnknownDrawingError
from engine.drawings.column import column_drawings
from engine.drawings.foundation import foundation_drawings
from engine.drawings.slab import slab_drawings
from engine.model.elements import Column
from engine.model.project import Project

LIST_BOUND_s = 2.0  # measured ~0.8 s for the 4-storey building


@pytest.fixture(scope="module")
def building() -> Project:
    return gridded_building()


@pytest.fixture(scope="module")
def catalog(building: Project) -> DrawingCatalog:
    return DrawingCatalog(building)


def test_every_drawing_is_the_builders_drawing(building: Project, catalog: DrawingCatalog) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    expected = [
        *beam_drawings(building, code),
        *slab_drawings(building, code),
        *column_drawings(building, code),
        *foundation_drawings(building, code),
    ]
    assert [h.id for h in catalog.heads] == [d.id for d in expected]
    for head, drawing in zip(catalog.heads, expected, strict=True):
        assert (head.kind, head.title, head.members) == (
            drawing.kind,
            drawing.title,
            drawing.members,
        )
        assert (head.out_of_date, head.provisional_marks) == (
            drawing.out_of_date, drawing.provisional_marks,
        )  # fmt: skip
        assert catalog.drawing(head.id).to_json() == drawing.to_json()
    assert {h.kind for h in catalog.heads} == {"beam", "slab", "column", "foundation"}


def test_the_list_lays_out_no_drawing_and_works_out_column_runs_once(
    building: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(self: object) -> None:
        raise AssertionError("a drawing was laid out for the list")

    for cls in (beam._Beam, slab._Floor, column._Column, foundation._Footing):
        monkeypatch.setattr(cls, "drawing", refused)
    calls: list[str] = []
    real = column_runs_module.column_runs

    def counted(project: Project, code: object, c: Column) -> object:
        calls.append(c.id)
        return real(project, code, c)  # type: ignore[arg-type]

    monkeypatch.setattr(column_runs_module, "column_runs", counted)
    heads = DrawingCatalog(building).heads
    columns = sorted(e.id for e in building.elements if isinstance(e, Column))
    assert sorted(calls) == columns  # once each: marks, column and footing drawings share them
    assert len(heads) == 18


def test_a_drawing_is_laid_out_once_and_unknown_ids_raise(catalog: DrawingCatalog) -> None:
    first = catalog.heads[0].id
    assert catalog.drawing(first) is catalog.drawing(first)
    with pytest.raises(UnknownDrawingError):
        catalog.drawing("beam:B99")


def test_one_catalog_per_project_state(building: Project) -> None:
    cache = CatalogCache()
    one = cache.catalog("a.mtsd", 3, building)
    saved = building.model_copy(update={"meta": building.meta})  # as a save: results kept
    assert cache.catalog("a.mtsd", 3, saved) is one
    assert cache.catalog("a.mtsd", 4, saved) is not one  # a model edit, undo or redo
    two = cache.catalog("a.mtsd", 4, saved)
    rerun = saved.model_copy(update={"results": tuple(list(saved.results))})  # a design run
    assert cache.catalog("a.mtsd", 4, rerun) is not two
    three = cache.catalog("a.mtsd", 4, rerun)
    assert cache.catalog("b.mtsd", 4, rerun) is not three
    cache.clear()
    assert cache.catalog("b.mtsd", 4, rerun) is not three


@pytest.mark.timing
def test_the_list_is_fast(building: Project) -> None:
    best = min(_timed(lambda: DrawingCatalog(building)) for _ in range(3))
    assert best <= LIST_BOUND_s, f"drawing list took {best:.2f} s"


def _timed(build: Callable[[], object]) -> float:
    start = time.perf_counter()
    build()
    return time.perf_counter() - start
