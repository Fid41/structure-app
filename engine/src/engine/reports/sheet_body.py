"""Body of the calc sheet: design basis, analysis summary with BMD/SFD, check working, section
table and summary (spec 06 steps 1, 2a and 2b). What is printed depends on the detail level
(`sheet_content.select_content`); every string is the engine's display text.

Step rows are compact: the Calculation column holds title, formula and substituted values;
the Output column holds "= value unit", the check as printed ("0.070 ≤ 0.156") and
"✓ OK" / "✗ FAILS".
"""

import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Spacer, Table
from reportlab.platypus.flowables import Flowable

from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.reports.beam_sheet import SectionRow, with_unit
from engine.reports.diagrams import BeamDiagrams, Envelope, envelope_drawing
from engine.reports.fonts import MONO, SANS, SANS_BOLD
from engine.reports.grouping import group_label, step_location
from engine.reports.sheet_content import Detail, SheetContent, is_failing, select_content
from engine.reports.styles import (
    CONTENT_WIDTH,
    FAIL_RED,
    FILL_GROUP,
    FILL_HEAD,
    MUTED,
    RULE,
    para,
    status_label,
    table_style,
)

OUTPUT_WIDTH = 31 * mm
REFERENCE_WIDTH = 31 * mm
STEP_COLUMNS = (REFERENCE_WIDTH, CONTENT_WIDTH - REFERENCE_WIDTH - OUTPUT_WIDTH, OUTPUT_WIDTH)
SECTION_COLUMNS = (46 * mm, 24 * mm, 27 * mm, 35 * mm, 14 * mm, CONTENT_WIDTH - 146 * mm)
# The required-steel heading names the code's link symbol (BS 8110 Asv/sv, EC2 Asw/s).
DEFAULT_REQUIRED_HEADING = "As,req / Asv/sv"


DEFAULT_ACTION_HEADING = "Design M / V"


def section_headings(required: str, action: str = DEFAULT_ACTION_HEADING) -> tuple[str, ...]:
    return ("Location", action, required, "Bars / links", "Util.", "")


CELL_PADDING = 1.5  # pt, top and bottom of each table cell
TITLE_SIZE = 8  # pt, step title
MONO_SIZE = 7.5  # pt, formula, substituted values and results
CLAUSE_SIZE = 7  # pt, reference column
# Design-load steps of the analysis, printed as one arrangement × span matrix.
LOAD_STEP = re.compile(r"\.analysis\.arrangement(\d+)\.span(\d+)\.load$")
GAP = 3 * mm
EXPLAIN_SIZE = 8  # pt, a plain-language paragraph under its step (Structural Notes)
# The printed steps → step id: its paragraph
Explain = Callable[[Sequence[CalcStepModel]], Mapping[str, str]]


class _Rows:
    """Table rows plus their style commands, built row by row."""

    def __init__(self, headings: Sequence[str], notes: Mapping[str, str]) -> None:
        self.notes = notes
        self.rows: list[list[Any]] = [[para(t, SANS_BOLD, 8) for t in headings]]
        self.cmds: list[tuple[Any, ...]] = [
            ("GRID", (0, 0), (-1, -1), 0.25, RULE),
            ("BACKGROUND", (0, 0), (-1, 0), FILL_HEAD),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), CELL_PADDING),
            ("BOTTOMPADDING", (0, 0), (-1, -1), CELL_PADDING),
        ]

    def heading(self, text: str, size: float, fill: bool = False) -> None:
        """A title row, on the same page as the row after it (never alone at a page's foot)."""
        n = len(self.rows)
        self.cmds.append(("SPAN", (0, n), (-1, n)))
        self.cmds.append(("NOSPLIT", (0, n), (-1, n + 1)))
        if fill:
            self.cmds.append(("BACKGROUND", (0, n), (-1, n), FILL_GROUP))
        self.rows.append([para(text, SANS_BOLD, size)] + [""] * (len(self.rows[0]) - 1))

    def add(self, cells: list[Any], failing: bool = False) -> None:
        if failing:
            n = len(self.rows)
            self.cmds.append(("LINEBEFORE", (0, n), (0, n), 2, FAIL_RED))
        self.rows.append(cells)

    def explain(self, step: CalcStepModel) -> None:
        """The step's paragraph over the full width, on the same page as its row."""
        text = self.notes.get(step.id)
        if text is None:
            return
        n = len(self.rows)
        self.cmds += [
            ("SPAN", (0, n), (-1, n)),
            ("NOSPLIT", (0, n - 1), (-1, n)),
            ("BACKGROUND", (0, n), (-1, n), FILL_GROUP),
        ]
        self.rows.append([para(text, SANS, EXPLAIN_SIZE)] + [""] * (len(self.rows[0]) - 1))

    def steps(self, steps: Sequence[CalcStepModel], locations: bool) -> None:
        current: str | None = None
        for step in steps:
            here = step_location(step)
            if locations and here is not None and here != current:
                self.heading(here, 8)
            current = here
            self.add(_step_row(step), failing=is_failing(step))
            self.explain(step)

    def table(self, widths: Sequence[float]) -> Table:
        return Table(self.rows, colWidths=widths, repeatRows=1, style=table_style(self.cmds))


def body(
    title: Sequence[Flowable],
    model: DesignResultModel,
    detail: Detail,
    sections: Sequence[SectionRow],
    element_summary: Sequence[tuple[str, str]],
    reinforcement_summary: Sequence[tuple[str, str]],
    diagrams: BeamDiagrams | None = None,
    required_heading: str = DEFAULT_REQUIRED_HEADING,
    action_heading: str = DEFAULT_ACTION_HEADING,
    explain: Explain | None = None,
) -> list[Flowable]:
    content = select_content(model.steps, detail)
    notes = {} if explain is None else explain(_printed(content))
    story: list[Flowable] = [*title, Spacer(0, GAP)]
    if element_summary or content.basis:
        story.append(para("Design basis", SANS_BOLD, 10))
        if element_summary:
            story.append(key_values(element_summary))
        if content.basis:
            story += [Spacer(0, 2 * mm), _basis_table(content.basis, notes)]
        story.append(Spacer(0, GAP))
    if content.results or diagrams is not None:
        story.append(para("Analysis summary", SANS_BOLD, 10))
        if diagrams is not None:
            story += diagram_flowables(diagrams)
        story += [*_results(content.results, notes), Spacer(0, GAP)]
    heading = "Design checks" if detail == "standard" else "Calculations"
    story += [para(heading, SANS_BOLD, 10), _checks_table(content, notes), Spacer(0, GAP)]
    if sections:
        story += [
            para("Sections", SANS_BOLD, 10),
            _section_table(sections, required_heading, action_heading),
            Spacer(0, GAP),
        ]
    story.append(para("Summary", SANS_BOLD, 10))
    if reinforcement_summary:
        story.append(key_values(reinforcement_summary))
    return [*story, Spacer(0, 2 * mm), *_overall(model)]


def _printed(content: SheetContent) -> list[CalcStepModel]:
    blocks = [s for b in content.blocks for s in (*b.steps, *b.failures)]
    return [*content.basis, *content.results, *blocks]


def diagram_flowables(diagrams: BeamDiagrams) -> list[Flowable]:
    """BMD (sagging drawn below the line) and SFD (positive above), full width, each kept
    with its title."""
    out: list[Flowable] = []
    parts: tuple[tuple[str, Envelope, bool], ...] = (
        ("Bending moment envelope (kN·m)", diagrams.moment, True),
        ("Shear force envelope (kN)", diagrams.shear, False),
    )
    for title, envelope, positive_down in parts:
        drawing = envelope_drawing(envelope, CONTENT_WIDTH, positive_down)
        out.append(KeepTogether([para(title, SANS_BOLD, 8), drawing]))
    return [*out, Spacer(0, 2 * mm)]


def _step_row(step: CalcStepModel) -> list[Any]:
    check = step.check
    colour = FAIL_RED if is_failing(step) else colors.black
    calc: list[Any] = [para(step.title, SANS_BOLD, TITLE_SIZE, colour)]
    calc += [para(t, MONO, MONO_SIZE) for t in (step.formula, step.substituted) if t]
    output: list[Any] = [para(f"= {with_unit(step)}", MONO, MONO_SIZE)]
    if check is not None and check.status != "info":
        output.append(para(check.relation_text, MONO, MONO_SIZE, colour))
        output.append(para(status_label(check.status), SANS_BOLD, TITLE_SIZE, colour))
    return [para(step.clause, SANS, CLAUSE_SIZE, MUTED), calc, output]


def _basis_table(steps: Sequence[CalcStepModel], notes: Mapping[str, str]) -> Table:
    rows = _Rows(("Reference", "Basis", "Output"), notes)
    rows.steps(steps, locations=False)
    return rows.table(STEP_COLUMNS)


def _results(steps: Sequence[CalcStepModel], notes: Mapping[str, str]) -> list[Flowable]:
    """Design loads as an arrangement × span matrix, then the other analysis results."""
    loads = [s for s in steps if LOAD_STEP.search(s.id)]
    others = [s for s in steps if s not in loads]
    out: list[Flowable] = [_load_matrix(loads, notes), Spacer(0, 2 * mm)] if loads else []
    return [*out, _results_table(others, notes)] if others else out


def _load_matrix(steps: Sequence[CalcStepModel], notes: Mapping[str, str]) -> Table:
    """One row per load arrangement, one column per span; each cell the step's substituted
    values and "= value unit". The arrangement name is the step title after its colon
    ("Design load on span 1: all spans loaded")."""
    cells: dict[int, dict[int, CalcStepModel]] = {}
    for step in steps:
        match = LOAD_STEP.search(step.id)
        assert match is not None
        cells.setdefault(int(match[1]), {})[int(match[2])] = step
    spans = sorted({span for row in cells.values() for span in row})
    name_width = 45 * mm
    span_width = (CONTENT_WIDTH - name_width) / len(spans)
    headings = ["Design load (" + steps[0].clause + ")", *(f"Span {n}" for n in spans)]
    rows = _Rows(headings, notes)
    for arrangement in sorted(cells):
        row = cells[arrangement]
        first = next(iter(row.values()))
        name = first.title.partition(": ")[2] or f"Arrangement {arrangement}"
        rows.add(
            [para(name, SANS, TITLE_SIZE)] + [_load_cell(row[n]) if n in row else "" for n in spans]
        )
    for step in steps:
        rows.explain(step)
    return rows.table([name_width, *(span_width for _ in spans)])


def _load_cell(step: CalcStepModel) -> list[Any]:
    lines = [step.substituted] if step.substituted else []
    return [para(t, MONO, MONO_SIZE) for t in [*lines, f"= {with_unit(step)}"]]


def _results_table(steps: Sequence[CalcStepModel], notes: Mapping[str, str]) -> Table:
    """Analysis results, one compact row each: title and substituted values (where the
    governing arrangement is named), then "= value unit". When every row cites the same
    clause it is printed once, in the column heading, and the Reference column is dropped."""
    clauses = {step.clause for step in steps}
    shared = len(clauses) == 1
    headings = (
        (f"Result ({steps[0].clause})", "Output") if shared else ("Reference", "Result", "Output")
    )
    rows = _Rows(headings, notes)
    for step in steps:
        calc: list[Any] = [para(step.title, SANS_BOLD, TITLE_SIZE)]
        if step.substituted:
            calc.append(para(step.substituted, MONO, MONO_SIZE))
        output = para(f"= {with_unit(step)}", MONO, MONO_SIZE)
        reference = [] if shared else [para(step.clause, SANS, CLAUSE_SIZE, MUTED)]
        rows.add([*reference, calc, output])
        rows.explain(step)
    widths = STEP_COLUMNS[1:] if shared else STEP_COLUMNS
    return rows.table(
        [w + (REFERENCE_WIDTH if shared and i == 0 else 0) for i, w in enumerate(widths)]
    )


def _checks_table(content: SheetContent, notes: Mapping[str, str]) -> Table:
    rows = _Rows(("Reference", "Calculation", "Output"), notes)
    for block in content.blocks:
        rows.heading(group_label(block.group), 9, fill=True)
        if block.heading:
            rows.heading(block.heading, 8)
        rows.steps(block.steps, locations=not block.heading)
        if block.failures:
            rows.heading("Other failing checks", 8)
            rows.steps(block.failures, locations=True)
    return rows.table(STEP_COLUMNS)


def _section_table(
    sections: Sequence[SectionRow], required_heading: str, action_heading: str
) -> Table:
    rows = _Rows(section_headings(required_heading, action_heading), {})
    for s in sections:
        failing = s.status == "fail"
        colour = FAIL_RED if failing else colors.black
        cells: list[Any] = [para(f"{s.location} ({s.kind})", SANS, TITLE_SIZE)]
        texts = (s.design_action, s.required, s.reinforcement)
        cells += [para(t, MONO, MONO_SIZE) for t in texts]
        cells += [para(s.utilisation, MONO, MONO_SIZE, colour)]
        cells += [para(status_label(s.status), SANS_BOLD, TITLE_SIZE, colour)]
        rows.add(cells, failing=failing)
    return rows.table(SECTION_COLUMNS)


def key_values(rows: Sequence[tuple[str, str]]) -> Table:
    table = Table(
        [[para(k, SANS, 8.5, MUTED), para(v, SANS, 8.5)] for k, v in rows],
        colWidths=[50 * mm, CONTENT_WIDTH - 50 * mm],
        hAlign="LEFT",
    )
    cmds = [
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), CELL_PADDING),
        ("BOTTOMPADDING", (0, 0), (-1, -1), CELL_PADDING),
    ]
    table.setStyle(table_style(cmds))
    return table


def _overall(model: DesignResultModel) -> list[Flowable]:
    checks = [s for s in model.steps if s.check is not None and s.check.status != "info"]
    failing = [s for s in checks if is_failing(s)]
    detail = f"{len(failing)} of {len(checks)} checks fail" if failing else "all checks pass"
    colour = FAIL_RED if failing else colors.black
    lines: list[Flowable] = [
        para(f"Overall: {status_label(model.status)} ({detail})", SANS_BOLD, 10, colour)
    ]
    governing = next((s for s in model.steps if s.id == model.governing_step_id), None)
    if governing is not None:
        where = step_location(governing)
        name = f"{governing.title}, {where}" if where else governing.title
        text = f"Governing strength check: {name}, utilisation {model.max_utilisation_text}"
        lines.append(para(text, SANS, 9))
    return lines
