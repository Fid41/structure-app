"""The drawing catalog (spec 26 step 2, unit 6.4a): the same drawings as the drawing builders,
the list made without laying out any drawing, the column runs worked out once, each drawing
laid out once, and one catalog per project state (path, model revision, stored results)."""

import time
from collections.abc import Callable
from types import MappingProxyType

import pytest

from drawings.fixtures import gridded_building
from engine.codes import get_code
from engine.design.errors import DesignInputError
from engine.detailing import column_runs as column_runs_module
from engine.detailing.bbs import BarMarks
from engine.detailing.shapes import shape
from engine.drawings import beam, column, foundation, slab
from engine.drawings.beam import beam_drawings
from engine.drawings.catalog import CatalogCache, DrawingCatalog, UnknownDrawingError
from engine.drawings.column import column_drawings
from engine.drawings.foundation import foundation_drawings
from engine.drawings.scene import Text
from engine.drawings.slab import slab_drawings
from engine.model.drawing_edits import TitleBlock
from engine.model.elements import Column
from engine.model.project import Project, revalidated
from model.sample import full_project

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
    """Keyed on the base drawing's inputs: saves, drawing edits and the title block keep it;
    settings, model edits, design runs and another file rebuild it (6.4b)."""
    cache = CatalogCache()
    one = cache.catalog("a.mtsd", building)
    kept = [
        building.model_copy(update={"meta": building.meta.model_copy()}),  # a save
        revalidated(building),  # same values, new objects (as every edit's check)
        building.model_copy(update={"drawing_edits": full_project().drawing_edits}),
        building.model_copy(update={"title_block": TitleBlock(company="Metta Tech")}),
    ]
    for state in kept:
        assert cache.catalog("a.mtsd", state) is one
        assert cache.peek("a.mtsd", state) is one
    covers = building.settings.covers.model_copy(update={"beam_mm": 35.0})
    rebuilt = [
        building.model_copy(
            update={"settings": building.settings.model_copy(update={"covers": covers})}
        ),
        building.model_copy(update={"results": building.results[1:]}),  # a design run
        building.model_copy(update={"elements": building.elements[:-1]}),  # a model edit
    ]
    for state in rebuilt:
        assert cache.peek("a.mtsd", state) is None
        assert cache.catalog("a.mtsd", state) is not one
        one = cache.catalog("a.mtsd", building)
    assert cache.catalog("b.mtsd", building) is not one
    cache.clear()
    assert cache.peek("b.mtsd", building) is None


@pytest.mark.timing
def test_the_list_is_fast(building: Project) -> None:
    best = min(_timed(lambda: DrawingCatalog(building)) for _ in range(3))
    assert best <= LIST_BOUND_s, f"drawing list took {best:.2f} s"


def _timed(build: Callable[[], object]) -> float:
    start = time.perf_counter()
    build()
    return time.perf_counter() - start


def test_a_bar_without_a_mark_refuses_with_the_reason() -> None:
    """An undesigned member leaves its storey's beams out of the marks; a designed line on that
    storey then has no mark: the reason is raised (HTTP 422), not a KeyError (was a 500)."""
    marks = BarMarks(MappingProxyType({}), ("B5 has no stored design: run Design first",))
    assert marks.provisional
    with pytest.raises(DesignInputError, match="B5 has no stored design"):
        marks.of("beam", "Y", shape("00", 16.0, A=2000.0))


def _without_designs(project: Project, *ids: str) -> Project:
    return project.model_copy(
        update={"results": tuple(r for r in project.results if r.element_id not in ids)}
    )


def test_undesigned_members_refuse_only_their_own_drawings(
    building: Project, catalog: DrawingCatalog
) -> None:
    """Founder (6.4a-2): the list shows every drawing; a drawing that includes an undesigned
    member (or a footing whose column has none) gives the reason, the others open with
    PROVISIONAL MARKS, the same rule as the bar schedule's filter."""
    partial = DrawingCatalog(_without_designs(building, "B5", "C5", "S1"))
    heads = {h.id: h for h in partial.heads}
    refused = {i: h.reason for i, h in heads.items() if h.reason}
    assert refused == {
        "beam:B5+B6": "B5 has no stored design: run Design first",
        "slab:L1": "S1 has no stored design for the schedule: run Design",
        "column:C5": "C5 has no stored design: run Design first",
        "foundation:F5": "C5 has no stored design: run Design first",
    }
    assert heads["beam:B5+B6"].title == "B5+B6 (L1)"
    assert heads["slab:L1"].title == "Slab plan L1" and "S1" in heads["slab:L1"].members
    for drawing_id, reason in refused.items():
        with pytest.raises(DesignInputError, match=reason.split(":")[0]):
            partial.drawing(drawing_id)
    assert all(h.provisional_marks for h in partial.heads)
    assert heads["slab:L2"].title == "Slab plan L2"  # L1 left its typical group
    b1 = partial.drawing("beam:B1+B2")
    assert b1.provisional_marks and "B5+B6" not in b1.title
    assert [v.id for v in b1.views] == [v.id for v in catalog.drawing("beam:B1+B2").views]

    def labels(d: object) -> list[str]:
        assert hasattr(d, "views")
        return sorted(i.text for v in d.views for i in v.items if isinstance(i, Text))

    assert labels(b1) == labels(catalog.drawing("beam:B1+B2"))  # same marks: B5+B6 is typical
    for head in partial.heads:
        if not head.reason:
            partial.drawing(head.id)  # every other drawing opens
