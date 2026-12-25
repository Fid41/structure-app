"""Module 2 of the Structural Notes, the load path (spec 24 step 24b-2): roof → slabs → beams →
columns → foundations. Per floor the slab loads and how each slab sends them to its supports;
per printed column the take-down floor by floor with the imposed load reduction, and one
schematic of where its load comes from. Every number is a stored calc step's own text."""

import re
from collections.abc import Callable, Mapping, Sequence

from reportlab.graphics.shapes import Drawing, Line, Polygon, String
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, KeepTogether, Paragraph, Spacer, Table

from engine.analysis.slab_distribution import METHOD_LABELS
from engine.calc_trace.schemas import CalcStepModel
from engine.detailing.bbs import natural
from engine.model.elements import Slab
from engine.model.project import Project
from engine.reports.fonts import SANS, SANS_BOLD
from engine.reports.notes.toc import heading
from engine.reports.styles import CONTENT_WIDTH, FILL_HEAD, MUTED, RULE, para, table_style

SIZE = 8.5
LABELS: dict[str, str] = {str(k): v for k, v in METHOD_LABELS.items()}
_TAKEDOWN = re.compile(
    r"\.takedown\.(?P<storey>[^.]+)\.(?P<key>gk|qk|qk_reduced|floors|reduction|base\.gk"
    r"|base\.qk|base\.qk_reduced)$"
)
_ACTIONS = re.compile(r"\.actions\.(?P<storey>[^.]+)\.(?P<key>Nmax|Nmin)$")
_ENTERING = re.compile(r"\.takedown\.(?P<storey>[^.]+)\.(?P<key>in\d+|above\.(gk|qk))$")
_FROM = re.compile(r"^From (above \((?P<above>[^)]+)\)|(?P<by>.+?)): ")
_SLAB_LOAD = re.compile(r"\.loads\.(?P<key>gk|qk)$")
INTRO = (
    "Load travels from the roof down: each slab sends its loads to the beams and walls around "
    "it, each beam line passes its reactions to the columns and walls holding it, and each "
    "column carries the storeys above down to its foundation. The tables print the stored "
    "analysis; no value is calculated again here."
)


def by_storey(
    steps: Sequence[CalcStepModel], pattern: re.Pattern[str]
) -> dict[str, dict[str, CalcStepModel]]:
    found: dict[str, dict[str, CalcStepModel]] = {}
    for s in steps:
        m = pattern.search(s.id)
        if m:
            found.setdefault(m["storey"], {})[m["key"]] = s
    return found


def _text(step: CalcStepModel | None) -> str:
    return "–" if step is None else f"{step.value_text} {step.unit_text}".strip()


def _top_first(project: Project, storeys: Mapping[str, object]) -> list[tuple[str, str]]:
    return [(s.id, s.name) for s in reversed(project.storeys) if s.id in storeys]


def table(header: Sequence[str], rows: Sequence[Sequence[str]], widths: Sequence[float]) -> Table:
    cells: list[list[Paragraph]] = [[para(h, SANS_BOLD, SIZE) for h in header]]
    cells += [[para(c, SANS, SIZE) for c in row] for row in rows]
    out = Table(cells, colWidths=list(widths), hAlign="LEFT", repeatRows=1)
    out.setStyle(
        table_style(
            [
                ("BACKGROUND", (0, 0), (-1, 0), FILL_HEAD),
                ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return out


def column_loads(project: Project, steps: Sequence[CalcStepModel]) -> Table:
    """A column's part c: one row per storey, top first: Gk, Qk, Qk,reduced, Nmax, Nmin."""
    loads = by_storey(steps, _TAKEDOWN)
    axial = by_storey(steps, _ACTIONS)
    rows = [
        [name]
        + [_text(loads[sid].get(k)) for k in ("gk", "qk", "qk_reduced")]
        + [_text(axial.get(sid, {}).get(k)) for k in ("Nmax", "Nmin")]
        for sid, name in _top_first(project, loads)
    ]
    head = ("Storey", "Gk", "Qk", "Qk,reduced", "Nmax", "Nmin")
    return table(head, rows, [CONTENT_WIDTH / 6] * 6)


def takedown(project: Project, steps: Sequence[CalcStepModel]) -> list[Flowable]:
    """The take-down at the bottom of each storey, top first, then the base reaction."""
    loads = by_storey(steps, _TAKEDOWN)
    rows = [
        [name]
        + [_text(loads[sid].get(k)) for k in ("gk", "qk", "floors", "reduction", "qk_reduced")]
        for sid, name in _top_first(project, loads)
    ]
    head = ("Storey", "Gk", "Qk", "Floors carried", "Reduction factor", "Qk,reduced")
    out: list[Flowable] = [table(head, rows, [CONTENT_WIDTH / 6] * 6)]
    base = next((v for v in loads.values() if "base.gk" in v), None)
    if base is not None:
        text = ", ".join(
            f"{name} {_text(base.get(k))}"
            for name, k in (("Gk", "base.gk"), ("Qk", "base.qk"), ("Qk,reduced", "base.qk_reduced"))
        )
        out.append(para(f"Base reaction on the foundation: {text}", SANS, SIZE))
    return out


def _deliverers(steps: Mapping[str, CalcStepModel]) -> list[str]:
    """Who delivers load to the column on a storey, from the stored step titles."""
    names: list[str] = []
    for s in steps.values():
        m = _FROM.match(s.title)
        by = m and (m["above"] or m["by"])  # "From above (C5 above): Qk" → "C5 above"
        if by and by not in names:
            names.append(by)
    return names


def schematic(project: Project, column_id: str, steps: Sequence[CalcStepModel]) -> Drawing:
    """One column's load path: each storey (top first) with what delivers load to it and the
    stored Gk and Qk at its bottom, then an arrow to the foundation with the base reaction."""
    loads = by_storey(steps, _TAKEDOWN)
    entering = by_storey(steps, _ENTERING)
    storeys = _top_first(project, loads)
    band, arrow = 14 * mm, 9 * mm
    drawing = Drawing(CONTENT_WIDTH, band * len(storeys) + arrow + 8 * mm)
    x = 22 * mm
    top = drawing.height - 2 * mm
    for i, (sid, name) in enumerate(storeys):
        y = top - i * band
        drawing.add(Line(0, y, CONTENT_WIDTH, y, strokeColor=RULE, strokeWidth=0.4))
        drawing.add(String(0, y - 4.5 * mm, name, fontName=SANS_BOLD, fontSize=SIZE))
        by = ", ".join(_deliverers(entering.get(sid, {}))) or "–"
        drawing.add(String(x + 4 * mm, y - 4.5 * mm, f"From: {by}", fontName=SANS, fontSize=7.5))
        at_bottom = (
            f"At the bottom: Gk {_text(loads[sid].get('gk'))}, Qk {_text(loads[sid].get('qk'))}"
        )
        drawing.add(
            String(
                x + 4 * mm, y - 9.5 * mm, at_bottom, fontName=SANS, fontSize=7.5, fillColor=MUTED
            )
        )
    column_bottom = top - band * len(storeys)
    drawing.add(Line(x, top, x, column_bottom, strokeColor=colors.black, strokeWidth=2.5))
    tip = column_bottom - arrow
    drawing.add(Line(x, column_bottom, x, tip + 2 * mm, strokeColor=colors.black, strokeWidth=0.8))
    drawing.add(
        Polygon(
            [x - 1.5 * mm, tip + 2 * mm, x + 1.5 * mm, tip + 2 * mm, x, tip],
            fillColor=colors.black,
            strokeColor=colors.black,
        )
    )
    base = next((v for v in loads.values() if "base.gk" in v), {})
    drawing.add(
        String(
            x + 4 * mm,
            tip + 1 * mm,
            f"{column_id} to its foundation: Gk {_text(base.get('base.gk'))}, "
            f"Qk,reduced {_text(base.get('base.qk_reduced'))}",
            fontName=SANS_BOLD,
            fontSize=7.5,
        )
    )
    return drawing


def slab_rows(
    project: Project,
    steps_of: Callable[[str], Sequence[CalcStepModel] | None],
    marks: Mapping[str, str],
) -> list[list[str]]:
    """Every slab of the building, top storey first: its distribution and, where its stored
    design is current, its gk and qk (else "–"; a stale value never prints), and what the book
    does with it (`marks`: printed, typical of …, excluded – …; anything else is named by its
    state)."""
    results = {r.element_id: r for r in project.results}
    level = {s.id: i for i, s in enumerate(project.storeys)}
    names = {s.id: s.name for s in project.storeys}
    slabs = [e for e in project.elements if isinstance(e, Slab)]
    slabs.sort(key=lambda e: (-level[e.storey_id], natural(e.id)))
    rows = []
    for slab in slabs:
        r = results.get(slab.id)
        steps = steps_of(slab.id)
        excluded = marks.get(slab.id, "").startswith("excluded")
        current = r is not None and r.status != "out_of_date" and "design" in r.data and bool(steps)
        loads: dict[str, CalcStepModel] = {}
        for s in steps if current and steps and not excluded else ():
            if m := _SLAB_LOAD.search(s.id):
                loads[m["key"]] = s
        method = r.data.get("method") if r is not None else None
        state = "out of date" if r is not None and r.status == "out_of_date" else "not designed"
        rows.append(
            [
                names[slab.storey_id],
                slab.id,
                LABELS.get(method, "–") if isinstance(method, str) else "–",
                _text(loads.get("gk")),
                _text(loads.get("qk")),
                marks.get(slab.id, "not in this book" if current else state),
            ]
        )
    return rows


def load_path_module(
    project: Project,
    slabs: Sequence[Sequence[str]],
    columns: Sequence[tuple[str, Sequence[CalcStepModel]]],
    left_out: Sequence[str],
) -> list[Flowable]:
    """Module 2. `slabs`: the rows of `slab_rows`; `columns`: (id, stored steps) of the
    printed columns; `left_out`: excluded columns."""
    gap = Spacer(0, 3 * mm)
    story: list[Flowable] = [
        heading("Module 2 – Load path", 0, "module-load_path"),
        gap,
        para(INTRO, SANS, 9),
        gap,
        heading("Slab loads per floor", 1, "load-path-slabs"),
        para(
            "gk includes the slab self-weight; each slab sends its loads to its supports by "
            "the distribution named (Module 3 shows each slab's steps).",
            SANS,
            SIZE,
            MUTED,
        ),
    ]
    if slabs:
        head = ("Storey", "Slab", "Distribution", "gk", "qk", "In this book")
        rest = (CONTENT_WIDTH - 85 * mm) / 3
        widths = [20 * mm, 15 * mm, 30 * mm, 20 * mm, 20 * mm, rest * 3 - 20 * mm]
        story.append(table(head, slabs, widths))
    if left_out:
        story.append(
            para(f"Columns not in this book (excluded): {', '.join(left_out)}", SANS, SIZE, MUTED)
        )
    for i, (column_id, steps) in enumerate(columns):
        story += [
            gap,
            heading(f"Take-down of {column_id}", 1, f"load-path-{column_id}"),
            *takedown(project, steps),
        ]
        if i == 0:
            story.append(
                KeepTogether(
                    [
                        gap,
                        para(f"Load path of {column_id}", SANS_BOLD, 9),
                        schematic(project, column_id, steps),
                    ]
                )
            )
    return story
