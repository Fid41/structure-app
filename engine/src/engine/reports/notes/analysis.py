"""One element's analysis in the Structural Notes (spec 24 step 24b-1): part d. Beams: the
stored BMD/SFD. Slabs: design moments and shears per metre width, with the coefficient that gave
them. Columns: axial load and end moments per storey, slenderness against its limit. Footings:
soil pressures and the actions at the critical sections. Every number is a stored calc step's
own text; nothing is calculated here."""

import re
from collections.abc import Iterable, Mapping, Sequence

from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Paragraph, Table

from engine.calc_trace.schemas import CalcStepModel
from engine.model.elements import Beam, Column, Element, Foundation, Slab
from engine.model.project import Project
from engine.reports.diagrams import BeamDiagrams
from engine.reports.fonts import SANS, SANS_BOLD
from engine.reports.grouping import location_label
from engine.reports.sheet_body import diagram_flowables
from engine.reports.styles import CONTENT_WIDTH, FILL_HEAD, RULE, para, table_style

SIZE = 8.5
_PER_METRE = {"kN·m": "kN·m/m", "kN": "kN/m"}  # a slab is designed per metre width
_SLAB_ANALYSIS = re.compile(r"\.analysis\.(?P<loc>[^.]+)\.(?P<key>M|V)$")
_SLAB = re.compile(r"\.(flexure\.(?P<m>[^.]+)\.M|shear\.(?P<v>[^.]+)\.V)$")
_COLUMN_ACTION = re.compile(
    r"\.actions\.(?P<storey>[^.]+)\.(?P<key>Nmax|Nmin|[xy]\.M_top|[xy]\.M_bottom)$"
)
_FOOTING_PRESSURE = re.compile(r"\.sizing\.sls\d+\.(P|q_max|q_min)$")
_FOOTING_ACTION = re.compile(r"\.(M|V|M_hog|M_sag)$")
# the design groups repeat the same actions ("foundation.F1.flexure.x.M"); the analysis steps
# sit in the footing's own group ("foundation.F1.pad.x.shear.V")
_FOOTING_SKIP = re.compile(r"^[^.]+\.[^.]+\.(flexure|shear|takedown)\.")


def _value(step: CalcStepModel, unit: str | None = None) -> str:
    return f"{step.value_text} {step.unit_text if unit is None else unit}".strip()


def _table(header: Sequence[str], rows: Iterable[Sequence[str]], widths: Sequence[float]) -> Table:
    cells: list[list[Paragraph]] = [[para(h, SANS_BOLD, SIZE) for h in header]]
    cells += [[para(c, SANS, SIZE) for c in row] for row in rows]
    table = Table(cells, colWidths=list(widths), hAlign="LEFT", repeatRows=1)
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


def _slab(steps: Sequence[CalcStepModel]) -> list[Flowable]:
    """Design moment and shear per location, per metre width, with the analysis step that gave
    each (the coefficient in its title)."""
    basis = {(f["loc"], f["key"]): s.title for s in steps if (f := _SLAB_ANALYSIS.search(s.id))}
    rows: dict[str, list[str]] = {}
    for s in steps:
        found = _SLAB.search(s.id)
        if found is None:
            continue
        location = found["m"] or found["v"]
        row = rows.setdefault(location, [location_label(location), "", "", ""])
        key = "M" if found["m"] else "V"
        row[1 if found["m"] else 2] = _value(s, _PER_METRE.get(s.unit_text, s.unit_text))
        named = basis.get((location, key))
        if named:
            row[3] = "; ".join(x for x in (row[3], named) if x)
    if not rows:
        return [para("No stored slab actions.", SANS, SIZE)]
    widths = [40 * mm, 28 * mm, 25 * mm, CONTENT_WIDTH - 93 * mm]
    head = ("Location", "Moment", "Shear", "From the analysis")
    return [_table(head, rows.values(), widths)]


def _slenderness(steps: Mapping[str, CalcStepModel], prefix: str) -> str:
    """The governing slenderness of one storey against its limit, as the design stored it:
    BS 8110 le/h or le/b with the classification rule; EC2 λ against the lowest λlim."""
    ratios = [(a, steps.get(f"{prefix}.{a}.ratio")) for a in ("x", "y")]
    bs = [(a, s) for a, s in ratios if s is not None]
    if bs:
        axis, worst = max(bs, key=lambda x: float(x[1].value))
        name = "le/h" if axis == "x" else "le/b"
        rule = steps[f"{prefix}.class"]
        return f"{name} {worst.value_text} about {axis}; {rule.value_text} ({rule.formula})"
    best: tuple[float, str] | None = None
    for axis in ("x", "y"):
        lam = steps.get(f"{prefix}.{axis}.lambda")
        limits = [
            s
            for k, s in steps.items()
            if k.startswith(prefix + ".")
            and k.endswith(f".{axis}.lambda_lim")
            and isinstance(s.value, float)
        ]
        if lam is None or not limits:
            continue
        low = min(limits, key=lambda s: float(s.value))
        ratio = float(lam.value) / float(low.value)
        word = "slender" if float(lam.value) >= float(low.value) else "short"
        text = f"λ {lam.value_text} about {axis} vs λlim {low.value_text}: {word}"
        if best is None or ratio > best[0]:
            best = (ratio, text)
    return "" if best is None else best[1]


def _axial_chart(rows: Sequence[tuple[str, CalcStepModel]]) -> Drawing:
    """Nmax per storey as horizontal bars, top storey first, each labelled with its value."""
    line = 5 * mm
    width, label_w = CONTENT_WIDTH, 30 * mm
    drawing = Drawing(width, line * len(rows) + 2 * mm)
    top = max((float(s.value) for _, s in rows), default=0.0) or 1.0
    bar_room = width - label_w - 30 * mm
    for i, (name, step) in enumerate(rows):
        y = drawing.height - (i + 1) * line
        drawing.add(String(0, y + 1.2 * mm, name, fontName=SANS, fontSize=SIZE))
        length = bar_room * float(step.value) / top
        drawing.add(
            Rect(
                label_w,
                y + 0.6 * mm,
                length,
                line - 1.6 * mm,
                fillColor=colors.lightgrey,
                strokeColor=colors.black,
                strokeWidth=0.4,
            )
        )
        drawing.add(
            String(
                label_w + length + 1.5 * mm,
                y + 1.2 * mm,
                _value(step),
                fontName=SANS,
                fontSize=SIZE,
            )
        )
    return drawing


def _column(project: Project, steps: Sequence[CalcStepModel]) -> list[Flowable]:
    by_id = {s.id: s for s in steps}
    actions: dict[str, dict[str, CalcStepModel]] = {}
    for s in steps:
        found = _COLUMN_ACTION.search(s.id)
        if found:
            actions.setdefault(found["storey"], {})[found["key"]] = s
    names = {s.id: s.name for s in project.storeys}
    order = [s.id for s in reversed(project.storeys) if s.id in actions]  # top storey first
    rows = []
    for storey in order:
        a = actions[storey]
        prefix = next(k for k in by_id if f".actions.{storey}." in k).split(".actions.")[0]
        rows.append(
            [
                names[storey],
                " / ".join(_value(a[k]) for k in ("Nmax", "Nmin") if k in a),
                " / ".join(_value(a[k]) for k in ("x.M_top", "x.M_bottom") if k in a),
                " / ".join(_value(a[k]) for k in ("y.M_top", "y.M_bottom") if k in a),
                _slenderness(by_id, f"{prefix}.design.{storey}"),
            ]
        )
    if not rows:
        return [para("No stored column actions.", SANS, SIZE)]
    widths = [18 * mm, 34 * mm, 30 * mm, 30 * mm, CONTENT_WIDTH - 112 * mm]
    head = ("Storey", "Nmax / Nmin", "Mx top / bottom", "My top / bottom", "Slenderness")
    chart = [(names[s], actions[s]["Nmax"]) for s in order if "Nmax" in actions[s]]
    return [
        _table(head, rows, widths),
        para("Axial load Nmax at the bottom of each storey", SANS_BOLD, 8),
        _axial_chart(chart),
    ]


def _footing(steps: Sequence[CalcStepModel]) -> list[Flowable]:
    pressures = [s for s in steps if _FOOTING_PRESSURE.search(s.id)]
    actions = [
        s
        for s in steps
        if _FOOTING_ACTION.search(s.id)
        and not _FOOTING_SKIP.search(s.id)
        and s.unit_text in ("kN·m", "kN")
    ]
    widths = [CONTENT_WIDTH - 50 * mm, 50 * mm]
    out: list[Flowable] = []
    if pressures:
        rows = [
            [s.title, s.check.relation_text if s.check and s.check.status != "info" else _value(s)]
            for s in pressures
        ]
        out += [para("Soil pressure (service loads)", SANS_BOLD, 8), _table(("", ""), rows, widths)]
    if actions:
        rows = [[s.title, _value(s)] for s in actions]
        out += [
            para("Design actions at the critical sections", SANS_BOLD, 8),
            _table(("", ""), rows, widths),
        ]
    return out or [para("No stored footing actions.", SANS, SIZE)]


def analysis_part(
    project: Project,
    element: Element,
    steps: Sequence[CalcStepModel],
    diagrams: BeamDiagrams | None,
) -> list[Flowable]:
    """Part d of one element's section."""
    if isinstance(element, Beam):
        return diagram_flowables(diagrams) if diagrams else [para("No stored diagram.", SANS, SIZE)]
    if isinstance(element, Slab):
        return _slab(steps)
    if isinstance(element, Column):
        return _column(project, steps)
    if isinstance(element, Foundation):
        return _footing(steps)
    return []
