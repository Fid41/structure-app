"""Combined and strap footings in the building (spec 22 step 2d): both designed from the two
columns' stored bases (spec 20 step 2a) through the code's pad rules, the strap beam through
the code's beam rules.

Footing axes: u from the first column's centre to the second's, v = u turned +90°. A column
turned in plan gives its bounding dimensions along and across u. Column base moments are
plan moment vectors about the column's own axes (`column_actions`); they are resolved into
the footing's axes: about v (bending along the footing, + pushes the +u side down) and about
u (across). Their sense is not trusted for placement: a combined footing sits on the axial
resultant with the moments added in the worse sense; a strap takes them only where they
increase R1 (founder).

A combined footing whose column has a boundary side facing out along u is fixed flush at
that column (end = half the column beyond its centre); a boundary across the footing, or at
both columns, is refused with the reason.
"""

import math
from dataclasses import dataclass

from pydantic import JsonValue

from engine.analysis.column_loads import uls_combinations
from engine.calc_trace import CalcStep, Suggestion
from engine.codes.base import DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.beam_sections import Detailing
from engine.design.combined import CombinedColumn, CombinedInputs
from engine.design.errors import DesignInputError
from engine.design.pad import PadLoads, PadSoil
from engine.design.pad_rules import PadRules
from engine.design.strap import StrapInputs, design_strap
from engine.detailing.slab_bars import BarSpacing
from engine.loads.combinations import project_combinations
from engine.model.elements import Column, Foundation, FoundationBars, FoundationSize
from engine.model.project import Project, STRAP_ANGLE_TOLERANCE_deg, boundary_normal

Size = tuple[float | None, float | None, float | None]
Bars = tuple[BarSpacing | None, BarSpacing | None]


@dataclass(frozen=True)
class TwoColumnDesign:
    steps: tuple[CalcStep, ...]
    size_mm: tuple[float, float, float]  # combined L × B × h; strap: its boundary pad
    bars: tuple[str, str]  # bottom bars along / across (combined); boundary pad (strap)
    utilisation: float | None
    layout: dict[str, JsonValue]
    fixes: tuple[tuple[Suggestion, JsonValue], ...] = ()  # re-checked, with their edits
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Frame:
    u: tuple[float, float]
    spacing_mm: float
    columns: tuple[CombinedColumn, CombinedColumn]


def frame(
    project: Project, f: Foundation, loads: tuple[PadLoads, PadLoads]
) -> tuple[Frame, Column, Column]:
    """The two columns in the footing's axes."""
    by_id = {e.id: e for e in project.elements}
    first, second = (by_id[s] for s in f.supports)
    assert isinstance(first, Column) and isinstance(second, Column)
    nodes = {n.id: n for n in project.nodes}
    a, b = nodes[first.node], nodes[second.node]
    dx, dy = b.x_mm - a.x_mm, b.y_mm - a.y_mm
    spacing = math.hypot(dx, dy)
    u = (dx / spacing, dy / spacing)
    cols = tuple(_in_frame(c, load, u) for c, load in zip((first, second), loads, strict=True))
    assert len(cols) == 2
    return Frame(u, spacing, (cols[0], cols[1])), first, second


def column_extent(column: Column, u: tuple[float, float]) -> tuple[float, float]:
    """A column's bounding dimensions along and across the footing axis u."""
    delta = math.radians(column.angle_deg) - math.atan2(u[1], u[0])
    c, s = abs(math.cos(delta)), abs(math.sin(delta))
    return column.b_mm * c + column.h_mm * s, column.b_mm * s + column.h_mm * c


def _in_frame(column: Column, loads: PadLoads, u: tuple[float, float]) -> CombinedColumn:
    t = math.radians(column.angle_deg)
    along, across = column_extent(column, u)
    mx, my = loads.Mx_Nmm, loads.My_Nmm  # plan vectors about the column's x and y axes
    vector = (mx * math.cos(t) - my * math.sin(t), mx * math.sin(t) + my * math.cos(t))
    v = (-u[1], u[0])
    about_v = vector[0] * v[0] + vector[1] * v[1]
    about_u = vector[0] * u[0] + vector[1] * u[1]
    moved = PadLoads(loads.gk_N, loads.qk_N, loads.uls, about_u, about_v)
    return CombinedColumn(column.id, along, across, moved)


def _fixed_end(
    project: Project, f: Foundation, fr: Frame, cols: tuple[Column, Column]
) -> tuple[int, float] | None:
    """Flush at a boundary column whose boundary faces out along the footing."""
    cos_limit = math.cos(math.radians(STRAP_ANGLE_TOLERANCE_deg))
    ends = []
    for k, column in enumerate(cols):
        if column.boundary_side is None:
            continue
        n = boundary_normal(project, column)
        out = fr.u if k == 0 else (-fr.u[0], -fr.u[1])
        if n[0] * out[0] + n[1] * out[1] < cos_limit:
            raise DesignInputError(
                f"{f.id}: {column.id}'s site boundary runs along the footing, so a combined "
                "footing would cross it; use a strap footing"
            )
        ends.append((k, fr.columns[k].along_mm / 2))
    if len(ends) > 1:
        raise DesignInputError(f"{f.id}: both columns are at a site boundary; give the length")
    return ends[0] if ends else None


def design_combined_footing(
    project: Project,
    f: Foundation,
    loads: tuple[PadLoads, PadLoads],
    soil: PadSoil,
    rules: PadRules,
    given: tuple[Size, Bars],
    min_thickness_mm: float | None = None,
) -> TwoColumnDesign:
    fr, first, second = frame(project, f, loads)
    inputs = CombinedInputs(
        f.id,
        fr.columns,
        fr.spacing_mm,
        soil,
        rules.unit_weight_kN_per_m3,
        rules.cover_mm,
        rules.bar_sizes_mm,
        rules.bar_mark,
        given[0],
        given[1],
        _fixed_end(project, f, fr, (first, second)),
        min_thickness_mm,
    )
    d = rules.combined(inputs)
    z = d.sizing
    layout: dict[str, JsonValue] = {
        "u": list(fr.u),
        "start_mm": -z.centres_mm[0],  # left end, from the first column along u
        "bars": dict(d.bars),
        "mats": [p.stored(name) for name, p in d.places.items()],
    }
    size = (z.length_mm, z.width_mm, z.thickness_mm)
    bars = (d.bars.get("x", ""), d.bars.get("y", ""))
    return TwoColumnDesign(d.steps, size, bars, d.utilisation, layout)


def design_strap_footing(
    project: Project,
    code: DesignCode,
    f: Foundation,
    loads: tuple[PadLoads, PadLoads],
    soil: PadSoil,
    rules: PadRules,
    given: tuple[Size, Bars],
    interior: tuple[Size, Bars],
    min_thickness_mm: tuple[float | None, float | None] = (None, None),
) -> TwoColumnDesign:
    fr, _, _ = frame(project, f, loads)
    s = project.settings
    d = s.beam_detailing
    detailing = Detailing(
        s.covers.foundation_mm,
        d.link_diameter_mm,
        d.link_legs,
        d.aggregate_mm,
        d.assumed_main_bar_mm,
        d.min_main_bar_mm,
        s.bar_mark,
        d.max_main_bar_mm,
        d.layer_gap_mm,
    )
    beam = f.strap_beam
    inputs = StrapInputs(
        f.id,
        fr.columns[0],
        fr.columns[1],
        fr.spacing_mm,
        soil,
        rules.unit_weight_kN_per_m3,
        dead_factors(project, code, loads[0]),
        s.foundation_detailing.min_gap_mm,
        given[0],
        (beam.b_mm, beam.h_mm) if beam else (None, None),
        given[1],
        interior[0],
        interior[1],
        min_thickness_mm,
    )
    r = design_strap(inputs, code, rules, code_inputs(project, code), detailing)
    layout: dict[str, JsonValue] = {
        "u": list(fr.u),
        "x1_mm": fr.columns[0].along_mm / 2,  # boundary column centre from the boundary edge
        "spacing_mm": fr.spacing_mm,
        "pads": [list(r.pads[0]), list(r.pads[1])],
        "beam_mm": list(r.beam_mm),
        "bars": dict(r.bars),
        "mats": {
            "boundary": [m.stored() for m in r.pad_mats[0]],
            "interior": [m.stored() for m in r.pad_mats[1]],
        },
        "strap_bars": r.beam_bars.stored(),
    }
    bars = (r.bars["boundary_x"], r.bars["boundary_y"])
    return TwoColumnDesign(
        r.steps, r.pads[0], bars, r.utilisation, layout, r.fixes, r.beam_bars.warnings
    )


def dead_factors(project: Project, code: DesignCode, loads: PadLoads) -> tuple[float, ...]:
    """γG of each ULS case of a column base for the strap's self-weight: Nmin the smallest
    beneficial factor, Nmax the largest adverse one (it only raises R1)."""
    combos = uls_combinations(project_combinations(code, project.loads.selected_types))
    sup = max(c.dead.adverse for c in combos)
    inf = min(c.dead.beneficial for c in combos)
    return tuple(inf if name == "Nmin" else sup for name, _ in loads.uls)


def given_size(size: FoundationSize | None) -> Size:
    return (
        (None, None, None) if size is None else (size.length_mm, size.width_mm, size.thickness_mm)
    )


def given_bars(bars: FoundationBars | None) -> Bars:
    if bars is None:
        return (None, None)
    x, y = (
        None if b is None else BarSpacing(b.diameter_mm, b.spacing_mm) for b in (bars.x, bars.y)
    )
    return (x, y)
