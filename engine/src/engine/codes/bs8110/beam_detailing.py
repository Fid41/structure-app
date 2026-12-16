"""BS 8110-1 beam detailing and bar selection (spec 04 step 3b, unit 2.5b).

Checks one face of one section. Every quantity is a CalcStep in group "detailing".

- Minimum tension steel (Table 3.25): rectangular; flanged with the web in tension
  (by bw/b); flanged with the flange in tension (T or L). Minimum compression steel
  where compression steel is required.
- Bar selection (`engine.detailing.bars`) for max(As,req, As,min): one layer of one size,
  then one layer of two sizes, then two layers (tension only; spec 18 step 4). Two layers:
  vertical gap (the layer gap setting) ≥ 2 hagg / 3 (cl. 3.12.11.1, VERIFY).
- Maximum steel: As and As' each ≤ 4 % of the gross section (cl. 3.12.6.1).
- Clear spacing ≥ max(hagg + 5, φ) (cl. 3.12.11.1); tension bars ≤ Table 3.28 value.
- Cover is the engineer's input and is only checked. "1997 original": the grade is
  permitted for the exposure and cover ≥ Table 3.3. "Amd 3 (2007)": durability is per
  BS 8500 (VERIFY), not automated yet, so an info step is emitted. Both editions: cover
  to the main bars ≥ bar size. Fire (Table 3.4) later.

Bars sit inside the links within the web width b. fy must be 250, 410 or 460: fy 500 values
are not confirmed yet (VERIFY).
"""

import math
import re
from dataclasses import dataclass
from typing import Literal

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.types import Comparator, ResultStatus, status_from_steps
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.beam import BeamMaterials, BeamSection, Face
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.edition import BS8110Edition
from engine.design.errors import DesignInputError
from engine.detailing.bars import (
    BAR_DIAMETERS_MM,
    DEFAULT_BAR_MARK,
    DEFAULT_LAYER_GAP_MM,
    DEFAULT_MIN_MAIN_BAR_MM,
    SELECTION_RULE_TEXT,
    BarArrangement,
    BarMark,
    SpacingLimits,
    require_bar_mark,
    select_bars,
)

GROUP = "detailing"
Exposure = Literal["mild", "moderate", "severe", "very_severe", "most_severe"]
_LOCATION = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class DetailingInputs:
    """Cover to the links, link diameter and maximum aggregate size, all in mm.
    `min_main_bar_mm`: bar selection never picks a smaller main bar (founder setting,
    default Y12)."""

    cover_mm: float
    link_diameter_mm: float
    aggregate_mm: float
    exposure: Exposure
    min_main_bar_mm: float = DEFAULT_MIN_MAIN_BAR_MM
    bar_mark: BarMark = DEFAULT_BAR_MARK
    # bar selection and bar suggestions never pick a larger main bar (spec 18 setting)
    max_main_bar_mm: float = BAR_DIAMETERS_MM[-1]
    # clear gap between two layers of tension bars (Beam detailing setting, spec 18 step 4)
    layer_gap_mm: float = DEFAULT_LAYER_GAP_MM

    def __post_init__(self) -> None:
        require_bar_mark(self.bar_mark)
        names = ("cover_mm", "link_diameter_mm", "aggregate_mm", "min_main_bar_mm", "layer_gap_mm")
        for name in names:
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise DesignInputError(f"{name} must be a positive finite number, got {value!r}")
        if self.exposure not in f.NOMINAL_COVER_MM:
            raise DesignInputError(f"unknown exposure {self.exposure!r}")


@dataclass(frozen=True)
class DetailingResult:
    """Chosen bars. `as_design_mm2` = max(As from flexure, As,min). `tension_bars` is None
    when no arrangement fits; `compression_bars` is None when no compression steel is
    required (or none fits)."""

    steps: tuple[CalcStep, ...]
    as_design_mm2: float
    tension_bars: BarArrangement | None
    compression_bars: BarArrangement | None

    @property
    def as_prov_mm2(self) -> float:
        return 0.0 if self.tension_bars is None else self.tension_bars.area_mm2

    @property
    def as2_prov_mm2(self) -> float:
        return 0.0 if self.compression_bars is None else self.compression_bars.area_mm2

    @property
    def status(self) -> ResultStatus:
        return status_from_steps(self.steps)


@dataclass(frozen=True)
class DetailingContext:
    prefix: str
    code: BS8110
    bar_prefix: str

    def step(
        self,
        key: str,
        title: str,
        clause_ref: str,
        formula: str,
        template: str,
        values: dict[str, float],
        value: float | str,
        unit: str,
        limit: float | None = None,
        comparator: Comparator | None = None,
    ) -> CalcStep:
        return trace.step(
            id=f"{self.prefix}.{key}",
            group=GROUP,
            title=title,
            clause=self.code.clause(clause_ref),
            formula=formula,
            template=template,
            values=values,
            value=value,
            unit=unit,
            limit=limit,
            comparator=comparator,
        )


def check_detailing(
    *,
    element_id: str,
    location: str,
    face: Face,
    section: BeamSection,
    materials: BeamMaterials,
    inputs: DetailingInputs,
    as_req_mm2: float,
    as2_req_mm2: float,
    code: BS8110,
    tension_bars: BarArrangement | None = None,
) -> DetailingResult:
    """Detailing of the bars on one face. Step ids are `beam.{element_id}.detailing.{location}.…`.

    `as_req_mm2` / `as2_req_mm2` come from flexure; `face` is the tension face's moment
    sense (sagging: bottom bars in tension). `tension_bars` replaces the automatic
    selection with the engineer's arrangement, which is then checked like any other
    (used to verify bar suggestions, unit 2.6)."""
    steel_class = _validate(element_id, location, face, materials, as_req_mm2, as2_req_mm2)
    prefix = "R" if steel_class == "mild" else inputs.bar_mark
    ctx = DetailingContext(f"beam.{element_id}.{GROUP}.{location}", code, prefix)
    width = section.b_mm - 2 * inputs.cover_mm - 2 * inputs.link_diameter_mm
    if width <= 0:
        raise DesignInputError("bars do not fit: b - 2 × cover - 2 × link diameter must be > 0")
    gross = _gross_area_mm2(section)
    steps: list[CalcStep] = []

    as_min = _min_tension(ctx, steps, face, section, steel_class)
    max_clear = f.MAX_CLEAR_MM_BY_STEEL_CLASS[steel_class]
    tension = _face_bars(
        ctx, steps, "", "tension", as_req_mm2, as_min, section, inputs, max_clear, tension_bars
    )
    _max_steel(ctx, steps, "as_max", "As", tension, gross)

    compression = None
    if as2_req_mm2 > 0:
        as2_min = _min_compression(ctx, steps, face, section)
        compression = _face_bars(
            ctx, steps, "2", "compression", as2_req_mm2, as2_min, section, inputs, None
        )
        _max_steel(ctx, steps, "as2_max", "As'", compression, gross)

    cover_steps(ctx, steps, materials.fcu_MPa, inputs, tension, compression)
    return DetailingResult(tuple(steps), max(as_req_mm2, as_min), tension, compression)


def _validate(
    element_id: str,
    location: str,
    face: str,
    materials: BeamMaterials,
    as_req_mm2: float,
    as2_req_mm2: float,
) -> str:
    if not element_id.strip():
        raise DesignInputError("element_id must not be empty")
    if not _LOCATION.match(location):
        raise DesignInputError(f"location must be letters, digits, '_' or '-', got {location!r}")
    if face not in ("sagging", "hogging"):
        raise DesignInputError(f"face must be 'sagging' or 'hogging', got {face!r}")
    if not math.isfinite(as_req_mm2) or as_req_mm2 < 0:
        raise DesignInputError(f"as_req_mm2 must be finite and ≥ 0, got {as_req_mm2!r}")
    if not math.isfinite(as2_req_mm2) or as2_req_mm2 < 0:
        raise DesignInputError(f"as2_req_mm2 must be finite and ≥ 0, got {as2_req_mm2!r}")
    steel_class = f.STEEL_CLASS_BY_FY.get(materials.fy_MPa)
    if steel_class is None:
        raise DesignInputError(
            "detailing supports fy 250, 410 or 460 N/mm² (Table 3.25 / 3.28), "
            f"got {materials.fy_MPa}"
        )
    return steel_class


def _gross_area_mm2(section: BeamSection) -> float:
    gross = section.b_mm * section.h_mm
    if section.flange is not None:
        gross += (section.flange.bf_mm - section.b_mm) * section.flange.hf_mm
    return gross


def _min_tension(
    ctx: DetailingContext, steps: list[CalcStep], face: Face, section: BeamSection, steel_class: str
) -> float:
    b, h, flange = section.b_mm, section.h_mm, section.flange
    if flange is None:
        pct, case = f.MIN_TENSION_PCT_RECTANGULAR[steel_class], "rectangular"
    elif face == "sagging":
        narrow = b / flange.bf_mm < f.FLANGED_WEB_RATIO_MIN_STEEL
        table = f.MIN_TENSION_PCT_WEB_NARROW if narrow else f.MIN_TENSION_PCT_WEB_WIDE
        pct = table[steel_class]
        case = f"web in tension, bw/b {'<' if narrow else '≥'} 0.4"
    else:
        table = f.MIN_TENSION_PCT_FLANGE_T if flange.kind == "T" else f.MIN_TENSION_PCT_FLANGE_L
        pct, case = table[steel_class], f"{flange.kind}-beam flange in tension"
    as_min = pct / 100 * b * h
    steps.append(
        ctx.step(
            "as_min",
            "Minimum tension steel",
            f.MIN_STEEL_TABLE,
            f"As,min = {pct:g} % × b h ({case})",
            f"As,min = {pct:g} / 100 × {{b}} × {{h}}",
            {"b": b, "h": h},
            as_min,
            "mm²",
        )
    )
    return as_min


def _min_compression(
    ctx: DetailingContext, steps: list[CalcStep], face: Face, section: BeamSection
) -> float:
    flange = section.flange
    if flange is not None and face == "sagging":
        pct, w, d, case = f.MIN_COMPRESSION_PCT_FLANGE, flange.bf_mm, flange.hf_mm, "bf hf, flange"
    elif flange is not None:
        pct, w, d, case = f.MIN_COMPRESSION_PCT_WEB, section.b_mm, section.h_mm, "bw h, web"
    else:
        pct, w, d, case = f.MIN_COMPRESSION_PCT_RECTANGULAR, section.b_mm, section.h_mm, "b h"
    as2_min = pct / 100 * w * d
    steps.append(
        ctx.step(
            "as2_min",
            "Minimum compression steel",
            f.MIN_STEEL_TABLE,
            f"As',min = {pct:g} % × {case}",
            f"As',min = {pct:g} / 100 × {{w}} × {{d}}",
            {"w": w, "d": d},
            as2_min,
            "mm²",
        )
    )
    return as2_min


def _face_bars(
    ctx: DetailingContext,
    steps: list[CalcStep],
    tag: str,
    role: str,
    as_flexure_mm2: float,
    as_min_mm2: float,
    section: BeamSection,
    inputs: DetailingInputs,
    max_clear_mm: float | None,
    chosen: BarArrangement | None = None,
) -> BarArrangement | None:
    """Select bars for one face (or take `chosen`) and emit design area, bars, As,prov and
    spacing steps."""
    symbol = "As'" if tag else "As"
    as_design_mm2 = max(as_flexure_mm2, as_min_mm2)
    width = section.b_mm - 2 * inputs.cover_mm - 2 * inputs.link_diameter_mm

    def limits(diameter_mm: float) -> SpacingLimits:
        return SpacingLimits(min_clear_mm(diameter_mm, inputs.aggregate_mm), max_clear_mm)

    cover_bar = inputs.cover_mm + inputs.link_diameter_mm  # cover to main bars ≥ φ
    max_bar = min(cover_bar, inputs.max_main_bar_mm)
    gap_min = f.LAYER_GAP_AGGREGATE_FACTOR * inputs.aggregate_mm
    bars = chosen or select_bars(
        as_req_mm2=as_design_mm2,
        available_width_mm=width,
        web_width_mm=section.b_mm,
        limits=limits,
        min_diameter_mm=inputs.min_main_bar_mm,
        max_diameter_mm=max_bar,
        mixed=not tag,
        second_layer=None if tag else lambda _: inputs.layer_gap_mm >= gap_min,
    )
    sizes = [d for d in BAR_DIAMETERS_MM if inputs.min_main_bar_mm <= d <= max_bar]
    size_range = (
        f"{ctx.bar_prefix}{sizes[0]:g}-{ctx.bar_prefix}{sizes[-1]:g}" if sizes else "no stock size"
    )
    cover_limit = (
        f" and ≤ c + φlink = {max_bar:g} mm (cover)"
        if cover_bar == max_bar < BAR_DIAMETERS_MM[-1]
        else f" and ≤ {ctx.bar_prefix}{max_bar:g} (largest main bar setting)"
        if max_bar < BAR_DIAMETERS_MM[-1]
        else ""
    )
    rule = (
        "engineer's arrangement, checked below"
        if chosen
        else (
            f"one layer, one size ≥ {inputs.min_main_bar_mm:g} mm{cover_limit}, "
            f"{SELECTION_RULE_TEXT}"
        )
    )
    steps.append(
        ctx.step(
            f"as{tag}_design",
            f"{role.capitalize()} steel for bar selection",
            f.MIN_STEEL_TABLE,
            f"{symbol},req = max({symbol} from flexure, {symbol},min)",
            "max({req}, {min})",
            {"req": as_flexure_mm2, "min": as_min_mm2},
            as_design_mm2,
            "mm²",
        )
    )
    if bars is None:
        steps.append(
            ctx.step(
                f"as{tag}_prov",
                f"{role.capitalize()} steel provided",
                f.MIN_SPACING_CLAUSE,
                f"no arrangement of {size_range} fits within b; {symbol},prov ≥ {symbol},req",
                "inside width {w} mm: none fits",
                {"w": width},
                0.0,
                "mm²",
                limit=as_design_mm2,
                comparator=">=",
            )
        )
        return None
    if not chosen and not bars.is_simple:
        rule += "; one layer of one size does not fit: two sizes in a layer, then two layers"
    clear = bars.clear_spacing_mm(width)
    steps += [
        ctx.step(
            f"bars{tag}",
            f"{role.capitalize()} bars",
            f.MIN_SPACING_CLAUSE,
            rule,
            bars.label(ctx.bar_prefix),
            {},
            bars.label(ctx.bar_prefix),
            "",
        ),
        ctx.step(
            f"as{tag}_prov",
            f"{role.capitalize()} steel provided",
            f.MIN_STEEL_TABLE,
            f"{symbol},prov = {'n' if bars.is_simple else 'Σ n'} π φ² / 4 ≥ {symbol},req",
            bars.area_text(),
            {},
            bars.area_mm2,
            "mm²",
            limit=as_design_mm2,
            comparator=">=",
        ),
        *_spacing_steps(ctx, f"spacing{tag}_min", role, section, inputs, bars),
    ]
    if bars.layer2 is not None:
        steps += [
            *_spacing_steps(
                ctx, "spacing_min_layer2", "second-layer", section, inputs, bars.layer2
            ),
            ctx.step(
                "layer_gap",
                "Clear gap between layers",
                f.MIN_SPACING_CLAUSE,
                "gap (layer gap setting) ≥ 2 hagg / 3, bars vertically in line",
                "gap {g}, min 2 × {a} / 3",
                {"g": inputs.layer_gap_mm, "a": inputs.aggregate_mm},
                inputs.layer_gap_mm,
                "mm",
                limit=gap_min,
                comparator=">=",
            ),
        ]
    if max_clear_mm is not None:
        steps.append(
            ctx.step(
                f"spacing{tag}_max",
                f"Clear spacing of {role} bars (maximum)",
                f.MAX_SPACING_TABLE,
                "s ≤ Table 3.28 value (0 % redistribution)",
                "s = {s}, max {smax}",
                {"s": clear, "smax": max_clear_mm},
                clear,
                "mm",
                limit=max_clear_mm,
                comparator="<=",
            )
        )
    return bars


def min_clear_mm(diameter_mm: float, aggregate_mm: float) -> float:
    return max(aggregate_mm + f.MIN_CLEAR_AGGREGATE_EXTRA_MM, diameter_mm)


def _spacing_steps(
    ctx: DetailingContext,
    key: str,
    role: str,
    section: BeamSection,
    inputs: DetailingInputs,
    bars: BarArrangement,
) -> list[CalcStep]:
    """Clear spacing of one layer, the larger bar setting the minimum (VERIFY with mixed
    sizes)."""
    width = section.b_mm - 2 * inputs.cover_mm - 2 * inputs.link_diameter_mm
    min_clear = min_clear_mm(bars.diameter_mm, inputs.aggregate_mm)
    common = {"b": section.b_mm, "c": inputs.cover_mm, "pl": inputs.link_diameter_mm}
    if bars.extra_count:
        formula = "s = (b - 2c - 2φlink - Σφ) / (n - 1) ≥ max(hagg + 5, φ)"
        template = "({b} - 2 × {c} - 2 × {pl} - {sum}) / ({n} - 1), min {smin}"
        values = {**common, "sum": bars.count * bars.diameter_mm + bars.extra_count * bars.extra_mm}
    else:
        formula = "s = (b - 2c - 2φlink - nφ) / (n - 1) ≥ max(hagg + 5, φ)"
        template = "({b} - 2 × {c} - 2 × {pl} - {n} × {phi}) / ({n} - 1), min {smin}"
        values = {**common, "phi": bars.diameter_mm}
    return [
        ctx.step(
            key,
            f"Clear spacing of {role} bars (minimum)",
            f.MIN_SPACING_CLAUSE,
            formula,
            template,
            {**values, "n": bars.bars, "smin": min_clear},
            bars.clear_spacing_mm(width),
            "mm",
            limit=min_clear,
            comparator=">=",
        )
    ]


def _max_steel(
    ctx: DetailingContext,
    steps: list[CalcStep],
    key: str,
    symbol: str,
    bars: BarArrangement | None,
    gross_mm2: float,
) -> None:
    if bars is None:
        return
    as_max = f.MAX_STEEL_PCT / 100 * gross_mm2
    steps.append(
        ctx.step(
            key,
            f"Maximum steel {symbol}",
            f.MAX_STEEL_CLAUSE,
            f"{symbol},prov ≤ 4 % Ac (gross section)",
            f"{symbol},prov = {{a}}, 0.04 × {{ac}} = {{amax}}",
            {"a": bars.area_mm2, "ac": gross_mm2, "amax": as_max},
            bars.area_mm2,
            "mm²",
            limit=as_max,
            comparator="<=",
        )
    )


def cover_steps(
    ctx: DetailingContext,
    steps: list[CalcStep],
    fcu_MPa: float,
    inputs: DetailingInputs,
    tension: BarArrangement | None,
    compression: BarArrangement | None,
) -> None:
    if BS8110Edition(ctx.code.edition) == BS8110Edition.AMD3_2007:
        _durability_bs8500(ctx, steps)
    else:
        _durability_table_3_3(ctx, steps, fcu_MPa, inputs)
    sizes = [b.largest_mm for b in (tension, compression) if b is not None]
    if sizes:
        main = max(sizes)
        to_main = inputs.cover_mm + inputs.link_diameter_mm
        steps.append(
            ctx.step(
                "cover_bar",
                "Cover to main bars not less than bar size",
                f.COVER_BAR_SIZE_CLAUSE,
                "c + φlink ≥ φ",
                "{c} + {pl}, φ = {phi}",
                {"c": inputs.cover_mm, "pl": inputs.link_diameter_mm, "phi": main},
                to_main,
                "mm",
                limit=main,
                comparator=">=",
            )
        )


def _durability_bs8500(ctx: DetailingContext, steps: list[CalcStep]) -> None:
    """Amd 3 refers durability to BS 8500 (VERIFY); not automated, so an info step."""
    steps.append(
        ctx.step(
            "durability",
            "Durability (cover and grade)",
            f.COVER_BS8500_CLAUSE,
            "Durability per BS 8500: check cover and grade (not automated yet)",
            "Table 3.3 not applied under Amd 3",
            {},
            "check per BS 8500",
            "",
        )
    )


def _durability_table_3_3(
    ctx: DetailingContext, steps: list[CalcStep], fcu_MPa: float, inputs: DetailingInputs
) -> None:
    """Original 1997 printing: grade permitted for the exposure, then cover ≥ Table 3.3."""
    table = f.NOMINAL_COVER_MM[inputs.exposure]
    min_grade = min(table)
    exposure = inputs.exposure.replace("_", " ")
    if fcu_MPa >= min_grade:
        template = "fcu = {fcu} ≥ C{g}"
    else:
        template = f"fcu = {{fcu}} < C{{g}}: grade not permitted for {exposure} exposure"
    steps.append(
        ctx.step(
            "grade_exposure",
            "Concrete grade for the exposure",
            f.COVER_TABLE,
            f"fcu ≥ lowest grade in Table 3.3 for {exposure} exposure",
            template,
            {"fcu": fcu_MPa, "g": min_grade},
            fcu_MPa,
            "MPa",
            limit=min_grade,
            comparator=">=",
        )
    )
    if fcu_MPa < min_grade:
        return
    grade = max(g for g in f.COVER_GRADES_MPa if g <= fcu_MPa and g in table)
    template = "c = {c}, Table 3.3: {cmin}"
    if inputs.cover_mm < table[grade]:
        # No suggestion is made for cover (founder, 2026-11-12): the step states the fix.
        template = (
            f"Cover {{c}} mm < {{cmin}} mm required (Table 3.3, {exposure}, C{grade:g}): "
            "increase cover to ≥ {cmin} mm or use a higher grade"
        )
    steps.append(
        ctx.step(
            "cover_durability",
            "Nominal cover for durability",
            f.COVER_TABLE,
            f"c ≥ Table 3.3 value ({exposure}, C{grade:g})",
            template,
            {"c": inputs.cover_mm, "cmin": table[grade]},
            inputs.cover_mm,
            "mm",
            limit=table[grade],
            comparator=">=",
        )
    )
