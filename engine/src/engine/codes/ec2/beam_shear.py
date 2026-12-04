"""EN 1992-1-1 beam shear design (spec 07 step 2, unit 2.9).

Designs vertical links for one section at one design shear force VEd. Every quantity is
a CalcStep in group "shear".

- VRd,c = [CRd,c k (100 ρl fck)^(1/3)] bw d ≥ vmin bw d (cl. 6.2.2(1)), with
  CRd,c = 0.18/γc, k = 1 + √(200/d) ≤ 2, ρl ≤ 0.02, vmin = 0.035 k^(3/2) fck^(1/2), σcp = 0.
- VEd ≤ VRd,c → minimum links only. Otherwise the variable strut inclination method
  (cl. 6.2.3): z = 0.9d, ν1 = 0.6(1 - fck/250), VRd,max = αcw bw z ν1 fcd / (cot θ + tan θ).
  VEd above VRd,max at cot θ = 1 stops the design. cot θ is the largest value ≤ 2.5 with
  VRd,max ≥ VEd (founder rule, fewest links), and Asw/s = VEd / (z fywd cot θ).
- Asw/s ≥ ρw,min bw, ρw,min = 0.08 √fck / fyk (cl. 9.2.2(5)); spacing ≤ 0.75d (Expr. 9.6N),
  lateral leg spacing ≤ 0.75d and ≤ 600 mm (Expr. 9.8N).
- Spacing provided: the required spacing rounded DOWN to 25 mm (founder practice rule).
  Strength checks (utilisations): VEd ≤ VRd,max (cot θ = 1) and (Asw/s)req / (Asw/s)prov.

`as_provided_mm2` is the tension steel Asl used for ρl. The section is designed for the
given VEd: no reduction for loads near supports. fywd = fywk / code.gamma_m(STEEL); fcd for
the strut uses αcc = 1.0 (see factors.py). Persistent situation only. Inputs in N, mm, MPa.
"""

import math
import re
from dataclasses import dataclass, replace
from typing import Self

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.types import Comparator, ResultStatus, status_from_steps
from engine.codes.base import GammaMPurpose
from engine.codes.ec2 import factors as f
from engine.codes.ec2.code import EC2
from engine.codes.ec2.grades import CylinderGrade
from engine.design.beam_geometry import BeamSection, Links, require_positive
from engine.design.errors import DesignInputError
from engine.design.suggestions import ShearCase
from engine.detailing.bars import LINK_SPACING_STEP_MM
from engine.units import n_to_kn

GROUP = "shear"
_LOCATION = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class EC2ShearMaterials(CylinderGrade):
    fck_MPa: float
    fywk_MPa: float

    def __post_init__(self) -> None:
        require_positive("fck_MPa", self.fck_MPa)
        require_positive("fywk_MPa", self.fywk_MPa)
        if self.fck_MPa > f.FCK_MAX_MPa:
            raise DesignInputError(
                f"fck {self.fck_MPa:g} MPa is above C50/60: shear for higher grades is not"
                " implemented yet"
            )

    def with_grade(self, grade_MPa: float) -> Self:
        return replace(self, fck_MPa=grade_MPa)


@dataclass(frozen=True)
class EC2ShearResult:
    """Forces in N. `cot_theta`, `asw_s_req_mm2_per_mm` and `s_mm` are None when VEd exceeds
    VRd,max at cot θ = 1 and no link design exists."""

    steps: tuple[CalcStep, ...]
    v_ed_N: float
    v_rd_c_N: float
    v_rd_max_N: float
    cot_theta: float | None
    asw_s_req_mm2_per_mm: float | None
    s_mm: float | None
    s_prov_mm: float | None

    @property
    def status(self) -> ResultStatus:
        return status_from_steps(self.steps)


@dataclass(frozen=True)
class _Ctx:
    prefix: str
    code: EC2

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
        is_strength: bool = False,
    ) -> CalcStep:
        return trace.step(
            id=f"{self.prefix}.{key}",
            group=GROUP,
            title=title,
            clause=self.code.clause_en1992(clause_ref),
            formula=formula,
            template=template,
            values=values,
            value=value,
            unit=unit,
            limit=limit,
            comparator=comparator,
            is_strength=is_strength,
        )


def design_shear(
    *,
    element_id: str,
    location: str,
    section: BeamSection,
    materials: EC2ShearMaterials,
    links: Links,
    shear_N: float,
    as_provided_mm2: float,
    code: EC2,
) -> EC2ShearResult:
    """Link design of one beam section for a design shear magnitude `shear_N` ≥ 0.

    `section.b_mm` is bw (the web width of a flanged beam). Step ids are
    `beam.{element_id}.shear.{location}.…`.
    """
    _validate(element_id, location, section, links, shear_N, as_provided_mm2)
    ctx = _Ctx(prefix=f"beam.{element_id}.{GROUP}.{location}", code=code)
    steps = [
        ctx.step(
            "V",
            "Design shear force",
            f.CL_6_2_2,
            "VEd",
            "VEd = {V}",
            {"V": n_to_kn(shear_N)},
            n_to_kn(shear_N),
            "kN",
        ),
    ]
    v_rd_c = _concrete_resistance(ctx, steps, section, materials.fck_MPa, as_provided_mm2)
    designed = shear_N > v_rd_c
    steps.append(
        ctx.step(
            "regime",
            "Shear reinforcement required",
            f.CL_6_2_3_ASW if designed else f.CL_9_2_2_MIN,
            "VEd ≤ VRd,c: minimum links | VEd > VRd,c: links designed (Expr. 6.8)",
            (
                "VEd = {V} > VRd,c = {Vc}: links designed"
                if designed
                else "VEd = {V} ≤ VRd,c = {Vc}: minimum links"
            ),
            {"V": n_to_kn(shear_N), "Vc": n_to_kn(v_rd_c)},
            "designed" if designed else "minimum links",
            "",
        )
    )
    z, nu_fcd, v_rd_max_45 = _strut_limit(ctx, steps, section, materials.fck_MPa, shear_N)
    if shear_N > v_rd_max_45:
        return EC2ShearResult(tuple(steps), shear_N, v_rd_c, v_rd_max_45, None, None, None, None)
    cot_theta = _strut_angle(ctx, steps, section.b_mm, z, nu_fcd, shear_N)
    asw_s = _links_required(ctx, steps, section.b_mm, z, materials, shear_N, cot_theta, designed)
    s, s_prov = _spacing(ctx, steps, section, links, asw_s)
    return EC2ShearResult(tuple(steps), shear_N, v_rd_c, v_rd_max_45, cot_theta, asw_s, s, s_prov)


def _validate(
    element_id: str,
    location: str,
    section: BeamSection,
    links: Links,
    shear_N: float,
    as_provided_mm2: float,
) -> None:
    if not element_id.strip():
        raise DesignInputError("element_id must not be empty")
    if not _LOCATION.match(location):
        raise DesignInputError(f"location must be letters, digits, '_' or '-', got {location!r}")
    if not math.isfinite(shear_N) or shear_N < 0:
        raise DesignInputError(f"shear_N must be a finite magnitude ≥ 0, got {shear_N!r}")
    require_positive("as_provided_mm2", as_provided_mm2)
    if section.b_mm - 2 * links.cover_mm - links.diameter_mm <= 0:
        raise DesignInputError("links do not fit: bw - 2 × cover - link diameter must be > 0")


def concrete_resistance_steps(
    *, prefix: str, code: EC2, section: BeamSection, fck_MPa: float, as_mm2: float
) -> tuple[tuple[CalcStep, ...], float]:
    """The VRd,c steps (ids `{prefix}.k`, …, `.v_rd_c`) and VRd,c in N, for a member
    without shear reinforcement (a slab, spec 19)."""
    steps: list[CalcStep] = []
    v_rd_c = _concrete_resistance(_Ctx(prefix=prefix, code=code), steps, section, fck_MPa, as_mm2)
    return tuple(steps), v_rd_c


def _concrete_resistance(
    ctx: _Ctx, steps: list[CalcStep], section: BeamSection, fck_MPa: float, as_mm2: float
) -> float:
    """VRd,c in N (cl. 6.2.2(1)), with its steps."""
    b, d = section.b_mm, section.d_mm
    gamma_c = ctx.code.gamma_m(GammaMPurpose.CONCRETE_SHEAR)
    k = min(1 + math.sqrt(f.SHEAR_K_DEPTH_REF_MM / d), f.SHEAR_K_MAX)
    rho_l = min(as_mm2 / (b * d), f.SHEAR_RHO_L_MAX)
    c_rd_c = f.SHEAR_CRDC_NUMERATOR / gamma_c
    v_min: float = f.SHEAR_VMIN_COEFF * k**1.5 * math.sqrt(fck_MPa)
    v_c: float = c_rd_c * k * (100 * rho_l * fck_MPa) ** (1 / 3)
    v_rd_c = max(v_c, v_min) * b * d
    steps += [
        ctx.step(
            "k",
            "Size effect factor",
            f.CL_6_2_2,
            "k = 1 + √(200/d) ≤ 2.0",
            "k = min(1 + √(200 / {d}), 2.0)",
            {"d": d},
            k,
            "-",
        ),
        ctx.step(
            "rho_l",
            "Tension steel ratio",
            f.CL_6_2_2,
            "ρl = Asl / (bw d) ≤ 0.02",
            "ρl = min({As} / ({b} × {d}), 0.02)",
            {"As": as_mm2, "b": b, "d": d},
            rho_l,
            "-",
        ),
        ctx.step(
            "c_rd_c",
            "Coefficient CRd,c",
            f.CL_6_2_2,
            "CRd,c = 0.18 / γc",
            "CRd,c = 0.18 / {gc}",
            {"gc": gamma_c},
            c_rd_c,
            "-",
        ),
        ctx.step(
            "v_min",
            "Minimum shear strength",
            f.CL_6_2_2,
            "vmin = 0.035 k^(3/2) fck^(1/2)",
            "vmin = 0.035 × {k}^1.5 × {fck}^0.5",
            {"k": k, "fck": fck_MPa},
            v_min,
            "MPa",
        ),
        ctx.step(
            "v_rd_c",
            "Shear resistance without shear reinforcement",
            f.CL_6_2_2,
            "VRd,c = max(CRd,c k (100 ρl fck)^(1/3), vmin) bw d",
            "VRd,c = max({c} × {k} × (100 × {rho} × {fck})^(1/3), {vmin}) × {b} × {d}",
            {"c": c_rd_c, "k": k, "rho": rho_l, "fck": fck_MPa, "vmin": v_min, "b": b, "d": d},
            n_to_kn(v_rd_c),
            "kN",
        ),
    ]
    return v_rd_c


def _strut_limit(
    ctx: _Ctx, steps: list[CalcStep], section: BeamSection, fck_MPa: float, shear_N: float
) -> tuple[float, float, float]:
    """z, ν1 fcd and VRd,max at cot θ = 1 (N), with the strut check as a strength step."""
    b, d = section.b_mm, section.d_mm
    gamma_c = ctx.code.gamma_m(GammaMPurpose.CONCRETE_SHEAR)
    z = f.SHEAR_LEVER_ARM_RATIO * d
    fcd = f.ALPHA_CC_SHEAR * fck_MPa / gamma_c
    nu = f.NU_COEFF * (1 - fck_MPa / f.NU_FCK_REF_MPa)
    v_rd_max = f.ALPHA_CW * b * z * nu * fcd / (f.COT_THETA_MIN + 1 / f.COT_THETA_MIN)
    steps += [
        ctx.step(
            "z", "Lever arm for shear", f.CL_6_2_3_Z, "z = 0.9d", "z = 0.9 × {d}", {"d": d}, z, "mm"
        ),
        ctx.step(
            "fcd",
            "Design concrete strength for the strut",
            f.CL_3_1_6_EXPR,
            "fcd = αcc fck / γc (αcc = 1.0 for shear)",
            "fcd = {acc} × {fck} / {gc}",
            {"acc": f.ALPHA_CC_SHEAR, "fck": fck_MPa, "gc": gamma_c},
            fcd,
            "MPa",
        ),
        ctx.step(
            "nu1",
            "Strength reduction factor for concrete cracked in shear",
            f.CL_6_2_3_NU,
            "ν1 = 0.6 (1 - fck/250)",
            "ν1 = 0.6 × (1 - {fck} / 250)",
            {"fck": fck_MPa},
            nu,
            "-",
        ),
        ctx.step(
            "v_rd_max_45",
            "Maximum shear resistance, cot θ = 1.0",
            f.CL_6_2_3_VRD_MAX,
            "VEd ≤ VRd,max = αcw bw z ν1 fcd / (cot θ + tan θ), cot θ = 1.0",
            "VRd,max = {acw} × {b} × {z} × {nu} × {fcd} / (1.0 + 1.0)",
            {"acw": f.ALPHA_CW, "b": b, "z": z, "nu": nu, "fcd": fcd},
            n_to_kn(v_rd_max),
            "kN",
            limit=n_to_kn(shear_N),
            comparator=">=",
            is_strength=True,
        ),
    ]
    return z, nu * fcd, v_rd_max


def _strut_angle(
    ctx: _Ctx, steps: list[CalcStep], b_mm: float, z_mm: float, nu_fcd_MPa: float, shear_N: float
) -> float:
    """The largest cot θ ≤ 2.5 with VRd,max(θ) ≥ VEd, and VRd,max at that angle."""
    full_N = f.ALPHA_CW * b_mm * z_mm * nu_fcd_MPa  # VRd,max = full × sin θ cos θ
    cot_max = f.COT_THETA_MAX
    ratio = shear_N / (0.5 * full_N)  # = sin 2θ at VRd,max = VEd
    if ratio <= 2 * cot_max / (1 + cot_max**2):
        cot_theta = cot_max
    else:
        cot_theta = 1 / math.tan(0.5 * math.asin(ratio))
    v_rd_max = full_N / (cot_theta + 1 / cot_theta)
    steps += [
        ctx.step(
            "cot_theta",
            "Strut inclination",
            f.CL_6_2_3_THETA,
            "largest cot θ ≤ 2.5 with VRd,max ≥ VEd: sin 2θ = VEd / (0.5 αcw bw z ν1 fcd)",
            "sin 2θ = {V} / (0.5 × {acw} × {b} × {z} × {nfcd}) = {r}; cot θ = {cot}",
            {
                "V": shear_N,
                "acw": f.ALPHA_CW,
                "b": b_mm,
                "z": z_mm,
                "nfcd": nu_fcd_MPa,
                "r": ratio,
                "cot": cot_theta,
            },
            cot_theta,
            "-",
        ),
        ctx.step(
            "v_rd_max",
            "Maximum shear resistance at the strut angle",
            f.CL_6_2_3_VRD_MAX,
            "VRd,max = αcw bw z ν1 fcd / (cot θ + tan θ)",
            "VRd,max = {full} / ({cot} + 1 / {cot})",
            {"full": full_N, "cot": cot_theta},
            n_to_kn(v_rd_max),
            "kN",
        ),
    ]
    return cot_theta


def _links_required(
    ctx: _Ctx,
    steps: list[CalcStep],
    b_mm: float,
    z_mm: float,
    materials: EC2ShearMaterials,
    shear_N: float,
    cot_theta: float,
    designed: bool,
) -> float:
    gamma_s = ctx.code.gamma_m(GammaMPurpose.STEEL)
    fck, fywk = materials.fck_MPa, materials.fywk_MPa
    fywd = fywk / gamma_s
    rho_w_min = f.RHO_W_MIN_COEFF * math.sqrt(fck) / fywk
    asw_s_min = rho_w_min * b_mm
    steps += [
        ctx.step(
            "fywd",
            "Design yield strength of links",
            f.CL_3_2_7,
            "fywd = fywk / γs",
            "fywd = {fy} / {gs}",
            {"fy": fywk, "gs": gamma_s},
            fywd,
            "MPa",
        ),
        ctx.step(
            "rho_w_min",
            "Minimum shear reinforcement ratio",
            f.CL_9_2_2_MIN,
            "ρw,min = 0.08 √fck / fyk",
            "ρw,min = 0.08 × √{fck} / {fy}",
            {"fck": fck, "fy": fywk},
            rho_w_min,
            "-",
        ),
        ctx.step(
            "asw_s_min",
            "Minimum link area per unit length",
            f.CL_9_2_2_MIN,
            "(Asw/s)min = ρw,min bw sin α, α = 90°",
            "(Asw/s)min = {rho} × {b}",
            {"rho": rho_w_min, "b": b_mm},
            asw_s_min,
            "mm²/mm",
        ),
    ]
    if not designed:
        asw_s = asw_s_min
        formula, template = "Asw/s = (Asw/s)min (VEd ≤ VRd,c)", "Asw/s = {min}"
        values = {"min": asw_s_min}
    else:
        strength = shear_N / (z_mm * fywd * cot_theta)
        steps.append(
            ctx.step(
                "asw_s_strength",
                "Link area per unit length for VEd",
                f.CL_6_2_3_ASW,
                "Asw/s = VEd / (z fywd cot θ)",
                "Asw/s = {V} / ({z} × {fywd} × {cot})",
                {"V": shear_N, "z": z_mm, "fywd": fywd, "cot": cot_theta},
                strength,
                "mm²/mm",
            )
        )
        asw_s = max(strength, asw_s_min)
        formula, template = "Asw/s = max(VEd / (z fywd cot θ), (Asw/s)min)", "max({s}, {min})"
        values = {"s": strength, "min": asw_s_min}
    steps.append(
        ctx.step(
            "asw_s",
            "Link area per unit length required",
            f.CL_6_2_3_ASW if designed else f.CL_9_2_2_MIN,
            formula,
            template if not designed else "Asw/s = " + template,
            values,
            asw_s,
            "mm²/mm",
        )
    )
    return asw_s


def _spacing(
    ctx: _Ctx, steps: list[CalcStep], section: BeamSection, links: Links, asw_s: float
) -> tuple[float, float]:
    """Required spacing s = min(Asw/(Asw/s), 0.75d) and the spacing provided (s rounded down
    to the 25 mm step), with their steps."""
    b, d = section.b_mm, section.d_mm
    phi, legs = links.diameter_mm, links.legs
    asw = legs * math.pi * phi**2 / 4
    s_calc = asw / asw_s
    s_max = f.LINK_SPACING_MAX_RATIO * d
    s = min(s_calc, s_max)
    step = LINK_SPACING_STEP_MM
    s_prov = math.floor(s / step) * step
    lateral = (b - 2 * links.cover_mm - phi) / (legs - 1)
    st_max = min(f.LINK_LATERAL_SPACING_MAX_RATIO * d, f.LINK_LATERAL_SPACING_MAX_MM)
    steps += [
        ctx.step(
            "asw",
            "Area of link legs",
            f.CL_6_2_3_ASW,
            "Asw = legs × π φ² / 4",
            "Asw = {n} × π × {phi}² / 4",
            {"n": legs, "phi": phi},
            asw,
            "mm²",
        ),
        ctx.step(
            "s_calc",
            "Link spacing from strength",
            f.CL_6_2_3_ASW,
            "s = Asw / (Asw/s)",
            "s = {asw} / {req}",
            {"asw": asw, "req": asw_s},
            s_calc,
            "mm",
        ),
        ctx.step(
            "sl_max",
            "Maximum longitudinal link spacing",
            f.CL_9_2_2_SL,
            "sl,max = 0.75d (1 + cot α), α = 90°",
            "sl,max = 0.75 × {d}",
            {"d": d},
            s_max,
            "mm",
        ),
        ctx.step(
            "s",
            "Required link spacing",
            f.CL_9_2_2_SL,
            "s = min(Asw / (Asw/s), sl,max)",
            "s = min({calc}, {max})",
            {"calc": s_calc, "max": s_max},
            s,
            "mm",
        ),
        ctx.step(
            "s_prov",
            "Link spacing provided",
            f.CL_9_2_2_SL,
            "s,prov = s rounded down to 25 mm ≥ 25 mm",
            "s,prov = {step} × floor({s} / {step})",
            {"s": s, "step": step},
            s_prov,
            "mm",
            limit=step,
            comparator=">=",
        ),
        ctx.step(
            "s_prov_strength",
            "Provided spacing within required (strength)",
            f.CL_6_2_3_ASW,
            "s,prov ≤ Asw / (Asw/s)",
            "{prov} ≤ {calc}",
            {"prov": s_prov, "calc": s_calc},
            s_prov,
            "mm",
            limit=s_calc,
            comparator="<=",
        ),
        ctx.step(
            "s_prov_max",
            "Provided spacing within maximum",
            f.CL_9_2_2_SL,
            "s,prov ≤ sl,max",
            "{prov} ≤ {max}",
            {"prov": s_prov, "max": s_max},
            s_prov,
            "mm",
            limit=s_max,
            comparator="<=",
        ),
        *_link_utilisation(ctx, asw, asw_s, s_prov),
        ctx.step(
            "lateral",
            "Lateral spacing of link legs",
            f.CL_9_2_2_ST,
            "(bw - 2c - φ) / (legs - 1) ≤ st,max = min(0.75d, 600 mm)",
            "({b} - 2 × {c} - {phi}) / ({n} - 1), st,max = min(0.75 × {d}, 600)",
            {"b": b, "c": links.cover_mm, "phi": phi, "n": legs, "d": d},
            lateral,
            "mm",
            limit=st_max,
            comparator="<=",
        ),
    ]
    return s, s_prov


def _link_utilisation(
    ctx: _Ctx, asw_mm2: float, asw_s_req: float, s_prov_mm: float
) -> list[CalcStep]:
    """(Asw/s)prov and the shear utilisation (Asw/s)req / (Asw/s)prov (a strength check);
    none when no spacing could be provided."""
    if s_prov_mm <= 0:
        return []
    provided = asw_mm2 / s_prov_mm
    return [
        ctx.step(
            "asw_s_prov",
            "Link area per unit length provided",
            f.CL_6_2_3_ASW,
            "(Asw/s)prov = Asw / s,prov",
            "{asw} / {s}",
            {"asw": asw_mm2, "s": s_prov_mm},
            provided,
            "mm²/mm",
        ),
        ctx.step(
            "utilisation",
            "Shear utilisation (links)",
            f.CL_6_2_3_ASW,
            "(Asw/s)req / (Asw/s)prov ≤ 1",
            "{req} / {prov}",
            {"req": asw_s_req, "prov": provided},
            asw_s_req / provided,
            "-",
            limit=1.0,
            comparator="<=",
            is_strength=True,
        ),
    ]


def design_shear_case(case: ShearCase) -> EC2ShearResult:
    """Re-run a suggestion case with EC2 (`ShearCase.design` for EC2 shear)."""
    materials, code = case.materials, case.code
    if not isinstance(materials, EC2ShearMaterials):
        raise DesignInputError(f"materials is not EC2ShearMaterials: {type(materials).__name__}")
    if not isinstance(code, EC2):
        raise DesignInputError(f"code is not EC2: {type(code).__name__}")
    return design_shear(
        element_id=case.element_id,
        location=case.location,
        section=case.section,
        materials=materials,
        links=case.links,
        shear_N=case.shear_N,
        as_provided_mm2=case.as_provided_mm2,
        code=code,
    )
