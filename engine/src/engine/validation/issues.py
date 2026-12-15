"""Model validation issues (spec 12 step 1).

An `Issue` names its rule, its severity (an error blocks analysis, a warning does not), the
things it is about as selection keys ("element:B4", "soil:SP1"), the storey to show, a
message and a suggested fix written by the engine, the code clause where one applies (the
modelling rules have none) and the box to zoom to (world mm, from the plan outlines). The
`Context` holds what several rules need, worked out once per validation run.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from pydantic import JsonValue

from engine.calc_trace.display import format_fixed
from engine.model.cantilever_slabs import outline
from engine.model.element_geometry import element_plans, wall_plans
from engine.model.elements import Beam, Column, Element, Slab, Wall
from engine.model.foundation_geometry import foundation_plans
from engine.model.geometry import Node
from engine.model.grid_geometry import Point
from engine.model.panels import Panel, detect_panels
from engine.model.project import Project

Severity = Literal["error", "warning"]
LENGTH_DECIMALS_m = 3


@dataclass(frozen=True)
class IssueAction:
    """A fix the model check can apply as one undoable command (spec 22 step 2d): its button
    label, the command body (as `POST /commands` takes it), and why it cannot be applied now
    (None when it can)."""

    label: str
    command: dict[str, JsonValue]
    disabled_reason: str | None = None


@dataclass(frozen=True)
class Extent:
    min_x_mm: float
    min_y_mm: float
    max_x_mm: float
    max_y_mm: float


@dataclass(frozen=True)
class Issue:
    rule_id: str
    severity: Severity
    select_keys: tuple[str, ...]
    storey_id: str | None
    message: str
    fix: str
    clause: str | None = None
    extent: Extent | None = None
    action: IssueAction | None = None


@dataclass(frozen=True)
class ValidationReport:
    issues: tuple[Issue, ...]  # errors first, then warnings; each in rule order

    @property
    def error_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "warning")

    @property
    def can_analyse(self) -> bool:
        return self.error_count == 0

    @property
    def summary_text(self) -> str:
        e, w = self.error_count, self.warning_count
        return f"{e} error{'' if e == 1 else 's'}, {w} warning{'' if w == 1 else 's'}"


def metres_text(length_mm: float) -> str:
    """A length in messages: metres, 3 decimals ("10.001 m")."""
    return f"{format_fixed(length_mm / 1000, LENGTH_DECIMALS_m)} m"


@dataclass
class Context:
    """The project and what several rules need, worked out once per run."""

    project: Project
    nodes: dict[str, Node] = field(init=False)
    order: dict[str, int] = field(init=False)
    elements: dict[str, Element] = field(init=False)
    _panels: dict[str, tuple[Panel, ...]] = field(init=False, default_factory=dict)
    _boxes: dict[str, Extent] | None = field(init=False, default=None)
    _kinds: dict[type, list[Element]] = field(init=False, default_factory=dict)
    _on: dict[tuple[str, str], list[Element]] = field(init=False, default_factory=dict)

    def __post_init__(self) -> None:
        self.nodes = {n.id: n for n in self.project.nodes}
        self.order = {s.id: i for i, s in enumerate(self.project.storeys)}
        self.elements = {e.id: e for e in self.project.elements}

    def of(self, kind: type[Element]) -> list[Element]:
        if kind not in self._kinds:
            self._kinds[kind] = [e for e in self.project.elements if isinstance(e, kind)]
        return self._kinds[kind]

    def columns_on(self, storey_id: str) -> list[Column]:
        """Columns spanning the storey."""
        return [e for e in self._spanning(Column, storey_id) if isinstance(e, Column)]

    def walls_on(self, storey_id: str) -> list[Wall]:
        """Walls spanning the storey."""
        return [e for e in self._spanning(Wall, storey_id) if isinstance(e, Wall)]

    def beams_on(self, storey_id: str) -> list[Beam]:
        key = ("beam", storey_id)
        if key not in self._on:
            self._on[key] = [
                e for e in self.of(Beam) if isinstance(e, Beam) and e.storey_id == storey_id
            ]
        return [e for e in self._on[key] if isinstance(e, Beam)]

    def _spanning(self, kind: type[Column] | type[Wall], storey_id: str) -> list[Element]:
        key = (kind.__name__, storey_id)
        if key not in self._on:
            self._on[key] = [
                e
                for e in self.of(kind)
                if isinstance(e, Column | Wall) and self.spans(e, storey_id)
            ]
        return self._on[key]

    def panels(self, storey_id: str) -> tuple[Panel, ...]:
        if storey_id not in self._panels:
            self._panels[storey_id] = detect_panels(self.project, storey_id)
        return self._panels[storey_id]

    def spans(self, element: Column | Wall, storey_id: str) -> bool:
        low, high = sorted((self.order[element.storey_from], self.order[element.storey_to]))
        return low <= self.order[storey_id] <= high

    def lowest(self, element: Column | Wall) -> int:
        return min(self.order[element.storey_from], self.order[element.storey_to])

    def lowest_storey_id(self) -> str | None:
        return self.project.storeys[0].id if self.project.storeys else None

    def extent(self, ids: Iterable[str]) -> Extent | None:
        """The box around the plan outlines of these elements (soils: none)."""
        boxes = self._element_boxes()
        found = [boxes[i] for i in ids if i in boxes]
        if not found:
            return None
        return Extent(
            min(b.min_x_mm for b in found),
            min(b.min_y_mm for b in found),
            max(b.max_x_mm for b in found),
            max(b.max_y_mm for b in found),
        )

    def _element_boxes(self) -> dict[str, Extent]:
        if self._boxes is not None:
            return self._boxes
        columns, beams = element_plans(self.project)
        rings: dict[str, list[Point]] = {}
        for c in columns:
            rings[c.column.id] = list(c.outline)
        for b in beams:
            rings[b.beam.id] = list(b.outline)
        for w in wall_plans(self.project):
            rings[w.wall.id] = [p for ring in w.outlines for p in ring]
        for f in foundation_plans(self.project):
            rings[f.foundation.id] = [p for ring in f.outlines for p in ring]
        for s in self.of(Slab):
            assert isinstance(s, Slab)
            support = self.elements.get(s.boundary[0])
            if s.cantilever is not None and isinstance(support, Beam):
                rings[s.id] = list(outline(self.project, support, s.cantilever))
            else:
                rings[s.id] = [p for m in s.boundary for p in rings.get(m, [])]
        self._boxes = {
            key: Extent(
                min(p.x_mm for p in ring),
                min(p.y_mm for p in ring),
                max(p.x_mm for p in ring),
                max(p.y_mm for p in ring),
            )
            for key, ring in rings.items()
            if ring
        }
        return self._boxes


def element_keys(*ids: str) -> tuple[str, ...]:
    return tuple(f"element:{i}" for i in ids)
