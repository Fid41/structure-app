"""BS 8110 braced column design (spec 20 step 1c-1, unit 5.3).

Effective lengths (Table 3.19), slenderness (cl. 3.8.1.3), additional moments of slender
columns (cl. 3.8.3), design moments (cl. 3.8.3.2), biaxial bending (cl. 3.8.4.5) and the
section check against the strain-compatibility capacity of every bar. Founder decisions
(2026-12-10): b' the smaller dimension for uniaxial bending, the dimension in the plane for
biaxial bending (cl. 3.8.3.6); K from 1 down by (Nuz - N)/(Nuz - Nbal); Table 3.22 β
interpolated; Nuz with fy/γms; shear (cl. 3.8.4.6) and cracking (cl. 3.8.6) as warnings.
Detailing and bar selection follow in step 1c-2. Values from the founder's copy of the code
(docs/verification/bs8110-tables.md).
"""

import itertools
from dataclasses import dataclass

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.types import Comparator, ResultStatus, status_from_steps
from engine.codes.base import GammaMPurpose
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.code import BS8110
from engine.design.column_actions import AXES, AxisActions, ColumnActions
from engine.design.column_section import ColumnAxis, ColumnSection
from engine.design.errors import DesignInputError
from engine.design.section_interaction import moment_capacity, squash_load_N
from engine.units import n_to_kn, nmm_to_knm

GROUP = "column"
ZERO_MOMENT_Nmm = 1e-6  # round-off below this counts as no moment


@dataclass(frozen=True)
class ColumnMaterials:
    fcu_MPa: float
    fy_MPa: float

    def __post_init__(self) -> None:
        if min(self.fcu_MPa, self.fy_MPa) <= 0:
            raise DesignInputError("column fcu and fy must be > 0")


@dataclass(frozen=True)
class Slenderness:
    axis: ColumnAxis
    beta: float
    le_mm: float
    ratio: float  # le / depth in the plane


@dataclass(frozen=True)
class CaseDesign:
    name: str
    N_N: float
    Mx_Nmm: float
    My_Nmm: float
    axis: ColumnAxis  # axis the section is checked about
    M_Nmm: float  # design moment about it (enhanced where biaxial)
    capacity_Nmm: float | None  # None: N beyond the section's squash load
    utilisation: float | None


@dataclass(frozen=True)
class BS8110ColumnDesign:
    steps: tuple[CalcStep, ...]
    slenderness: tuple[Slenderness, Slenderness]
    is_slender: bool
    cases: tuple[CaseDesign, ...]
    warnings: tuple[str, ...]

    @property
    def status(self) -> ResultStatus:
        return status_from_steps(self.steps)

    @property
    def utilisation(self) -> float | None:
        values = [c.utilisation for c in self.cases]
        return None if None in values or not values else max(v for v in values if v is not None)


def design_column(
    section: ColumnSection, materials: ColumnMaterials, actions: ColumnActions, code: BS8110
) -> BS8110ColumnDesign:
    return _Design(section, materials, actions, code).run()


def biaxial_beta(ratio: float) -> float:
    """Table 3.22 β at N/(b h fcu), linear between the columns, 0.30 at ≥ 0.6."""
    table = f.COLUMN_BIAXIAL_BETA
    if ratio >= table[-1][0]:
        return table[-1][1]
    for (r0, b0), (r1, b1) in itertools.pairwise(table):
        if ratio <= r1:
            return b0 + (b1 - b0) * (max(ratio, r0) - r0) / (r1 - r0)
    return table[-1][1]


def _end_moments(axis: AxisActions) -> tuple[float, float]:
    """(M1, M2): M2 the larger end moment (≥ 0), M1 negative in double curvature."""
    top, bottom = axis.top_Nmm, axis.bottom_Nmm
    m2, m1 = max(abs(top), abs(bottom)), min(abs(top), abs(bottom))
    return (-m1 if top * bottom > 0 else m1), m2


class _Design:
    def __init__(
        self, section: ColumnSection, mat: ColumnMaterials, act: ColumnActions, code: BS8110
    ) -> None:
        self.section, self.mat, self.act, self.code = section, mat, act, code
        self.prefix = f"column.{act.column_id}.design.{act.storey_id}"
        self.block = code.column_stress_block(mat.fcu_MPa, mat.fy_MPa)
        self.fyd = mat.fy_MPa / code.gamma_m(GammaMPurpose.STEEL)
        self.steps: list[CalcStep] = []
        self.warnings: list[str] = []

    def step(
        self,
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
    ) -> None:
        self.steps.append(
            trace.step(
                id=f"{self.prefix}.{key}",
                group=GROUP,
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
        )

    def warn(self, key: str, ref: str, text: str) -> None:
        self.warnings.append(f"{self.act.column_id} ({self.act.storey_id}): {text}")
        self.step(key, "Warning", ref, "", "", {}, text, "-")

    # --- slenderness ------------------------------------------------------------------------

    def run(self) -> BS8110ColumnDesign:
        s = self.section
        self.step(
            "braced",
            "Braced column",
            f.COLUMN_BRACED_CLAUSE,
            "",
            "",
            {},
            "Braced: walls or cores resist all lateral load (no wind on columns)",
            "-",
        )
        lo = max(self.act.x.clear_height_mm, self.act.y.clear_height_mm)
        thickness = min(s.b_mm, s.h_mm)
        self.step(
            "height",
            "Clear height limit",
            f.COLUMN_HEIGHT_CLAUSE,
            "lo ≤ 60 × minimum thickness",
            "lo = {lo}",
            {"lo": lo},
            lo,
            "mm",
            limit=f.COLUMN_HEIGHT_LIMIT_RATIO * thickness,
            comparator="<=",
        )
        slender = (self._slenderness("x"), self._slenderness("y"))
        is_slender = any(sl.ratio >= f.COLUMN_SHORT_LIMIT for sl in slender)
        self.step(
            "class",
            "Classification",
            f.COLUMN_SLENDERNESS_CLAUSE,
            "short when lex/h and ley/b < 15",
            "",
            {},
            "slender" if is_slender else "short",
            "-",
        )
        biaxial = self._biaxial_mode(slender) if is_slender else False
        cases = tuple(
            self._case(n.name, n.N_N, floor, slender, is_slender, biaxial)
            for n in self.act.axial
            for floor in AXES
        )
        self._warnings(slender, cases)
        return BS8110ColumnDesign(
            tuple(self.steps), slender, is_slender, cases, tuple(self.warnings)
        )

    def _slenderness(self, axis: ColumnAxis) -> Slenderness:
        a = self.act.axis(axis)
        beta = f.COLUMN_BRACED_BETA[(a.top.condition, a.bottom.condition)]
        depth = self.section.depth_mm(axis)
        le = beta * a.clear_height_mm
        name = "h" if axis == "x" else "b"
        self.step(
            f"{axis}.beta",
            f"Effective length factor about {axis} (top {a.top.condition}, "
            f"bottom {a.bottom.condition})",
            f.COLUMN_BETA_TABLE,
            "β from end conditions (braced)",
            "β = {beta}",
            {"beta": beta},
            beta,
            "-",
        )
        self.step(
            f"{axis}.le",
            f"Effective length about {axis}",
            f.COLUMN_BETA_TABLE,
            "le = β × lo",
            "le = {beta} × {lo}",
            {"beta": beta, "lo": a.clear_height_mm},
            le,
            "mm",
        )
        self.step(
            f"{axis}.ratio",
            f"Slenderness about {axis}",
            f.COLUMN_SLENDERNESS_CLAUSE,
            f"le/{name}",
            "{le} / {d}",
            {"le": le, "d": depth},
            le / depth,
            "-",
        )
        return Slenderness(axis, beta, le, le / depth)

    def _biaxial_mode(self, slender: tuple[Slenderness, Slenderness]) -> bool:
        """Additional moments in both directions (cl. 3.8.3.6) when both axes carry an
        initial moment, or when the uniaxial method is not valid (cl. 3.8.3.3-3.8.3.5)."""
        s = self.section
        both = all(_end_moments(self.act.axis(a))[1] > ZERO_MOMENT_Nmm for a in AXES)
        major: ColumnAxis = "x" if s.h_mm >= s.b_mm else "y"
        aspect = max(s.b_mm, s.h_mm) / min(s.b_mm, s.h_mm)
        major_ratio = slender[AXES.index(major)].ratio
        invalid = (
            aspect >= f.COLUMN_UNIAXIAL_ASPECT_MAX
            or major_ratio > f.COLUMN_UNIAXIAL_SLENDERNESS_MAX
        )
        reason = (
            "bending about both axes"
            if both
            else "uniaxial method not valid (longer/shorter ≥ 3 or major-axis le/h > 20)"
            if invalid
            else "uniaxial: b' = smaller dimension"
        )
        self.step(
            "additional_mode",
            "Additional moments",
            f.COLUMN_BIAXIAL_ADDITIONAL_CLAUSE if both or invalid else f.COLUMN_UNIAXIAL_CLAUSE,
            "",
            "",
            {},
            reason if not (both or invalid) else f"both directions, b' = h in each plane: {reason}",
            "-",
        )
        return both or invalid

    # --- one design case --------------------------------------------------------------------

    def _case(
        self,
        name: str,
        axial_N: float,
        floor: ColumnAxis,
        slender: tuple[Slenderness, Slenderness],
        is_slender: bool,
        biaxial: bool,
    ) -> CaseDesign:
        key = f"{name.lower()}_{floor}"
        label = f"{name}, emin about {floor}"
        self.step(
            f"{key}.N",
            f"Axial load ({label})",
            f.COLUMN_DESIGN_MOMENT_CLAUSE,
            "N",
            "",
            {},
            n_to_kn(axial_N),
            "kN",
        )
        bending = self._bending_axis(floor)
        moments = {}
        # cl. 3.8.2.4: emin one axis at a time; with no real moment on the floored axis the
        # case is uniaxial about it (founder 2026-12-10, VERIFY).
        floor_real = _end_moments(self.act.axis(floor))[1] > ZERO_MOMENT_Nmm
        for sl in slender:
            if sl.axis != floor and not floor_real:
                moments[sl.axis] = 0.0
                continue
            m_add = 0.0
            if is_slender and (biaxial or sl.axis == bending):
                m_add = self._additional(key, sl, axial_N, biaxial)
            moments[sl.axis] = self._design_moment(key, sl.axis, axial_N, m_add, floor == sl.axis)
        axis, m = self._combined(key, axial_N, moments)
        return self._check(key, label, axial_N, moments, axis, m)

    def _bending_axis(self, floor: ColumnAxis) -> ColumnAxis:
        with_moment = [a for a in AXES if _end_moments(self.act.axis(a))[1] > ZERO_MOMENT_Nmm]
        return with_moment[0] if len(with_moment) == 1 else floor

    def _additional(self, key: str, sl: Slenderness, axial_N: float, biaxial: bool) -> float:
        s = self.section
        h = s.depth_mm(sl.axis)
        b_dash = h if biaxial else min(s.b_mm, s.h_mm)
        beta_a = (sl.le_mm / b_dash) ** 2 / f.COLUMN_BETA_A_DIVISOR
        d = h - s.edge_mm
        nuz = f.COLUMN_NUZ_CONCRETE * self.mat.fcu_MPa * s.gross_area_mm2 + (
            self.fyd * s.steel_area_mm2
        )
        nbal = f.COLUMN_NBAL_FACTOR * self.mat.fcu_MPa * s.width_mm(sl.axis) * d
        k = min(1.0, (nuz - axial_N) / (nuz - nbal)) if nuz > nbal else 1.0
        au = beta_a * k * h
        p = f"{key}.{sl.axis}"
        clause = f.COLUMN_ADDITIONAL_CLAUSE
        self.step(
            f"{p}.beta_a",
            f"βa about {sl.axis}",
            clause,
            "βa = (le/b')² / 2000",
            "({le} / {b})² / 2000",
            {"le": sl.le_mm, "b": b_dash},
            beta_a,
            "-",
        )
        self.step(
            f"{p}.nuz",
            "Nuz",
            clause,
            "Nuz = 0.45 fcu Ac + Asc fy/γms",
            "0.45 × {fcu} × {ac} + {asc} × {fyd}",
            {
                "fcu": self.mat.fcu_MPa,
                "ac": s.gross_area_mm2,
                "asc": s.steel_area_mm2,
                "fyd": self.fyd,
            },
            n_to_kn(nuz),
            "kN",
        )
        self.step(
            f"{p}.nbal",
            f"Nbal about {sl.axis}",
            clause,
            "Nbal = 0.25 fcu b d",
            "0.25 × {fcu} × {b} × {d}",
            {"fcu": self.mat.fcu_MPa, "b": s.width_mm(sl.axis), "d": d},
            n_to_kn(nbal),
            "kN",
        )
        self.step(
            f"{p}.K",
            f"K about {sl.axis}",
            clause,
            "K = (Nuz - N)/(Nuz - Nbal) ≤ 1, from K = 1",
            "({nuz} - {n}) / ({nuz} - {nbal})",
            {"nuz": n_to_kn(nuz), "n": n_to_kn(axial_N), "nbal": n_to_kn(nbal)},
            k,
            "-",
        )
        self.step(
            f"{p}.au",
            f"Deflection au about {sl.axis}",
            clause,
            "au = βa K h",
            "{ba} × {k} × {h}",
            {"ba": beta_a, "k": k, "h": h},
            au,
            "mm",
        )
        self.step(
            f"{p}.Madd",
            f"Additional moment about {sl.axis}",
            clause,
            "Madd = N au",
            "{n} × {au} / 1000",
            {"n": n_to_kn(axial_N), "au": au},
            nmm_to_knm(axial_N * au),
            "kN·m",
        )
        return axial_N * au

    def _design_moment(
        self, key: str, axis: ColumnAxis, axial_N: float, m_add: float, floored: bool
    ) -> float:
        a = self.act.axis(axis)
        m1, m2 = _end_moments(a)
        candidates = {"M2": m2}
        if m_add > 0:
            mi = max(f.COLUMN_MI_M1 * m1 + f.COLUMN_MI_M2 * m2, f.COLUMN_MI_MIN * m2)
            candidates["Mi + Madd"] = mi + m_add
            candidates["M1 + Madd/2"] = m1 + f.COLUMN_MADD_HALF * m_add
        if floored:
            candidates["emin N"] = a.emin.e_mm * axial_N
        governing = max(candidates, key=lambda k: candidates[k])
        working = ", ".join(f"{k} = {nmm_to_knm(v):.1f}" for k, v in candidates.items())
        self.step(
            f"{key}.M{axis}",
            f"Design moment about {axis}",
            f.COLUMN_DESIGN_MOMENT_CLAUSE,
            f"greatest of {', '.join(candidates)}: {governing}",
            working,
            {},
            nmm_to_knm(candidates[governing]),
            "kN·m",
        )
        return candidates[governing]

    def _combined(
        self, key: str, axial_N: float, moments: dict[ColumnAxis, float]
    ) -> tuple[ColumnAxis, float]:
        """Biaxial bending (cl. 3.8.4.5, equations 40/41) or the one moment there is."""
        mx, my = moments["x"], moments["y"]
        if mx <= ZERO_MOMENT_Nmm or my <= ZERO_MOMENT_Nmm:
            return ("x", mx) if mx >= my else ("y", my)
        s = self.section
        hd, bd = s.h_mm - s.edge_mm, s.b_mm - s.edge_mm  # h', b'
        ratio = axial_N / (s.b_mm * s.h_mm * self.mat.fcu_MPa)
        beta = biaxial_beta(ratio)
        self.step(
            f"{key}.beta_biaxial",
            "Biaxial coefficient β",
            f.COLUMN_BIAXIAL_TABLE,
            "β at N/(b h fcu), interpolated",
            "N/(b h fcu) = {r}",
            {"r": ratio},
            beta,
            "-",
        )
        axis: ColumnAxis = "x" if mx / hd >= my / bd else "y"
        if axis == "x":
            m = mx + beta * hd / bd * my
            formula = "Mx' = Mx + β (h'/b') My (Mx/h' ≥ My/b')"
        else:
            m = my + beta * bd / hd * mx
            formula = "My' = My + β (b'/h') Mx (Mx/h' < My/b')"
        self.step(
            f"{key}.M_enhanced",
            f"Enhanced moment about {axis}",
            f.COLUMN_BIAXIAL_CLAUSE,
            formula,
            "h' = {hd}, b' = {bd}",
            {"hd": hd, "bd": bd},
            nmm_to_knm(m),
            "kN·m",
        )
        return axis, m

    def _check(
        self,
        key: str,
        label: str,
        axial_N: float,
        moments: dict[ColumnAxis, float],
        axis: ColumnAxis,
        m: float,
    ) -> CaseDesign:
        s = self.section
        squash = squash_load_N(s, self.block)
        self.step(
            f"{key}.squash",
            "Axial load within the squash load",
            f.COLUMN_SECTION_CLAUSE,
            "N ≤ 0.45 fcu (Ac - Asc) + Asc fy/γms",
            "N = {n}",
            {"n": n_to_kn(axial_N)},
            n_to_kn(axial_N),
            "kN",
            limit=n_to_kn(squash),
            comparator="<=",
            is_strength=True,
        )
        point = moment_capacity(s, axis, axial_N, self.block)
        cap: float | None = None
        util: float | None = None
        if point is not None:
            cap = point.M_Nmm
            util = m / cap if cap > 0 else None
            self.step(
                f"{key}.Mu",
                f"Moment capacity about {axis} at N",
                f.COLUMN_SECTION_CLAUSE,
                "strain compatibility, every bar",
                "x = {x} mm",
                {"x": point.x_mm},
                nmm_to_knm(cap),
                "kN·m",
            )
            self.step(
                f"{key}.utilisation",
                f"Utilisation ({label})",
                f.COLUMN_SECTION_CLAUSE,
                "M / Mu ≤ 1",
                "{m} / {mu}",
                {"m": nmm_to_knm(m), "mu": nmm_to_knm(cap)},
                m / cap,
                "-",
                limit=1.0,
                comparator="<=",
                is_strength=True,
            )
        return CaseDesign(label, axial_N, moments["x"], moments["y"], axis, m, cap, util)

    # --- warnings ---------------------------------------------------------------------------

    def _warnings(
        self, slender: tuple[Slenderness, Slenderness], cases: tuple[CaseDesign, ...]
    ) -> None:
        s = self.section
        for sl in slender:
            if sl.ratio > f.COLUMN_FRAMING_SLENDERNESS:
                self.warn(
                    f"{sl.axis}.framing",
                    f.COLUMN_FRAMING_CLAUSE,
                    f"le/h about {sl.axis} {sl.ratio:.1f} > 20: the members framing in"
                    " should also resist the additional moments",
                )
        for axis in AXES:
            depth = s.depth_mm(axis)
            worst = max(
                ((c.Mx_Nmm if axis == "x" else c.My_Nmm) / c.N_N for c in cases if c.N_N > 0),
                default=0.0,
            )
            if worst > f.COLUMN_SHEAR_ECCENTRICITY_RATIO * depth:
                self.warn(
                    f"{axis}.shear",
                    f.COLUMN_SHEAR_CLAUSE,
                    f"M/N about {axis} {worst:.0f} mm > 0.6h = "
                    f"{f.COLUMN_SHEAR_ECCENTRICITY_RATIO * depth:.0f} mm: check shear"
                    " (cl. 3.4.5.12; not automated in v1)",
                )
        n_min = min(c.N_N for c in cases)
        limit = f.COLUMN_CRACK_AXIAL_RATIO * self.mat.fcu_MPa * s.gross_area_mm2
        if n_min < limit:
            self.warn(
                "crack",
                f.COLUMN_CRACK_CLAUSE,
                f"N {n_to_kn(n_min):.0f} kN < 0.2 fcu Ac = {n_to_kn(limit):.0f} kN:"
                " check crack widths as for a beam (not automated in v1)",
            )
