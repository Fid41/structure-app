"""EC2 braced column design (spec 20 step 1d-1, unit 5.3).

Imperfections (cl. 5.2), effective lengths from the 20-1b stiffness sums (Expr. 5.15), the
slenderness limit with A, B, C (cl. 5.8.3.1), first-order moments with e0 (cl. 6.1(4)), the
nominal curvature method (cl. 5.8.8) and biaxial bending (cl. 5.8.9(3) exemption or Expr.
5.39), checked against the strain-compatibility capacity of every bar. Founder decisions
(2026-12-10): rm positive in single curvature (tension on the same side), negative in double
curvature; k = 0.1 at a pad (designed for the base moment, spec 22); B from the bars being
checked; e0 one axis at a time with the imperfection in that direction; φef an input until the
project setting (spec 20 step 2). Every clause value is VERIFY (codes/ec2/factors.py).
Detailing and bar selection follow in step 1d-2.
"""

import itertools
import math
from dataclasses import dataclass

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.types import Comparator, ResultStatus, status_from_steps
from engine.codes.base import GammaMPurpose
from engine.codes.ec2 import factors as f
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.design.column_actions import AXES, AxisActions, ColumnActions, EndRestraint
from engine.design.column_section import ColumnAxis, ColumnSection
from engine.design.errors import DesignInputError
from engine.design.section_interaction import moment_capacity, squash_load_N
from engine.units import n_to_kn, nmm_to_knm

GROUP = "column"
ZERO_MOMENT_Nmm = 1e-6  # round-off below this counts as no moment
DEFAULT_CREEP_RATIO = 2.0  # φef until the project setting (founder, VERIFY)


@dataclass(frozen=True)
class AxisSlenderness:
    axis: ColumnAxis
    k_top: float  # math.inf: pinned
    k_bottom: float
    l0_mm: float
    slenderness: float  # λ = l0/i
    ei_mm: float  # imperfection eccentricity in this plane


@dataclass(frozen=True)
class EC2CaseDesign:
    name: str
    N_N: float
    Mx_Nmm: float
    My_Nmm: float
    method: str  # "about x", "about y", "separate (cl. 5.8.9(3))" or "Expr. (5.39)"
    utilisation: float | None  # None: N beyond the section's squash load


@dataclass(frozen=True)
class EC2ColumnDesign:
    steps: tuple[CalcStep, ...]
    axes: tuple[AxisSlenderness, AxisSlenderness]
    cases: tuple[EC2CaseDesign, ...]
    slender_axes: tuple[ColumnAxis, ...] = ()  # λ ≥ λlim in at least one case

    @property
    def status(self) -> ResultStatus:
        return status_from_steps(self.steps)

    @property
    def utilisation(self) -> float | None:
        values = [c.utilisation for c in self.cases]
        if not values or any(v is None for v in values):
            return None
        return max(v for v in values if v is not None)


def design_column(
    section: ColumnSection,
    materials: EC2BeamMaterials,
    actions: ColumnActions,
    code: EC2,
    creep_ratio: float = DEFAULT_CREEP_RATIO,
) -> EC2ColumnDesign:
    if not math.isfinite(creep_ratio) or creep_ratio < 0:
        raise DesignInputError(f"φef must be ≥ 0, got {creep_ratio!r}")
    return _Design(section, materials, actions, code, creep_ratio).run()


def end_moments(axis: AxisActions) -> tuple[float, float]:
    """(M01, M02) magnitudes with the EC2 sign of M01: positive when the end moments give
    tension on the same side (single curvature), negative otherwise (founder). The sub-frame
    moments of 20-1b have the same sign in double curvature."""
    top, bottom = axis.top_Nmm, axis.bottom_Nmm
    m02, m01 = max(abs(top), abs(bottom)), min(abs(top), abs(bottom))
    return (-m01 if top * bottom > 0 else m01), m02


def biaxial_exponent(ratio: float) -> float:
    """Expr. (5.39) exponent a at NEd/NRd: 1.0 at ≤ 0.1, 2.0 at ≥ 1.0, linear between."""
    table = f.BIAXIAL_EXPONENT
    if ratio <= table[0][0]:
        return table[0][1]
    for (r0, a0), (r1, a1) in itertools.pairwise(table):
        if ratio <= r1:
            return a0 + (a1 - a0) * (ratio - r0) / (r1 - r0)
    return table[-1][1]


def effective_length_factor(k1: float, k2: float) -> float:
    """l0/l of a braced member (Expr. 5.15); math.inf is a pinned end (term → 2)."""

    def term(k: float) -> float:
        return 2.0 if math.isinf(k) else 1 + k / (f.EFFECTIVE_LENGTH_K_OFFSET + k)

    return f.EFFECTIVE_LENGTH_FACTOR * math.sqrt(term(k1) * term(k2))


class _Design:
    def __init__(
        self,
        section: ColumnSection,
        mat: EC2BeamMaterials,
        act: ColumnActions,
        code: EC2,
        creep_ratio: float,
    ) -> None:
        self.section, self.mat, self.act, self.code = section, mat, act, code
        self.creep = creep_ratio
        self.prefix = f"column.{act.column_id}.design.{act.storey_id}"
        self.block = code.column_stress_block(mat.fck_MPa, mat.fyk_MPa)
        self.fcd = code.alpha_cc * mat.fck_MPa / code.gamma_m(GammaMPurpose.CONCRETE_FLEXURE_AXIAL)
        self.fyd = mat.fyk_MPa / code.gamma_m(GammaMPurpose.STEEL)
        s = section
        self.omega = s.steel_area_mm2 * self.fyd / (s.gross_area_mm2 * self.fcd)
        self.steps: list[CalcStep] = []
        self.slender: set[ColumnAxis] = set()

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
                clause=self.code.clause_en1992(ref),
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

    def run(self) -> EC2ColumnDesign:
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
        theta = self._theta()
        axes = (self._axis("x", theta), self._axis("y", theta))
        cases = tuple(
            self._case(n.name, n.N_N, floor, axes) for n in self.act.axial for floor in AXES
        )
        return EC2ColumnDesign(tuple(self.steps), axes, cases, tuple(sorted(self.slender)))

    # --- imperfection and slenderness -------------------------------------------------------

    def _theta(self) -> float:
        length_m = max(self.act.x.clear_height_mm, self.act.y.clear_height_mm) / 1000
        alpha_h = min(
            f.IMPERFECTION_ALPHA_H_MAX,
            max(f.IMPERFECTION_ALPHA_H_MIN, f.IMPERFECTION_ALPHA_H_COEFF / math.sqrt(length_m)),
        )
        alpha_m = math.sqrt(0.5 * (1 + 1 / f.IMPERFECTION_MEMBERS))
        theta = f.IMPERFECTION_THETA0 * alpha_h * alpha_m
        self.step(
            "theta_i",
            "Geometric imperfection θi",
            f.IMPERFECTION_CLAUSE,
            "θi = θ0 αh αm, αh = 2/√l (2/3 ≤ αh ≤ 1), αm = √(0.5(1 + 1/m)), m = 1",
            "1/200 × {ah} × {am}",
            {"ah": alpha_h, "am": alpha_m},
            theta,
            "-",
        )
        return theta

    def _k(self, end: EndRestraint, is_pad: bool, is_transfer_bottom: bool) -> float:
        if is_pad:
            return f.EFFECTIVE_LENGTH_K_MIN  # fixed base, pad designed for the moment
        if is_transfer_bottom or end.beam_stiffness_mm3 <= 0:
            return math.inf  # pinned (no beam stiffness in the plane)
        k = end.column_stiffness_mm3 / (f.BEAM_CRACKED_STIFFNESS_FACTOR * end.beam_stiffness_mm3)
        return max(k, f.EFFECTIVE_LENGTH_K_MIN)

    def _axis(self, axis: ColumnAxis, theta: float) -> AxisSlenderness:
        a = self.act.axis(axis)
        k1 = self._k(a.top, False, False)
        k2 = self._k(a.bottom, self.act.is_base and self.act.on_pad, self.act.is_transfer)
        factor = effective_length_factor(k1, k2)
        l0 = factor * a.clear_height_mm
        depth = self.section.depth_mm(axis)
        lam = l0 / (depth / math.sqrt(12))
        ei = theta * l0 / 2

        def show(k: float) -> str:
            return "∞ (pinned)" if math.isinf(k) else f"{k:.3f}"

        self.step(
            f"{axis}.l0",
            f"Effective length about {axis} (k1 {show(k1)}, k2 {show(k2)})",
            f.EFFECTIVE_LENGTH_CLAUSE,
            "l0 = 0.5 l √((1 + k1/(0.45 + k1))(1 + k2/(0.45 + k2))),"
            " k = Σ(EI/l)c / Σ2(EI/l)b ≥ 0.1",
            "{factor} × {l}",
            {"factor": factor, "l": a.clear_height_mm},
            l0,
            "mm",
        )
        self.step(
            f"{axis}.lambda",
            f"Slenderness about {axis}",
            f.SLENDERNESS_RATIO_CLAUSE,
            "λ = l0/i, i = h/√12",
            "{l0} / ({h} / √12)",
            {"l0": l0, "h": depth},
            lam,
            "-",
        )
        self.step(
            f"{axis}.ei",
            f"Imperfection eccentricity about {axis}",
            f.IMPERFECTION_CLAUSE,
            "ei = θi l0 / 2",
            "{t} × {l0} / 2",
            {"t": theta, "l0": l0},
            ei,
            "mm",
        )
        return AxisSlenderness(axis, k1, k2, l0, lam, ei)

    # --- one design case --------------------------------------------------------------------

    def _case(
        self, name: str, axial_N: float, floor: ColumnAxis, axes: tuple[AxisSlenderness, ...]
    ) -> EC2CaseDesign:
        key = f"{name.lower()}_{floor}"
        label = f"{name}, imperfection and e0 about {floor}"
        self.step(
            f"{key}.N",
            f"Axial load ({label})",
            f.DESIGN_MOMENT_CLAUSE,
            "NEd",
            "",
            {},
            n_to_kn(axial_N),
            "kN",
        )
        floor_real = end_moments(self.act.axis(floor))[1] > ZERO_MOMENT_Nmm
        moments: dict[ColumnAxis, float] = {}
        for ax in axes:
            if ax.axis != floor and not floor_real:
                moments[ax.axis] = 0.0  # e0 one axis at a time: uniaxial about the floor axis
                continue
            moments[ax.axis] = self._moment(key, ax, axial_N, ax.axis == floor)
        return self._check(key, label, axial_N, moments, axes)

    def _moment(self, key: str, ax: AxisSlenderness, axial_N: float, floored: bool) -> float:
        a = self.act.axis(ax.axis)
        m01, m02 = end_moments(a)
        p = f"{key}.{ax.axis}"
        n = axial_N / (self.section.gross_area_mm2 * self.fcd)
        if m02 > ZERO_MOMENT_Nmm:
            rm = m01 / m02
            c = f.SLENDERNESS_C_BASE - rm
        else:
            rm, c = 0.0, f.SLENDERNESS_C_IMPERFECTION
        a_f = 1 / (1 + f.SLENDERNESS_A_CREEP * self.creep)
        b_f = math.sqrt(1 + 2 * self.omega)
        lam_lim = f.SLENDERNESS_LIMIT_COEFF * a_f * b_f * c / math.sqrt(n) if n > 0 else math.inf
        slender = ax.slenderness >= lam_lim
        if slender:
            self.slender.add(ax.axis)
        self.step(
            f"{p}.lambda_lim",
            f"Slenderness limit about {ax.axis}",
            f.SLENDERNESS_CLAUSE,
            "λlim = 20 A B C / √n, A = 1/(1 + 0.2φef), B = √(1 + 2ω), C = 1.7 - rm",
            "A {a}, B {b}, C {c} (rm {rm}), n {n}; λ = {lam}",
            {"a": a_f, "b": b_f, "c": c, "rm": rm, "n": n, "lam": ax.slenderness},
            lam_lim if math.isfinite(lam_lim) else "no limit (N ≤ 0)",
            "-",
        )
        ei_n = ax.ei_mm * axial_N if floored else 0.0
        m01, m02 = m01 + ei_n, m02 + ei_n  # M01, M02 include ei NEd (one direction at a time)
        candidates = {"M02": m02}
        if slender:
            m2 = self._second_order(p, ax, axial_N, n)
            m0e = max(f.EQUIVALENT_M02 * m02 + f.EQUIVALENT_M01 * m01, f.EQUIVALENT_MIN * m02)
            candidates["M0e + M2"] = m0e + m2
            candidates["M01 + 0.5 M2"] = m01 + f.SECOND_ORDER_HALF * m2
        if floored:
            e0 = self.code.column_minimum_eccentricity(self.section.depth_mm(ax.axis))
            candidates["e0 NEd"] = e0.e_mm * axial_N
        governing = max(candidates, key=lambda k: candidates[k])
        working = ", ".join(f"{k} = {nmm_to_knm(v):.1f}" for k, v in candidates.items())
        self.step(
            f"{p}.MEd",
            f"Design moment about {ax.axis}",
            f.DESIGN_MOMENT_CLAUSE,
            f"{'slender' if slender else 'short'}: greatest of {', '.join(candidates)}:"
            f" {governing}",
            working,
            {},
            nmm_to_knm(candidates[governing]),
            "kN·m",
        )
        return candidates[governing]

    def _second_order(self, p: str, ax: AxisSlenderness, axial_N: float, n: float) -> float:
        s = self.section
        depth = s.depth_mm(ax.axis)
        offsets = [depth / 2 - y for y in s.bar_depths_mm(ax.axis)]
        i_s = math.sqrt(sum(o * o for o in offsets) / len(offsets))
        d = depth / 2 + i_s
        nu = 1 + self.omega
        kr = min(1.0, (nu - n) / (nu - f.CURVATURE_N_BAL))
        beta = (
            f.CREEP_BETA_BASE
            + self.mat.fck_MPa / f.CREEP_BETA_FCK_DIVISOR
            - ax.slenderness / f.CREEP_BETA_LAMBDA_DIVISOR
        )
        k_phi = max(1.0, 1 + beta * self.creep)
        curvature = kr * k_phi * (self.fyd / self.block.es_MPa) / (f.CURVATURE_DEPTH_FACTOR * d)
        e2 = curvature * ax.l0_mm**2 / f.CURVATURE_C
        self.step(
            f"{p}.Kr",
            f"Kr about {ax.axis}",
            f.CURVATURE_CLAUSE,
            "Kr = (nu - n)/(nu - nbal) ≤ 1, nu = 1 + ω, nbal = 0.4",
            "({nu} - {n}) / ({nu} - 0.4)",
            {"nu": nu, "n": n},
            kr,
            "-",
        )
        self.step(
            f"{p}.Kphi",
            f"Kφ about {ax.axis}",
            f.CURVATURE_CLAUSE,
            "Kφ = 1 + β φef ≥ 1, β = 0.35 + fck/200 - λ/150",
            "1 + {b} × {phi}",
            {"b": beta, "phi": self.creep},
            k_phi,
            "-",
        )
        self.step(
            f"{p}.e2",
            f"Second-order eccentricity about {ax.axis}",
            f.CURVATURE_CLAUSE,
            "e2 = Kr Kφ (fyd/Es)/(0.45 d) × l0²/10, d = h/2 + is",
            "d = {d}, l0 = {l0}",
            {"d": d, "l0": ax.l0_mm},
            e2,
            "mm",
        )
        self.step(
            f"{p}.M2",
            f"Nominal second-order moment about {ax.axis}",
            f.CURVATURE_CLAUSE,
            "M2 = NEd e2",
            "{n} × {e2} / 1000",
            {"n": n_to_kn(axial_N), "e2": e2},
            nmm_to_knm(axial_N * e2),
            "kN·m",
        )
        return axial_N * e2

    def _check(
        self,
        key: str,
        label: str,
        axial_N: float,
        moments: dict[ColumnAxis, float],
        axes: tuple[AxisSlenderness, ...],
    ) -> EC2CaseDesign:
        s = self.section
        squash = squash_load_N(s, self.block)
        self.step(
            f"{key}.squash",
            "Axial load within the squash load",
            f.COLUMN_SECTION_CLAUSE,
            "NEd ≤ NRd of the section (εc2 strain)",
            "NEd = {n}",
            {"n": n_to_kn(axial_N)},
            n_to_kn(axial_N),
            "kN",
            limit=n_to_kn(squash),
            comparator="<=",
            is_strength=True,
        )
        mx, my = moments["x"], moments["y"]
        capacity = {a: moment_capacity(s, a, axial_N, self.block) for a in AXES}
        if any(c is None for c in capacity.values()):
            return EC2CaseDesign(label, axial_N, mx, my, "squash", None)
        mr = {a: c.M_Nmm for a, c in capacity.items() if c is not None}
        for a in AXES:
            if moments[a] > ZERO_MOMENT_Nmm:
                self.step(
                    f"{key}.MRd_{a}",
                    f"Moment resistance about {a} at NEd",
                    f.COLUMN_SECTION_CLAUSE,
                    "strain compatibility, every bar",
                    "",
                    {},
                    nmm_to_knm(mr[a]),
                    "kN·m",
                )
        both = mx > ZERO_MOMENT_Nmm and my > ZERO_MOMENT_Nmm
        if both and not self._exempt(key, axial_N, mx, my, axes):
            n_rd = s.gross_area_mm2 * self.fcd + s.steel_area_mm2 * self.fyd
            a_exp = biaxial_exponent(axial_N / n_rd)
            util = (mx / mr["x"]) ** a_exp + (my / mr["y"]) ** a_exp
            self.step(
                f"{key}.utilisation",
                f"Biaxial check ({label})",
                f.BIAXIAL_CLAUSE,
                "(MEdx/MRdx)^a + (MEdy/MRdy)^a ≤ 1, a from NEd/NRd, NRd = Ac fcd + As fyd",
                "a = {a} (NEd/NRd = {r})",
                {"a": a_exp, "r": axial_N / n_rd},
                util,
                "-",
                limit=1.0,
                comparator="<=",
                is_strength=True,
            )
            return EC2CaseDesign(label, axial_N, mx, my, "Expr. (5.39)", util)
        util = max(moments[a] / mr[a] for a in AXES)
        method = "separate (cl. 5.8.9(3))" if both else ("about x" if mx >= my else "about y")
        self.step(
            f"{key}.utilisation",
            f"Utilisation ({label})",
            f.COLUMN_SECTION_CLAUSE,
            "MEd / MRd ≤ 1" + (", each axis separately" if both else ""),
            ", ".join(
                f"{nmm_to_knm(moments[a]):.1f} / {nmm_to_knm(mr[a]):.1f}"
                for a in AXES
                if moments[a] > ZERO_MOMENT_Nmm
            ),
            {},
            util,
            "-",
            limit=1.0,
            comparator="<=",
            is_strength=True,
        )
        return EC2CaseDesign(label, axial_N, mx, my, method, util)

    def _exempt(
        self, key: str, axial_N: float, mx: float, my: float, axes: tuple[AxisSlenderness, ...]
    ) -> bool:
        """cl. 5.8.9(3): separate checks when the slenderness ratios are within 2 and the
        relative eccentricities differ by a factor of 5 or more."""
        lx, ly = axes[0].slenderness, axes[1].slenderness
        relative = (mx / axial_N / self.section.h_mm) / (my / axial_N / self.section.b_mm)
        exempt = max(lx / ly, ly / lx) <= f.BIAXIAL_SLENDERNESS_RATIO_MAX and (
            relative <= f.BIAXIAL_ECCENTRICITY_LOW or relative >= f.BIAXIAL_ECCENTRICITY_HIGH
        )
        self.step(
            f"{key}.biaxial_exemption",
            "Biaxial exemption",
            f.BIAXIAL_EXEMPT_CLAUSE,
            "λx/λy ≤ 2 and λy/λx ≤ 2, (ex/h)/(ey/b) ≤ 0.2 or ≥ 5",
            "λx/λy = {lr}, (ex/h)/(ey/b) = {er}",
            {"lr": lx / ly, "er": relative},
            "separate checks" if exempt else "Expr. (5.39)",
            "-",
        )
        return exempt
