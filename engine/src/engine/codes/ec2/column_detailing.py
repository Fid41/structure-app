"""EC2 column detailing and bar selection (spec 20 step 1d-2, unit 5.3).

Longitudinal bars (cl. 9.5.2), clear spacing (cl. 8.2(2)), links: size, spacing scl,tmax and
its 0.6 reduction near beams and slabs (cl. 9.5.3), restraint of corner bars and bars more than
150 mm from a restrained bar (cl. 9.5.3(6)), cover as for EC2 beams. Bars: one size, 4, 6, 8
or 12 laid out symmetrically; selection as BS 8110 (smallest Asc that passes, ties fewer bars).
Every value VERIFY (codes/ec2/factors.py); scl,tmax is a high-priority VERIFY (founder: the UK NA
may tighten it).
"""

import math
from dataclasses import dataclass

from engine.calc_trace import CalcStep
from engine.calc_trace.types import ResultStatus, status_from_steps
from engine.codes.base import GammaMPurpose
from engine.codes.ec2 import factors as f
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.beam_detailing import (
    DetailingContext,
    EC2DetailingInputs,
    cover_steps,
    min_clear_mm,
)
from engine.codes.ec2.code import EC2
from engine.codes.ec2.column import DEFAULT_CREEP_RATIO, EC2ColumnDesign, design_column
from engine.design.beam_geometry import BeamSection
from engine.design.column_actions import ColumnActions
from engine.design.column_section import BARS_PER_FACE, ColumnSection
from engine.design.errors import DesignInputError
from engine.detailing.bars import BAR_DIAMETERS_MM, LINK_SPACING_STEP_MM, BarArrangement


@dataclass(frozen=True)
class EC2ColumnLinks:
    diameter_mm: float
    spacing_mm: float  # scl,tmax rounded down to 25 mm
    spacing_near_mm: float  # × 0.6 near beams, slabs and laps
    legs_b: int
    legs_h: int

    @property
    def label(self) -> str:
        return (
            f"φ{self.diameter_mm:g} @ {self.spacing_mm:g} (@ {self.spacing_near_mm:g} near"
            f" beams and laps; {self.legs_b} × {self.legs_h} legs)"
        )


@dataclass(frozen=True)
class EC2ColumnSectionDesign:
    section: ColumnSection
    design: EC2ColumnDesign
    detailing: tuple[CalcStep, ...]
    links: EC2ColumnLinks
    bars_label: str
    engineer_bars: bool

    @property
    def steps(self) -> tuple[CalcStep, ...]:
        return self.design.steps + self.detailing

    @property
    def status(self) -> ResultStatus:
        return status_from_steps(self.steps)

    @property
    def utilisation(self) -> float | None:
        return self.design.utilisation


def design_column_section(
    b_mm: float,
    h_mm: float,
    materials: EC2BeamMaterials,
    actions: ColumnActions,
    inputs: EC2DetailingInputs,
    code: EC2,
    creep_ratio: float = DEFAULT_CREEP_RATIO,
    bars: tuple[int, float] | None = None,
) -> EC2ColumnSectionDesign:
    """As BS 8110: the engineer's (count, size) checked as given, or the smallest Asc of 4, 6,
    8 or 12 bars within the bar sizes allowed that passes everything (ties: fewer bars); none
    passing → the arrangement with the most steel that fits, failing."""

    n_max = max(c.N_N for c in actions.axial)

    def detailing(
        section: ColumnSection, engineer: bool
    ) -> tuple[tuple[CalcStep, ...], EC2ColumnLinks]:
        return check_column_detailing(section, materials, inputs, code, actions, n_max, engineer)

    def run(section: ColumnSection, engineer: bool) -> EC2ColumnSectionDesign:
        design = design_column(section, materials, actions, code, creep_ratio)
        steps, links = detailing(section, engineer)
        label = f"{section.bar_count}{inputs.bar_mark}{section.bar_mm:g}"
        return EC2ColumnSectionDesign(section, design, steps, links, label, engineer)

    if bars is not None:
        section = _section(b_mm, h_mm, inputs, *bars)
        if section is None:
            raise DesignInputError(f"{bars[0]} bars of {bars[1]:g} mm do not fit the column")
        return run(section, engineer=True)
    sizes = [d for d in BAR_DIAMETERS_MM if inputs.min_main_bar_mm <= d <= inputs.max_main_bar_mm]
    options = sorted(
        ((n, d) for n in BARS_PER_FACE for d in sizes), key=lambda nd: (nd[0] * nd[1] ** 2, nd[0])
    )
    last: ColumnSection | None = None
    for n, d in options:
        section = _section(b_mm, h_mm, inputs, n, d)
        if section is None:
            continue
        last = section
        if status_from_steps(detailing(section, False)[0]) != "pass":
            continue  # detailing first: it is cheap, and the strength check is not
        result = run(section, engineer=False)
        if result.status == "pass":
            return result
    if last is None:
        raise DesignInputError(f"no bar arrangement fits a {b_mm:g} × {h_mm:g} column")
    return run(last, engineer=False)


def _section(
    b_mm: float, h_mm: float, inputs: EC2DetailingInputs, count: int, bar_mm: float
) -> ColumnSection | None:
    try:
        return ColumnSection(b_mm, h_mm, inputs.cover_mm, inputs.link_diameter_mm, count, bar_mm)
    except DesignInputError:
        return None


def check_column_detailing(
    section: ColumnSection,
    materials: EC2BeamMaterials,
    inputs: EC2DetailingInputs,
    code: EC2,
    actions: ColumnActions,
    n_max_N: float,
    engineer: bool = False,
) -> tuple[tuple[CalcStep, ...], EC2ColumnLinks]:
    s, phi = section, section.bar_mm
    fyd = materials.fyk_MPa / code.gamma_m(GammaMPurpose.STEEL)
    ctx = DetailingContext(
        f"column.{actions.column_id}.detailing.{actions.storey_id}",
        code,
        inputs,
        BeamSection(s.b_mm, s.h_mm, s.h_mm - s.edge_mm, s.edge_mm),
        fyd,
    )
    note = "engineer's arrangement, checked below" if engineer else "smallest Asc that passes"
    label = f"{s.bar_count}{inputs.bar_mark}{phi:g}"
    as_min = max(
        f.COLUMN_MIN_STEEL_AXIAL * n_max_N / fyd, f.COLUMN_MIN_STEEL_GROSS * s.gross_area_mm2
    )
    asc = s.steel_area_mm2
    steps = [
        ctx.step(
            "bars",
            "Longitudinal bars",
            ctx.en1992(f.COLUMN_BARS_CLAUSE),
            f"{label}: {note}; at least 4 bars",
            "n = {n}",
            {"n": s.bar_count},
            s.bar_count,
            "-",
            limit=f.COLUMN_MIN_BARS,
            comparator=">=",
        ),
        ctx.step(
            "bar_size",
            "Bar size",
            ctx.en1992(f.COLUMN_BARS_CLAUSE),
            "φ ≥ 12 mm",
            "φ = {phi}",
            {"phi": phi},
            phi,
            "mm",
            limit=f.COLUMN_MIN_BAR_MM,
            comparator=">=",
        ),
        ctx.step(
            "steel_min",
            "Minimum longitudinal steel",
            ctx.en1992(f.COLUMN_MIN_STEEL_CLAUSE),
            "As ≥ max(0.10 NEd/fyd, 0.002 Ac)",
            "max(0.10 × {n} / {fyd}, 0.002 × {ac}) = {amin}",
            {"n": n_max_N, "fyd": fyd, "ac": s.gross_area_mm2, "amin": as_min},
            asc,
            "mm²",
            limit=as_min,
            comparator=">=",
        ),
        ctx.step(
            "steel_max",
            "Maximum longitudinal steel (outside laps)",
            ctx.en1992(f.COLUMN_MAX_STEEL_CLAUSE),
            "As ≤ 0.04 Ac",
            "0.04 × {ac}",
            {"ac": s.gross_area_mm2},
            asc,
            "mm²",
            limit=f.COLUMN_MAX_STEEL_RATIO * s.gross_area_mm2,
            comparator="<=",
        ),
    ]
    clear_min = min_clear_mm(phi, inputs.aggregate_mm)
    along_b, along_h = BARS_PER_FACE[s.bar_count]
    for face, count, length in (("b", along_b, s.b_mm), ("h", along_h, s.h_mm)):
        clear = (length - 2 * s.edge_mm) / (count - 1) - phi
        steps.append(
            ctx.step(
                f"spacing_{face}",
                f"Clear spacing of bars along the {face} faces",
                ctx.en1992(f.CL_8_2),
                "clear ≥ max(φ, dg + 5, 20)",
                "({L} - 2 × {e}) / ({n} - 1) - {phi}",
                {"L": length, "e": s.edge_mm, "n": count, "phi": phi},
                clear,
                "mm",
                limit=clear_min,
                comparator=">=",
            )
        )
    links = _links(s, inputs)
    steps += _link_steps(ctx, s, inputs, links)
    cover_steps(ctx, steps, BarArrangement(s.bar_count, phi), None)
    return tuple(steps), links


def _restrained(count: int, length_mm: float, edge_mm: float) -> int:
    """Bars on one face held by a link: the corners, then any bar more than 150 mm (centre to
    centre) from a held bar (cl. 9.5.3(6)); every face taken as a compression zone."""
    pitch = (length_mm - 2 * edge_mm) / (count - 1)
    held = {0, count - 1}
    for i in range(count):
        if min(abs(i - j) for j in held) * pitch > f.COLUMN_RESTRAINT_MAX_MM:
            held.add(i)
    return len(held)


def _links(section: ColumnSection, inputs: EC2DetailingInputs) -> EC2ColumnLinks:
    s, step = section, LINK_SPACING_STEP_MM
    limit = min(
        f.COLUMN_LINK_SPACING_BAR_RATIO * s.bar_mm, s.b_mm, s.h_mm, f.COLUMN_LINK_SPACING_MAX_MM
    )
    along_b, along_h = BARS_PER_FACE[s.bar_count]
    return EC2ColumnLinks(
        inputs.link_diameter_mm,
        math.floor(limit / step) * step,
        math.floor(f.COLUMN_LINK_REDUCTION * limit / step) * step,
        _restrained(along_b, s.b_mm, s.edge_mm),
        _restrained(along_h, s.h_mm, s.edge_mm),
    )


def _link_steps(
    ctx: DetailingContext, s: ColumnSection, inputs: EC2DetailingInputs, links: EC2ColumnLinks
) -> list[CalcStep]:
    phi = s.bar_mm
    limit = min(f.COLUMN_LINK_SPACING_BAR_RATIO * phi, s.b_mm, s.h_mm, f.COLUMN_LINK_SPACING_MAX_MM)
    along_b, along_h = BARS_PER_FACE[s.bar_count]
    return [
        ctx.step(
            "link_size",
            "Link size",
            ctx.en1992(f.COLUMN_LINK_SIZE_CLAUSE),
            "φlink ≥ max(6, φ/4)",
            "φ = {phi}",
            {"phi": phi},
            inputs.link_diameter_mm,
            "mm",
            limit=max(f.COLUMN_LINK_MIN_MM, f.COLUMN_LINK_BAR_RATIO * phi),
            comparator=">=",
        ),
        ctx.step(
            "link_spacing",
            "Link spacing",
            ctx.en1992(f.COLUMN_LINK_SPACING_CLAUSE),
            "scl,tmax = min(20 φmin, b, h, 400), rounded down to 25 mm",
            "min(20 × {phi}, {b}, {h}, 400)",
            {"phi": phi, "b": s.b_mm, "h": s.h_mm},
            links.spacing_mm,
            "mm",
            limit=limit,
            comparator="<=",
        ),
        ctx.step(
            "link_spacing_near",
            "Link spacing near beams, slabs and laps",
            ctx.en1992(f.COLUMN_LINK_REDUCTION_CLAUSE),
            "0.6 scl,tmax within the larger column dimension of a beam or slab, and at laps",
            "0.6 × {s}",
            {"s": limit},
            links.spacing_near_mm,
            "mm",
            limit=f.COLUMN_LINK_REDUCTION * limit,
            comparator="<=",
        ),
        ctx.step(
            "restraint",
            "Bars held by links",
            ctx.en1992(f.COLUMN_RESTRAINT_CLAUSE),
            "corner bars held; no bar more than 150 mm from a held bar",
            "",
            {},
            f"b faces {links.legs_b} of {along_b} bars, h faces {links.legs_h} of {along_h}"
            f": links {links.label}",
            "-",
        ),
    ]
