"""What the Structural Notes cover (spec 24 step 24a): each element printed, typical of another,
or excluded with the reason, and the stored designs and traces the book prints from."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast

from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.calc_trace.types import DesignResult
from engine.detailing.bbs import natural
from engine.io.traces import StoredTrace, decode_trace
from engine.model.elements import Beam, Column, Element, Foundation, Slab
from engine.model.project import Project
from engine.reports.element_sheet import element_parts
from engine.reports.notes.sections import KIND_NAMES, storey_text
from engine.reports.notes.summary import SummaryRow

# Element modules in book order: (module key, its number in spec 24 §2.1, title, element type)
ELEMENT_MODULES: tuple[tuple[str, int, str, type[Element]], ...] = (
    ("slabs", 3, "Slabs", Slab),
    ("beams", 4, "Beams", Beam),
    ("columns", 5, "Columns", Column),
    ("foundations", 7, "Foundations", Foundation),
)

Stored = tuple[DesignResult, dict[str, Any]]


@dataclass(frozen=True)
class Entry:
    """An element in the book's coverage: printed, typical of another, or excluded with the
    reason ("out of date" / "not designed")."""

    element_id: str
    typical_of: str | None = None
    excluded: str | None = None

    @property
    def printed(self) -> bool:
        return self.typical_of is None and self.excluded is None

    @property
    def role(self) -> str:
        if self.excluded is not None:
            return f"excluded – {self.excluded}"
        return "" if self.typical_of is None else f"typical of {self.typical_of}"


def stored(project: Project, traces: Mapping[str, StoredTrace], element_id: str) -> Stored:
    """An element's stored design result (from its trace) and its stored design data."""
    result = next(r for r in project.results if r.element_id == element_id)
    documents = decode_trace(traces[element_id])
    steps = tuple(CalcStepModel.model_validate(s).to_domain() for s in documents)
    return DesignResult.from_steps(steps), cast(dict[str, Any], result.data["design"])


def book_order(project: Project) -> dict[str, tuple[int, int, tuple[str, int, str]]]:
    """Kind (module order), then lowest storey first, then natural id."""
    level = {s.id: i for i, s in enumerate(project.storeys)}
    kinds = [kind for *_, kind in ELEMENT_MODULES]
    order = {}
    for e in project.elements:
        storey = e.storey_from if isinstance(e, Column) else getattr(e, "storey_id", "")
        kind = kinds.index(type(e)) if type(e) in kinds else len(kinds)
        order[e.id] = (kind, level.get(storey, len(level)), natural(e.id))
    return order


def summary_rows(
    project: Project, entries: Sequence[Entry], designs: Mapping[str, Stored]
) -> tuple[list[SummaryRow], list[str]]:
    """One row per entry in book order, and the stored design warnings (each once)."""
    elements = {e.id: e for e in project.elements}
    order = book_order(project)
    rows, warnings = [], []
    for entry in sorted(entries, key=lambda x: order[x.element_id]):
        element = elements[entry.element_id]
        model, bars = None, ""
        if entry.element_id in designs:
            result, design = designs[entry.element_id]
            model = DesignResultModel.from_domain(result)
            sections = element_parts(project, entry.element_id, result, design).sections
            bars = "; ".join(dict.fromkeys(s.reinforcement for s in sections if s.reinforcement))
            warnings += [f"{entry.element_id}: {w}" for w in design.get("warnings", [])]
        kind = KIND_NAMES[type(element)]
        storey = storey_text(project, element)
        rows.append(SummaryRow(entry.element_id, kind, storey, bars, model, entry.role))
    return rows, list(dict.fromkeys(warnings))
