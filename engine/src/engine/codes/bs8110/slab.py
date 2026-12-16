"""BS 8110-1 one-way slab rules for the 1 m strip design (spec 19 step 1, unit 5.2).

Table 3.12 coefficients where cl. 3.5.2.4 holds (every condition printed), flexure and
span/depth through the beam functions (b = 1000 mm), shear without links (cl. 3.5.5.2),
minimum steel (Table 3.25), maximum spacing (cl. 3.12.11.2.7), distribution steel and
nominal top steel at simple edges (cl. 3.12.10.3.2). Values VERIFY in `factors.py`.
"""

from dataclasses import dataclass, replace
from typing import Self

from engine.analysis.calc_steps import support_label
from engine.calc_trace import CalcStep, trace
from engine.calc_trace.types import Comparator
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.beam import BeamMaterials, design_flexure
from engine.codes.bs8110.beam_deflection import SupportCondition, check_deflection
from engine.codes.bs8110.beam_shear import concrete_shear_steps
from engine.codes.bs8110.code import BS8110
from engine.design.beam_geometry import BeamSection, Face
from engine.design.errors import DesignInputError
from engine.design.slab_strip import (
    STRIP_WIDTH_MM,
    Actions,
    MomentAction,
    ShearAction,
    SlabSection,
    SlabStrip,
    SpanKind,
    Steps,
)
from engine.detailing.slab_bars import BarSpacing, select_bar_spacing
from engine.units import mm2_to_m2, mm_to_m, n_per_mm2_to_kn_per_m2, n_to_kn, nmm_to_knm

_DEFLECTION_SUPPORT: dict[SpanKind, SupportCondition] = {
    "simple": "simply_supported",
    "end": "continuous",
    "interior": "continuous",
    "cantilever": "cantilever",
}
_MET = {True: "met", False: "not met"}


@dataclass(frozen=True)
class BS8110SlabRules:
    code: BS8110
    materials: BeamMaterials

    def __post_init__(self) -> None:
        if self.materials.fy_MPa not in f.STEEL_CLASS_BY_FY:
            raise DesignInputError(
                f"slab steel fy must be 250, 410 or 460, got {self.materials.fy_MPa:g}"
            )

    @property
    def grade_field(self) -> str:
        return self.materials.grade_field

    @property
    def grade_MPa(self) -> float:
        return self.materials.grade_MPa

    @property
    def suggested_grades_MPa(self) -> tuple[float, ...]:
        return self.materials.suggested_grades_MPa

    def grade_label(self, grade_MPa: float) -> str:
        return self.materials.grade_label(grade_MPa)

    def with_grade(self, grade_MPa: float) -> Self:
        return replace(self, materials=self.materials.with_grade(grade_MPa))

    def bar_prefix(self, mark: str) -> str:
        return self.materials.bar_prefix(mark)

    @property
    def _steel(self) -> str:
        return f.STEEL_CLASS_BY_FY[self.materials.fy_MPa]

    def _step(
        self,
        strip: SlabStrip,
        group: str,
        key: str,
        title: str,
        ref: str,
        formula: str,
        template: str,
        values: dict[str, float],
        value: float | str,
        unit: str,
        limit: float | None = None,
        comparator: Comparator | None = None,
        is_strength: bool = False,
    ) -> CalcStep:
        return trace.step(
            id=f"slab.{strip.element_id}.{group}.{key}",
            group=group,
            title=title,
            clause=self.code.clause(ref),
            formula=formula,
            template=template,
            values=values,
            value=value,
            unit=unit,
            limit=limit,
            comparator=comparator,
            is_strength=is_strength,
        )

    def cantilever_span(
        self, strip: SlabStrip, projection_mm: float, support_width_mm: float
    ) -> tuple[Steps, float]:
        """leff of a cantilever slab off a beam with a back slab: to the support centre."""
        leff = projection_mm + support_width_mm / 2
        step = self._step(
            strip,
            "geometry",
            "span1.leff",
            "Effective span of the cantilever (to the centre of the supporting beam)",
            f.SLAB_CANTILEVER_SPAN_CLAUSE,
            "leff = projection + b/2",
            "{p} + {b} / 2",
            {"p": projection_mm, "b": support_width_mm},
            leff,
            "mm",
        )
        return (step,), leff

    def coefficient_actions(
        self, strip: SlabStrip, gk_N_per_mm2: float, d_min_mm: float
    ) -> tuple[Steps, Actions | None]:
        spans, qk = strip.spans_mm, strip.qk_N_per_mm2
        n_uls = f.ULS_DI_DEAD.adverse * gk_N_per_mm2 + f.ULS_DI_IMPOSED.adverse * qk
        loads = [n_uls * STRIP_WIDTH_MM * span for span in spans]  # F per span, N
        fl = [load * span for load, span in zip(loads, spans, strict=True)]
        difference = (max(spans) - min(spans)) / max(spans)
        k_max = max(fl) * f.SLAB_M_END_SPAN / (STRIP_WIDTH_MM * d_min_mm**2 * self.grade_MPa)
        gk, qk_kn = n_per_mm2_to_kn_per_m2(gk_N_per_mm2), n_per_mm2_to_kn_per_m2(qk)
        conditions: tuple[tuple[str, str, str, bool, dict[str, float]], ...] = (
            (
                "ends",
                "Both ends simply supported",
                "ends",
                strip.start == strip.end == "discontinuous",
                {},
            ),
            (
                "spans",
                "At least 3 spans (practice: two equal spans give 0.100 F l > 0.086 F l)",
                f"n = {len(spans)} ≥ 3",
                len(spans) >= f.SLAB_COEFF_MIN_SPANS,
                {},
            ),
            (
                "equal",
                "Spans within 15 %",
                "(Lmax - Lmin) / Lmax = {r} ≤ 0.15",
                difference <= f.SLAB_COEFF_SPAN_DIFFERENCE,
                {"r": difference},
            ),
            (
                "area",
                "Bay area over 30 m²",
                "A = {a} m² > 30",
                mm2_to_m2(strip.bay_area_mm2) > f.SLAB_COEFF_MIN_BAY_AREA_m2,
                {"a": mm2_to_m2(strip.bay_area_mm2)},
            ),
            (
                "qk_gk",
                "Qk ≤ 1.25 Gk",
                "{q} ≤ 1.25 × {g}",
                qk_kn <= f.SLAB_COEFF_QK_GK_MAX * gk,
                {"q": qk_kn, "g": gk},
            ),
            (
                "qk",
                "Qk ≤ 5 kN/m² (excluding partitions)",
                "{q} ≤ 5",
                qk_kn <= f.SLAB_COEFF_QK_MAX_kN_per_m2,
                {"q": qk_kn},
            ),
            (
                "K",
                "K ≤ 0.132 at every section (20 % redistribution, βb 0.8)",
                "K = 0.086 F l / (b d² fcu) = {k} ≤ 0.132",
                k_max <= f.SLAB_COEFF_K_MAX,
                {"k": k_max},
            ),
        )
        steps = [
            self._step(
                strip,
                "analysis",
                f"coefficients.{key}",
                f"Coefficient condition: {title}",
                f.SLAB_COEFF_CONDITIONS_CLAUSE,
                title,
                template,
                values,
                _MET[ok],
                "-",
            )
            for key, title, template, ok, values in conditions
        ]
        use = all(ok for *_, ok, _ in conditions)
        method = (
            "Table 3.12 moment and shear coefficients"
            if use
            else "Elastic analysis with pattern loading (Table 3.12 conditions not met)"
        )
        steps.append(
            self._step(
                strip,
                "analysis",
                "method",
                "Analysis method",
                f.SLAB_COEFF_TABLE,
                "method",
                "",
                {},
                method,
                "-",
            )
        )
        if not use:
            return tuple(steps), None
        steps.append(
            self._step(
                strip,
                "analysis",
                "n",
                "Design load",
                f.ULS_TABLE,
                "n = 1.4 gk + 1.6 qk",
                "1.4 × {g} + 1.6 × {q}",
                {"g": gk, "q": qk_kn},
                n_per_mm2_to_kn_per_m2(n_uls),
                "kN/m²",
            )
        )
        actions = self._coefficients(strip, steps, loads, fl)
        return tuple(steps), actions

    def _coefficients(
        self, strip: SlabStrip, steps: list[CalcStep], loads: list[float], fl: list[float]
    ) -> Actions:
        last = len(loads) - 1
        moments: list[MomentAction] = []
        shears: list[ShearAction] = []
        for i, load in enumerate(loads):
            c = f.SLAB_M_END_SPAN if i in (0, last) else f.SLAB_M_INTERIOR_SPAN
            moments.append(self._moment(strip, steps, f"span{i + 1}", "sagging", i, None, c, load))
        for s in range(1, last + 1):
            c = f.SLAB_M_FIRST_INTERIOR_SUPPORT if s in (1, last) else f.SLAB_M_INTERIOR_SUPPORT
            span = max((s - 1, s), key=lambda k: fl[k])  # larger F l of the two spans
            loc = f"support{support_label(s)}"
            moments.append(self._moment(strip, steps, loc, "hogging", span, s, c, loads[span]))
        for i, load in enumerate(loads):
            for end, s in (("left", i), ("right", i + 1)):
                outer = s in (0, last + 1)
                first = s in (1, last)
                c = (
                    f.SLAB_V_OUTER_SUPPORT
                    if outer
                    else f.SLAB_V_FIRST_INTERIOR
                    if first
                    else f.SLAB_V_INTERIOR
                )
                loc = f"span{i + 1}-{end}"
                v = c * load
                steps.append(
                    self._step(
                        strip,
                        "analysis",
                        f"{loc}.V",
                        f"Shear at support {support_label(s)}",
                        f.SLAB_COEFF_TABLE,
                        f"V = {c:g} F",
                        f"{c:g} × {{F}}",
                        {"F": n_to_kn(load)},
                        n_to_kn(v),
                        "kN",
                    )
                )
                shears.append(ShearAction(loc, i, s, v))
        steps.append(
            self._step(
                strip,
                "analysis",
                "redistribution",
                "Moment redistribution in the coefficients",
                f.SLAB_COEFF_TABLE,
                "20 % (supports reduced): Table 3.28 -20 % column for every bar spacing",
                "",
                {},
                f.SLAB_COEFF_REDISTRIBUTION_PERCENT,
                "%",
            )
        )
        return Actions((), tuple(moments), tuple(shears), f.SLAB_COEFF_REDISTRIBUTION_PERCENT)

    def _moment(
        self,
        strip: SlabStrip,
        steps: list[CalcStep],
        loc: str,
        face: Face,
        span_index: int,
        support: int | None,
        c: float,
        load_N: float,
    ) -> MomentAction:
        l_mm = strip.spans_mm[span_index]
        m = c * load_N * l_mm
        steps.append(
            self._step(
                strip,
                "analysis",
                f"{loc}.M",
                f"Moment ({face})",
                f.SLAB_COEFF_TABLE,
                f"M = {c:g} F l",
                f"{c:g} × {{F}} × {{l}}",
                {"F": n_to_kn(load_N), "l": mm_to_m(l_mm)},
                nmm_to_knm(m),
                "kN·m",
            )
        )
        return MomentAction(loc, face, span_index, support, m, "Table 3.12")

    def _section(self, strip: SlabStrip, d_mm: float) -> BeamSection:
        return BeamSection(
            STRIP_WIDTH_MM, strip.thickness_mm, d_mm, strip.cover_mm + min(strip.bar_sizes_mm) / 2
        )

    def flexure(self, strip: SlabStrip, a: MomentAction, d_mm: float) -> tuple[Steps, float | None]:
        result = design_flexure(
            element_id=strip.element_id,
            location=a.location,
            face=a.face,
            section=self._section(strip, d_mm),
            materials=self.materials,
            moment_Nmm=a.moment_Nmm,
            code=self.code,
            governing_case=a.case,
            element_kind="slab",
        )
        if result.as2_req_mm2 <= 0:
            return result.steps, result.as_req_mm2
        no_compression = self._step(
            strip,
            "flexure",
            f"{a.location}.no_compression_steel",
            "Slab without compression steel",
            f.FLEXURE_RECT_CLAUSE,
            "As' = 0 (slab)",
            "As' = {a}",
            {"a": result.as2_req_mm2},
            result.as2_req_mm2,
            "mm²",
            limit=0.0,
            comparator="==",
            is_strength=True,
        )
        return (*result.steps, no_compression), None

    def _as_min(self, strip: SlabStrip, key: str) -> tuple[CalcStep, float]:
        pct = f.MIN_TENSION_PCT_RECTANGULAR[self._steel]
        area = pct / 100 * STRIP_WIDTH_MM * strip.thickness_mm
        return self._step(
            strip,
            "detailing",
            f"{key}.as_min",
            "Minimum steel",
            f.MIN_STEEL_TABLE,
            f"As,min = {pct:g} % b h",
            f"{pct:g} / 100 × {{b}} × {{h}}",
            {"b": STRIP_WIDTH_MM, "h": strip.thickness_mm},
            area,
            "mm²",
        ), area

    def _table_3_28_mm(self, redistribution_percent: float) -> float:
        if redistribution_percent == f.SLAB_COEFF_REDISTRIBUTION_PERCENT:
            return f.MAX_CLEAR_MM_MINUS_20_PERCENT[self._steel]
        if redistribution_percent == 0.0:
            return f.MAX_CLEAR_MM_BY_STEEL_CLASS[self._steel]
        raise DesignInputError(f"no Table 3.28 column for {redistribution_percent:g} %")

    def _max_spacing(
        self, strip: SlabStrip, d_mm: float, bars: BarSpacing, redistribution_percent: float
    ) -> float:
        clear = min(f.SLAB_MAX_CLEAR_D_RATIO * d_mm, f.SLAB_MAX_CLEAR_MM)
        pct = 100 * bars.area_mm2_per_m / (STRIP_WIDTH_MM * d_mm)
        if (
            strip.thickness_mm > f.SLAB_SPACING_FREE_H_MM[self._steel]
            and pct >= f.SLAB_SPACING_FREE_PCT
        ):
            table = self._table_3_28_mm(redistribution_percent)
            clear = min(clear, table if pct >= f.SLAB_SPACING_FULL_TABLE_PCT else table / pct)
        return clear + bars.diameter_mm  # centre-to-centre spacing

    def bar_steps(
        self,
        strip: SlabStrip,
        key: str,
        d_mm: float,
        as_req: float,
        title: str,
        formula: str,
        redistribution_percent: float,
    ) -> tuple[Steps, BarSpacing | None]:
        def max_spacing(bars: BarSpacing) -> float:
            return self._max_spacing(strip, d_mm, bars, redistribution_percent)

        bars = select_bar_spacing(
            as_req,
            strip.bar_sizes_mm,
            strip.spacings_mm,
            max_spacing,
        )
        prefix = self.bar_prefix(strip.bar_mark)
        provided = bars.area_mm2_per_m if bars else 0.0
        label = bars.label(prefix) if bars else "none fits the bar sizes and spacings"
        steps = [
            self._step(
                strip,
                "detailing",
                f"{key}.bars",
                title,
                f.SLAB_SPACING_CLAUSE,
                formula,
                "",
                {},
                label,
                "-",
            ),
            self._step(
                strip,
                "detailing",
                f"{key}.as_prov",
                "Steel provided",
                f.MIN_STEEL_TABLE,
                "As,prov ≥ As,req",
                "{p} ≥ {r}",
                {"p": provided, "r": as_req},
                provided,
                "mm²",
                limit=as_req,
                comparator=">=",
            ),
        ]
        if bars:
            limit = max_spacing(bars) - bars.diameter_mm
            clear = bars.spacing_mm - bars.diameter_mm
            steps.append(
                self._step(
                    strip,
                    "detailing",
                    f"{key}.spacing_max",
                    "Maximum clear spacing",
                    f.SLAB_SPACING_CLAUSE,
                    f"s - φ ≤ min(3d, 750) (and Table 3.28 at {redistribution_percent:g} % "
                    "redistribution, where h and 100As/bd require)",
                    "{s} - {p}",
                    {"s": bars.spacing_mm, "p": bars.diameter_mm},
                    clear,
                    "mm",
                    limit=limit,
                    comparator="<=",
                )
            )
        return tuple(steps), bars

    def main_bars(
        self,
        strip: SlabStrip,
        location: str,
        d_mm: float,
        as_mm2: float,
        redistribution_percent: float,
    ) -> tuple[Steps, BarSpacing | None]:
        min_step, as_min = self._as_min(strip, location)
        as_req = max(as_mm2, as_min)
        req = self._step(
            strip,
            "detailing",
            f"{location}.as_req",
            "Steel required",
            f.MIN_STEEL_TABLE,
            "As,req = max(As, As,min)",
            "max({a}, {m})",
            {"a": as_mm2, "m": as_min},
            as_req,
            "mm²",
        )
        bar_steps, bars = self.bar_steps(
            strip,
            location,
            d_mm,
            as_req,
            "Main bars per metre",
            "smallest area of Y10-Y16 at 100-300 mm (25 mm steps)",
            redistribution_percent,
        )
        gross = STRIP_WIDTH_MM * strip.thickness_mm
        extra = (
            [
                self._step(
                    strip,
                    "detailing",
                    f"{location}.as_max",
                    "Maximum steel",
                    f.MAX_STEEL_CLAUSE,
                    "As ≤ 4 % b h",
                    "{a}",
                    {"a": bars.area_mm2_per_m if bars else 0.0},
                    bars.area_mm2_per_m if bars else 0.0,
                    "mm²",
                    limit=f.MAX_STEEL_PCT / 100 * gross,
                    comparator="<=",
                )
            ]
            if bars
            else []
        )
        if bars:
            extra.append(
                self._step(
                    strip,
                    "detailing",
                    f"{location}.cover_bar",
                    "Cover not less than bar size",
                    f.COVER_BAR_SIZE_CLAUSE,
                    "c ≥ φ",
                    "{c} ≥ {p}",
                    {"c": strip.cover_mm, "p": bars.diameter_mm},
                    strip.cover_mm,
                    "mm",
                    limit=bars.diameter_mm,
                    comparator=">=",
                )
            )
        return (min_step, req, *bar_steps, *extra), bars

    def shear(
        self, strip: SlabStrip, location: str, d_mm: float, shear_N: float, as_mm2: float
    ) -> Steps:
        b = STRIP_WIDTH_MM
        v = shear_N / (b * d_mm)
        v_max = min(f.V_MAX_SQRT_FCU_COEFF * self.grade_MPa**0.5, f.V_MAX_MPa)
        prefix = f"slab.{strip.element_id}.shear.{location}"
        vc_steps, vc = concrete_shear_steps(
            prefix=prefix,
            code=self.code,
            section=self._section(strip, d_mm),
            fcu_MPa=self.grade_MPa,
            as_mm2=as_mm2,
            with_links=False,
        )
        key = f"{location}"
        return (
            self._step(
                strip,
                "shear",
                f"{key}.V",
                "Design shear force",
                f.SLAB_SHEAR_CLAUSE,
                "V",
                "",
                {},
                n_to_kn(shear_N),
                "kN",
            ),
            self._step(
                strip,
                "shear",
                f"{key}.v",
                "Design shear stress",
                f.SHEAR_STRESS_CLAUSE,
                "v = V / (b d)",
                "{V} / ({b} × {d})",
                {"V": shear_N, "b": b, "d": d_mm},
                v,
                "MPa",
            ),
            self._step(
                strip,
                "shear",
                f"{key}.vmax",
                "Maximum shear stress",
                f.SHEAR_STRESS_CLAUSE,
                "v ≤ min(0.8√fcu, 5 N/mm²)",
                "{v}",
                {"v": v},
                v,
                "MPa",
                limit=v_max,
                comparator="<=",
                is_strength=True,
            ),
            *vc_steps,
            self._step(
                strip,
                "shear",
                f"{key}.v_vc",
                "No shear reinforcement in the slab",
                f.SLAB_SHEAR_CLAUSE,
                "v ≤ vc",
                "{v} ≤ {vc}",
                {"v": v, "vc": vc},
                v,
                "MPa",
                limit=vc,
                comparator="<=",
                is_strength=True,
            ),
        )

    def deflection(
        self, strip: SlabStrip, location: str, kind: SpanKind, span_mm: float, s: SlabSection
    ) -> Steps:
        assert s.bars is not None and s.as_req_mm2 is not None
        return check_deflection(
            element_id=strip.element_id,
            location=location,
            support=_DEFLECTION_SUPPORT[kind],
            span_mm=span_mm,
            section=self._section(strip, s.d_mm),
            materials=self.materials,
            moment_Nmm=s.action.moment_Nmm,
            as_req_mm2=s.as_req_mm2,
            as_prov_mm2=s.bars.area_mm2_per_m,
            as2_prov_mm2=0.0,
            code=self.code,
            element_kind="slab",
        ).steps

    def distribution(
        self, strip: SlabStrip, d_mm: float, main_as_mm2: float, redistribution_percent: float
    ) -> Steps:
        min_step, as_min = self._as_min(strip, "distribution")
        bar_steps, _ = self.bar_steps(
            strip,
            "distribution",
            d_mm,
            as_min,
            "Distribution bars per metre",
            "minimum steel across the span, inside the main bars",
            redistribution_percent,
        )
        return (min_step, *bar_steps)

    def nominal_top(
        self,
        strip: SlabStrip,
        location: str,
        span_mm: float,
        bottom_as_mm2: float,
        redistribution_percent: float,
    ) -> Steps:
        key = f"{location}_top"
        min_step, as_min = self._as_min(strip, key)
        half = f.SLAB_NOMINAL_TOP_RATIO * bottom_as_mm2
        area = max(half, as_min)
        req = self._step(
            strip,
            "detailing",
            f"{key}.as_req",
            "Top steel at a simply supported edge",
            f.SLAB_NOMINAL_TOP_CLAUSE,
            "As ≥ max(0.5 As,span, As,min)",
            "max(0.5 × {s}, {m})",
            {"s": bottom_as_mm2, "m": as_min},
            area,
            "mm²",
        )
        d_mm = strip.thickness_mm - strip.cover_mm - max(strip.bar_sizes_mm) / 2
        bar_steps, bars = self.bar_steps(
            strip, key, d_mm, area, "Top bars per metre", "as main bars", redistribution_percent
        )
        steps = [min_step, req, *bar_steps]
        if bars:
            extent = max(
                f.SLAB_NOMINAL_TOP_SPAN_RATIO * span_mm,
                f.SLAB_NOMINAL_TOP_BAR_DIAMETERS * bars.diameter_mm,
            )
            steps.append(
                self._step(
                    strip,
                    "detailing",
                    f"{key}.extent",
                    "Top bars extend into the span",
                    f.SLAB_NOMINAL_TOP_CLAUSE,
                    "max(0.15 l, 45 φ)",
                    "max(0.15 × {l}, 45 × {p})",
                    {"l": span_mm, "p": bars.diameter_mm},
                    extent,
                    "mm",
                )
            )
        return tuple(steps)
