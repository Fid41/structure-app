"""One element's section in the Structural Notes (spec 24 step 24a): a. description, b. materials,
c. loads, e. the design checks (the calc sheet body, as the single-element calc sheet prints
it). Every value is the engine's stored text; nothing is calculated here."""

import re
from collections.abc import Sequence
from typing import Any

from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Paragraph, Spacer, Table

from engine.calc_trace.display import value_text
from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.calc_trace.types import DesignResult
from engine.model.commands import grid_lines_through
from engine.model.elements import Beam, Column, Element, Foundation, Slab, Wall
from engine.model.loads import AppliedLoad, AreaLoad, LineLoad
from engine.model.project import Project
from engine.reports.element_sheet import element_parts
from engine.reports.fonts import SANS, SANS_BOLD
from engine.reports.grouping import LOCATION_NAMES
from engine.reports.notes.toc import heading
from engine.reports.sheet_body import body, key_values
from engine.reports.sheet_content import Detail
from engine.reports.styles import CONTENT_WIDTH, RULE, para, table_style
from engine.units import n_per_mm2_to_kn_per_m2, n_per_mm_to_kn_per_m, n_to_kn

LOAD_TYPE_NAMES = {
    "dead": "Dead",
    "superimposed_dead": "Superimposed dead",
    "imposed": "Imposed",
    "roof_imposed": "Roof imposed",
    "wind": "Wind",
}
KIND_NAMES = {Slab: "Slab", Beam: "Beam", Column: "Column", Foundation: "Foundation"}
_MATERIAL_KEYS = ("Concrete", "Steel", "Cover")
# The load steps each kind's (c) lists: the characteristic loads and where they come from.
_LOAD_STEPS = {
    Beam: re.compile(r"\.loads\.span\d+\."),
    Slab: re.compile(r"\.loads\."),
    Column: re.compile(r"\.takedown\.[^.]+\.(gk|qk|qk_reduced)$|\.actions\.[^.]+\.N(max|min)$"),
    Foundation: re.compile(r"\.sizing\.sls\d+\.P$"),
}


def grid_text(project: Project, node_id: str) -> str:
    """Where a node is on the grid: "A/1", "on line A", or its plan position. The grid lines
    passing through it now (the engine's own lookup), so a grid added later still counts."""
    node = next(n for n in project.nodes if n.id == node_id)
    axes = {(g.id, ln.label): ln.axis for g in project.grids for ln in g.lines}
    through = grid_lines_through(project.grids, node.x_mm, node.y_mm)
    refs = sorted(through, key=lambda r: axes.get((r.grid_id, r.label), "z"))
    labels = [r.label for r in refs]
    if len(labels) >= 2:
        return "/".join(labels[:2])
    if labels:
        return f"on line {labels[0]}"
    return _position(project, node_id)


def _position(project: Project, node_id: str) -> str:
    node = next(n for n in project.nodes if n.id == node_id)
    return f"({node.x_mm / 1000:.3f}, {node.y_mm / 1000:.3f}) m"


def beam_end_text(project: Project, beam: Beam, node_id: str) -> str:
    """A beam end: its grid intersection, else the column or wall holding it on the beam's
    storey, else its plan position."""
    where = grid_text(project, node_id)
    if "/" in where:
        return where
    level = {s.id: i for i, s in enumerate(project.storeys)}
    here = level[beam.storey_id]
    for e in project.elements:
        if isinstance(e, Column | Wall) and level[e.storey_from] <= here <= level[e.storey_to]:
            nodes = (e.node,) if isinstance(e, Column) else e.polyline
            if node_id in nodes:
                return e.id
    return _position(project, node_id)


def _storey_names(project: Project) -> dict[str, str]:
    return {s.id: s.name for s in project.storeys}


def storey_text(project: Project, element: Element) -> str:
    names = _storey_names(project)
    if isinstance(element, Column):
        lo, hi = names[element.storey_from], names[element.storey_to]
        return lo if lo == hi else f"{lo} to {hi}"
    if isinstance(element, Slab | Beam):
        return names[element.storey_id]
    return "Foundations"


def _description(
    project: Project, element: Element, summary: Sequence[tuple[str, str]]
) -> list[tuple[str, str]]:
    rows = [("Storey", storey_text(project, element))]
    if isinstance(element, Beam):
        rows += [
            (
                "Between",
                " – ".join(
                    beam_end_text(project, element, n)
                    for n in (element.start_node, element.end_node)
                ),
            ),
            ("Section b × h", f"{element.b_mm:g} × {element.h_mm:g} mm"),
        ]
    elif isinstance(element, Column):
        rows.append(("Grid position", grid_text(project, element.node)))
    elif isinstance(element, Slab):
        rows.append(("Bounded by", ", ".join(element.boundary)))
    return rows + [r for r in summary if r[0] not in _MATERIAL_KEYS]


def _materials(project: Project, element: Element) -> list[tuple[str, str]]:
    s = project.settings
    if s.code == "BS8110":
        b = s.bs8110
        rows = [
            ("Concrete", f"fcu {b.fcu_MPa:g} N/mm²"),
            ("Steel", f"fy {b.fy_MPa:g} N/mm², fyv {b.fyv_MPa:g} N/mm²"),
        ]
    else:
        e = s.ec2
        rows = [
            ("Concrete", f"fck {e.fck_MPa:g} N/mm²"),
            ("Steel", f"fyk {e.fyk_MPa:g} N/mm², fywk {e.fywk_MPa:g} N/mm²"),
        ]
    cover = {
        Slab: s.covers.slab_mm,
        Beam: s.covers.beam_mm,
        Column: s.covers.column_mm,
        Foundation: s.covers.foundation_mm,
    }
    return [*rows, ("Cover", f"{cover[type(element)]:g} mm")]


def load_text(applied: AppliedLoad, load_type: str) -> str:
    """An applied load by its type and value, e.g. "superimposed dead 1.50 kN/m²"."""
    if isinstance(applied, AreaLoad):
        value, unit = n_per_mm2_to_kn_per_m2(applied.value_N_per_mm2), "kN/m²"
    elif isinstance(applied, LineLoad):
        value, unit = n_per_mm_to_kn_per_m(applied.value_N_per_mm), "kN/m"
    else:
        value, unit = n_to_kn(applied.value_N), "kN"
    return f"{LOAD_TYPE_NAMES[load_type].lower()} {value_text(value, unit)} {unit}"


def _load_title(project: Project, step: CalcStepModel) -> str:
    """The step title with a load id replaced by the load's type and value: "S1 L1 (Gk)" →
    "S1 superimposed dead 1.50 kN/m² (Gk)" (a load id reads like a storey name)."""
    load_id = step.id.rsplit(".", 1)[-1]
    load = next((x for x in project.loads.applied if x.id == load_id), None)
    if load is None:
        return step.title
    load_type = next(c.load_type for c in project.loads.cases if c.id == load.case_id)
    return re.sub(rf"\b{re.escape(load_id)}\b", load_text(load, load_type), step.title, count=1)


def _loads(project: Project, element: Element, steps: Sequence[CalcStepModel]) -> Table | Paragraph:
    pattern = _LOAD_STEPS[type(element)]
    chosen = [s for s in steps if pattern.search(s.id)]
    if not chosen:
        return para("No load steps stored.", SANS, 8.5)
    rows = [
        [
            para(_load_title(project, s), SANS, 8.5),
            para(f"{s.value_text} {s.unit_text}".strip(), SANS, 8.5),
        ]
        for s in chosen
    ]
    table = Table(rows, colWidths=[CONTENT_WIDTH - 40 * mm, 40 * mm], hAlign="LEFT")
    table.setStyle(
        table_style(
            [("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP")]
        )
    )
    return table


def element_section(
    project: Project,
    element: Element,
    result: DesignResult,
    design: dict[str, Any],
    detail: Detail,
    typical: Sequence[str],
) -> list[Flowable]:
    model = DesignResultModel.from_domain(result)
    parts = element_parts(project, element.id, result, design)
    kind = KIND_NAMES[type(element)]
    description = _description(project, element, parts.element_summary)
    if typical:
        description.append(("Typical of", ", ".join(typical)))
    gap = Spacer(0, 3 * mm)
    story: list[Flowable] = [
        heading(
            f"{element.id} – {kind}, {storey_text(project, element)}", 1, f"element-{element.id}"
        ),
        gap,
        para("a. Description", SANS_BOLD, 10),
        key_values(description),
        gap,
        para("b. Materials", SANS_BOLD, 10),
        key_values(_materials(project, element)),
        gap,
        para("c. Loads (characteristic, ULS combinations as Module 1)", SANS_BOLD, 10),
        _loads(project, element, model.steps),
        gap,
        para("e. Design checks", SANS_BOLD, 10),
    ]
    token = LOCATION_NAMES.set(dict(parts.location_names))
    try:
        story += body(
            [],
            model,
            detail,
            parts.sections,
            (),
            (),
            parts.diagrams,
            parts.required_heading,
            parts.action_heading,
        )
    finally:
        LOCATION_NAMES.reset(token)
    return story
