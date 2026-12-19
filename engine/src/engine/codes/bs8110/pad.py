"""BS 8110 pad footing design (spec 22 step 1b, unit 5.5).

Source: docs/verification/bs8110-tables.md, pad clauses (cl. 3.11, 3.7.7, 3.5.5.2) from the
founder's BS 8110-1:1997 copy. For bases lx is the LONGER side (cl. 3.11.1), the opposite of
the slab convention; the bars parallel to lx are the outer (lower) layer.

The plan size comes from `design.pad.size_pad`; this module designs a thickness: bending at
the column faces across the full width (cl. 3.11.2.2, 3.11.3.1), the cl. 3.11.3.2 bar
concentration, full-width shear at d from the face (cl. 3.11.3.4 a, simplified section of
cl. 3.4.5.10, no enhancement), punching on the 1.5d perimeter (cl. 3.7.7.6) and the column
face maximum (cl. 3.7.7.2). No shear reinforcement and no compression steel in pads (v1):
a thicker pad is tried instead (`design_pad`).
"""

from dataclasses import dataclass, field, replace

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.display import utilisation
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.beam import BeamMaterials, design_flexure
from engine.codes.bs8110.beam_shear import concrete_shear_steps
from engine.codes.bs8110.code import BS8110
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
# VERIFY (practice reading of cl. 3.11.3.2): for bars along an axis, lc = half the pad
# dimension across which they are spread, c = the column dimension in that direction, zone =
# column width + 1.5d each side, centred on the column.
CONCENTRATION_SHARE = 2.0 / 3.0  # BS 8110-1:1997 cl. 3.11.3.2
CONCENTRATION_C_FACTOR = 0.75  # BS 8110-1:1997 cl. 3.11.3.2: 3c/4
CONCENTRATION_D_FACTOR = 2.25  # BS 8110-1:1997 cl. 3.11.3.2: 9d/4
CONCENTRATION_ZONE_D = 1.5  # BS 8110-1:1997 cl. 3.11.3.2: 1.5d from the column face
SETTLE_PASSES = 3
# Founder (spec 22): BS 8110 projects size pads by permissible stress; no EN 1997 factors.
BEARING_CLAUSE = (
    "Allowable bearing pressure checked at service loads (permissible stress); EN 1997 not applied"
)
PUNCHING_PERIMETER_D = 1.5  # BS 8110-1:1997 cl. 3.7.7.6


@dataclass(frozen=True)
class PadInputs:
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
    # A strip footing (spec 22 step 2a): a 1 m run along the wall (x), the wall thickness
    # across it (column_mm = (1000, t)); transverse bars along y, distribution bars along x.
    strip: bool = False
    min_thickness_mm: float | None = None  # starter anchorage (spec 25 step 2c)
    min_width_mm: float | None = None  # a wall strip: wall + 2 × the minimum projection


@dataclass(frozen=True)
class PadDesign:
    sizing: PadSizing
    steps: tuple[CalcStep, ...]
    bars: tuple[str, str]  # x, y labels
    status: str
    utilisation: float | None
    mats: tuple[Mat, ...] = ()  # each direction that has bars (spec 25 step 2d)


def design_pad(inputs: PadInputs, materials: BeamMaterials, code: BS8110) -> PadDesign:
    """The thinnest pad (the engineer's thickness, else 300 mm up in 50 mm steps) whose
    every check passes; the last tried, failing, when none does."""
    if materials.fy_MPa not in f.STEEL_CLASS_BY_FY:
        raise DesignInputError(f"pad steel fy must be 250, 410 or 460, got {materials.fy_MPa:g}")
    given_h = inputs.given_mm[2]
    design: PadDesign | None = None
    for h in thickness_candidates(given_h, inputs.soil.founding_depth_mm, inputs.min_thickness_mm):
        sizing = size_pad(
            *plan_inputs(inputs, h),
            clause=BEARING_CLAUSE,
            sized_text=plan_text(inputs.strip),
            min_width_mm=inputs.min_width_mm,
        )
        design = _Pad(inputs, materials, code, sizing).run()
        if design.status == "pass":
            return design
    if design is None:  # pragma: no cover - thickness_candidates is never empty
        raise DesignInputError(f"{inputs.element_id}: no thickness to try")
    return design


@dataclass(frozen=True)
class BendingAxis:
    """A column base moment for the effective punching shear: the axis it bends about, M, and
    x, the side of the perimeter (or of the column, at the face) parallel to that axis."""

    name: str
    moment_Nmm: float
    x_mm: float
    parallel_to_free_edge: bool = False


def effective_punching(
    key: str,
    code: BS8110,
    v_n: float,
    axes: tuple[BendingAxis, ...],
    free_edge: bool = False,
    where: str = "perimeter",
) -> tuple[list[CalcStep], float]:
    """Effective shear for moment transfer (cl. 3.11.3.4 b) → cl. 3.7.6), each axis on its own,
    the worse governs. Away from a free edge: Veff = V (1 + 1.5 M / (V x)) (cl. 3.7.6.2, eq. 25);
    no step where there is no moment. At a free edge (a combined footing flush at its end,
    cl. 3.7.6.3): bending about an axis parallel to the edge Veff = 1.25 V; perpendicular to it
    Veff = V (1.25 + 1.5 M / (V x)) (eq. 26). `where`: "perimeter" or "face" (cl. 3.7.6.4)."""
    k = f.PUNCHING_MOMENT_FACTOR
    found: list[tuple[float, str, str, dict[str, float]]] = []
    for a in axes:
        m, x = abs(a.moment_Nmm), a.x_mm
        values = {"V": n_to_kn(v_n), "M": nmm_to_knm(m), "x": x / 1000}
        if not m:
            continue
        if not free_edge:
            found.append((v_n + k * m / x, a.name, "Veff = {V} + 1.5 × {M} / {x}", values))
        elif a.parallel_to_free_edge:
            found.append(
                (f.EDGE_SHEAR_FACTOR * v_n, a.name, "Veff = 1.25 × {V}", {"V": values["V"]})
            )
        else:
            found.append(
                (
                    f.EDGE_SHEAR_FACTOR * v_n + k * m / x,
                    a.name,
                    "Veff = 1.25 × {V} + 1.5 × {M} / {x}",
                    values,
                )
            )
    if free_edge and not found:
        found.append(
            (f.EDGE_SHEAR_FACTOR * v_n, "no moment", "Veff = 1.25 × {V}", {"V": n_to_kn(v_n)})
        )
    if not found:
        return [], v_n
    veff, axis, template, values = max(found, key=lambda t: t[0])
    others = "; ".join(f"about {n}: {n_to_kn(v):.1f} kN" for v, n, _, _ in found if n != axis)
    governs = "no base moment" if axis == "no moment" else f"about {axis} governs"
    edge = ", free edge" if free_edge else ""
    step = trace.step(
        id=f"{key}.veff" + ("_face" if where == "face" else ""),
        group="shear",
        title=f"Effective shear for the base moment at the {where}{edge} ({governs}"
        + (f"; {others})" if others else ")"),
        clause=code.clause(f.PUNCHING_EDGE_CLAUSE if free_edge else f.PUNCHING_MOMENT_CLAUSE)
        + (f", {f.PUNCHING_FACE_MOMENT_CLAUSE}" if where == "face" else ""),
        formula=(
            "Veff = 1.25 V (axis parallel to the free edge); "
            "Veff = V (1.25 + 1.5 M / (V x)) (perpendicular)"
            if free_edge
            else "Veff = V (1 + 1.5 M / (V x)), x = side parallel to the bending axis"
        ),
        template=template,
        values=values,
        value=n_to_kn(veff),
        unit="kN",
    )
    return [step], veff


@dataclass
class _Pad:
    inputs: PadInputs
    materials: BeamMaterials
    code: BS8110
    sizing: PadSizing
    chosen: dict[Axis, float] = field(default_factory=dict)
    mats: dict[Axis, Mat] = field(default_factory=dict)

    def _given_size(self, axis: Axis) -> float | None:
        given = self.inputs.given_bars[0 if axis == "x" else 1]
        return given.diameter_mm if given else None

    def run(self) -> PadDesign:
        s = self.sizing
        lx_axis: Axis = "x" if s.length_mm >= s.width_mm else "y"
        steps = list(s.steps)
        if self.inputs.strip:
            lx_axis = "y"
            steps.append(self._note("lx", "Strip footing", STRIP_TEXT))
        else:
            steps.append(
                self._note(
                    "lx",
                    "lx (longer side) and ly (shorter side), cl. 3.11.1",
                    self._lx_text(lx_axis),
                )
            )
        other: Axis = "y" if lx_axis == "x" else "x"
        h, c = s.thickness_mm, self.inputs.cover_mm
        # d from the bars chosen: start from the largest size, design again with the sizes
        # chosen until they repeat (at most 3 passes, as beams; see below when they do not).
        axes: tuple[Axis, Axis] = ("x", "y")
        phi: dict[Axis, float] = {
            a: self._given_size(a) or max(self.inputs.bar_sizes_mm) for a in axes
        }
        body: list[CalcStep] = []
        labels: dict[Axis, str] = {}
        kept: tuple[list[CalcStep], dict[Axis, str], dict[Axis, Mat]] | None = None
        for _ in range(SETTLE_PASSES):
            self.chosen, self.mats = {}, {}
            depths: dict[Axis, float] = {
                lx_axis: h - c - phi[lx_axis] / 2,
                other: h - c - phi[lx_axis] - phi[other] / 2,
            }
            body = []
            provided: dict[Axis, float] = {}
            for axis in (lx_axis, other):
                step_list, as_prov, label = self._direction(axis, depths[axis], axis == lx_axis)
                body += step_list
                provided[axis], labels[axis] = as_prov, label
            if not self.inputs.strip:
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
        result = tuple(steps + body)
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
        return PadDesign(
            s,
            result,
            (labels["x"], labels["y"]),
            "fail" if fails else "pass",
            max(ratios) if ratios else None,
            tuple(self.mats[a] for a in ("x", "y") if a in self.mats),
        )

    # --- one direction of bars ------------------------------------------------------------

    def _direction(self, axis: Axis, d_mm: float, outer: bool) -> tuple[list[CalcStep], float, str]:
        s, i = self.sizing, self.inputs
        span_mm = s.length_mm if axis == "x" else s.width_mm
        width_mm = s.width_mm if axis == "x" else s.length_mm
        c_along = i.column_mm[0] if axis == "x" else i.column_mm[1]
        c_across = i.column_mm[1] if axis == "x" else i.column_mm[0]
        key = f"{self._prefix}.{axis}"
        name = f"bars along {axis} ({'outer' if outer else 'inner'} layer)"
        if i.strip and axis == "x":
            return self._distribution(key, d_mm, width_mm)
        case, moment = max(
            ((n, fld.moment_beyond(axis, c_along / 2)) for n, fld in s.uls), key=lambda t: t[1]
        )
        steps: list[CalcStep] = [
            trace.step(
                id=f"{key}.d",
                group="geometry",
                title=f"Effective depth, {name}",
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
                title=f"Moment at the {self._face} face, {name} ({case})",
                clause=self.code.clause(f.PAD_BENDING_CLAUSE),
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
            steps.append(
                self._fail(
                    f"{key}.no_compression_steel",
                    "Compression steel is not used in pads: increase h",
                )
            )
        steel = f.STEEL_CLASS_BY_FY[self.materials.fy_MPa]
        as_min = f.MIN_TENSION_PCT_RECTANGULAR[steel] / 100 * width_mm * s.thickness_mm
        as_req = max(as_flex, as_min)
        steps.append(
            trace.step(
                id=f"{key}.as_min",
                group="detailing",
                title="Minimum tension steel",
                clause=self.code.clause(f.MIN_STEEL_TABLE),
                formula=f"As,min = {f.MIN_TENSION_PCT_RECTANGULAR[steel]:g} % b h",
                template=f"As,min = {f.MIN_TENSION_PCT_RECTANGULAR[steel]:g} / 100 × {{b}} × {{h}}",
                values={"b": width_mm, "h": s.thickness_mm},
                value=as_min,
                unit="mm²",
            )
        )
        lc = width_mm / 2
        threshold = CONCENTRATION_C_FACTOR * c_across + CONCENTRATION_D_FACTOR * d_mm
        concentrate = lc > threshold and not i.strip  # cl. 3.11.3.2 is for pads
        if not i.strip:
            steps.append(
                trace.step(
                    id=f"{key}.lc",
                    group="detailing",
                    title="Bar distribution, cl. 3.11.3.2",
                    clause=self.code.clause(f.PAD_DISTRIBUTION_CLAUSE),
                    formula="lc > 3c/4 + 9d/4: 2/3 of As within 1.5d of the column face",
                    template="lc = {lc} vs 3 × {c} / 4 + 9 × {d} / 4 = {t}",
                    values={"lc": lc, "c": c_across, "d": d_mm, "t": threshold},
                    value="concentrated" if concentrate else "uniform",
                    unit="-",
                )
            )
        bar_steps, as_prov, label = self._bars(
            key, axis, d_mm, width_mm, c_across, as_req, as_flex, concentrate
        )
        steps += bar_steps
        steps += self._shear(key, axis, d_mm, width_mm, span_mm, c_along, as_prov)
        return steps, as_prov, label

    def _bars(
        self,
        key: str,
        axis: Axis,
        d_mm: float,
        width_mm: float,
        c_across: float,
        as_req: float,
        as_flex: float,
        concentrate: bool,
    ) -> tuple[list[CalcStep], float, str]:
        i = self.inputs
        given = i.given_bars[0 if axis == "x" else 1]
        prefix = self.materials.bar_prefix(i.bar_mark)
        zone = (
            min(width_mm, c_across + 2 * CONCENTRATION_ZONE_D * d_mm) if concentrate else width_mm
        )

        def pick(per_m: float, sizes: tuple[float, ...]) -> BarSpacing | None:
            if given is not None:
                return given
            return select_bar_spacing(
                per_m, sizes, PAD_SPACINGS_MM, lambda option: self._max_spacing(d_mm, option)
            )

        if concentrate and zone < width_mm:
            inner = pick(CONCENTRATION_SHARE * as_req / zone * STRIP_MM, i.bar_sizes_mm)
            if inner:
                self.chosen[axis] = inner.diameter_mm
            outer = pick(
                (1 - CONCENTRATION_SHARE) * as_req / (width_mm - zone) * STRIP_MM,
                (inner.diameter_mm,) if inner else i.bar_sizes_mm,
            )
            as_prov = (
                (inner.area_mm2_per_m * zone + outer.area_mm2_per_m * (width_mm - zone)) / STRIP_MM
                if inner and outer
                else 0.0
            )
            if inner and outer:
                self.mats[axis] = Mat(axis, d_mm, inner, zone, outer)
            zone_ok = (
                inner is not None
                and inner.area_mm2_per_m * zone / STRIP_MM >= (CONCENTRATION_SHARE * as_req) - 1e-9
            )
            label = (
                f"{inner.label(prefix)} in the middle {zone:g} mm, {outer.label(prefix)} outside"
                if inner and outer
                else "none fits"
            )
        else:
            bars = pick(as_req / width_mm * STRIP_MM, i.bar_sizes_mm)
            if bars:
                self.chosen[axis] = bars.diameter_mm
                self.mats[axis] = Mat(axis, d_mm, bars)
            as_prov = bars.area_mm2_per_m * width_mm / STRIP_MM if bars else 0.0
            zone_ok = True
            label = bars.label(prefix) if bars else "none fits"
        if axis in self.mats and as_prov > 0:
            self.mats[axis] = replace(self.mats[axis], ratio=min(1.0, as_req / as_prov))
        note = " (engineer's bars, checked)" if given else ""
        steps = [
            trace.step(
                id=f"{key}.bars",
                group="detailing",
                title=f"Bars along {axis}{note}",
                clause=self.code.clause(f.SLAB_SPACING_CLAUSE),
                formula="widest spacing of each size within the spacing limit, least area",
                template="",
                values={},
                value=label,
                unit="-",
            ),
            trace.step(
                id=f"{key}.as_prov",
                group="detailing",
                title="Steel provided",
                clause=self.code.clause(f.MIN_STEEL_TABLE),
                formula="As,prov ≥ As,req",
                template="",
                values={},
                value=as_prov,
                unit="mm²",
                limit=as_req,
                comparator=">=",
            ),
            trace.step(
                id=f"{key}.utilisation",
                group="flexure",
                title="Flexural utilisation",
                clause=self.code.clause(f.PAD_BENDING_CLAUSE),
                formula="As / As,prov",
                template="{a} / {p}",
                values={"a": as_flex, "p": as_prov or 1.0},
                value=as_flex / as_prov if as_prov else 9.99,
                unit="-",
                limit=1.0,
                comparator="<=",
                is_strength=True,
            ),
        ]
        if not zone_ok:
            steps.append(
                self._fail(
                    f"{key}.zone", "Bars in the middle zone give less than 2/3 of As (cl. 3.11.3.2)"
                )
            )
        return steps, as_prov, label

    def _distribution(
        self, key: str, d_mm: float, width_mm: float
    ) -> tuple[list[CalcStep], float, str]:
        """Strip: bars along the wall at the minimum steel (Table 3.25, as slab distribution
        steel), no bending along the wall."""
        s = self.sizing
        steel = f.STEEL_CLASS_BY_FY[self.materials.fy_MPa]
        pct = f.MIN_TENSION_PCT_RECTANGULAR[steel]
        as_min = pct / 100 * width_mm * s.thickness_mm
        steps = [
            trace.step(
                id=f"{key}.as_min",
                group="detailing",
                title="Distribution steel along the wall (minimum steel)",
                clause=self.code.clause(f.MIN_STEEL_TABLE),
                formula=f"As,min = {pct:g} % b h",
                template=f"As,min = {pct:g} / 100 × {{b}} × {{h}}",
                values={"b": width_mm, "h": s.thickness_mm},
                value=as_min,
                unit="mm²",
            )
        ]
        bar_steps, as_prov, label = self._bars(key, "x", d_mm, width_mm, 0.0, as_min, 0.0, False)
        return steps + [x for x in bar_steps if not x.id.endswith(".utilisation")], as_prov, label

    @property
    def _face(self) -> str:
        return "wall" if self.inputs.strip else "column"

    def _max_spacing(self, d_mm: float, bars: BarSpacing) -> float:
        """Slab rules, cl. 3.12.11.2.7, Table 3.28 at 0 % (pads: no redistribution)."""
        steel = f.STEEL_CLASS_BY_FY[self.materials.fy_MPa]
        clear = min(f.SLAB_MAX_CLEAR_D_RATIO * d_mm, f.SLAB_MAX_CLEAR_MM)
        pct = 100 * bars.area_mm2_per_m / (STRIP_MM * d_mm)
        if self.sizing.thickness_mm > f.SLAB_SPACING_FREE_H_MM[steel] and (
            pct >= f.SLAB_SPACING_FREE_PCT
        ):
            table = f.MAX_CLEAR_MM_BY_STEEL_CLASS[steel]
            clear = min(clear, table if pct >= f.SLAB_SPACING_FULL_TABLE_PCT else table / pct)
        return clear + bars.diameter_mm

    # --- shear --------------------------------------------------------------------------------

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
            return [
                self._note(
                    f"{key}.shear",
                    "Full-width shear at d from the face",
                    "the section at d lies outside the pad: no check",
                )
            ]
        case, v_n = max(
            ((n, fld.force_beyond(axis, at)) for n, fld in self.sizing.uls), key=lambda t: t[1]
        )
        return self._shear_check(
            f"{key}.shear",
            f"Full-width shear at d from the face ({case})",
            v_n,
            width_mm,
            d_mm,
            as_prov,
            "v = V / (b d)",
            f.PAD_SHEAR_CLAUSE,
        )

    def _punching(self, depths: dict[Axis, float], provided: dict[Axis, float]) -> list[CalcStep]:
        s, i = self.sizing, self.inputs
        d = (depths["x"] + depths["y"]) / 2
        cx, cy = i.column_mm
        key = f"{self._prefix}.punching"
        n_max = max(n for _, n in i.loads.uls)
        u0 = 2 * (cx + cy)
        loads = i.loads
        face_steps, n_face = effective_punching(
            key,
            self.code,
            n_max,
            (BendingAxis("x", loads.Mx_Nmm, cx), BendingAxis("y", loads.My_Nmm, cy)),
            where="face",
        )
        v_face = n_face / (u0 * d)
        vmax = min(f.V_MAX_SQRT_FCU_COEFF * self.materials.fcu_MPa**0.5, f.V_MAX_MPa)
        steps = [
            *face_steps,
            trace.step(
                id=f"{key}.v_face",
                group="shear",
                title="Shear at the column face",
                clause=self.code.clause(f.PAD_PUNCHING_FACE_CLAUSE),
                formula="vmax = V / (u0 d) ≤ 0.8√fcu, 5 N/mm²"
                + (" (V = Veff)" if face_steps else ""),
                template="v = {V} × 10³ / ({u} × {d})",
                values={"V": n_to_kn(n_face), "u": u0, "d": d},
                value=v_face,
                unit="MPa",
                limit=vmax,
                comparator="<=",
                is_strength=True,
            ),
        ]
        ax, ay = cx + 2 * PUNCHING_PERIMETER_D * d, cy + 2 * PUNCHING_PERIMETER_D * d
        if ax >= s.length_mm or ay >= s.width_mm:
            steps.append(
                self._note(
                    f"{key}.perimeter",
                    "Punching perimeter at 1.5d",
                    "outside the pad: full-width shear governs (cl. 3.7.7.8)",
                )
            )
            return steps
        u = 2 * (ax + ay)
        case, v_n = max(
            (
                (n, n_case - fld.force_in(-ax / 2, ax / 2, -ay / 2, ay / 2))
                for (n, fld), (_, n_case) in zip(s.uls, i.loads.uls, strict=True)
            ),
            key=lambda t: t[1],
        )
        as_mean = (provided["x"] / s.width_mm + provided["y"] / s.length_mm) / 2 * STRIP_MM
        steps.append(
            self._note(
                f"{key}.u",
                "Punching perimeter at 1.5d (rectangular)",
                f"u = 2 × ({ax:.0f} + {ay:.0f}) = {u:.0f} mm, d = {d:.1f} mm",
            )
        )
        veff_steps, veff = effective_punching(
            key,
            self.code,
            v_n,
            (BendingAxis("x", loads.Mx_Nmm, ax), BendingAxis("y", loads.My_Nmm, ay)),
        )
        return (
            steps
            + veff_steps
            + self._shear_check(
                key,
                f"Punching shear on the 1.5d perimeter ({case})" + (": Veff" if veff_steps else ""),
                veff,
                u,
                d,
                as_mean * u / STRIP_MM,
                "v = Veff / (u d), V = N - reaction inside u"
                if veff_steps
                else "v = V / (u d), V = N - reaction inside u",
                f.PAD_PUNCHING_CLAUSE,
            )
        )

    def _shear_check(
        self,
        key: str,
        title: str,
        v_n: float,
        b_mm: float,
        d_mm: float,
        as_mm2: float,
        formula: str,
        clause: str,
    ) -> list[CalcStep]:
        section = BeamSection(
            b_mm=b_mm, h_mm=self.sizing.thickness_mm, d_mm=d_mm, d2_mm=self.inputs.cover_mm
        )
        vc_steps, vc = concrete_shear_steps(
            prefix=key,
            code=self.code,
            section=section,
            fcu_MPa=self.materials.fcu_MPa,
            as_mm2=as_mm2,
            with_links=False,
        )
        v = v_n / (b_mm * d_mm)
        vmax = min(f.V_MAX_SQRT_FCU_COEFF * self.materials.fcu_MPa**0.5, f.V_MAX_MPa)
        return [
            trace.step(
                id=f"{key}.V",
                group="shear",
                title=title,
                clause=self.code.clause(clause),
                formula="V = design ultimate load beyond the section",
                template="",
                values={},
                value=n_to_kn(v_n),
                unit="kN",
            ),
            trace.step(
                id=f"{key}.v",
                group="shear",
                title="Shear stress",
                clause=self.code.clause(clause),
                formula=formula,
                template="v = {V} × 10³ / ({b} × {d})",
                values={"V": n_to_kn(v_n), "b": b_mm, "d": d_mm},
                value=v,
                unit="MPa",
                limit=vmax,
                comparator="<=",
            ),
            *vc_steps,
            trace.step(
                id=f"{key}.v_vc",
                group="shear",
                title="No shear reinforcement: v ≤ vc",
                clause=self.code.clause(clause),
                formula="v ≤ vc (thicker pad otherwise)",
                template="",
                values={},
                value=v,
                unit="MPa",
                limit=vc,
                comparator="<=",
                is_strength=True,
            ),
        ]

    # --- helpers --------------------------------------------------------------------------------

    @property
    def _prefix(self) -> str:
        kind = "strip" if self.inputs.strip else "pad"
        return f"foundation.{self.inputs.element_id}.{kind}"

    def _lx_text(self, lx_axis: Axis) -> str:
        s = self.sizing
        lx, ly = max(s.length_mm, s.width_mm), min(s.length_mm, s.width_mm)
        return f"lx = {lx:g} mm (along column {lx_axis}), ly = {ly:g} mm"

    def _note(self, key: str, title: str, value: str) -> CalcStep:
        step_id = key if key.startswith("foundation.") else f"{self._prefix}.{key}"
        return trace.step(
            id=step_id,
            group="geometry",
            title=title,
            clause=self.code.clause(f.PAD_SYMBOLS_CLAUSE),
            formula="",
            template="",
            values={},
            value=value,
            unit="-",
        )

    def _fail(self, key: str, title: str) -> CalcStep:
        return trace.step(
            id=key,
            group="detailing",
            title=title,
            clause=self.code.clause(f.PAD_DESIGN_CLAUSE),
            formula="",
            template="",
            values={},
            value=1.0,
            unit="-",
            limit=0.0,
            comparator="<=",
        )
