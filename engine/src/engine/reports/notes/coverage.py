"""What the Structural Notes cover (spec 24 step 24a): each element printed, typical of another,
or excluded with the reason, and the stored designs and traces the book prints from."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast

from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.calc_trace.types import DesignResult
from engine.detailing.bbs import natural
from engine.io.traces import StoredTrace, decode_trace
from engine.model.elements import Beam, Column, Element, Foundation, Slab, Wall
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


Coverage = Literal["typical", "all", "selected"]
_KINDS = (Slab, Beam, Column, Foundation)


def in_coverage(project: Project, coverage: Coverage, element_ids: Sequence[str]) -> list[str]:
    """The elements a book covers (walls wait for spec 21), in model order."""
    chosen = set(element_ids)
    return [
        e.id
        for e in project.elements
        if isinstance(e, _KINDS) and (coverage != "selected" or e.id in chosen)
    ]


def _slab_key(project: Project, slab: Slab) -> tuple[frozenset[str], str | None]:
    """Where a slab is on plan, the same on every storey: its boundary's nodes (and side)."""
    members = {e.id: e for e in project.elements}
    nodes: set[str] = set()
    for m in (members[b] for b in slab.boundary):
        if isinstance(m, Beam):
            nodes |= {m.start_node, m.end_node}
        elif isinstance(m, Wall):
            nodes |= set(m.polyline)
    return frozenset(nodes), None if slab.cantilever is None else slab.cantilever.side


def _typical(rows: Sequence[Sequence[str]], excluded: Mapping[str, str]) -> dict[str, str]:
    """element → the element it is typical of: rows of the same group line up position by
    position; the first row with nothing excluded is printed."""
    printed = next((r for r in rows if not any(x in excluded for x in r)), None)
    if printed is None:
        return {}
    return {
        x: printed[i]
        for r in rows
        if r is not printed and len(r) == len(printed)
        for i, x in enumerate(r)
        if x not in excluded
    }


def coverage_entries(
    project: Project,
    coverage: Coverage,
    element_ids: Sequence[str],
    excluded: Mapping[str, str],
    groups: Sequence[tuple[str, Sequence[str]]] = (),
) -> list[Entry]:
    """The book's entries. `excluded`: element → "out of date" / "not designed". `groups`:
    the drawing groups (kind, members) for typical coverage: beam members are lines
    ("B1+B2"), slab members the slabs of floors with identical plans."""
    covered = in_coverage(project, coverage, element_ids)
    typical_of: dict[str, str] = {}
    if coverage == "typical":
        slabs = {e.id: e for e in project.elements if isinstance(e, Slab)}
        level = {s.id: i for i, s in enumerate(project.storeys)}
        for kind, members in groups:
            if kind == "beam":
                typical_of |= _typical([m.split("+") for m in members], excluded)
            elif kind == "slab":
                by_place: dict[object, list[str]] = {}
                ordered = sorted(members, key=lambda s: level[slabs[s].storey_id])
                for s in ordered:
                    by_place.setdefault(_slab_key(project, slabs[s]), []).append(s)
                for same in by_place.values():
                    typical_of |= _typical([[s] for s in same], excluded)
            else:
                typical_of |= _typical([[m] for m in members], excluded)
    return [Entry(x, typical_of.get(x), excluded.get(x)) for x in covered]
