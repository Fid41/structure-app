"""The engineer overrides page of the Structural Notes (spec 24 step 24a): every override,
a failing one in red with the words, so it reads in black and white too."""

from collections.abc import Sequence

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Spacer, Table

from engine.model.project import Project
from engine.reports.fonts import SANS, SANS_BOLD
from engine.reports.notes.toc import heading
from engine.reports.styles import CONTENT_WIDTH, FAIL_RED, FILL_HEAD, RULE, para, table_style

OVERRIDE_FAILS = "✗ FAILS – check again (engineer override)"


def notes_table(
    head: Sequence[str], rows: list[list[str]], widths: Sequence[float], red: set[int]
) -> Table:
    data = [[para(h, SANS_BOLD, 8) for h in head]]
    for i, row in enumerate(rows, start=1):
        colour = FAIL_RED if i in red else colors.black
        data.append([para(x, SANS, 8, colour) for x in row])
    table = Table(data, colWidths=list(widths), repeatRows=1)
    table.setStyle(
        table_style(
            [
                ("BACKGROUND", (0, 0), (-1, 0), FILL_HEAD),
                ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return table


def overrides_page(project: Project) -> list[Flowable]:
    """Every engineer override; a failing one in red with the words (black-and-white safe)."""
    status = {r.element_id: r.status for r in project.results}
    rows, red = [], set()
    for i, o in enumerate(project.overrides, start=1):
        fails = status.get(o.element_id) == "override_fail"
        if fails:
            red.add(i)
        value = o.value if isinstance(o.value, str) else f"{o.value:g}"
        when = o.timestamp.date().isoformat()
        rows.append(
            [
                o.element_id,
                o.field,
                value,
                o.reason,
                f"{o.user}, {when}",
                OVERRIDE_FAILS if fails else "",
            ]
        )
    widths = [18 * mm, 25 * mm, 20 * mm, 52 * mm, 25 * mm]
    widths.append(CONTENT_WIDTH - sum(widths))
    head = ("Element", "Field", "Value", "Reason", "By", "Check")
    return [
        heading("Engineer overrides", 0, "overrides"),
        Spacer(0, 3 * mm),
        notes_table(head, rows, widths, red),
    ]
