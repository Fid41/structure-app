"""EN 1992-1-1 beam detailing and bar selection (spec 07 step 3b, unit 2.9).

Checks one face of one section. Every quantity is a CalcStep in group "detailing".

- As,min = max(0.26 fctm/fyk, 0.0013) bt d, fctm = 0.30 fck^(2/3) (cl. 9.2.1.1(1),
  Table 3.1). bt: b; bw for a flanged section in sagging and, for now, in hogging (founder:
  a literal bt = bf with the flange in tension gives unrealistic minima; VERIFY).
- Bars (`engine.detailing.bars`) for max(As, As,min): one layer of one size, then one
  layer of two sizes, then two layers (tension only; spec 18 step 4), the vertical gap (the
  layer gap setting) ≥ max(φ, dg + 5, 20 mm) (cl. 8.2(2), VERIFY); compression bars for
  As2, one layer (EC2 sets no minimum compression steel for beams).
- Crack control and the maximum spacing use the layer nearest the tension face.
- Clear spacing ≥ max(φ, dg + 5, 20 mm) (cl. 8.2(2)).
- Crack control (tension bars, cl. 7.3.3(2), Table 7.3N, wk 0.3 mm): σs = fyd × ratio ×
  As,req/As,prov, ratio = (Gk + ψ2 Qk)/(γG Gk + γQ Qk) from the caller; centre spacing ≤
  the table value. Bar selection uses σs at As,prov = As,req (the highest σs), so a
  selected arrangement always meets the check.
- As and As2 ≤ 0.04 Ac (cl. 9.2.1.1(3)).
- Cover (cl. 4.4.1): the engineer's input, only checked. c + φlink ≥ φ + Δcdev (bond) and
  c ≥ max(φlink, 10) + Δcdev; durability (cmin,dur, BS 8500) is an info step for now.

Bars sit inside the links within the web width bw. fyk must be 400-600 MPa.
"""

import itertools
import math
import re
from dataclasses import dataclass

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.types import Comparator, ResultStatus, status_from_steps
from engine.codes.base import GammaMPurpose
from engine.codes.ec2 import factors as f
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.design.beam_geometry import BeamSection, Face, gross_area_mm2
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
_LOCATION = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class EC2DetailingInputs:
    """Nominal cover to the links, link diameter and maximum aggregate size dg, in mm.
    `min_main_bar_mm`: smallest main bar chosen (founder default Y12). `delta_c_dev_mm`:
    allowance for deviation Δcdev (cl. 4.4.1.3). `bar_mark`: label letter (Y, H or T)."""

    cover_mm: float
    link_diameter_mm: float
    aggregate_mm: float
    min_main_bar_mm: float = DEFAULT_MIN_MAIN_BAR_MM
    delta_c_dev_mm: float = f.DELTA_C_DEV_DEFAULT_MM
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
        if not math.isfinite(self.delta_c_dev_mm) or self.delta_c_dev_mm < 0:
            raise DesignInputError(f"delta_c_dev_mm must be ≥ 0, got {self.delta_c_dev_mm!r}")


@dataclass(frozen=True)
class EC2DetailingResult:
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
    code: EC2
    inputs: EC2DetailingInputs
    section: BeamSection
    fyd_MPa: float

    def step(
        self,
        key: str,
        title: str,
        clause: str,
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
            clause=clause,
            formula=formula,
            template=template,
            values=values,
            value=value,
            unit=unit,
            limit=limit,
            comparator=comparator,
        )

    def en1992(self, ref: str) -> str:
        return self.code.clause_en1992(ref)

    @property
    def inside_width_mm(self) -> float:
        return self.section.b_mm - 2 * self.inputs.cover_mm - 2 * self.inputs.link_diameter_mm


def check_detailing(
    *,
    element_id: str,
    location: str,
    face: Face,
    section: BeamSection,
    materials: EC2BeamMaterials,
    inputs: EC2DetailingInputs,
    as_req_mm2: float,
    as2_req_mm2: float,
    quasi_permanent_ratio: float,
    code: EC2,
    tension_bars: BarArrangement | None = None,
) -> EC2DetailingResult:
    """Detailing of the bars on one face. Step ids are `beam.{element_id}.detailing.{location}.…`.

    `as_req_mm2` / `as2_req_mm2` come from flexure. `quasi_permanent_ratio` is
    (Gk + ψ2 Qk)/(γG Gk + γQ Qk) for the steel stress in crack control. `tension_bars`
    replaces the automatic selection with the engineer's arrangement, then checked."""
    _validate(element_id, location, face, materials, as_req_mm2, as2_req_mm2)
    if not math.isfinite(quasi_permanent_ratio) or not 0 < quasi_permanent_ratio <= 1:
        raise DesignInputError(
            f"quasi_permanent_ratio must be in (0, 1], got {quasi_permanent_ratio!r}"
        )
    fyd = materials.fyk_MPa / code.gamma_m(GammaMPurpose.STEEL)
    ctx = DetailingContext(f"beam.{element_id}.{GROUP}.{location}", code, inputs, section, fyd)
    if ctx.inside_width_mm <= 0:
        raise DesignInputError("bars do not fit: b - 2 × cover - 2 × link diameter must be > 0")
    gross = gross_area_mm2(section)
    steps: list[CalcStep] = []

    as_min = _min_tension(ctx, steps, face, materials)
    as_design = max(as_req_mm2, as_min)
    selection_sigma = fyd * quasi_permanent_ratio  # σs at As,prov = As,req
    steps.append(
        ctx.step(
            "as_design",
            "Tension steel for bar selection",
            ctx.en1992(f.CL_9_2_1_1_MIN),
            "As,req = max(As from flexure, As,min)",
            "max({req}, {min})",
            {"req": as_req_mm2, "min": as_min},
            as_design,
            "mm²",
        )
    )
    tension = _face_bars(ctx, steps, "", "tension", as_design, selection_sigma, tension_bars)
    if tension is not None:
        _crack_control(ctx, steps, tension, as_design, quasi_permanent_ratio)
        _max_steel(ctx, steps, "as_max", "As", tension, gross)

    compression = None
    if as2_req_mm2 > 0:
        compression = _face_bars(ctx, steps, "2", "compression", as2_req_mm2, None)
        if compression is not None:
            _max_steel(ctx, steps, "as2_max", "As2", compression, gross)

    cover_steps(ctx, steps, tension, compression)
    return EC2DetailingResult(tuple(steps), as_design, tension, compression)


def _validate(
    element_id: str,
    location: str,
    face: str,
    materials: EC2BeamMaterials,
    as_req_mm2: float,
    as2_req_mm2: float,
) -> None:
    if not element_id.strip():
        raise DesignInputError("element_id must not be empty")
    if not _LOCATION.match(location):
        raise DesignInputError(f"location must be letters, digits, '_' or '-', got {location!r}")
    if face not in ("sagging", "hogging"):
        raise DesignInputError(f"face must be 'sagging' or 'hogging', got {face!r}")
    for name, value in (("as_req_mm2", as_req_mm2), ("as2_req_mm2", as2_req_mm2)):
        if not math.isfinite(value) or value < 0:
            raise DesignInputError(f"{name} must be finite and ≥ 0, got {value!r}")
    if not f.FYK_MIN_MPa <= materials.fyk_MPa <= f.FYK_MAX_MPa:
        raise DesignInputError(
            f"detailing supports fyk 400-600 N/mm² (EN 1992-1-1 Annex C), got {materials.fyk_MPa}"
        )


def _min_tension(
    ctx: DetailingContext, steps: list[CalcStep], face: Face, materials: EC2BeamMaterials
) -> float:
    section = ctx.section
    if section.flange is None:
        bt, width = section.b_mm, "b (rectangular)"
    elif face == "sagging":
        bt, width = section.b_mm, "bw (flange in compression)"
    else:
        bt, width = section.b_mm, "bw (flange in tension; bt = bf open, VERIFY)"
    fck, fyk, d = materials.fck_MPa, materials.fyk_MPa, section.d_mm
    fctm: float = f.FCTM_COEFF * fck ** (2 / 3)
    ratio = max(f.AS_MIN_FCTM_COEFF * fctm / fyk, f.AS_MIN_RATIO)
    as_min = ratio * bt * d
    steps += [
        ctx.step(
            "fctm",
            "Mean tensile strength of concrete",
            ctx.en1992(f.CL_TABLE_3_1),
            "fctm = 0.30 fck^(2/3)",
            "fctm = 0.30 × {fck}^(2/3)",
            {"fck": fck},
            fctm,
            "MPa",
        ),
        ctx.step(
            "as_min",
            "Minimum tension steel",
            ctx.en1992(f.CL_9_2_1_1_MIN),
            f"As,min = max(0.26 fctm/fyk, 0.0013) bt d, bt = {width}",
            "max(0.26 × {fctm} / {fyk}, 0.0013) × {bt} × {d}",
            {"fctm": fctm, "fyk": fyk, "bt": bt, "d": d},
            as_min,
            "mm²",
        ),
    ]
    return as_min


def min_clear_mm(diameter_mm: float, aggregate_mm: float) -> float:
    return max(f.MIN_CLEAR_K1 * diameter_mm, aggregate_mm + f.MIN_CLEAR_K2_MM, f.MIN_CLEAR_ABS_MM)


def crack_spacing_mm(sigma_s_MPa: float) -> float | None:
    """Table 7.3N (wk 0.3 mm) maximum centre spacing, linear between rows; None above
    the last row."""
    table = f.CRACK_SPACING_WK_0_3
    if sigma_s_MPa <= table[0][0]:
        return table[0][1]
    for (s0, w0), (s1, w1) in itertools.pairwise(table):
        if sigma_s_MPa <= s1:
            return w0 + (w1 - w0) * (sigma_s_MPa - s0) / (s1 - s0)
    return None


def _face_bars(
    ctx: DetailingContext,
    steps: list[CalcStep],
    tag: str,
    role: str,
    as_design_mm2: float,
    selection_sigma_MPa: float | None,
    chosen: BarArrangement | None = None,
) -> BarArrangement | None:
    """Select bars for one face (or take `chosen`) and emit bars, As,prov and minimum
    spacing steps. `selection_sigma_MPa` adds the crack-control limit to the selection."""
    inputs, symbol, width = ctx.inputs, f"As{tag}", ctx.inside_width_mm
    mark = inputs.bar_mark

    def limits(diameter_mm: float) -> SpacingLimits:
        max_clear = None
        if selection_sigma_MPa is not None:
            spacing = crack_spacing_mm(selection_sigma_MPa)
            max_clear = -1.0 if spacing is None else spacing - diameter_mm
        return SpacingLimits(min_clear_mm(diameter_mm, inputs.aggregate_mm), max_clear)

    def gap_min(diameter_mm: float) -> float:
        return min_clear_mm(diameter_mm, inputs.aggregate_mm)

    cover_bar = inputs.cover_mm + inputs.link_diameter_mm - inputs.delta_c_dev_mm  # bond cover
    max_bar = min(cover_bar, inputs.max_main_bar_mm)
    bars = chosen or select_bars(
        as_req_mm2=as_design_mm2,
        available_width_mm=width,
        web_width_mm=ctx.section.b_mm,
        limits=limits,
        min_diameter_mm=inputs.min_main_bar_mm,
        max_diameter_mm=max_bar,
        mixed=not tag,
        second_layer=None if tag else lambda phi: inputs.layer_gap_mm >= gap_min(phi),
    )
    if bars is None:
        sizes = [d for d in BAR_DIAMETERS_MM if inputs.min_main_bar_mm <= d <= max_bar]
        size_range = f"{mark}{sizes[0]:g}-{mark}{sizes[-1]:g}" if sizes else "no stock size"
        steps.append(
            ctx.step(
                f"as{tag}_prov",
                f"{role.capitalize()} steel provided",
                ctx.en1992(f.CL_8_2),
                f"no arrangement of {size_range} fits within bw; {symbol},prov ≥ {symbol},req",
                "inside width {w} mm: none fits",
                {"w": width},
                0.0,
                "mm²",
                limit=as_design_mm2,
                comparator=">=",
            )
        )
        return None
    cover_limit = (
        f" and ≤ c + φlink - Δcdev = {max_bar:g} mm (bond cover)"
        if cover_bar == max_bar < BAR_DIAMETERS_MM[-1]
        else f" and ≤ {mark}{max_bar:g} (largest main bar setting)"
        if max_bar < BAR_DIAMETERS_MM[-1]
        else ""
    )
    rule = (
        "engineer's arrangement, checked below"
        if chosen
        else f"one layer, one size ≥ {inputs.min_main_bar_mm:g} mm{cover_limit}, "
        f"{SELECTION_RULE_TEXT}"
    )
    if not chosen and not bars.is_simple:
        rule += "; one layer of one size does not fit: two sizes in a layer, then two layers"
    steps += [
        ctx.step(
            f"bars{tag}",
            f"{role.capitalize()} bars",
            ctx.en1992(f.CL_8_2),
            rule,
            bars.label(mark),
            {},
            bars.label(mark),
            "",
        ),
        ctx.step(
            f"as{tag}_prov",
            f"{role.capitalize()} steel provided",
            ctx.en1992(f.CL_9_2_1_1_MIN),
            f"{symbol},prov = {'n' if bars.is_simple else 'Σ n'} π φ² / 4 ≥ {symbol},req",
            bars.area_text(),
            {},
            bars.area_mm2,
            "mm²",
            limit=as_design_mm2,
            comparator=">=",
        ),
        _spacing_step(ctx, f"spacing{tag}_min", role, bars),
    ]
    if bars.layer2 is not None:
        gap = gap_min(bars.largest_mm)
        steps += [
            _spacing_step(ctx, "spacing_min_layer2", "second-layer", bars.layer2),
            ctx.step(
                "layer_gap",
                "Clear gap between layers",
                ctx.en1992(f.CL_8_2),
                "gap (layer gap setting) ≥ max(φ, dg + 5, 20), bars vertically in line",
                "gap {g}, min max({phi}, {a} + 5, 20)",
                {"g": inputs.layer_gap_mm, "phi": bars.largest_mm, "a": inputs.aggregate_mm},
                inputs.layer_gap_mm,
                "mm",
                limit=gap,
                comparator=">=",
            ),
        ]
    return bars


def _spacing_step(ctx: DetailingContext, key: str, role: str, bars: BarArrangement) -> CalcStep:
    """Clear spacing of one layer, the larger bar setting the minimum (VERIFY with mixed
    sizes)."""
    inputs = ctx.inputs
    min_clear = min_clear_mm(bars.diameter_mm, inputs.aggregate_mm)
    common = {"b": ctx.section.b_mm, "c": inputs.cover_mm, "pl": inputs.link_diameter_mm}
    if bars.extra_count:
        formula = "s = (bw - 2c - 2φlink - Σφ) / (n - 1) ≥ max(φ, dg + 5, 20)"
        template = "({b} - 2 × {c} - 2 × {pl} - {sum}) / ({n} - 1), min {smin}"
        values = {**common, "sum": bars.count * bars.diameter_mm + bars.extra_count * bars.extra_mm}
    else:
        formula = "s = (bw - 2c - 2φlink - nφ) / (n - 1) ≥ max(φ, dg + 5, 20)"
        template = "({b} - 2 × {c} - 2 × {pl} - {n} × {phi}) / ({n} - 1), min {smin}"
        values = {**common, "phi": bars.diameter_mm}
    return ctx.step(
        key,
        f"Clear spacing of {role} bars (minimum)",
        ctx.en1992(f.CL_8_2),
        formula,
        template,
        {**values, "n": bars.bars, "smin": min_clear},
        bars.clear_spacing_mm(ctx.inside_width_mm),
        "mm",
        limit=min_clear,
        comparator=">=",
    )


def _crack_control(
    ctx: DetailingContext,
    steps: list[CalcStep],
    bars: BarArrangement,
    as_req_mm2: float,
    ratio: float,
) -> None:
    sigma = ctx.fyd_MPa * ratio * as_req_mm2 / bars.area_mm2
    spacing = crack_spacing_mm(sigma)
    centre = bars.clear_spacing_mm(ctx.inside_width_mm) + bars.diameter_mm
    table = ctx.en1992(f.CL_7_3_3)
    if spacing is None:
        max_text, spacing_value = "σs = {s} > 360 N/mm²: no spacing satisfies the table", 0.0
    else:
        max_text, spacing_value = "Table 7.3N (wk = 0.3 mm) at σs = {s}", spacing
    steps += [
        ctx.step(
            "sigma_s",
            "Steel stress under quasi-permanent load",
            f"{table}; {f.CRACK_STRESS_REF}",
            "σs = fyd × (Gk + ψ2 Qk)/(γG Gk + γQ Qk) × As,req / As,prov",
            "σs = {fyd} × {r} × {req} / {prov}",
            {"fyd": ctx.fyd_MPa, "r": ratio, "req": as_req_mm2, "prov": bars.area_mm2},
            sigma,
            "MPa",
        ),
        ctx.step(
            "crack_spacing_max",
            "Maximum bar spacing for crack control",
            table,
            "smax from Table 7.3N, linear between rows",
            max_text,
            {"s": sigma},
            spacing_value,
            "mm",
        ),
        ctx.step(
            "spacing_crack",
            "Bar spacing for crack control (centre to centre)",
            table,
            "s = clear spacing + φ ≤ smax",
            "{clear} + {phi}",
            {"clear": centre - bars.diameter_mm, "phi": bars.diameter_mm},
            centre,
            "mm",
            limit=spacing_value,
            comparator="<=",
        ),
    ]


def _max_steel(
    ctx: DetailingContext,
    steps: list[CalcStep],
    key: str,
    symbol: str,
    bars: BarArrangement,
    gross_mm2: float,
) -> None:
    as_max = f.AS_MAX_RATIO * gross_mm2
    steps.append(
        ctx.step(
            key,
            f"Maximum steel {symbol}",
            ctx.en1992(f.CL_9_2_1_1_MAX),
            f"{symbol},prov ≤ 0.04 Ac (gross section)",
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
    tension: BarArrangement | None,
    compression: BarArrangement | None,
) -> None:
    inputs = ctx.inputs
    c, link, dev = inputs.cover_mm, inputs.link_diameter_mm, inputs.delta_c_dev_mm
    sizes = [b.largest_mm for b in (tension, compression) if b is not None]
    if sizes:
        phi = max(sizes)
        steps.append(
            ctx.step(
                "cover_bond",
                "Cover to main bars (bond)",
                ctx.en1992(f.CL_4_4_1_BOND),
                "c + φlink ≥ cmin,b + Δcdev, cmin,b = φ",
                "{c} + {pl} ≥ {phi} + {dev}"
                + (
                    ""
                    if c + link >= phi + dev
                    else ": increase cover to ≥ {need} mm or use smaller bars"
                ),
                {"c": c, "pl": link, "phi": phi, "dev": dev, "need": phi + dev - link},
                c + link,
                "mm",
                limit=phi + dev,
                comparator=">=",
            )
        )
    link_min = max(link, f.CMIN_ABS_MM) + dev
    steps += [
        ctx.step(
            "cover_link",
            "Cover to links",
            ctx.en1992(f.CL_4_4_1_MIN),
            "c ≥ max(cmin,b = φlink, 10 mm) + Δcdev",
            "c = {c}, max({pl}, 10) + {dev} = {cmin}"
            + ("" if c >= link_min else ": increase cover to ≥ {cmin} mm"),
            {"c": c, "pl": link, "dev": dev, "cmin": link_min},
            c,
            "mm",
            limit=link_min,
            comparator=">=",
        ),
        ctx.step(
            "cover_durability",
            "Cover for durability",
            ctx.en1992(f.CL_4_4_1_DUR),
            "cmin,dur per BS 8500 / Table 4.4N",
            "check cover for durability and the exposure class (not automated yet)",
            {},
            "check (not automated)",
            "",
        ),
    ]
