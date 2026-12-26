"""The Structural Notes job's child process (spec 24 step 24a-2): it groups the coverage by the
drawing catalog (typical coverage) and builds the book, reporting each element as the pages
are laid out. Imports no session, file store or API module, as the analysis child.

Messages (tuples): ("progress", done, total, text), ("pdf", bytes), ("failed", message).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from multiprocessing.connection import Connection

from engine.drawings.catalog import DrawingCatalog
from engine.io.traces import StoredTrace
from engine.model.project import Project
from engine.reports.notes import Module, NotesHeader, build_notes
from engine.reports.notes.coverage import Coverage, coverage_entries
from engine.reports.sheet_content import Detail

LAYOUT_PASSES = 2  # the contents page needs a second pass (page numbers)


@dataclass(frozen=True)
class NotesOrder:
    """What the book is to hold, as the request gave it and the session checked it."""

    coverage: Coverage
    element_ids: tuple[str, ...]
    excluded: Mapping[str, str]  # element → "out of date" / "not designed"
    modules: tuple[Module, ...]
    detail: Detail
    header: NotesHeader
    explanations: bool = False


def groups(project: Project) -> Sequence[tuple[str, Sequence[str]]]:
    return [(h.kind, h.members) for h in DrawingCatalog(project).heads]


def child_main(
    project_json: str, traces: Mapping[str, StoredTrace], order: NotesOrder, out: Connection
) -> None:
    try:
        project = Project.model_validate_json(project_json)
        out.send(("progress", 0, 1, "Grouping typical elements"))
        found = groups(project) if order.coverage == "typical" else ()
        entries = coverage_entries(
            project, order.coverage, order.element_ids, order.excluded, found
        )
        total = LAYOUT_PASSES * max(1, sum(e.printed for e in entries))

        def progress(done: int, heading: str) -> None:
            out.send(("progress", min(done, total), total, f"Laying out pages: {heading}"))

        selected = order.element_ids if order.coverage == "selected" else None
        pdf = build_notes(
            project,
            order.header,
            order.modules,
            entries,
            traces,
            order.detail,
            progress,
            selected,
            order.explanations,
        )
        out.send(("pdf", pdf))
    except MemoryError:
        out.send(("failed", "the book ran out of memory"))
    except Exception as error:  # reported, never a hang
        out.send(("failed", f"the book stopped ({type(error).__name__}: {error})"))
    finally:
        out.close()
