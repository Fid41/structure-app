"""EN 1992-1-1 one-way slab rules for the 1 m strip design (spec 19 step 1, unit 5.2).

One-way coefficients (Concrete Centre, from BS 8110 Table 3.12) where their conditions
hold and xu/d is within the 20 % redistribution limit of cl. 5.5(4), else the solver;
flexure and span/depth through the beam functions (b = 1000 mm), VEd ≤ VRd,c without
links, minimum and secondary steel, bar spacing (cl. 9.3.1.1), crack control above
200 mm (Table 7.3N), cover, and top steel at simple edges (cl. 9.3.1.2). VERIFY values.
"""

import math
from dataclasses import dataclass, replace
from typing import Self

from engine.analysis.calc_steps import support_label
from engine.calc_trace import CalcStep, trace
from engine.calc_trace.types import Comparator
from engine.codes.base import GammaMPurpose
from engine.codes.ec2 import factors as f
from engine.codes.ec2.beam import EC2BeamMaterials, design_flexure
from engine.codes.ec2.beam_deflection import EC2Support, check_deflection
from engine.codes.ec2.beam_detailing import crack_spacing_mm
from engine.codes.ec2.beam_shear import concrete_resistance_steps
from engine.codes.ec2.code import EC2
from engine.codes.ec2.settings import EC2NationalAnnex
from engine.design.beam_geometry import BeamSection, Face
from engine.design.quick_beam_codes import quasi_permanent_ratio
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
from engine.units import (
    kn_per_m3_to_n_per_mm3,
    mm2_to_m2,
    mm_to_m,
    n_per_mm2_to_kn_per_m2,
    n_to_kn,
    nmm_to_knm,
)

_MET = {True: "met", False: "not met"}
_SUPPORT: dict[SpanKind, EC2Support] = {
    "simple": "simply_supported",
    "end": "end_span",
    "interior": "interior_span",
    "cantilever": "cantilever",
}


@dataclass(frozen=True)
class EC2SlabRules:
    code: EC2
    materials: EC2BeamMaterials
    delta_c_dev_mm: float = f.DELTA_C_DEV_DEFAULT_MM
    supports_brittle_partitions: bool = True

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
    def _fyd_MPa(self) -> float:
        return self.materials.fyk_MPa / self.code.gamma_m(GammaMPurpose.STEEL)

    def _step(
        self,
        strip: SlabStrip,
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
        """A step with id `slab.{id}.{key}`; the key's first part is the group."""
        return trace.step(
            id=f"slab.{strip.element_id}.{key}",
            group=key.split(".")[0],
            title=title,
            clause=ref
            if ref.startswith(("Concrete", "EN", "BS EN"))
            else self.code.clause_en1992(ref),
            formula=formula,
            template=template,
            values=values,
            value=value,
            unit=unit,
            limit=limit,
            comparator=comparator,
            is_strength=is_strength,
        )

    def _uls_load(
        self, gk_N_per_mm2: float, qk_N_per_mm2: float
    ) -> tuple[float, float, float, str]:
        """n from the code's governing ULS dead + imposed combination, its factors and clause."""
        best = max(
            (c for c in self.code.uls_combinations() if {"dead", "imposed"} <= set(c.factors)),
            key=lambda c: (
                c.factors["dead"].adverse * gk_N_per_mm2
                + c.factors["imposed"].adverse * qk_N_per_mm2
            ),
        )
        g, q = best.factors["dead"].adverse, best.factors["imposed"].adverse
        return g * gk_N_per_mm2 + q * qk_N_per_mm2, g, q, best.clause

    def _xu_d_limit(self) -> float:
        k1, k2 = f.REDISTRIBUTION_K1_K2[EC2NationalAnnex(self.code.edition)]
        return (f.SLAB_COEFF_DELTA - k1) / k2

    def _xu_d(self, moment_Nmm: float, d_mm: float) -> float:
        """xu/d of a singly reinforced section (cl. 3.1.7(3) stress block); inf if K is
        beyond the block."""
        k_block = (
            f.STRESS_BLOCK_STRENGTH_FACTOR
            * self.code.alpha_cc
            / self.code.gamma_m(GammaMPurpose.CONCRETE_FLEXURE_AXIAL)
        )
        k = moment_Nmm / (STRIP_WIDTH_MM * d_mm**2 * self.grade_MPa)
        radicand = 0.25 - k / (2 * k_block)
        if radicand < 0:
            return math.inf
        return 2 * (0.5 - math.sqrt(radicand)) / f.STRESS_BLOCK_DEPTH_FACTOR

    def cantilever_span(
        self, strip: SlabStrip, projection_mm: float, support_width_mm: float
    ) -> tuple[Steps, float]:
        """leff = ln + a with a = min(h/2, t/2) (VERIFY, see factors)."""
        r = f.SLAB_CANTILEVER_SUPPORT_RATIO
        a = min(r * strip.thickness_mm, r * support_width_mm)
        step = self._step(
            strip,
            "geometry.span1.leff",
            "Effective span of the cantilever",
            f.SLAB_CANTILEVER_SPAN_CLAUSE,
            "leff = ln + min(h/2, t/2)",
            "{ln} + min({h} / 2, {t} / 2)",
            {"ln": projection_mm, "h": strip.thickness_mm, "t": support_width_mm},
            projection_mm + a,
            "mm",
        )
        return (step,), projection_mm + a

    def coefficient_actions(
        self, strip: SlabStrip, gk_N_per_mm2: float, d_min_mm: float
    ) -> tuple[Steps, Actions | None]:
        spans, qk = strip.spans_mm, strip.qk_N_per_mm2
        n, g_factor, q_factor, n_clause = self._uls_load(gk_N_per_mm2, qk)
        totals = [n * STRIP_WIDTH_MM * span for span in spans]  # F per span, N
        spread = (max(spans) - min(spans)) / max(spans)
        area_m2 = mm2_to_m2(strip.bay_area_mm2)
        gk, qk_kn = n_per_mm2_to_kn_per_m2(gk_N_per_mm2), n_per_mm2_to_kn_per_m2(qk)
        worst = f.SLAB_M_END_SPAN * max(t * s for t, s in zip(totals, spans, strict=True))
        xu_d, xu_limit = self._xu_d(worst, d_min_mm), self._xu_d_limit()
        checks: tuple[tuple[str, str, str, dict[str, float], bool], ...] = (
            (
                "ends",
                "Both ends simply supported",
                "ends",
                {},
                strip.start == strip.end == "discontinuous",
            ),
            (
                "spans",
                "At least 3 spans (practice: two equal spans give 0.100 F l > 0.086 F l)",
                f"n = {len(spans)} ≥ 3",
                {},
                len(spans) >= f.SLAB_COEFF_MIN_SPANS,
            ),
            (
                "equal",
                "Spans within 15 %",
                "(Lmax - Lmin) / Lmax = {r} ≤ 0.15",
                {"r": spread},
                spread <= f.SLAB_COEFF_SPAN_DIFFERENCE,
            ),
            (
                "area",
                "Bay area over 30 m²",
                "A = {a} m² > 30",
                {"a": area_m2},
                area_m2 > f.SLAB_COEFF_MIN_BAY_AREA_m2,
            ),
            (
                "qk_gk",
                "qk ≤ 1.25 gk",
                "{q} ≤ 1.25 × {g}",
                {"q": qk_kn, "g": gk},
                qk_kn <= f.SLAB_COEFF_QK_GK_MAX * gk,
            ),
            ("qk", "qk ≤ 5 kN/m²", "{q} ≤ 5", {"q": qk_kn}, qk_kn <= f.SLAB_COEFF_QK_MAX_kN_per_m2),
        )
        steps = [
            self._step(
                strip,
                f"analysis.coefficients.{key}",
                f"Coefficient condition: {title}",
                f.SLAB_COEFF_REF,
                title,
                template,
                values,
                _MET[ok],
                "-",
            )
            for key, title, template, values, ok in checks
        ]
        xu_ok = xu_d <= xu_limit
        steps.append(
            self._step(
                strip,
                "analysis.coefficients.xu_d",
                "Coefficient condition: xu/d within the limit for 20 % redistribution (δ 0.8)",
                f.CL_5_5_4,
                "xu/d ≤ (δ - k1) / k2, at 0.086 F l and the smallest d",
                "{x} ≤ {lim}" if math.isfinite(xu_d) else "K beyond the stress block",
                {"x": xu_d, "lim": xu_limit} if math.isfinite(xu_d) else {},
                _MET[xu_ok],
                "-",
            )
        )
        use = xu_ok and all(ok for *_, ok in checks)
        method = (
            "One-way coefficients (Concrete Centre)"
            if use
            else "Elastic analysis with pattern loading (coefficient conditions not met)"
        )
        steps.append(
            self._step(
                strip,
                "analysis.method",
                "Analysis method",
                f.SLAB_COEFF_REF,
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
                "analysis.n",
                "Design load",
                n_clause,
                "n = γG gk + γQ qk",
                f"{g_factor:g} × {{g}} + {q_factor:g} × {{q}}",
                {"g": gk, "q": qk_kn},
                n_per_mm2_to_kn_per_m2(n),
                "kN/m²",
            )
        )
        actions = self._coefficients(strip, steps, totals)
        return tuple(steps), actions

    def _coefficients(
        self, strip: SlabStrip, steps: list[CalcStep], totals: list[float]
    ) -> Actions:
        spans, last = strip.spans_mm, len(totals) - 1
        moments: list[MomentAction] = []
        for i in range(len(totals)):
            c = f.SLAB_M_END_SPAN if i in (0, last) else f.SLAB_M_INTERIOR_SPAN
            moments.append(
                self._moment(strip, steps, f"span{i + 1}", "sagging", i, None, c, totals)
            )
        for s in range(1, last + 1):
            c = f.SLAB_M_FIRST_INTERIOR_SUPPORT if s in (1, last) else f.SLAB_M_INTERIOR_SUPPORT
            i = max((s - 1, s), key=lambda k: totals[k] * spans[k])  # larger F l
            moments.append(
                self._moment(strip, steps, f"support{support_label(s)}", "hogging", i, s, c, totals)
            )
        shears: list[ShearAction] = []
        for i, total in enumerate(totals):
            for end, s in (("left", i), ("right", i + 1)):
                c = (
                    f.SLAB_V_OUTER_SUPPORT
                    if s in (0, last + 1)
                    else f.SLAB_V_FIRST_INTERIOR
                    if s in (1, last)
                    else f.SLAB_V_INTERIOR
                )
                loc = f"span{i + 1}-{end}"
                steps.append(
                    self._step(
                        strip,
                        f"analysis.{loc}.V",
                        f"Shear at support {support_label(s)}",
                        f.SLAB_COEFF_REF,
                        f"VEd = {c:g} F",
                        f"{c:g} × {{F}}",
                        {"F": n_to_kn(total)},
                        n_to_kn(c * total),
                        "kN",
                    )
                )
                shears.append(ShearAction(loc, i, s, c * total))
        steps.append(
            self._step(
                strip,
                "analysis.redistribution",
                "Moment redistribution in the coefficients",
                f.CL_5_5_4,
                "δ = 0.8 (supports reduced 20 %)",
                "",
                {},
                -20.0,
                "%",
            )
        )
        return Actions((), tuple(moments), tuple(shears), -20.0)

    def _moment(
        self,
        strip: SlabStrip,
        steps: list[CalcStep],
        loc: str,
        face: Face,
        span_index: int,
        support: int | None,
        c: float,
        totals: list[float],
    ) -> MomentAction:
        total, l_mm = totals[span_index], strip.spans_mm[span_index]
        m = c * total * l_mm
        steps.append(
            self._step(
                strip,
                f"analysis.{loc}.M",
                f"Moment ({face})",
                f.SLAB_COEFF_REF,
                f"MEd = {c:g} F l",
                f"{c:g} × {{F}} × {{l}}",
                {"F": n_to_kn(total), "l": mm_to_m(l_mm)},
                nmm_to_knm(m),
                "kN·m",
            )
        )
        return MomentAction(loc, face, span_index, support, m, "one-way coefficients")

    def _section(self, strip: SlabStrip, d_mm: float) -> BeamSection:
        d2 = strip.cover_mm + min(strip.bar_sizes_mm) / 2
        return BeamSection(STRIP_WIDTH_MM, strip.thickness_mm, d_mm, d2)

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
        none = self._step(
            strip,
            f"flexure.{a.location}.no_compression_steel",
            "Slab without compression steel",
            f.CL_6_1,
            "As2 = 0 (slab)",
            "As2 = {a}",
            {"a": result.as2_req_mm2},
            result.as2_req_mm2,
            "mm²",
            limit=0.0,
            comparator="==",
            is_strength=True,
        )
        return (*result.steps, none), None

    def _as_min(self, strip: SlabStrip, key: str, d_mm: float) -> tuple[CalcStep, float]:
        fck, fyk = self.grade_MPa, self.materials.fyk_MPa
        fctm = f.FCTM_COEFF * fck ** (2 / 3)
        ratio = max(f.AS_MIN_FCTM_COEFF * fctm / fyk, f.AS_MIN_RATIO)
        area = ratio * STRIP_WIDTH_MM * d_mm
        return self._step(
            strip,
            f"detailing.{key}.as_min",
            "Minimum steel",
            f.CL_9_2_1_1_MIN,
            "As,min = max(0.26 fctm/fyk, 0.0013) b d, fctm = 0.30 fck^(2/3)",
            "max(0.26 × {fctm} / {fyk}, 0.0013) × {b} × {d}",
            {"fctm": fctm, "fyk": fyk, "b": STRIP_WIDTH_MM, "d": d_mm},
            area,
            "mm²",
        ), area

    def _sigma_s_MPa(self, strip: SlabStrip, as_req_mm2: float, bars: BarSpacing) -> float:
        """σs ≈ fyd × (gk + ψ2 qk)/(γG gk + γQ qk) × As,req/As,prov (Concrete Centre)."""
        sw = strip.thickness_mm * kn_per_m3_to_n_per_mm3(strip.concrete_unit_weight_kN_per_m3)
        per_m = STRIP_WIDTH_MM * strip.spans_mm[0]
        ratio, _ = quasi_permanent_ratio(
            self.code,
            strip.element_id,
            0,
            (strip.gk_N_per_mm2 + sw) * per_m,
            strip.qk_N_per_mm2 * per_m,
            "slab",
        )
        return self._fyd_MPa * ratio * as_req_mm2 / bars.area_mm2_per_m

    def _max_spacing_mm(
        self, strip: SlabStrip, rule: tuple[float, float], as_req_mm2: float, bars: BarSpacing
    ) -> float:
        limit = min(rule[0] * strip.thickness_mm, rule[1])
        if strip.thickness_mm > f.SLAB_CRACK_FREE_H_MM:
            limit = min(limit, crack_spacing_mm(self._sigma_s_MPa(strip, as_req_mm2, bars)) or 0.0)
        return limit

    def _bars(
        self, strip: SlabStrip, key: str, as_req: float, title: str, rule: tuple[float, float]
    ) -> tuple[Steps, BarSpacing | None]:
        bars = select_bar_spacing(
            as_req,
            strip.bar_sizes_mm,
            strip.spacings_mm,
            lambda option: self._max_spacing_mm(strip, rule, as_req, option),
        )
        provided = bars.area_mm2_per_m if bars else 0.0
        steps = [
            self._step(
                strip,
                f"detailing.{key}.bars",
                title,
                f.CL_9_3_1_1,
                "smallest area of Y10-Y16 at 100-300 mm (25 mm steps)",
                "",
                {},
                bars.label(self.bar_prefix(strip.bar_mark))
                if bars
                else "none fits the bar sizes and spacings",
                "-",
            ),
            self._step(
                strip,
                f"detailing.{key}.as_prov",
                "Steel provided",
                f.CL_9_3_1_1,
                "As,prov ≥ As,req",
                "{p} ≥ {r}",
                {"p": provided, "r": as_req},
                provided,
                "mm²",
                limit=as_req,
                comparator=">=",
            ),
        ]
        if bars is None:
            return tuple(steps), None
        factor, cap = rule
        steps.append(
            self._step(
                strip,
                f"detailing.{key}.spacing_max",
                "Maximum bar spacing",
                f.CL_9_3_1_1,
                f"s ≤ min({factor:g}h, {cap:g} mm)",
                f"min({factor:g} × {{h}}, {cap:g})",
                {"h": strip.thickness_mm},
                bars.spacing_mm,
                "mm",
                limit=min(factor * strip.thickness_mm, cap),
                comparator="<=",
            )
        )
        if strip.thickness_mm > f.SLAB_CRACK_FREE_H_MM:
            sigma = self._sigma_s_MPa(strip, as_req, bars)
            smax = crack_spacing_mm(sigma)
            steps.append(
                self._step(
                    strip,
                    f"detailing.{key}.crack",
                    "Crack control: maximum spacing (h > 200 mm)",
                    f.CL_7_3_3,
                    "s ≤ smax (Table 7.3N, wk 0.3 mm) at σs = fyd ψ-ratio As,req/As,prov",
                    "σs = {s}",
                    {"s": sigma},
                    bars.spacing_mm,
                    "mm",
                    limit=smax or 0.0,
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
        min_step, as_min = self._as_min(strip, location, d_mm)
        as_req = max(as_mm2, as_min)
        req = self._step(
            strip,
            f"detailing.{location}.as_req",
            "Steel required",
            f.CL_9_2_1_1_MIN,
            "As,req = max(As, As,min)",
            "max({a}, {m})",
            {"a": as_mm2, "m": as_min},
            as_req,
            "mm²",
        )
        bar_steps, bars = self._bars(
            strip,
            location,
            as_req,
            "Main bars per metre (maximum moment)",
            f.SLAB_SPACING_MAX_MOMENT[0],
        )
        if bars is None:
            return (min_step, req, *bar_steps), None
        c, phi, dev = strip.cover_mm, bars.diameter_mm, self.delta_c_dev_mm
        checks = (
            self._step(
                strip,
                f"detailing.{location}.as_max",
                "Maximum steel",
                f.CL_9_2_1_1_MAX,
                "As ≤ 0.04 Ac",
                "{a}",
                {"a": bars.area_mm2_per_m},
                bars.area_mm2_per_m,
                "mm²",
                limit=f.AS_MAX_RATIO * STRIP_WIDTH_MM * strip.thickness_mm,
                comparator="<=",
            ),
            self._step(
                strip,
                f"detailing.{location}.cover_bond",
                "Cover for bond",
                f.CL_4_4_1_BOND,
                "c ≥ φ + Δcdev",
                "{p} + {dev}",
                {"p": phi, "dev": dev},
                c,
                "mm",
                limit=phi + dev,
                comparator=">=",
            ),
            self._step(
                strip,
                f"detailing.{location}.cover_min",
                "Minimum cover",
                f.CL_4_4_1_MIN,
                "c ≥ 10 + Δcdev",
                "10 + {dev}",
                {"dev": dev},
                c,
                "mm",
                limit=f.CMIN_ABS_MM + dev,
                comparator=">=",
            ),
        )
        return (min_step, req, *bar_steps, *checks), bars

    def shear(
        self, strip: SlabStrip, location: str, d_mm: float, shear_N: float, as_mm2: float
    ) -> Steps:
        prefix = f"slab.{strip.element_id}.shear.{location}"
        vrd_steps, v_rd_c = concrete_resistance_steps(
            prefix=prefix,
            code=self.code,
            section=self._section(strip, d_mm),
            fck_MPa=self.grade_MPa,
            as_mm2=as_mm2,
        )
        v_ed = self._step(
            strip,
            f"shear.{location}.VEd",
            "No shear reinforcement in the slab",
            f.CL_6_2_1_SLAB,
            "VEd ≤ VRd,c",
            "{v}",
            {"v": n_to_kn(shear_N)},
            n_to_kn(shear_N),
            "kN",
            limit=n_to_kn(v_rd_c),
            comparator="<=",
            is_strength=True,
        )
        return (*vrd_steps, v_ed)

    def deflection(
        self, strip: SlabStrip, location: str, kind: SpanKind, span_mm: float, s: SlabSection
    ) -> Steps:
        assert s.bars is not None and s.as_req_mm2 is not None
        return check_deflection(
            element_id=strip.element_id,
            location=location,
            support=_SUPPORT[kind],
            span_mm=span_mm,
            section=self._section(strip, s.d_mm),
            materials=self.materials,
            as_req_mm2=s.as_req_mm2,
            as_prov_mm2=s.bars.area_mm2_per_m,
            supports_brittle_partitions=self.supports_brittle_partitions,
            code=self.code,
            element_kind="slab",
        ).steps

    def distribution(
        self, strip: SlabStrip, d_mm: float, main_as_mm2: float, redistribution_percent: float
    ) -> Steps:
        area = f.SLAB_SECONDARY_RATIO * main_as_mm2
        req = self._step(
            strip,
            "detailing.distribution.as_req",
            "Secondary steel",
            f.CL_9_3_1_1,
            "As ≥ 0.2 As,main",
            "0.2 × {m}",
            {"m": main_as_mm2},
            area,
            "mm²",
        )
        bar_steps, _ = self._bars(
            strip, "distribution", area, "Secondary bars per metre", f.SLAB_SPACING_MAX_MOMENT[1]
        )
        return (req, *bar_steps)

    def nominal_top(
        self,
        strip: SlabStrip,
        location: str,
        span_mm: float,
        bottom_as_mm2: float,
        redistribution_percent: float,
    ) -> Steps:
        key = f"{location}_top"
        area = f.SLAB_EDGE_TOP_RATIO * bottom_as_mm2
        req = self._step(
            strip,
            f"detailing.{key}.as_req",
            "Top steel at a simple edge",
            f.CL_9_3_1_2,
            "As ≥ 0.25 As,span",
            "0.25 × {s}",
            {"s": bottom_as_mm2},
            area,
            "mm²",
        )
        bar_steps, bars = self._bars(
            strip, key, area, "Top bars per metre", f.SLAB_SPACING_ELSEWHERE_MAIN
        )
        extent = self._step(
            strip,
            f"detailing.{key}.extent",
            "Top bars extend from the support",
            f.CL_9_3_1_2,
            "0.2 l",
            "0.2 × {l}",
            {"l": span_mm},
            f.SLAB_EDGE_TOP_SPAN_RATIO * span_mm,
            "mm",
        )
        return (req, *bar_steps, *((extent,) if bars else ()))
