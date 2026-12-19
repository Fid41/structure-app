"""EC2 pad footing design (spec 22 step 1c, unit 5.5).

The plan size comes from `design.pad.size_pad`; this module designs a thickness in the EN
1992-1-1 way: bending at the column faces across the full width (practice, Concrete Centre
"How to: Foundations"), As,min (Expr. 9.1N), bar spacing at the maximum moment (cl. 9.3.1.1(3))
and, above h 200 mm, Table 7.3N crack control (cl. 7.3.3); full-width shear at d from the face
against VRd,c (cl. 6.2.2(1), no reduction for loads near the support: conservative); punching
on control perimeters within 2d of the column (cl. 6.4.4(2)), the soil reaction inside each
taken off and vRd,c raised by 2d/a, β for the base moments (Expr. 6.43); the column face
vEd,0 ≤ vRd,max (cl. 6.4.5(3)). No shear reinforcement and no compression steel in pads (v1):
a thicker pad is tried instead. Every value VERIFY (`codes/ec2/factors.py`).
"""

import math
from dataclasses import dataclass, field, replace

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.display import utilisation
from engine.codes.base import GammaMPurpose
from engine.codes.ec2 import factors as f
from engine.codes.ec2.beam import EC2BeamMaterials, design_flexure
from engine.codes.ec2.beam_detailing import crack_spacing_mm
from engine.codes.ec2.beam_shear import concrete_resistance_steps
from engine.codes.ec2.code import EC2
from engine.design.beam_geometry import BeamSection
from engine.design.errors import DesignInputError
from engine.design.pad import (
    PAD_SPACINGS_MM,
    STRIP_TEXT,
    Axis,
    Mat,
    PadLoads,
    PadSizing,
    PadSoil,
    plan_inputs,
    plan_text,
    size_pad,
    thickness_candidates,
)
from engine.detailing.slab_bars import BarSpacing, select_bar_spacing
from engine.units import n_to_kn, nmm_to_knm

STRIP_MM = 1000.0
SETTLE_PASSES = 3


@dataclass(frozen=True)
class EC2PadInputs:
    element_id: str
    loads: PadLoads
    soil: PadSoil
    column_mm: tuple[float, float]  # b along the column's x axis, h along its y axis
    concrete_unit_weight_kN_per_m3: float
    cover_mm: float
    bar_sizes_mm: tuple[float, ...]
    bar_mark: str
    given_mm: tuple[float | None, float | None, float | None] = (None, None, None)  # L, B, h
    given_bars: tuple[BarSpacing | None, BarSpacing | None] = (None, None)  # x, y
    strip: bool = False  # a 1 m run along a wall (spec 22 step 2a), as in the BS 8110 pad
    min_thickness_mm: float | None = None  # starter anchorage (spec 25 step 2c)
    min_width_mm: float | None = None  # a wall strip: wall + 2 × the minimum projection


@dataclass(frozen=True)
class EC2PadDesign:
    sizing: PadSizing
    steps: tuple[CalcStep, ...]
    bars: tuple[str, str]
    status: str
    utilisation: float | None
    mats: tuple[Mat, ...] = ()  # each direction that has bars (spec 25 step 2d)


def design_pad(inputs: EC2PadInputs, materials: EC2BeamMaterials, code: EC2) -> EC2PadDesign:
    """The thinnest pad (the engineer's thickness, else 300 mm up in 50 mm steps) whose
    every check passes; the last tried, failing, when none does."""
    given_h = inputs.given_mm[2]
    design: EC2PadDesign | None = None
    for h_mm in thickness_candidates(
        given_h, inputs.soil.founding_depth_mm, inputs.min_thickness_mm
    ):
        sizing = size_pad(
            *plan_inputs(inputs, h_mm),
            sized_text=plan_text(inputs.strip),
            min_width_mm=inputs.min_width_mm,
        )
        design = _Pad(inputs, materials, code, sizing).run()
        if design.status == "pass":
            return design
    if design is None:  # pragma: no cover - thickness_candidates is never empty
        raise DesignInputError(f"{inputs.element_id}: no thickness to try")
    return design


@dataclass
class _Pad:
    inputs: EC2PadInputs
    materials: EC2BeamMaterials
    code: EC2
    sizing: PadSizing
    chosen: dict[Axis, float] = field(default_factory=dict)
    mats: dict[Axis, Mat] = field(default_factory=dict)
    main_as_per_m: float = 0.0  # transverse steel provided (strips: for the distribution steel)

    def run(self) -> EC2PadDesign:
        s, i = self.sizing, self.inputs
        long_axis: Axis = "y" if i.strip else "x" if s.length_mm >= s.width_mm else "y"
        short_axis: Axis = "y" if long_axis == "x" else "x"
        ratio, ratio_step = self._quasi_permanent_ratio()
        h_mm, c_mm = s.thickness_mm, i.cover_mm
        phi: dict[Axis, float] = {
            a: self._given(a).diameter_mm if self._given(a) else max(i.bar_sizes_mm)  # type: ignore[union-attr]
            for a in ("x", "y")
        }
        body: list[CalcStep] = []
        labels: dict[Axis, str] = {}
        kept: tuple[list[CalcStep], dict[Axis, str], dict[Axis, Mat]] | None = None
        for _ in range(SETTLE_PASSES):
            self.chosen, self.mats = {}, {}
            depths: dict[Axis, float] = {
                long_axis: h_mm - c_mm - phi[long_axis] / 2,
                short_axis: h_mm - c_mm - phi[long_axis] - phi[short_axis] / 2,
            }
            body = []
            provided: dict[Axis, float] = {}
            for axis in (long_axis, short_axis):
                more, provided[axis], labels[axis] = self._direction(
                    axis, depths[axis], axis == long_axis, ratio
                )
                body += more
            if not i.strip:
                body += self._punching(depths, provided)
            settled = {a: self.chosen.get(a, phi[a]) for a in phi}
            if all(settled[a] <= phi[a] for a in phi):  # d no deeper than the bars allow
                kept = (body, dict(labels), dict(self.mats))
            if settled == phi:
                break
            phi = settled
        # Not settled (the size flips between two): keep the last pass whose bars are no
        # larger than the size d assumed, the conservative d (as slabs, spec 19).
        if kept is not None:
            body, labels, self.mats = kept
        strip_note = (self._note(f"{self._prefix}.lx", STRIP_TEXT),) if i.strip else ()
        result = (*s.steps, ratio_step, *strip_note, *body)
        fails = any(x.check is not None and x.check.status == "fail" for x in result)
        ratios = [
            r
            for x in result
            if x.check is not None
            and x.check.strength
            and isinstance(x.value, float)
            and (r := utilisation(x.value, x.check.comparator, x.check.status, x.check.limit))
            is not None
        ]
        return EC2PadDesign(
            s,
            result,
            (labels["x"], labels["y"]),
            "fail" if fails else "pass",
            max(ratios) if ratios else None,
            tuple(self.mats[a] for a in ("x", "y") if a in self.mats),
        )

    def _given(self, axis: Axis) -> BarSpacing | None:
        return self.inputs.given_bars[0 if axis == "x" else 1]

    # --- one direction of bars ---------------------------------------------------------------

    def _direction(
        self, axis: Axis, d_mm: float, outer: bool, ratio: float
    ) -> tuple[list[CalcStep], float, str]:
        s, i = self.sizing, self.inputs
        span_mm = s.length_mm if axis == "x" else s.width_mm
        width_mm = s.width_mm if axis == "x" else s.length_mm
        c_along = i.column_mm[0] if axis == "x" else i.column_mm[1]
        key = f"{self._prefix}.{axis}"
        layer = "outer layer, longer side" if outer else "inner layer"
        if i.strip and axis == "x":
            return self._distribution(key, d_mm, width_mm, ratio)
        face = "wall" if i.strip else "column"
        case, moment = max(
            ((n, fld.moment_beyond(axis, c_along / 2)) for n, fld in s.uls), key=lambda t: t[1]
        )
        steps: list[CalcStep] = [
            trace.step(
                id=f"{key}.d",
                group="geometry",
                title=f"Effective depth, bars along {axis} ({layer})",
                clause="Section geometry",
                formula="d = h - c - φ/2" if outer else "d = h - c - φouter - φ/2",
                template="",
                values={},
                value=d_mm,
                unit="mm",
            ),
            trace.step(
                id=f"{key}.M",
                group="flexure",
                title=f"Moment at the {face} face, bars along {axis} ({case})",
                clause=self.code.clause_en1992(f.PAD_BENDING_CLAUSE),
                formula="M = soil reaction beyond the face × lever arm, full width",
                template="",
                values={},
                value=nmm_to_knm(moment),
                unit="kN·m",
            ),
        ]
        section = BeamSection(b_mm=width_mm, h_mm=s.thickness_mm, d_mm=d_mm, d2_mm=i.cover_mm)
        flex = design_flexure(
            element_id=i.element_id,
            location=axis,
            face="sagging",
            section=section,
            materials=self.materials,
            moment_Nmm=moment,
            code=self.code,
            element_kind="foundation",
        )
        steps += flex.steps
        as_flex = flex.as_req_mm2 or 0.0
        if flex.as2_req_mm2 > 0 or flex.as_req_mm2 is None:
            steps.append(self._fail(f"{key}.no_compression_steel"))
        fctm = f.FCTM_COEFF * self.materials.fck_MPa ** (2 / 3)
        min_ratio = max(f.AS_MIN_FCTM_COEFF * fctm / self.materials.fyk_MPa, f.AS_MIN_RATIO)
        as_min = min_ratio * width_mm * d_mm
        as_req = max(as_flex, as_min)
        steps.append(
            trace.step(
                id=f"{key}.as_min",
                group="detailing",
                title="Minimum tension steel",
                clause=self.code.clause_en1992(f.PAD_MIN_STEEL_CLAUSE),
                formula="As,min = max(0.26 fctm/fyk, 0.0013) b d",
                template="max(0.26 × {fctm} / {fyk}, 0.0013) × {b} × {d}",
                values={"fctm": fctm, "fyk": self.materials.fyk_MPa, "b": width_mm, "d": d_mm},
                value=as_min,
                unit="mm²",
            )
        )
        bar_steps, as_prov = self._bars(key, axis, d_mm, width_mm, as_req, as_flex, ratio)
        self.main_as_per_m = as_prov / width_mm * STRIP_MM
        steps += bar_steps
        steps += self._shear(key, axis, d_mm, width_mm, span_mm, c_along, as_prov)
        return steps, as_prov, str(next(x.value for x in bar_steps if x.id.endswith(".bars")))

    def _bars(
        self,
        key: str,
        axis: Axis,
        d_mm: float,
        width_mm: float,
        as_req: float,
        as_flex: float,
        ratio: float,
        secondary: bool = False,
    ) -> tuple[list[CalcStep], float]:
        h_mm = self.sizing.thickness_mm
        fyd = self.materials.fyk_MPa / self.code.gamma_m(GammaMPurpose.STEEL)
        main_factor, main_cap = f.SLAB_SPACING_MAX_MOMENT[1 if secondary else 0]

        def sigma_s(option: BarSpacing) -> float:
            return fyd * ratio * (as_req / width_mm * STRIP_MM) / option.area_mm2_per_m

        def max_spacing(option: BarSpacing) -> float:
            limit = min(main_factor * h_mm, main_cap)
            if h_mm > f.SLAB_CRACK_FREE_H_MM and not secondary:
                crack = crack_spacing_mm(sigma_s(option))
                limit = min(limit, crack if crack is not None else 0.0)
            return limit

        given = self._given(axis)
        bars = given or select_bar_spacing(
            as_req / width_mm * STRIP_MM, self.inputs.bar_sizes_mm, PAD_SPACINGS_MM, max_spacing
        )
        if bars is not None:
            self.chosen[axis] = bars.diameter_mm
            self.mats[axis] = Mat(axis, d_mm, bars)
        as_prov = bars.area_mm2_per_m * width_mm / STRIP_MM if bars else 0.0
        label = bars.label(self.inputs.bar_mark) if bars else "none fits"
        if axis in self.mats and as_prov > 0:
            self.mats[axis] = replace(self.mats[axis], ratio=min(1.0, as_req / as_prov))
        note = " (engineer's bars, checked)" if given else ""
        steps = [
            trace.step(
                id=f"{key}.bars",
                group="detailing",
                title=f"Bars along {axis}{note}",
                clause=self.code.clause_en1992(f.CL_9_3_1_1),
                formula="widest spacing of each size within the spacing limits, least area",
                template="",
                values={},
                value=label,
                unit="-",
            ),
            trace.step(
                id=f"{key}.as_prov",
                group="detailing",
                title="Steel provided",
                clause=self.code.clause_en1992(f.PAD_MIN_STEEL_CLAUSE),
                formula="As,prov ≥ As,req",
                template="",
                values={},
                value=as_prov,
                unit="mm²",
                limit=as_req,
                comparator=">=",
            ),
        ]
        if bars is not None:
            steps.append(
                trace.step(
                    id=f"{key}.spacing_max",
                    group="detailing",
                    title="Bar spacing (2h ≤ 250 mm; Table 7.3N above h 200 mm)",
                    clause=self.code.clause_en1992(f.PAD_SPACING_CLAUSE),
                    formula="s ≤ min(2h, 250, smax Table 7.3N at σs)",
                    template="σs = {fyd} × {r} × As,req / As,prov = {s}",
                    values={"fyd": fyd, "r": ratio, "s": sigma_s(bars)},
                    value=bars.spacing_mm,
                    unit="mm",
                    limit=max_spacing(bars),
                    comparator="<=",
                )
            )
        steps.append(
            trace.step(
                id=f"{key}.utilisation",
                group="flexure",
                title="Flexural utilisation",
                clause=self.code.clause_en1992(f.PAD_BENDING_CLAUSE),
                formula="As / As,prov",
                template="{a} / {p}",
                values={"a": as_flex, "p": as_prov or 1.0},
                value=as_flex / as_prov if as_prov else 9.99,
                unit="-",
                limit=1.0,
                comparator="<=",
                is_strength=True,
            )
        )
        return steps, as_prov

    def _distribution(
        self, key: str, d_mm: float, width_mm: float, ratio: float
    ) -> tuple[list[CalcStep], float, str]:
        """Strip: bars along the wall, max(As,min, 20 % of the transverse steel) as slab
        secondary steel (cl. 9.3.1.1(2), VERIFY for strip footings), at 3h ≤ 400 mm."""
        fctm = f.FCTM_COEFF * self.materials.fck_MPa ** (2 / 3)
        min_ratio = max(f.AS_MIN_FCTM_COEFF * fctm / self.materials.fyk_MPa, f.AS_MIN_RATIO)
        as_req = max(
            min_ratio * width_mm * d_mm,
            f.SLAB_SECONDARY_RATIO * self.main_as_per_m * width_mm / STRIP_MM,
        )
        depth = trace.step(
            id=f"{key}.d",
            group="geometry",
            title="Effective depth, distribution bars along the wall (inner layer)",
            clause="Section geometry",
            formula="d = h - c - φouter - φ/2",
            template="",
            values={},
            value=d_mm,
            unit="mm",
        )
        step = trace.step(
            id=f"{key}.as_min",
            group="detailing",
            title="Distribution steel along the wall",
            clause=self.code.clause_en1992(f.CL_9_3_1_1),
            formula="As = max(As,min, 0.2 As,main)",
            template="max(max(0.26 × {fctm} / {fyk}, 0.0013) × {b} × {d}, 0.2 × {m} × {b} / 1000)",
            values={
                "fctm": fctm,
                "fyk": self.materials.fyk_MPa,
                "b": width_mm,
                "d": d_mm,
                "m": self.main_as_per_m,
            },
            value=as_req,
            unit="mm²",
        )
        bar_steps, as_prov = self._bars(key, "x", d_mm, width_mm, as_req, 0.0, ratio, True)
        kept = [x for x in bar_steps if not x.id.endswith(".utilisation")]
        label = str(next(x.value for x in kept if x.id.endswith(".bars")))
        return [depth, step, *kept], as_prov, label

    # --- shear and punching ------------------------------------------------------------------

    def _shear(
        self,
        key: str,
        axis: Axis,
        d_mm: float,
        width_mm: float,
        span_mm: float,
        c_along: float,
        as_prov: float,
    ) -> list[CalcStep]:
        at = c_along / 2 + d_mm
        if at >= span_mm / 2:
            return [self._note(f"{key}.shear", "the section at d lies outside the pad: no check")]
        case, v_ed = max(
            ((n, fld.force_beyond(axis, at)) for n, fld in self.sizing.uls), key=lambda t: t[1]
        )
        section = BeamSection(
            b_mm=width_mm, h_mm=self.sizing.thickness_mm, d_mm=d_mm, d2_mm=self.inputs.cover_mm
        )
        vc_steps, v_rd_c = concrete_resistance_steps(
            prefix=f"{key}.shear",
            code=self.code,
            section=section,
            fck_MPa=self.materials.fck_MPa,
            as_mm2=as_prov,
        )
        return [
            *vc_steps,
            trace.step(
                id=f"{key}.shear.v_ed",
                group="shear",
                title=f"Full-width shear at d from the face ({case}): VEd ≤ VRd,c",
                clause=self.code.clause_en1992(f.PAD_SHEAR_CLAUSE),
                formula="VEd = soil reaction beyond d from the face, full width",
                template="",
                values={},
                value=n_to_kn(v_ed),
                unit="kN",
                limit=n_to_kn(v_rd_c),
                comparator="<=",
                is_strength=True,
            ),
        ]

    def _punching(self, depths: dict[Axis, float], provided: dict[Axis, float]) -> list[CalcStep]:
        s, i = self.sizing, self.inputs
        d_mm = (depths["x"] + depths["y"]) / 2
        cx, cy = i.column_mm
        key = f"{self._prefix}.punching"
        gamma_c = self.code.gamma_m(GammaMPurpose.CONCRETE_SHEAR)
        k = min(1 + math.sqrt(f.SHEAR_K_DEPTH_REF_MM / d_mm), f.SHEAR_K_MAX)
        rho_x = provided["x"] / (s.width_mm * depths["x"])
        rho_y = provided["y"] / (s.length_mm * depths["y"])
        rho = min(math.sqrt(rho_x * rho_y), f.SHEAR_RHO_L_MAX)
        fck = self.materials.fck_MPa
        v_c = max(
            f.SHEAR_CRDC_NUMERATOR / gamma_c * k * (100 * rho * fck) ** (1 / 3),
            f.SHEAR_VMIN_COEFF * k**1.5 * math.sqrt(fck),
        )
        n_max = max(n for _, n in i.loads.uls)
        ex = abs(i.loads.My_Nmm) / n_max
        ey = abs(i.loads.Mx_Nmm) / n_max
        nu = f.NU_COEFF * (1 - fck / f.NU_FCK_REF_MPa)
        v_rd_max = f.PAD_VRD_MAX_NU_FACTOR * nu * fck / gamma_c
        beta0 = 1 + f.PAD_BETA_COEFF * math.hypot(ey / cx, ex / cy)
        v_face = beta0 * n_max / (2 * (cx + cy) * d_mm)
        steps = [
            trace.step(
                id=f"{key}.v_face",
                group="shear",
                title="Shear at the column face: vEd,0 ≤ vRd,max",
                clause=self.code.clause_en1992(f.PAD_FACE_CLAUSE),
                formula="vEd,0 = β VEd / (u0 d) ≤ 0.4 ν fcd",
                template="{b} × {V} × 10³ / ({u} × {d})",
                values={"b": beta0, "V": n_to_kn(n_max), "u": 2 * (cx + cy), "d": d_mm},
                value=v_face,
                unit="MPa",
                limit=v_rd_max,
                comparator="<=",
                is_strength=True,
            )
        ]
        worst: tuple[float, float, float, float, float, float] | None = None
        a = f.PAD_PUNCHING_FIRST_A_D * d_mm
        while a <= f.PAD_PUNCHING_LAST_A_D * d_mm + 1e-9:
            if cx + 2 * a >= s.length_mm or cy + 2 * a >= s.width_mm:
                break
            u = 2 * (cx + cy) + 2 * math.pi * a
            area = cx * cy + 2 * a * (cx + cy) + math.pi * a**2
            v_red = max(
                n - fld.q0_MPa * area for (_, n), (_, fld) in zip(i.loads.uls, s.uls, strict=True)
            )
            beta = 1 + f.PAD_BETA_COEFF * math.hypot(ey / (cx + 2 * a), ex / (cy + 2 * a))
            v_ed = beta * v_red / (u * d_mm)
            v_rd = v_c * 2 * d_mm / a
            if worst is None or v_ed / v_rd > worst[4] / worst[5]:
                worst = (a, u, v_red, beta, v_ed, v_rd)
            a += f.PAD_PUNCHING_STEP_A_D * d_mm
        if worst is None:
            return [
                *steps,
                self._note(f"{key}.perimeter", "control perimeters lie outside the pad"),
            ]
        a, u, v_red, beta, v_ed, v_rd = worst
        steps += [
            self._note(
                f"{key}.perimeter",
                f"governing a = {a:.0f} mm ({a / d_mm:.2f}d), u = {u:.0f} mm, d = {d_mm:.1f} mm",
            ),
            trace.step(
                id=f"{key}.v_ed",
                group="shear",
                title="Punching shear stress",
                clause=self.code.clause_en1992(f.PAD_PUNCHING_CLAUSE),
                formula="vEd = β VEd,red / (u d), VEd,red = VEd - reaction inside u",
                template="{b} × {V} × 10³ / ({u} × {d})",
                values={"b": beta, "V": n_to_kn(v_red), "u": u, "d": d_mm},
                value=v_ed,
                unit="MPa",
            ),
            trace.step(
                id=f"{key}.v_rd",
                group="shear",
                title="Punching resistance: vEd ≤ vRd,c 2d/a",
                clause=self.code.clause_en1992(f.PAD_PUNCHING_CLAUSE),
                formula="vRd = max(CRd,c k (100 ρl fck)^⅓, vmin) × 2d/a, ρl = √(ρx ρy)",
                template="{vc} × 2 × {d} / {a}",
                values={"vc": v_c, "d": d_mm, "a": a},
                value=v_ed,
                unit="MPa",
                limit=v_rd,
                comparator="<=",
                is_strength=True,
            ),
        ]
        return steps

    # --- helpers --------------------------------------------------------------------------------

    def _quasi_permanent_ratio(self) -> tuple[float, CalcStep]:
        loads = self.inputs.loads
        quasi = [c for c in self.code.sls_combinations() if "quasi-permanent" in c.name]
        psi2 = quasi[0].factors["imposed"].adverse if quasi else 1.0
        n_max = max(n for _, n in loads.uls)
        ratio = min((loads.gk_N + psi2 * loads.qk_N) / n_max, 1.0) if n_max > 0 else 1.0
        return ratio, trace.step(
            id=f"{self._prefix}.quasi_permanent_ratio",
            group="detailing",
            title="Quasi-permanent / ULS load ratio (steel stress for crack control)",
            clause=self.code.clause_en1992(f.PAD_SPACING_CLAUSE),
            formula="(Gk + ψ2 Qk) / NEd",
            template="({G} + {psi} × {Q}) / {N}",
            values={
                "G": n_to_kn(loads.gk_N),
                "psi": psi2,
                "Q": n_to_kn(loads.qk_N),
                "N": n_to_kn(n_max),
            },
            value=ratio,
            unit="-",
        )

    @property
    def _prefix(self) -> str:
        return f"foundation.{self.inputs.element_id}.{'strip' if self.inputs.strip else 'pad'}"

    def _note(self, key: str, value: str) -> CalcStep:
        return trace.step(
            id=key,
            group="geometry",
            title="Note",
            clause=self.code.clause_en1992(f.PAD_PUNCHING_CLAUSE),
            formula="",
            template="",
            values={},
            value=value,
            unit="-",
        )

    def _fail(self, key: str) -> CalcStep:
        return trace.step(
            id=key,
            group="detailing",
            title="Compression steel is not used in pads: increase h",
            clause=self.code.clause_en1992(f.PAD_BENDING_CLAUSE),
            formula="",
            template="",
            values={},
            value=1.0,
            unit="-",
            limit=0.0,
            comparator="<=",
        )
