"""EC2 combined footing design (spec 22 step 2b-2, unit 5.6): two columns, rectangular.

Plan and analysis from `design.combined`. Longitudinal: bottom bars for the sagging at the
column faces, top bars for the hogging between the columns (Concrete Centre practice), As,min
(Expr. 9.1N), spacing (cl. 9.3.1.1(3)) and above h 200 mm Table 7.3N crack control, full width
shear at d against VRd,c (cl. 6.2.2(1)). Transverse: each column's band (column + 1.5d each
side, practice, VERIFY) for its moment at the face, minimum steel elsewhere, band shear at d.
Punching per column on control perimeters 0.5d to 2d (cl. 6.4.4(2)), open at a near footing
end with β 1.4 (VERIFY), else β from Expr. (6.43); column face vEd,0 ≤ vRd,max (cl. 6.4.5(3),
0.4 ν fcd, HIGH VERIFY). Bars and spacing rules as EC2 pads. Every value VERIFY.
"""

import math
from dataclasses import dataclass

from engine.calc_trace import CalcStep, trace
from engine.codes.base import GammaMPurpose
from engine.codes.ec2 import factors as f
from engine.codes.ec2.beam import EC2BeamMaterials, design_flexure
from engine.codes.ec2.beam_shear import concrete_resistance_steps
from engine.codes.ec2.code import EC2
from engine.codes.ec2.pad import EC2PadInputs, _Pad
from engine.design import combined as cb
from engine.design.beam_geometry import BeamSection
from engine.design.errors import DesignInputError
from engine.design.pad import SIZING_CLAUSE, Axis, PadLoads, PadSizing, thickness_candidates
from engine.units import n_to_kn, nmm_to_knm


@dataclass(frozen=True)
class EC2CombinedDesign:
    sizing: cb.CombinedSizing
    steps: tuple[CalcStep, ...]
    bars: dict[str, str]
    status: str
    utilisation: float | None
    places: dict[str, cb.Place]  # bars for the schedule (spec 25 step 2d)


def design_combined(
    inputs: cb.CombinedInputs, materials: EC2BeamMaterials, code: EC2
) -> EC2CombinedDesign:
    """The thinnest footing (the engineer's thickness, else 300 mm up in 50 mm steps) whose
    every check passes; the last tried, failing, when none does."""
    design: EC2CombinedDesign | None = None
    for h_mm in thickness_candidates(
        inputs.given_mm[2], inputs.soil.founding_depth_mm, inputs.min_thickness_mm
    ):
        sizing = cb.size_combined(inputs, h_mm, SIZING_CLAUSE)
        design = _Combined(inputs, materials, code, sizing).run()
        if design.status == "pass":
            return design
    if design is None:  # pragma: no cover - thickness_candidates is never empty
        raise DesignInputError(f"{inputs.element_id}: no thickness to try")
    return design


@dataclass
class _Combined:
    i: cb.CombinedInputs
    materials: EC2BeamMaterials
    code: EC2
    z: cb.CombinedSizing

    def _helper(self, given: bool) -> _Pad:
        """An EC2 pad designer used for its bar, spacing and crack rules."""
        i, z = self.i, self.z
        c1, c2 = i.columns
        uls = tuple(
            (name, n1 + n2) for (name, n1), (_, n2) in zip(c1.loads.uls, c2.loads.uls, strict=True)
        )
        total = PadLoads(c1.loads.gk_N + c2.loads.gk_N, c1.loads.qk_N + c2.loads.qk_N, uls, 0, 0)
        pad = EC2PadInputs(
            i.element_id,
            total,
            i.soil,
            (c1.along_mm, c1.across_mm),
            i.concrete_unit_weight_kN_per_m3,
            i.cover_mm,
            i.bar_sizes_mm,
            i.bar_mark,
            given_bars=i.given_bars if given else (None, None),
        )
        sizing = PadSizing((), z.length_mm, z.width_mm, z.thickness_mm, ())
        return _Pad(pad, self.materials, self.code, sizing)

    def run(self) -> EC2CombinedDesign:
        sizes = max(self.i.bar_sizes_mm)
        start = {"x": sizes, "y": sizes, "top": sizes}
        for slot, given in zip(("x", "y"), self.i.given_bars, strict=True):
            if given:
                start[slot] = given.diameter_mm
        ratio, ratio_step = self._helper(False)._quasi_permanent_ratio()
        body, (labels, places) = cb.settle(lambda phi: self._pass(phi, ratio), start)
        result = (*self.z.steps, ratio_step, *body)
        fails = any(s.check is not None and s.check.status == "fail" for s in result)
        ratios = [
            s.value / s.check.limit
            for s in result
            if s.check is not None
            and s.check.strength
            and isinstance(s.value, float)
            and s.check.limit
        ]
        status = "fail" if fails else "pass"
        return EC2CombinedDesign(self.z, result, labels, status, max(ratios, default=None), places)

    def _pass(
        self, phi: dict[str, float], ratio: float
    ) -> tuple[list[CalcStep], tuple[dict[str, str], dict[str, cb.Place]], dict[str, float]]:
        i, z = self.i, self.z
        h_mm, c_mm = z.thickness_mm, i.cover_mm
        whole = (0.0, z.length_mm)
        bottom, top = self._helper(True), self._helper(False)
        key = f"foundation.{i.element_id}.combined"
        d_x, d_top = h_mm - c_mm - phi["x"] / 2, h_mm - c_mm - phi["top"] / 2
        d_y = h_mm - c_mm - phi["x"] - phi["y"] / 2
        sag, hog = cb.sagging(z, i), cb.hogging(z, i)
        steps, as_x = self._flexure(bottom, f"{key}.bottom_x", "x", d_x, z.width_mm, sag, ratio)
        places = cb.take(bottom.mats, "x", "bottom_x", whole)
        chosen = {"x": bottom.chosen.get("x", phi["x"])}
        as_top = 0.0
        if hog.value > 0:
            more, as_top = self._flexure(top, f"{key}.top_x", "x", d_top, z.width_mm, hog, ratio)
            steps += more
            places |= cb.take(top.mats, "x", "top_x", whole)
            chosen["top"] = top.chosen.get("x", phi["top"])
        labels = {
            "x": self._label(steps, f"{key}.bottom_x"),
            "top": self._label(steps, f"{key}.top_x"),
        }
        outer, inner = cb.shears(z, i, d_x)
        for name, sec, as_mm2, d_mm in (
            ("outer", outer, as_x, d_x),
            ("inner", inner, as_top, d_top),
        ):
            if sec is not None:
                title = f"Longitudinal shear at d from the {name} column faces ({sec.case})"
                steps += self._shear(
                    f"{key}.shear_{name}", title, sec.value, z.width_mm, d_mm, as_mm2
                )
        y_sizes: list[float] = []
        bands = 0.0
        for k, col in enumerate(i.columns):
            band = cb.band(z, i, k, d_y)
            bands += band
            case, m, v = cb.transverse(z, i, k, col.across_mm / 2 + d_y)
            band_key = f"{key}.{col.column_id}_y"
            more, as_y = self._flexure(
                bottom, band_key, "y", d_y, band, cb.Section(case, 0.0, m), ratio
            )
            steps += more
            places |= cb.take(bottom.mats, "y", col.column_id, cb.band_range(z, i, k, d_y))
            y_sizes.append(bottom.chosen.get("y", phi["y"]))
            labels[col.column_id] = self._label(more, band_key)
            if v > 0:
                title = f"Transverse shear at d from the {col.column_id} face, band {band:.0f} mm"
                steps += self._shear(f"{band_key}.shear", f"{title} ({case})", v, band, d_y, as_y)
            rho = math.sqrt(as_x / (z.width_mm * d_x) * as_y / (band * d_y))
            steps += self._punching(bottom, k, (d_x + d_y) / 2, rho)
        rest = z.length_mm - bands
        if rest > 0:
            more = self._minimum(bottom, f"{key}.rest_y", d_y, rest, ratio)
            steps += more
            places |= cb.take(bottom.mats, "y", "rest_y", whole)
            y_sizes.append(bottom.chosen.get("y", phi["y"]))
            labels["y"] = self._label(more, f"{key}.rest_y")
        chosen["y"] = max(y_sizes)
        return steps, (labels, places), chosen

    def _flexure(
        self,
        helper: _Pad,
        key: str,
        axis: Axis,
        d_mm: float,
        width_mm: float,
        sec: cb.Section,
        ratio: float,
    ) -> tuple[list[CalcStep], float]:
        z = self.z
        location = key.rsplit(".", 1)[1]
        steps = [
            trace.step(
                id=f"{key}.d",
                group="geometry",
                title=f"Effective depth, {location}",
                clause="Section geometry",
                formula="d = h - c - φ/2 (inner layer: - φouter)",
                template="",
                values={},
                value=d_mm,
                unit="mm",
            ),
            trace.step(
                id=f"{key}.M",
                group="flexure",
                title=f"Design moment, {location} ({sec.case})",
                clause=self.code.clause_en1992(f.PAD_BENDING_CLAUSE),
                formula="M from the net soil pressure and the column loads (statics)",
                template="",
                values={},
                value=nmm_to_knm(sec.value),
                unit="kN·m",
            ),
        ]
        flex = design_flexure(
            element_id=self.i.element_id,
            location=location,
            face="sagging",
            section=BeamSection(
                b_mm=width_mm, h_mm=z.thickness_mm, d_mm=d_mm, d2_mm=self.i.cover_mm
            ),
            materials=self.materials,
            moment_Nmm=sec.value,
            code=self.code,
            element_kind="foundation",
        )
        steps += flex.steps
        if flex.as2_req_mm2 > 0 or flex.as_req_mm2 is None:
            steps.append(helper._fail(f"{key}.no_compression_steel"))
        as_flex = flex.as_req_mm2 or 0.0
        min_step, as_min = self._as_min(key, width_mm, d_mm)
        bar_steps, as_prov = helper._bars(
            key, axis, d_mm, width_mm, max(as_flex, as_min), as_flex, ratio
        )
        return [*steps, min_step, *bar_steps], as_prov

    def _minimum(
        self, helper: _Pad, key: str, d_mm: float, width_mm: float, ratio: float
    ) -> list[CalcStep]:
        min_step, as_min = self._as_min(key, width_mm, d_mm)
        bar_steps, _ = helper._bars(key, "y", d_mm, width_mm, as_min, 0.0, ratio, True)
        return [min_step, *(s for s in bar_steps if not s.id.endswith(".utilisation"))]

    def _as_min(self, key: str, width_mm: float, d_mm: float) -> tuple[CalcStep, float]:
        fctm = f.FCTM_COEFF * self.materials.fck_MPa ** (2 / 3)
        ratio = max(f.AS_MIN_FCTM_COEFF * fctm / self.materials.fyk_MPa, f.AS_MIN_RATIO)
        as_min = ratio * width_mm * d_mm
        return trace.step(
            id=f"{key}.as_min",
            group="detailing",
            title="Minimum tension steel",
            clause=self.code.clause_en1992(f.PAD_MIN_STEEL_CLAUSE),
            formula="As,min = max(0.26 fctm/fyk, 0.0013) b d",
            template="max(0.26 × {fctm} / {fyk}, 0.0013) × {b} × {d}",
            values={"fctm": fctm, "fyk": self.materials.fyk_MPa, "b": width_mm, "d": d_mm},
            value=as_min,
            unit="mm²",
        ), as_min

    def _shear(
        self, key: str, title: str, v_ed_N: float, width_mm: float, d_mm: float, as_mm2: float
    ) -> list[CalcStep]:
        section = BeamSection(
            b_mm=width_mm, h_mm=self.z.thickness_mm, d_mm=d_mm, d2_mm=self.i.cover_mm
        )
        vc_steps, v_rd_c = concrete_resistance_steps(
            prefix=key,
            code=self.code,
            section=section,
            fck_MPa=self.materials.fck_MPa,
            as_mm2=as_mm2,
        )
        return [
            *vc_steps,
            trace.step(
                id=f"{key}.v_ed",
                group="shear",
                title=f"{title}: VEd ≤ VRd,c",
                clause=self.code.clause_en1992(f.PAD_SHEAR_CLAUSE),
                formula="VEd = net soil reaction beyond the section, less the column loads",
                template="",
                values={},
                value=n_to_kn(v_ed_N),
                unit="kN",
                limit=n_to_kn(v_rd_c),
                comparator="<=",
                is_strength=True,
            ),
        ]

    def _punching(self, helper: _Pad, k: int, d_mm: float, rho_l: float) -> list[CalcStep]:
        i, z = self.i, self.z
        col = i.columns[k]
        al, ac = col.along_mm, col.across_mm
        key = f"foundation.{i.element_id}.combined.{col.column_id}_punching"
        gamma_c = self.code.gamma_m(GammaMPurpose.CONCRETE_SHEAR)
        fck = self.materials.fck_MPa
        k_d = min(1 + math.sqrt(f.SHEAR_K_DEPTH_REF_MM / d_mm), f.SHEAR_K_MAX)
        rho = min(rho_l, f.SHEAR_RHO_L_MAX)
        v_c = max(
            f.SHEAR_CRDC_NUMERATOR / gamma_c * k_d * (100 * rho * fck) ** (1 / 3),
            f.SHEAR_VMIN_COEFF * k_d**1.5 * math.sqrt(fck),
        )
        n_max = max(n for _, n in col.loads.uls)
        ex, ey = abs(col.loads.My_Nmm) / n_max, abs(col.loads.Mx_Nmm) / n_max

        def beta(a_mm: float, open_end: bool) -> float:
            if open_end:
                return f.PAD_BETA_OPEN_END
            return 1 + f.PAD_BETA_COEFF * math.hypot(ey / (al + 2 * a_mm), ex / (ac + 2 * a_mm))

        flush = cb.end_projection(z, i, k) <= 0
        u0 = min(ac + 3 * d_mm, ac + 2 * al) if flush else 2 * (al + ac)  # cl. 6.4.5(3)
        nu = f.NU_COEFF * (1 - fck / f.NU_FCK_REF_MPa)
        v_rd_max = f.PAD_VRD_MAX_NU_FACTOR * nu * fck / gamma_c
        b0 = beta(0.0, flush)
        steps = [
            trace.step(
                id=f"{key}.v_face",
                group="shear",
                title=f"Shear at the {col.column_id} face: vEd,0 ≤ vRd,max",
                clause=self.code.clause_en1992(f.PAD_FACE_CLAUSE),
                formula="vEd,0 = β VEd / (u0 d) ≤ 0.4 ν fcd",
                template="{b} × {V} × 10³ / ({u} × {d})",
                values={"b": b0, "V": n_to_kn(n_max), "u": u0, "d": d_mm},
                value=b0 * n_max / (u0 * d_mm),
                unit="MPa",
                limit=v_rd_max,
                comparator="<=",
                is_strength=True,
            )
        ]
        worst: tuple[float, float, float, float, float, float, bool] | None = None
        a_mm = f.PAD_PUNCHING_FIRST_A_D * d_mm
        while a_mm <= f.PAD_PUNCHING_LAST_A_D * d_mm + 1e-9:
            found = cb.perimeter(z, i, k, a_mm, rounded=True)
            if found is None:
                break
            u, area, open_end = found
            v_red = max(
                n - cb.reaction_inside(z, k, j, area) for j, (_, n) in enumerate(col.loads.uls)
            )
            b = beta(a_mm, open_end)
            v_ed, v_rd = b * v_red / (u * d_mm), v_c * 2 * d_mm / a_mm
            if worst is None or v_ed / v_rd > worst[4] / worst[5]:
                worst = (a_mm, u, v_red, b, v_ed, v_rd, open_end)
            a_mm += f.PAD_PUNCHING_STEP_A_D * d_mm
        if worst is None:
            note = "control perimeters reach the sides or the other column: beam shear governs"
            return [*steps, helper._note(f"{key}.perimeter", note)]
        a_mm, u, v_red, b, v_ed, v_rd, open_end = worst
        where = ", open at the footing end" if open_end else ""
        return [
            *steps,
            helper._note(
                f"{key}.perimeter",
                f"governing a = {a_mm:.0f} mm ({a_mm / d_mm:.2f}d){where}, u = {u:.0f} mm, "
                f"d = {d_mm:.1f} mm, β = {b:.3f}",
            ),
            trace.step(
                id=f"{key}.v_ed",
                group="shear",
                title=f"Punching round {col.column_id}: vEd ≤ vRd,c 2d/a",
                clause=self.code.clause_en1992(f.PAD_PUNCHING_CLAUSE),
                formula="vEd = β VEd,red / (u d); vRd = max(CRd,c k (100 ρl fck)^⅓, vmin) 2d/a",
                template="{b} × {V} × 10³ / ({u} × {d}) vs {vc} × 2 × {d} / {a}",
                values={"b": b, "V": n_to_kn(v_red), "u": u, "d": d_mm, "vc": v_c, "a": a_mm},
                value=v_ed,
                unit="MPa",
                limit=v_rd,
                comparator="<=",
                is_strength=True,
            ),
        ]

    @staticmethod
    def _label(steps: list[CalcStep], key: str) -> str:
        return next((str(s.value) for s in steps if s.id == f"{key}.bars"), "none")
