"""The building's member drawings for the viewer (spec 26 step 2, unit 6.4a).

`DrawingCatalog` works out the bar marks and every member's bar runs once (the column starter
search is the slow part, so the column runs are shared), groups every kind and keeps each
group's head (id, kind, title, members, flags) for the list. A drawing is laid out only when it
is opened, then kept. `CatalogCache` keeps one catalog for one state of the project: the path
and every part of the project a drawing is built from (settings, geometry, elements, loads,
soils, overrides, underlays, stored results), compared by value (identity first, which is
cheap). Every model edit, settings change, undo, redo and design run changes one of them. The
engineer's drawing
edits and the title block are not part of it: they are applied on top (6.4b).
"""

import threading
from collections.abc import Mapping

from engine.codes import get_code
from engine.detailing.bbs import bar_marks
from engine.detailing.column_runs import ColumnRunCache
from engine.drawings.beam import beam_builders
from engine.drawings.column import column_builders
from engine.drawings.foundation import foundation_builders
from engine.drawings.scales import NO_SCALES, scale_key
from engine.drawings.scene import Drawing, DrawingBuilder, DrawingHead
from engine.drawings.slab import slab_builders
from engine.model.project import Project

# Not read by the drawing builders: the save times, display choices, and what is applied on top.
NOT_BASE_FIELDS = frozenset({"meta", "view", "drawing_edits", "title_block"})
BASE_FIELDS = tuple(f for f in Project.model_fields if f not in NOT_BASE_FIELDS)


NUMBER_LETTER = {"beam": "B", "column": "C", "slab": "S", "foundation": "F"}


class UnknownDrawingError(KeyError):
    """No drawing with this id in the catalog."""


class DrawingCatalog:
    def __init__(self, project: Project) -> None:
        code = get_code(project.settings.code, project.settings.code_settings())
        columns = ColumnRunCache(project, code)
        marks = bar_marks(project, code, columns)
        builders: list[DrawingBuilder] = [
            *beam_builders(project, code, marks),
            *slab_builders(project, code, marks),
            *column_builders(project, code, marks, columns),
            *foundation_builders(project, code, marks, columns),
        ]
        self.heads: tuple[DrawingHead, ...] = tuple(b.head() for b in builders)
        self._builders = {h.id: b for h, b in zip(self.heads, builders, strict=True)}
        self._drawings: dict[tuple[str, tuple[tuple[str, int], ...]], Drawing] = {}
        self._lock = threading.Lock()

    def default_number(self, drawing_id: str) -> str:
        """The drawing number when the engineer has set none: S-B-01, S-C-01, S-S-01, S-F-01,
        by kind in list order (founder, 6.5c)."""
        head = self.head(drawing_id)
        same = [h.id for h in self.heads if h.kind == head.kind]
        return f"S-{NUMBER_LETTER[head.kind]}-{same.index(drawing_id) + 1:02d}"

    def head(self, drawing_id: str) -> DrawingHead:
        head = next((h for h in self.heads if h.id == drawing_id), None)
        if head is None:
            raise UnknownDrawingError(drawing_id)
        return head

    def drawing(self, drawing_id: str, scales: Mapping[str, int] = NO_SCALES) -> Drawing:
        """The drawing at these view scales (the others at their default), laid out the first
        time it is asked for at them (6.5a)."""
        key = (drawing_id, scale_key(scales))
        with self._lock:
            if key not in self._drawings:
                builder = self._builders.get(drawing_id)
                if builder is None:
                    raise UnknownDrawingError(drawing_id)
                self._drawings[key] = builder.drawing(scales)
            return self._drawings[key]

    def default_scales(self, drawing_id: str) -> dict[str, int]:
        return {v.id: v.scale for v in self.drawing(drawing_id).views}


def _key(path: str, project: Project) -> tuple[object, ...]:
    return (path, *(getattr(project, f) for f in BASE_FIELDS))


def _same(one: tuple[object, ...], other: tuple[object, ...]) -> bool:
    return one[0] == other[0] and all(
        a is b or a == b for a, b in zip(one[1:], other[1:], strict=True)
    )


class CatalogCache:
    """One catalog, rebuilt when the project's model or stored results change."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key: tuple[object, ...] | None = None
        self._catalog: DrawingCatalog | None = None

    def catalog(self, path: str, project: Project) -> DrawingCatalog:
        key = _key(path, project)
        with self._lock:
            if self._catalog is None or self._key is None or not _same(self._key, key):
                self._catalog, self._key = DrawingCatalog(project), key
            return self._catalog

    def peek(self, path: str, project: Project) -> DrawingCatalog | None:
        """The catalog of this state if it is built already (never builds one)."""
        with self._lock:
            if self._key is not None and _same(self._key, _key(path, project)):
                return self._catalog
            return None

    def clear(self) -> None:
        with self._lock:
            self._key, self._catalog = None, None
