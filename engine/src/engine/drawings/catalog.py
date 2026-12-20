"""The building's member drawings for the viewer (spec 26 step 2, unit 6.4a).

`DrawingCatalog` works out the bar marks and every member's bar runs once (the column starter
search is the slow part, so the column runs are shared), groups every kind and keeps each
group's head (id, kind, title, members, flags) for the list. A drawing is laid out only when it
is opened, then kept. `CatalogCache` keeps one catalog for one state of the project: the path,
the model revision (every model edit, settings change, undo and redo) and the stored results
(every design run); anything else builds a new one.
"""

import threading
from dataclasses import dataclass

from engine.codes import get_code
from engine.detailing.bbs import bar_marks
from engine.detailing.column_runs import ColumnRunCache
from engine.drawings.beam import beam_builders
from engine.drawings.column import column_builders
from engine.drawings.foundation import foundation_builders
from engine.drawings.scene import Drawing, DrawingBuilder, DrawingHead
from engine.drawings.slab import slab_builders
from engine.model.project import ElementResult, Project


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
        self._drawings: dict[str, Drawing] = {}
        self._lock = threading.Lock()

    def drawing(self, drawing_id: str) -> Drawing:
        """The drawing, laid out the first time it is asked for."""
        with self._lock:
            if drawing_id not in self._drawings:
                builder = self._builders.get(drawing_id)
                if builder is None:
                    raise UnknownDrawingError(drawing_id)
                self._drawings[drawing_id] = builder.drawing()
            return self._drawings[drawing_id]


@dataclass(frozen=True)
class _Key:
    path: str
    model_revision: int
    results: tuple[ElementResult, ...]  # held, and compared by identity

    def same(self, other: "_Key") -> bool:
        return (
            self.path == other.path
            and self.model_revision == other.model_revision
            and self.results is other.results
        )


class CatalogCache:
    """One catalog, rebuilt when the project's model or stored results change."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key: _Key | None = None
        self._catalog: DrawingCatalog | None = None

    def catalog(self, path: str, model_revision: int, project: Project) -> DrawingCatalog:
        key = _Key(path, model_revision, project.results)
        with self._lock:
            if self._catalog is None or self._key is None or not self._key.same(key):
                self._catalog, self._key = DrawingCatalog(project), key
            return self._catalog

    def clear(self) -> None:
        with self._lock:
            self._key, self._catalog = None, None
