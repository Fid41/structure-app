"""BS 8110 combined footing design (spec 22 step 2b, unit 5.6): two columns, rectangular.

Plan and analysis from `design.combined`. Longitudinal: bottom bars for the sagging moment at
the column faces, top bars for the hogging between the columns (cl. 3.11.2.2, 3.11.3.1), full
width shear at d from the faces (cl. 3.11.3.4 a). Transverse: each column's band (column +
1.5d each side, practice, VERIFY) for its moment at the face, minimum steel elsewhere, band
shear at d. Punching per column on the 1.5d perimeter (cl. 3.7.7.6), open at a near footing
end, and the column face maximum (cl. 3.7.7.2). Bars, shear and spacing rules as BS 8110 pads.
"""

from dataclasses import dataclass

from engine.calc_trace import CalcStep, trace
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.beam import BeamMaterials, design_flexure
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.pad import (
    BEARING_CLAUSE,
    PUNCHING_PERIMETER_D,
    BendingAxis,
    PadInputs,
    _Pad,
    effective_punching,
)
from engine.design import combined as cb
from engine.design.beam_geometry import BeamSection
from engine.design.errors import DesignInputError
from engine.design.pad import Axis, PadLoads, PadSizing, thickness_candidates
from engine.units import n_to_kn, nmm_to_knm


@dataclass(frozen=True)
class CombinedDesign:
    sizing: cb.CombinedSizing
    steps: tuple[CalcStep, ...]
    bars: dict[str, str]  # bottom x, bottom y, top x
    status: str
    utilisation: float | None
    places: dict[str, cb.Place]  # bars for the schedule (spec 25 step 2d)


def design_combined(
    inputs: cb.CombinedInputs, materials: BeamMaterials, code: BS8110
) -> CombinedDesign:
    """The thinnest footing (the engineer's thickness, else 300 mm up in 50 mm steps) whose
    every check passes; the last tried, failing, when none does."""
    if materials.fy_MPa not in f.STEEL_CLASS_BY_FY:
        raise DesignInputError(
            f"footing steel fy must be 250, 410 or 460, got {materials.fy_MPa:g}"
        )
    design: CombinedDesign | None = None
    for h in thickness_candidates(
        inputs.given_mm[2], inputs.soil.founding_depth_mm, inputs.min_thickness_mm
    ):
        design = _Combined(
            inputs, materials, code, cb.size_combined(inputs, h, BEARING_CLAUSE)
        ).run()
        if design.status == "pass":
            return design
    if design is None:  # pragma: no cover - thickness_candidates is never empty
        raise DesignInputError(f"{inputs.element_id}: no thickness to try")
    return design


@dataclass
class _Combined:
    i: cb.CombinedInputs
    materials: BeamMaterials
    code: BS8110
    z: cb.CombinedSizing

    def _helper(self, given_x: bool) -> _Pad:
        """A BS 8110 pad designer used for its bar, shear and note rules."""
        i, z = self.i, self.z
        c1, c2 = i.columns
        total = PadLoads(c1.loads.gk_N + c2.loads.gk_N, c1.loads.qk_N + c2.loads.qk_N, (), 0, 0)
        pad = PadInputs(
            i.element_id,
            total,
            i.soil,
            (c1.along_mm, c1.across_mm),
            i.concrete_unit_weight_kN_per_m3,
            i.cover_mm,
            i.bar_sizes_mm,
            i.bar_mark,
            given_bars=i.given_bars if given_x else (None, None),
        )
        return _Pad(
            pad,
            self.materials,
            self.code,
            PadSizing((), z.length_mm, z.width_mm, z.thickness_mm, ()),
        )

    def run(self) -> CombinedDesign:
        z = self.z
        sizes = max(self.i.bar_sizes_mm)
        start = {"x": sizes, "y": sizes, "top": sizes}
        if self.i.given_bars[0]:
            start["x"] = self.i.given_bars[0].diameter_mm
        if self.i.given_bars[1]:
            start["y"] = self.i.given_bars[1].diameter_mm
        body, (labels, places) = cb.settle(self._pass, start)
        result = (*z.steps, *body)
        fails = any(s.check is not None and s.check.status == "fail" for s in result)
        ratios = [
            s.value / s.check.limit
            for s in result
            if s.check is not None
            and s.check.strength
            and isinstance(s.value, float)
            and s.check.limit
        ]
        return CombinedDesign(
            z, result, labels, "fail" if fails else "pass", max(ratios, default=None), places
        )

    def _pass(
        self, phi: dict[str, float]
    ) -> tuple[list[CalcStep], tuple[dict[str, str], dict[str, cb.Place]], dict[str, float]]:
        i, z = self.i, self.z
        h, c = z.thickness_mm, i.cover_mm
        whole = (0.0, z.length_mm)
        bottom, top = self._helper(True), self._helper(False)
        key = f"foundation.{i.element_id}.combined"
        d_x, d_top = h - c - phi["x"] / 2, h - c - phi["top"] / 2
        d_y = h - c - phi["x"] - phi["y"] / 2
        sag, hog = cb.sagging(z, i), cb.hogging(z, i)
        steps, as_x = self._flexure(bottom, f"{key}.bottom_x", "x", d_x, z.width_mm, sag, "sagging")
        places = cb.take(bottom.mats, "x", "bottom_x", whole)
        chosen = {"x": bottom.chosen.get("x", phi["x"])}
        as_top = 0.0
        if hog.value > 0:
            more, as_top = self._flexure(
                top, f"{key}.top_x", "x", d_top, z.width_mm, hog, "hogging"
            )
            steps += more
            places |= cb.take(top.mats, "x", "top_x", whole)
            chosen["top"] = top.chosen.get("x", phi["top"])
        labels = {
            "x": self._label(steps, f"{key}.bottom_x"),
            "top": self._label(steps, f"{key}.top_x"),
        }
        outer, inner = cb.shears(z, i, d_x)
        for name, sec, as_mm2, d in (("outer", outer, as_x, d_x), ("inner", inner, as_top, d_top)):
            if sec is not None:
                steps += bottom._shear_check(
                    f"{key}.shear_{name}",
                    f"Longitudinal shear at d from the {name} column faces ({sec.case})",
                    sec.value,
                    z.width_mm,
                    d,
                    as_mm2,
                    "v = V / (B d)",
                    f.PAD_SHEAR_CLAUSE,
                )
        y_sizes: list[float] = []
        bands = 0.0
        for k, col in enumerate(i.columns):
            band = cb.band(z, i, k, d_y)
            bands += band
            case, m, v = cb.transverse(z, i, k, col.across_mm / 2 + d_y)
            more, as_y = self._flexure(
                bottom,
                f"{key}.{col.column_id}_y",
                "y",
                d_y,
                band,
                cb.Section(case, 0.0, m),
                "sagging",
            )
            steps += more
            places |= cb.take(bottom.mats, "y", col.column_id, cb.band_range(z, i, k, d_y))
            y_sizes.append(bottom.chosen.get("y", phi["y"]))
            labels[col.column_id] = self._label(more, f"{key}.{col.column_id}_y")
            if v > 0:
                steps += bottom._shear_check(
                    f"{key}.{col.column_id}_y.shear",
                    f"Transverse shear at d from the {col.column_id} "
                    f"face, band {band:.0f} mm ({case})",
                    v,
                    band,
                    d_y,
                    as_y,
                    "v = V / (band d)",
                    f.PAD_SHEAR_CLAUSE,
                )
            steps += self._punching(
                bottom, k, (d_x + d_y) / 2, (as_x / z.width_mm + as_y / band) / 2
            )
        rest = z.length_mm - bands
        if rest > 0:
            more, _ = self._minimum(bottom, f"{key}.rest_y", d_y, rest)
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
        face: str,
    ) -> tuple[list[CalcStep], float]:
        z = self.z
        where = "at a column face" if face == "sagging" else "between the columns"
        steps = [
            trace.step(
                id=f"{key}.d",
                group="geometry",
                title=f"Effective depth, {key.rsplit('.', 1)[1]}",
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
                title=f"Design moment {where} ({sec.case})",
                clause=self.code.clause(f.PAD_BENDING_CLAUSE),
                formula="M from the net soil pressure and the column loads (statics)",
                template="",
                values={},
                value=nmm_to_knm(sec.value),
                unit="kN·m",
            ),
        ]
        flex = design_flexure(
            element_id=self.i.element_id,
            location=key.rsplit(".", 1)[1],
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
            steps.append(
                helper._fail(
                    f"{key}.no_compression_steel",
                    "Compression steel is not used in footings: increase h",
                )
            )
        as_flex = flex.as_req_mm2 or 0.0
        min_steps, as_min = self._as_min(key, width_mm)
        bar_steps, as_prov, _ = helper._bars(
            key, axis, d_mm, width_mm, 0.0, max(as_flex, as_min), as_flex, False
        )
        return steps + min_steps + bar_steps, as_prov

    def _minimum(
        self, helper: _Pad, key: str, d_mm: float, width_mm: float
    ) -> tuple[list[CalcStep], float]:
        min_steps, as_min = self._as_min(key, width_mm)
        bar_steps, as_prov, _ = helper._bars(key, "y", d_mm, width_mm, 0.0, as_min, 0.0, False)
        return min_steps + [s for s in bar_steps if not s.id.endswith(".utilisation")], as_prov

    def _as_min(self, key: str, width_mm: float) -> tuple[list[CalcStep], float]:
        pct = f.MIN_TENSION_PCT_RECTANGULAR[f.STEEL_CLASS_BY_FY[self.materials.fy_MPa]]
        as_min = pct / 100 * width_mm * self.z.thickness_mm
        return [
            trace.step(
                id=f"{key}.as_min",
                group="detailing",
                title="Minimum tension steel",
                clause=self.code.clause(f.MIN_STEEL_TABLE),
                formula=f"As,min = {pct:g} % b h",
                template=f"As,min = {pct:g} / 100 × {{b}} × {{h}}",
                values={"b": width_mm, "h": self.z.thickness_mm},
                value=as_min,
                unit="mm²",
            )
        ], as_min

    def _punching(self, helper: _Pad, k: int, d_mm: float, rho_as_per_mm: float) -> list[CalcStep]:
        i, z = self.i, self.z
        col = i.columns[k]
        key = f"foundation.{i.element_id}.combined.{col.column_id}_punching"
        flush = cb.end_projection(z, i, k) <= 0
        u0 = col.across_mm + 2 * col.along_mm if flush else 2 * (col.along_mm + col.across_mm)
        n_max = max(n for _, n in col.loads.uls)
        vmax = min(f.V_MAX_SQRT_FCU_COEFF * self.materials.fcu_MPa**0.5, f.V_MAX_MPa)
        # Mx bends about the footing axis (perpendicular to a free end), My about the cross
        # axis (parallel to it); x = the side parallel to the axis of bending
        face_steps, n_face = effective_punching(
            key,
            self.code,
            n_max,
            self._axes(col, col.along_mm, col.across_mm),
            free_edge=flush,
            where="face",
        )
        steps = [
            *face_steps,
            trace.step(
                id=f"{key}.v_face",
                group="shear",
                title=f"Shear at the {col.column_id} face",
                clause=self.code.clause(f.PAD_PUNCHING_FACE_CLAUSE),
                formula="vmax = V / (u0 d) ≤ 0.8√fcu, 5 N/mm²"
                + (" (V = Veff)" if face_steps else ""),
                template="v = {V} × 10³ / ({u} × {d})",
                values={"V": n_to_kn(n_face), "u": u0, "d": d_mm},
                value=n_face / (u0 * d_mm),
                unit="MPa",
                limit=vmax,
                comparator="<=",
                is_strength=True,
            ),
        ]
        found = cb.perimeter(z, i, k, PUNCHING_PERIMETER_D * d_mm, rounded=False)
        if found is None:
            return [
                *steps,
                helper._note(
                    f"{key}.perimeter",
                    "Punching perimeter at 1.5d",
                    "reaches the sides or the other column: longitudinal shear governs",
                ),
            ]
        u, area, open_end = found
        case, v_n = max(
            (
                (name, n - cb.reaction_inside(z, k, j, area))
                for j, (name, n) in enumerate(col.loads.uls)
            ),
            key=lambda t: t[1],
        )
        steps.append(
            helper._note(
                f"{key}.u",
                "Punching perimeter at 1.5d" + (" (open at the end)" if open_end else ""),
                f"u = {u:.0f} mm, d = {d_mm:.1f} mm",
            )
        )
        # sides of the perimeter: along the footing (open at a near end) and across it
        t = PUNCHING_PERIMETER_D * d_mm
        along = col.along_mm + (cb.end_projection(z, i, k) + t if open_end else 2 * t)
        across = col.across_mm + 2 * t
        veff_steps, veff = effective_punching(
            key, self.code, v_n, self._axes(col, along, across), free_edge=open_end
        )
        return (
            steps
            + veff_steps
            + helper._shear_check(
                key,
                f"Punching shear round {col.column_id} ({case})" + (": Veff" if veff_steps else ""),
                veff,
                u,
                d_mm,
                rho_as_per_mm * u,
                "v = Veff / (u d), V = N - reaction inside u"
                if veff_steps
                else "v = V / (u d), V = N - reaction inside u",
                f.PAD_PUNCHING_CLAUSE,
            )
        )

    @staticmethod
    def _axes(col: cb.CombinedColumn, along_mm: float, across_mm: float) -> tuple[BendingAxis, ...]:
        """The column's base moments with the side parallel to each bending axis."""
        return (
            BendingAxis("the footing axis", col.loads.Mx_Nmm, along_mm),
            BendingAxis("the cross axis", col.loads.My_Nmm, across_mm, parallel_to_free_edge=True),
        )

    @staticmethod
    def _label(steps: list[CalcStep], key: str) -> str:
        return next((str(s.value) for s in steps if s.id == f"{key}.bars"), "none")
