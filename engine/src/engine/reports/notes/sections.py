"""One element's section in the Structural Notes (spec 24 steps 24a, 24b-1): a. description,
b. materials, c. loads, d. analysis, e. the design checks (the calc sheet body, as the single
element calc sheet prints it). Every value is stored engine text; nothing is calculated here."""

import re
from collections.abc import Mapping, Sequence
from typing import Any

from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Paragraph, Spacer, Table

from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.calc_trace.types import DesignResult
from engine.model.commands import grid_lines_through
from engine.model.elements import Beam, Column, Element, Foundation, Slab, Wall
from engine.model.project import Project
from engine.reports.element_sheet import element_parts
from engine.reports.fonts import SANS, SANS_BOLD
from engine.reports.grouping import LOCATION_NAMES
from engine.reports.notes.analysis import analysis_part
from engine.reports.notes.explain import explain_steps
from engine.reports.notes.load_path import column_loads
from engine.reports.notes.toc import heading
from engine.reports.sheet_body import body, key_values
from engine.reports.sheet_content import Detail
from engine.reports.styles import CONTENT_WIDTH, RULE, para, table_style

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


def _loads(project: Project, element: Element, steps: Sequence[CalcStepModel]) -> Table | Paragraph:
    if isinstance(element, Column):  # one row per storey (founder, spec 24 step 24b)
        return column_loads(project, steps)
    pattern = _LOAD_STEPS[type(element)]
    chosen = [s for s in steps if pattern.search(s.id)]
    if not chosen:
        return para("No load steps stored.", SANS, 8.5)
    rows = [
        [
            para(s.title, SANS, 8.5),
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
    key: Sequence[Flowable] = (),
    after: Sequence[Flowable] = (),
    explanations: bool = False,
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
        *key,
        gap,
        para("b. Materials", SANS_BOLD, 10),
        key_values(_materials(project, element)),
        gap,
        para("c. Loads (characteristic, ULS combinations as Module 1)", SANS_BOLD, 10),
        _loads(project, element, model.steps),
        gap,
        para("d. Analysis", SANS_BOLD, 10),
        *analysis_part(project, element, model.steps, parts.diagrams),
        gap,
        para("e. Design checks", SANS_BOLD, 10),
    ]

    def explain(printed: Sequence[CalcStepModel]) -> Mapping[str, str]:
        return explain_steps(model.steps, project.settings.code, printed)

    token = LOCATION_NAMES.set(dict(parts.location_names))
    try:
        story += body(
            [],
            model,
            detail,
            parts.sections,
            (),
            (),
            None,  # the diagrams print in part d
            parts.required_heading,
            parts.action_heading,
            explain if explanations else None,
        )
    finally:
        LOCATION_NAMES.reset(token)
    return [*story, *after]  # parts f and g
