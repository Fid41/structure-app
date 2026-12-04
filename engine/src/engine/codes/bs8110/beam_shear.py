"""BS 8110-1 beam shear design (spec 04 step 2, unit 2.4).

Designs links for one section at one design shear force. Every quantity is a CalcStep
in group "shear".

- v = V/(bv d) ≤ min(0.8√fcu, 5 N/mm²) (cl. 3.4.5.2). Above vmax the design stops.
- vc from Table 3.8: 0.79 [100As/(bv d)]^(1/3) (400/d)^(1/4) / γm × (fcu/25)^(1/3),
  with 100As/(bv d) ≤ 3, (400/d)^(1/4) ≥ 1 (member with links) and fcu ≤ 40.
- Table 3.7 band. A main beam gets at least minimum links in every band:
  Asv/sv = 0.4 bv / (fyv/γms), or bv (v - vc) / (fyv/γms) when v ≥ vc + 0.4.
- Spacing sv = Asv / (Asv/sv) ≤ 0.75d; lateral spacing of legs ≤ d (cl. 3.4.5.5).
- Spacing provided: the required spacing rounded DOWN to 25 mm (founder practice rule),
  checked ≤ required and ≤ 0.75d; utilisation (Asv/sv)req / (Asv/sv)prov and v/vmax are the
  strength checks.

`as_provided_mm2` is the tension steel used for vc. Passing As required is conservative.
Shear enhancement near supports (cl. 3.4.5.8 / 3.4.5.9) is not applied: the section is
designed for the given V. Link design strength is fyv / code.gamma_m(STEEL).
Persistent design situation only. Inputs in N, mm and MPa; V is shown in kN.
"""

import math
import re
from dataclasses import dataclass, replace
from typing import Literal, Self

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.types import Comparator, ResultStatus, status_from_steps
from engine.codes.base import GammaMPurpose
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.beam import BeamSection
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.grades import CubeGrade
from engine.design.beam_geometry import Links as Links
from engine.design.errors import DesignInputError
from engine.design.suggestions import ShearCase
from engine.detailing.bars import LINK_SPACING_STEP_MM
from engine.units import n_to_kn

GROUP = "shear"
ShearBand = Literal["nominal", "minimum", "designed"]
_LOCATION = re.compile(r"^[A-Za-z0-9_-]+$")


def _require_positive(name: str, value: float) -> None:
    if not math.isfinite(value) or value <= 0:
        raise DesignInputError(f"{name} must be a positive finite number, got {value!r}")


@dataclass(frozen=True)
class ShearMaterials(CubeGrade):
    fcu_MPa: float
    fyv_MPa: float

    def __post_init__(self) -> None:
        _require_positive("fcu_MPa", self.fcu_MPa)
        _require_positive("fyv_MPa", self.fyv_MPa)

    def with_grade(self, grade_MPa: float) -> Self:
        return replace(self, fcu_MPa=grade_MPa)


@dataclass(frozen=True)
class ShearResult:
    """`asv_sv_req_mm2_per_mm` and `sv_mm` (the largest spacing allowed for the given
    links) are None when v exceeds vmax and no link design exists."""

    steps: tuple[CalcStep, ...]
    v_MPa: float
    v_max_MPa: float
    vc_MPa: float | None
    band: ShearBand | None
    asv_sv_req_mm2_per_mm: float | None
    sv_mm: float | None
    sv_prov_mm: float | None = None

    @property
    def status(self) -> ResultStatus:
        return status_from_steps(self.steps)


@dataclass(frozen=True)
class _Ctx:
    prefix: str
    code: BS8110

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
            clause=self.code.clause(clause_ref),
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
    materials: ShearMaterials,
    links: Links,
    shear_N: float,
    as_provided_mm2: float,
    code: BS8110,
) -> ShearResult:
    """Link design of one beam section for a design shear magnitude `shear_N` ≥ 0.

    `section.b_mm` is bv (the web width of a flanged beam). Step ids are
    `beam.{element_id}.shear.{location}.…`.
    """
    _validate(element_id, location, section, links, shear_N, as_provided_mm2)
    ctx = _Ctx(prefix=f"beam.{element_id}.{GROUP}.{location}", code=code)
    b, d, fcu = section.b_mm, section.d_mm, materials.fcu_MPa

    v = shear_N / (b * d)
    v_max = min(f.V_MAX_SQRT_FCU_COEFF * math.sqrt(fcu), f.V_MAX_MPa)
    steps = [
        ctx.step(
            "V",
            "Design shear force",
            f.SHEAR_STRESS_CLAUSE,
            "V",
            "V = {V}",
            {"V": n_to_kn(shear_N)},
            n_to_kn(shear_N),
            "kN",
        ),
        ctx.step(
            "v",
            "Design shear stress",
            f.SHEAR_STRESS_CLAUSE,
            "v = V / (bv d)",
            "v = {V} / ({b} × {d})",
            {"V": shear_N, "b": b, "d": d},
            v,
            "MPa",
        ),
        ctx.step(
            "vmax",
            "Maximum shear stress",
            f.SHEAR_STRESS_CLAUSE,
            "v ≤ min(0.8√fcu, 5 N/mm²)",
            "v = {v}, vmax = min(0.8 × √{fcu}, 5) = {vmax}",
            {"v": v, "fcu": fcu, "vmax": v_max},
            v,
            "MPa",
            limit=v_max,
            comparator="<=",
            is_strength=True,
        ),
    ]
    if v > v_max:
        return ShearResult(tuple(steps), v, v_max, None, None, None, None)

    vc = _concrete_shear(ctx, steps, section, fcu, as_provided_mm2)
    band = _band(ctx, steps, v, vc)
    asv_sv = _links_required(ctx, steps, b, v, vc, materials.fyv_MPa, band)
    sv, sv_prov = _spacing(ctx, steps, section, links, asv_sv)
    return ShearResult(tuple(steps), v, v_max, vc, band, asv_sv, sv, sv_prov)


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
    _require_positive("as_provided_mm2", as_provided_mm2)
    if section.b_mm - 2 * links.cover_mm - links.diameter_mm <= 0:
        raise DesignInputError("links do not fit: b - 2 × cover - link diameter must be > 0")


def concrete_shear_steps(
    *,
    prefix: str,
    code: BS8110,
    section: BeamSection,
    fcu_MPa: float,
    as_mm2: float,
    with_links: bool,
) -> tuple[tuple[CalcStep, ...], float]:
    """The Table 3.8 vc steps (ids `{prefix}.rho`, …, `.vc`) and vc. A member without links
    (a slab, spec 19) uses the lower depth-factor floor."""
    steps: list[CalcStep] = []
    vc = _concrete_shear(
        _Ctx(prefix=prefix, code=code), steps, section, fcu_MPa, as_mm2, with_links
    )
    return tuple(steps), vc


def _concrete_shear(
    ctx: _Ctx,
    steps: list[CalcStep],
    section: BeamSection,
    fcu_MPa: float,
    as_mm2: float,
    with_links: bool = True,
) -> float:
    b, d = section.b_mm, section.d_mm
    rho = min(100 * as_mm2 / (b * d), f.VC_STEEL_RATIO_MAX)
    floor = f.VC_DEPTH_FACTOR_MIN_WITH_LINKS if with_links else f.VC_DEPTH_FACTOR_MIN_NO_LINKS
    member = "member with links" if with_links else "member without links"
    depth_factor: float = max((f.VC_DEPTH_REF_MM / d) ** 0.25, floor)
    fcu_factor: float = (min(fcu_MPa, f.VC_FCU_MAX_MPa) / f.VC_FCU_REF_MPa) ** (1 / 3)
    gamma_mv = ctx.code.gamma_m(GammaMPurpose.CONCRETE_SHEAR)
    vc: float = f.VC_COEFF * rho ** (1 / 3) * depth_factor / gamma_mv * fcu_factor
    steps += [
        ctx.step(
            "rho",
            "Tension steel ratio for vc",
            f.SHEAR_VC_TABLE,
            "100As / (bv d), not more than 3",
            "min(100 × {As} / ({b} × {d}), 3)",
            {"As": as_mm2, "b": b, "d": d},
            rho,
            "-",
        ),
        ctx.step(
            "depth_factor",
            "Depth factor",
            f.SHEAR_VC_TABLE,
            f"(400/d)^(1/4), not less than {floor:g} ({member})",
            f"max((400 / {{d}})^0.25, {floor:g})",
            {"d": d},
            depth_factor,
            "-",
        ),
        ctx.step(
            "fcu_factor",
            "Concrete grade factor",
            f.SHEAR_VC_TABLE,
            "(fcu/25)^(1/3), fcu not more than 40",
            "(min({fcu}, 40) / 25)^(1/3)",
            {"fcu": fcu_MPa},
            fcu_factor,
            "-",
        ),
        ctx.step(
            "vc",
            "Design concrete shear stress",
            f.SHEAR_VC_TABLE,
            "vc = 0.79 (100As/bvd)^(1/3) (400/d)^(1/4) (fcu/25)^(1/3) / γm",
            "vc = 0.79 × {rho}^(1/3) × {df} × {ff} / {gm}",
            {"rho": rho, "df": depth_factor, "ff": fcu_factor, "gm": gamma_mv},
            vc,
            "MPa",
        ),
    ]
    return vc


def _band(ctx: _Ctx, steps: list[CalcStep], v_MPa: float, vc_MPa: float) -> ShearBand:
    lower = f.NOMINAL_BAND_VC_RATIO * vc_MPa
    upper = vc_MPa + f.MIN_LINK_BAND_MPa
    band: ShearBand
    if v_MPa < lower:
        band, template = "nominal", "v = {v} < 0.5vc = {lo}: minimum links (main beam)"
    elif v_MPa < upper:
        band, template = "minimum", "0.5vc = {lo} ≤ v = {v} < vc + 0.4 = {hi}: minimum links"
    else:
        band, template = "designed", "v = {v} ≥ vc + 0.4 = {hi}: links designed for v - vc"
    steps.append(
        ctx.step(
            "band",
            "Form of shear reinforcement",
            f.SHEAR_LINKS_TABLE,
            "v < 0.5vc | 0.5vc ≤ v < vc + 0.4 | vc + 0.4 ≤ v < vmax",
            template,
            {"v": v_MPa, "lo": lower, "hi": upper},
            {"nominal": "minimum links", "minimum": "minimum links", "designed": "designed"}[band],
            "",
        )
    )
    return band


def _links_required(
    ctx: _Ctx,
    steps: list[CalcStep],
    b_mm: float,
    v_MPa: float,
    vc_MPa: float,
    fyv_MPa: float,
    band: ShearBand,
) -> float:
    gamma_ms = ctx.code.gamma_m(GammaMPurpose.STEEL)
    fyvd = fyv_MPa / gamma_ms
    steps.append(
        ctx.step(
            "fyvd",
            "Design strength of links",
            f.MATERIAL_CLAUSE,
            "fyv / γms",
            "fyv / γms = {fyv} / {gm}",
            {"fyv": fyv_MPa, "gm": gamma_ms},
            fyvd,
            "MPa",
        )
    )
    if band == "designed":
        asv_sv = b_mm * (v_MPa - vc_MPa) / fyvd
        formula, template = "Asv/sv = bv (v - vc) / (fyv/γms)", "{b} × ({v} - {vc}) / {fyvd}"
        values = {"b": b_mm, "v": v_MPa, "vc": vc_MPa, "fyvd": fyvd}
    else:
        asv_sv = f.MIN_LINK_STRESS_MPa * b_mm / fyvd
        formula, template = "Asv/sv = 0.4 bv / (fyv/γms)", "0.4 × {b} / {fyvd}"
        values = {"b": b_mm, "fyvd": fyvd}
    steps.append(
        ctx.step(
            "asv_sv",
            "Link area per unit length required",
            f.SHEAR_LINKS_TABLE,
            formula,
            "Asv/sv = " + template,
            values,
            asv_sv,
            "mm²/mm",
        )
    )
    return asv_sv


def _spacing(
    ctx: _Ctx, steps: list[CalcStep], section: BeamSection, links: Links, asv_sv: float
) -> tuple[float, float]:
    """Required spacing sv = min(Asv/(Asv/sv), 0.75d) and the spacing provided (sv rounded
    down to the 25 mm step), with their steps."""
    b, d = section.b_mm, section.d_mm
    phi, legs = links.diameter_mm, links.legs
    asv = legs * math.pi * phi**2 / 4
    sv_calc = asv / asv_sv
    sv_max = f.LINK_SPACING_MAX_RATIO * d
    sv = min(sv_calc, sv_max)
    step = LINK_SPACING_STEP_MM
    sv_prov = math.floor(sv / step) * step
    lateral = (b - 2 * links.cover_mm - phi) / (legs - 1)
    steps += [
        ctx.step(
            "asv",
            "Area of link legs",
            f.SHEAR_LINKS_TABLE,
            "Asv = legs × π φ² / 4",
            "Asv = {n} × π × {phi}² / 4",
            {"n": legs, "phi": phi},
            asv,
            "mm²",
        ),
        ctx.step(
            "sv_calc",
            "Link spacing from strength",
            f.SHEAR_LINKS_TABLE,
            "sv = Asv / (Asv/sv)",
            "sv = {asv} / {req}",
            {"asv": asv, "req": asv_sv},
            sv_calc,
            "mm",
        ),
        ctx.step(
            "sv_max",
            "Maximum link spacing",
            f.LINK_SPACING_CLAUSE,
            "sv ≤ 0.75d",
            "0.75 × {d}",
            {"d": d},
            sv_max,
            "mm",
        ),
        ctx.step(
            "sv",
            "Required link spacing",
            f.LINK_SPACING_CLAUSE,
            "sv = min(Asv / (Asv/sv), 0.75d)",
            "sv = min({calc}, {max})",
            {"calc": sv_calc, "max": sv_max},
            sv,
            "mm",
        ),
        ctx.step(
            "sv_prov",
            "Link spacing provided",
            f.LINK_SPACING_CLAUSE,
            "sv,prov = sv rounded down to 25 mm ≥ 25 mm",
            "sv,prov = {step} × floor({sv} / {step})",
            {"sv": sv, "step": step},
            sv_prov,
            "mm",
            limit=step,
            comparator=">=",
        ),
        ctx.step(
            "sv_prov_strength",
            "Provided spacing within required (strength)",
            f.SHEAR_LINKS_TABLE,
            "sv,prov ≤ Asv / (Asv/sv)",
            "{prov} ≤ {calc}",
            {"prov": sv_prov, "calc": sv_calc},
            sv_prov,
            "mm",
            limit=sv_calc,
            comparator="<=",
        ),
        ctx.step(
            "sv_prov_max",
            "Provided spacing within maximum",
            f.LINK_SPACING_CLAUSE,
            "sv,prov ≤ 0.75d",
            "{prov} ≤ {max}",
            {"prov": sv_prov, "max": sv_max},
            sv_prov,
            "mm",
            limit=sv_max,
            comparator="<=",
        ),
        *_link_utilisation(ctx, asv, asv_sv, sv_prov),
        ctx.step(
            "lateral",
            "Lateral spacing of link legs",
            f.LINK_SPACING_CLAUSE,
            "(bv - 2c - φ) / (legs - 1) ≤ d",
            "({b} - 2 × {c} - {phi}) / ({n} - 1), d = {d}",
            {"b": b, "c": links.cover_mm, "phi": phi, "n": legs, "d": d},
            lateral,
            "mm",
            limit=f.LINK_LATERAL_SPACING_MAX_RATIO * d,
            comparator="<=",
        ),
    ]
    return sv, sv_prov


def _link_utilisation(
    ctx: _Ctx, asv_mm2: float, asv_sv_req: float, sv_prov_mm: float
) -> list[CalcStep]:
    """(Asv/sv)prov with the spacing provided, and the shear utilisation
    (Asv/sv)req / (Asv/sv)prov (a strength check). None when no spacing could be provided."""
    if sv_prov_mm <= 0:
        return []
    provided = asv_mm2 / sv_prov_mm
    return [
        ctx.step(
            "asv_sv_prov",
            "Link area per unit length provided",
            f.SHEAR_LINKS_TABLE,
            "(Asv/sv)prov = Asv / sv,prov",
            "{asv} / {sv}",
            {"asv": asv_mm2, "sv": sv_prov_mm},
            provided,
            "mm²/mm",
        ),
        ctx.step(
            "utilisation",
            "Shear utilisation (links)",
            f.SHEAR_LINKS_TABLE,
            "(Asv/sv)req / (Asv/sv)prov ≤ 1",
            "{req} / {prov}",
            {"req": asv_sv_req, "prov": provided},
            asv_sv_req / provided,
            "-",
            limit=1.0,
            comparator="<=",
            is_strength=True,
        ),
    ]


def design_shear_case(case: ShearCase) -> ShearResult:
    """Re-run a suggestion case with BS 8110 (`ShearCase.design` for BS 8110 shear)."""
    materials, code = case.materials, case.code
    if not isinstance(materials, ShearMaterials):
        raise DesignInputError(f"materials is not ShearMaterials: {type(materials).__name__}")
    if not isinstance(code, BS8110):
        raise DesignInputError(f"code is not BS8110: {type(code).__name__}")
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
