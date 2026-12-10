"""BS 8110 column detailing and bar selection (spec 20 step 1c-2, unit 5.3).

Longitudinal bars (cl. 3.12.5.3, Table 3.25, cl. 3.12.6.2), clear spacing (cl. 3.12.11.1),
links (cl. 3.12.7.1) and their restraint of the bars (cl. 3.12.7.2), cover and durability as
for beams. Bars: one size, 4, 6, 8 or 12 laid out symmetrically (founder); selection takes
the smallest steel area that passes every check, then the fewer bars. Detailing inputs are
passed in (cover, link size, aggregate, exposure, bar sizes, bar mark); project settings in
spec 20 step 2. Values from the founder's copy (docs/verification/bs8110-tables.md).
"""

import math
from dataclasses import dataclass

from engine.calc_trace import CalcStep
from engine.calc_trace.types import ResultStatus, status_from_steps
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.beam_detailing import (
    DetailingContext,
    DetailingInputs,
    cover_steps,
    min_clear_mm,
)
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.column import BS8110ColumnDesign, ColumnMaterials, design_column
from engine.design.column_actions import ColumnActions
from engine.design.column_section import BARS_PER_FACE, ColumnSection
from engine.design.errors import DesignInputError
from engine.detailing.bars import BAR_DIAMETERS_MM, LINK_SPACING_STEP_MM, BarArrangement

MILD_STEEL_MAX_FY_MPa = 460.0  # below this the bars are mild steel, marked R (as beams)


@dataclass(frozen=True)
class ColumnLinks:
    diameter_mm: float
    spacing_mm: float
    legs_b: int  # legs crossing the b faces (restrained bars on each b face)
    legs_h: int

    @property
    def label(self) -> str:
        return f"φ{self.diameter_mm:g} @ {self.spacing_mm:g} ({self.legs_b} × {self.legs_h} legs)"


@dataclass(frozen=True)
class BS8110ColumnSectionDesign:
    section: ColumnSection
    design: BS8110ColumnDesign
    detailing: tuple[CalcStep, ...]
    links: ColumnLinks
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


def bars_label(section: ColumnSection, materials: ColumnMaterials, inputs: DetailingInputs) -> str:
    mark = "R" if materials.fy_MPa < MILD_STEEL_MAX_FY_MPa else inputs.bar_mark
    return f"{section.bar_count}{mark}{section.bar_mm:g}"


def design_column_section(
    b_mm: float,
    h_mm: float,
    materials: ColumnMaterials,
    actions: ColumnActions,
    inputs: DetailingInputs,
    code: BS8110,
    bars: tuple[int, float] | None = None,
) -> BS8110ColumnSectionDesign:
    """Design with the engineer's bars (count, size), checked as given, or choose them: the
    smallest Asc of 4, 6, 8 or 12 bars from the smallest to the largest main bar that passes
    the design and every detailing check (ties: fewer bars). If none passes, the arrangement
    with the most steel that fits is returned with its failing checks."""
    if bars is not None:
        section = _section(b_mm, h_mm, inputs, *bars)
        if section is None:
            raise DesignInputError(f"{bars[0]} bars of {bars[1]:g} mm do not fit the column")
        return _design(section, materials, actions, inputs, code, engineer=True)
    sizes = [d for d in BAR_DIAMETERS_MM if inputs.min_main_bar_mm <= d <= inputs.max_main_bar_mm]
    options = sorted(
        ((n, d) for n in BARS_PER_FACE for d in sizes),
        key=lambda nd: (nd[0] * nd[1] ** 2, nd[0]),
    )
    last: ColumnSection | None = None
    for n, d in options:
        section = _section(b_mm, h_mm, inputs, n, d)
        if section is None:
            continue
        last = section
        if status_from_steps(_detailing(section, materials, actions, inputs, code, False)[0]) != (
            "pass"
        ):
            continue  # detailing first: it is cheap, and the strength check is not
        result = _design(section, materials, actions, inputs, code, engineer=False)
        if result.status == "pass":
            return result
    if last is None:
        raise DesignInputError(f"no bar arrangement fits a {b_mm:g} × {h_mm:g} column")
    return _design(last, materials, actions, inputs, code, engineer=False)


def _section(
    b_mm: float, h_mm: float, inputs: DetailingInputs, count: int, bar_mm: float
) -> ColumnSection | None:
    try:
        return ColumnSection(b_mm, h_mm, inputs.cover_mm, inputs.link_diameter_mm, count, bar_mm)
    except DesignInputError:
        return None


def _detailing(
    section: ColumnSection,
    materials: ColumnMaterials,
    actions: ColumnActions,
    inputs: DetailingInputs,
    code: BS8110,
    engineer: bool,
) -> tuple[tuple[CalcStep, ...], ColumnLinks]:
    ctx = DetailingContext(f"column.{actions.column_id}.detailing.{actions.storey_id}", code, "")
    label = bars_label(section, materials, inputs)
    return check_column_detailing(ctx, section, materials, inputs, label, engineer)


def _design(
    section: ColumnSection,
    materials: ColumnMaterials,
    actions: ColumnActions,
    inputs: DetailingInputs,
    code: BS8110,
    engineer: bool,
) -> BS8110ColumnSectionDesign:
    design = design_column(section, materials, actions, code)
    steps, links = _detailing(section, materials, actions, inputs, code, engineer)
    label = bars_label(section, materials, inputs)
    return BS8110ColumnSectionDesign(section, design, steps, links, label, engineer)


def check_column_detailing(
    ctx: DetailingContext,
    section: ColumnSection,
    materials: ColumnMaterials,
    inputs: DetailingInputs,
    label: str,
    engineer: bool = False,
) -> tuple[tuple[CalcStep, ...], ColumnLinks]:
    s, phi = section, section.bar_mm
    pct = 100 * s.steel_area_mm2 / s.gross_area_mm2
    note = "engineer's arrangement, checked below" if engineer else "smallest Asc that passes"
    steps = [
        ctx.step(
            "bars",
            "Longitudinal bars",
            f.COLUMN_BARS_CLAUSE,
            f"{label}: {note}",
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
            f.COLUMN_BARS_CLAUSE,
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
            f.COLUMN_MIN_STEEL_TABLE,
            "100 Asc/Ac ≥ 0.4",
            "100 × {asc} / {ac}",
            {"asc": s.steel_area_mm2, "ac": s.gross_area_mm2},
            pct,
            "%",
            limit=f.COLUMN_MIN_STEEL_PCT,
            comparator=">=",
        ),
        ctx.step(
            "steel_max",
            "Maximum longitudinal steel (vertically cast)",
            f.COLUMN_MAX_STEEL_CLAUSE,
            "100 Asc/Ac ≤ 6",
            "100 × {asc} / {ac}",
            {"asc": s.steel_area_mm2, "ac": s.gross_area_mm2},
            pct,
            "%",
            limit=f.COLUMN_MAX_STEEL_PCT,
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
                f.MIN_SPACING_CLAUSE,
                "clear ≥ max(hagg + 5, φ)",
                "({L} - 2 × {e}) / ({n} - 1) - {phi}",
                {"L": length, "e": s.edge_mm, "n": count, "phi": phi},
                clear,
                "mm",
                limit=clear_min,
                comparator=">=",
            )
        )
    links = _links(section, inputs)
    steps += _link_steps(ctx, section, inputs, links)
    tension = BarArrangement(s.bar_count, phi)
    cover_steps(ctx, steps, materials.fcu_MPa, inputs, tension, None)
    return tuple(steps), links


def _restrained(count: int, length_mm: float, edge_mm: float) -> int:
    """Bars on one face restrained by a link: corners and each alternate bar, then any bar
    more than 150 mm (centre to centre) from a restrained bar (cl. 3.12.7.2)."""
    pitch = (length_mm - 2 * edge_mm) / (count - 1)
    held = {i for i in range(count) if i % 2 == 0} | {count - 1}
    for i in range(count):
        if min(abs(i - j) for j in held) * pitch > f.COLUMN_RESTRAINT_MAX_MM:
            held.add(i)
    return len(held)


def _links(section: ColumnSection, inputs: DetailingInputs) -> ColumnLinks:
    s = section
    along_b, along_h = BARS_PER_FACE[s.bar_count]
    step = LINK_SPACING_STEP_MM
    spacing = math.floor(f.COLUMN_LINK_SPACING_RATIO * s.bar_mm / step) * step
    return ColumnLinks(
        inputs.link_diameter_mm,
        spacing,
        _restrained(along_b, s.b_mm, s.edge_mm),
        _restrained(along_h, s.h_mm, s.edge_mm),
    )


def _link_steps(
    ctx: DetailingContext, section: ColumnSection, inputs: DetailingInputs, links: ColumnLinks
) -> list[CalcStep]:
    phi = section.bar_mm
    link_min = max(f.COLUMN_LINK_BAR_RATIO * phi, f.COLUMN_LINK_MIN_MM)
    along_b, along_h = BARS_PER_FACE[section.bar_count]
    return [
        ctx.step(
            "link_size",
            "Link size",
            f.COLUMN_LINKS_CLAUSE,
            "φlink ≥ max(φ/4, 6)",
            "φ = {phi}",
            {"phi": phi},
            inputs.link_diameter_mm,
            "mm",
            limit=link_min,
            comparator=">=",
        ),
        ctx.step(
            "link_spacing",
            "Link spacing",
            f.COLUMN_LINKS_CLAUSE,
            "sv ≤ 12 φ, rounded down to 25 mm",
            "12 × {phi}",
            {"phi": phi},
            links.spacing_mm,
            "mm",
            limit=f.COLUMN_LINK_SPACING_RATIO * phi,
            comparator="<=",
        ),
        ctx.step(
            "restraint",
            "Bars restrained by links",
            f.COLUMN_RESTRAINT_CLAUSE,
            "every corner and each alternate bar; no bar more than 150 mm from a restrained bar",
            "",
            {},
            f"b faces {links.legs_b} of {along_b} bars, h faces {links.legs_h} of {along_h}"
            f": links {links.label}",
            "-",
        ),
    ]
