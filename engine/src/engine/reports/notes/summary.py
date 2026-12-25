"""Module 9 of the Structural Notes (spec 24 step 24a): every element of the coverage, with its
reinforcement, governing check, utilisation and status, or why it is not printed; then the
stored design warnings."""

from collections.abc import Sequence
from dataclasses import dataclass

from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Spacer

from engine.calc_trace.schemas import DesignResultModel
from engine.reports.fonts import SANS, SANS_BOLD
from engine.reports.notes.overrides import notes_table
from engine.reports.notes.toc import heading
from engine.reports.sheet_content import utilisation_text
from engine.reports.styles import CONTENT_WIDTH, para, status_label


@dataclass(frozen=True)
class SummaryRow:
    element_id: str
    kind: str
    storey: str
    reinforcement: str
    model: DesignResultModel | None  # None for an excluded element
    role: str  # "" printed, "typical of B1", "excluded – out of date", "excluded – not designed"


def summary_module(rows: Sequence[SummaryRow], warnings: Sequence[str]) -> list[Flowable]:
    lines, red = [], set()
    for i, r in enumerate(rows, start=1):
        m = r.model
        if m is None:
            lines.append([r.element_id, r.kind, r.storey, "", "", "", r.role])
            continue
        governing = next((s.title for s in m.steps if s.id == m.governing_step_id), "")
        state = status_label("pass" if m.status == "pass" else "fail")
        if m.status != "pass":
            red.add(i)
        note = f"{state}, {r.role}" if r.role else state
        lines.append(
            [
                r.element_id,
                r.kind,
                r.storey,
                r.reinforcement,
                governing,
                utilisation_text(m.max_utilisation),
                note,
            ]
        )
    widths = [16 * mm, 20 * mm, 20 * mm, 45 * mm, 35 * mm, 16 * mm]
    widths.append(CONTENT_WIDTH - sum(widths))
    head = ("Element", "Kind", "Storey", "Reinforcement", "Governing check", "Util.", "Status")
    story: list[Flowable] = [
        heading("Module 9 – Summary", 0, "module-summary"),
        Spacer(0, 3 * mm),
        notes_table(head, lines, widths, red),
    ]
    if warnings:
        story += [Spacer(0, 4 * mm), para("Warnings", SANS_BOLD, 10)]
        story += [para(w, SANS, 8.5) for w in warnings]
    return story
