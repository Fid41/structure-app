"""EN 1992-1-1 beam flexure design (spec 07 step 1, unit 2.9).

Designs one section for one design moment, rectangular (singly or doubly reinforced) or
flanged (T/L), with the rectangular stress block of cl. 3.1.7(3): depth λx, stress η fcd,
fcd = αcc fck / γc.

With k = η αcc / γc and u = λx/d, force and moment equilibrium give
  K = M / (b d² fck) = k u (1 - u/2),  z = d (1 - u/2) = d[0.5 + √(0.25 - K/(2k))].
K' is K at the neutral-axis limit x/d = 0.45 (practice limit, no redistribution), so it
follows αcc: 0.167 with the UK NA (αcc 0.85), 0.197 with CEN (αcc 1.0).
K > K' → compression steel at z, x of the limit; its stress from strain compatibility
(εcu3, Es).

Flanged, sagging: M ≤ Mf (stress block filling the flange) → rectangular with b = bf.
Otherwise the outstands carry MR,f = η fcd (bf - bw) hf (d - hf/2) and the web the rest,
designed from Kw = (M - MR,f)/(bw d² fck) ≤ K' (above K' fails: compression steel in
flanged sections is not designed). Hogging puts the flange in tension → b = bw.

Steel design strength is fyk / code.gamma_m(STEEL). Inputs in N, mm and MPa; the design
moment step is shown in kN·m.
"""

import math
import re
from dataclasses import dataclass, replace
from typing import Self

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.display import LEVER_ARM_DECIMALS
from engine.calc_trace.types import Comparator, ResultStatus, status_from_steps
from engine.codes.base import GammaMPurpose
from engine.codes.ec2 import factors as f
from engine.codes.ec2.code import EC2
from engine.codes.ec2.grades import CylinderGrade
from engine.design.beam_geometry import BeamSection, Face, Flange, require_positive
from engine.design.errors import DesignInputError
from engine.units import nmm_to_knm

GROUP = "flexure"
_LOCATION = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class EC2BeamMaterials(CylinderGrade):
    fck_MPa: float
    fyk_MPa: float

    def __post_init__(self) -> None:
        require_positive("fck_MPa", self.fck_MPa)
        require_positive("fyk_MPa", self.fyk_MPa)
        if self.fck_MPa > f.FCK_MAX_MPa:
            raise DesignInputError(
                f"fck {self.fck_MPa:g} MPa is above C50/60: the stress block values for"
                " higher grades (EN 1992-1-1 cl. 3.1.7(3), Table 3.1) are not implemented yet"
            )

    def with_grade(self, grade_MPa: float) -> Self:
        return replace(self, fck_MPa=grade_MPa)

    def bar_prefix(self, mark: str) -> str:
        """Label letter: the bar mark (EC2 grades are high yield, fyk ≥ 400)."""
        return mark


@dataclass(frozen=True)
class EC2FlexureResult:
    """Required tension steel `as_req_mm2` and compression steel `as2_req_mm2`."""

    steps: tuple[CalcStep, ...]
    as_req_mm2: float | None
    as2_req_mm2: float
    z_mm: float | None
    x_mm: float | None

    @property
    def status(self) -> ResultStatus:
        return status_from_steps(self.steps)


@dataclass(frozen=True)
class _Ctx:
    prefix: str
    code: EC2
    section: BeamSection
    fck_MPa: float
    fyd_MPa: float
    gamma_c: float
    block_k: float  # η αcc / γc
    moment_Nmm: float

    def step(
        self,
        key: str,
        title: str,
        clause: str,
        formula: str,
        template: str,
        values: dict[str, float],
        value: float | str,
        unit: str,
        decimals: int | None = None,
        limit: float | None = None,
        comparator: Comparator | None = None,
    ) -> CalcStep:
        return trace.step(
            id=f"{self.prefix}.{key}",
            group=GROUP,
            title=title,
            clause=clause,
            formula=formula,
            template=template,
            values=values,
            value=value,
            unit=unit,
            decimals=decimals,
            limit=limit,
            comparator=comparator,
        )

    def en1992(self, ref: str) -> str:
        return self.code.clause_en1992(ref)


def k_prime(code: EC2) -> float:
    """K at x/d = 0.45: k u (1 - u/2) with u = λ (x/d)lim."""
    u = f.STRESS_BLOCK_DEPTH_FACTOR * f.NEUTRAL_AXIS_MAX_RATIO
    return _block_k(code) * u * (1 - u / 2)


def _block_k(code: EC2) -> float:
    gamma_c = code.gamma_m(GammaMPurpose.CONCRETE_FLEXURE_AXIAL)
    return f.STRESS_BLOCK_STRENGTH_FACTOR * code.alpha_cc / gamma_c


def design_flexure(
    *,
    element_id: str,
    location: str,
    face: Face,
    section: BeamSection,
    materials: EC2BeamMaterials,
    moment_Nmm: float,
    code: EC2,
    governing_case: str = "",
    element_kind: str = "beam",
) -> EC2FlexureResult:
    """Flexural design of one beam section for a design moment magnitude `moment_Nmm` ≥ 0.

    `face` says which face is in tension; ids are `beam.{element_id}.flexure.{location}.…`.
    """
    if not element_id.strip():
        raise DesignInputError("element_id must not be empty")
    if not _LOCATION.match(location):
        raise DesignInputError(f"location must be letters, digits, '_' or '-', got {location!r}")
    if face not in ("sagging", "hogging"):
        raise DesignInputError(f"face must be 'sagging' or 'hogging', got {face!r}")
    if not math.isfinite(moment_Nmm) or moment_Nmm < 0:
        raise DesignInputError(f"moment_Nmm must be a finite magnitude ≥ 0, got {moment_Nmm!r}")

    gamma_s = code.gamma_m(GammaMPurpose.STEEL)
    gamma_c = code.gamma_m(GammaMPurpose.CONCRETE_FLEXURE_AXIAL)
    ctx = _Ctx(
        prefix=f"{element_kind}.{element_id}.{GROUP}.{location}",
        code=code,
        section=section,
        fck_MPa=materials.fck_MPa,
        fyd_MPa=materials.fyk_MPa / gamma_s,
        gamma_c=gamma_c,
        block_k=_block_k(code),
        moment_Nmm=moment_Nmm,
    )
    fcd = code.alpha_cc * materials.fck_MPa / gamma_c
    steps = [
        ctx.step(
            "M",
            f"Design moment ({face})",
            ctx.en1992(f.CL_6_1),
            f"M, governing: {governing_case}" if governing_case else "M",
            "",
            {},
            nmm_to_knm(moment_Nmm),
            "kN·m",
        ),
        ctx.step(
            "fyd",
            "Design yield strength of reinforcement",
            ctx.en1992(f.CL_3_2_7),
            "fyd = fyk / γs",
            "fyd = {fyk} / {gs}",
            {"fyk": materials.fyk_MPa, "gs": gamma_s},
            ctx.fyd_MPa,
            "MPa",
        ),
        ctx.step(
            "fcd",
            "Design compressive strength of concrete",
            ctx.en1992(f.CL_3_1_6_EXPR),
            "fcd = αcc fck / γc",
            "fcd = {acc} × {fck} / {gc}",
            {"acc": code.alpha_cc, "fck": materials.fck_MPa, "gc": gamma_c},
            fcd,
            "MPa",
        ),
    ]
    flange = section.flange
    if flange is None:
        return _rectangular(ctx, steps, section.b_mm)
    if face == "hogging":
        steps.append(_width_step(ctx, "flange in tension: rectangular, b = bw", section.b_mm))
        return _rectangular(ctx, steps, section.b_mm)
    return _flanged_sagging(ctx, steps, flange)


def _width_step(ctx: _Ctx, text: str, width_mm: float) -> CalcStep:
    return ctx.step(
        "b",
        "Width used for flexure",
        ctx.en1992(f.CL_6_1),
        text,
        "b = {b}",
        {"b": width_mm},
        width_mm,
        "mm",
    )


def _flanged_sagging(ctx: _Ctx, steps: list[CalcStep], flange: Flange) -> EC2FlexureResult:
    """Stress block λx within the flange → rectangular with b = bf. Otherwise the flange
    outstands carry Ff = η fcd (bf - bw) hf at (d - hf/2) and the web the rest."""
    d = ctx.section.d_mm
    bw = ctx.section.b_mm
    bf, hf = flange.bf_mm, flange.hf_mm
    m = ctx.moment_Nmm
    stress = ctx.block_k * ctx.fck_MPa  # η αcc fck / γc
    lever_f = d - hf / 2
    # Moment when the stress block (depth λx) just fills the flange.
    m_f = stress * bf * hf * lever_f
    in_flange = m <= m_f
    block = {"eta": f.STRESS_BLOCK_STRENGTH_FACTOR, "acc": ctx.code.alpha_cc, "gc": ctx.gamma_c}
    steps += [
        ctx.step(
            "Mf",
            "Moment with the stress block filling the flange",
            ctx.en1992(f.CL_3_1_7),
            "Mf = η αcc fck/γc × bf hf (d - hf/2)",
            "Mf = {eta} × {acc} × {fck} / {gc} × {bf} × {hf} × ({d} - {hf} / 2)",
            {**block, "fck": ctx.fck_MPa, "bf": bf, "hf": hf, "d": d},
            nmm_to_knm(m_f),
            "kN·m",
        ),
        ctx.step(
            "neutral_axis",
            "Position of the neutral axis",
            ctx.en1992(f.CL_3_1_7),
            "M ≤ Mf → stress block (depth λx) within the flange",
            "M = {M} ≤ Mf = {Mf}" if in_flange else "M = {M} > Mf = {Mf}",
            {"M": nmm_to_knm(m), "Mf": nmm_to_knm(m_f)},
            "within flange" if in_flange else "below flange",
            "",
        ),
    ]
    if in_flange:
        steps.append(_width_step(ctx, "stress block in flange: rectangular, b = bf", bf))
        return _rectangular(ctx, steps, bf)

    f_f = stress * (bf - bw) * hf
    m_rf = f_f * lever_f
    m_w = m - m_rf
    k_w = m_w / (bw * d**2 * ctx.fck_MPa)
    kp = k_prime(ctx.code)
    k_w_step = ctx.step(
        "Kw",
        "Normalised web moment",
        f"{ctx.en1992(f.CL_6_1)}; {f.PRACTICE_LIMIT_REF}",
        "Kw = (M - MR,f) / (bw d² fck) ≤ K'",
        "Kw = ({M} - {Mrf}) / ({bw} × {d}² × {fck})",
        {"M": m, "Mrf": m_rf, "bw": bw, "d": d, "fck": ctx.fck_MPa},
        k_w,
        "-",
        limit=kp,
        comparator="<=",
    )
    steps += [
        ctx.step(
            "MRf",
            "Moment carried by the flange outstands",
            ctx.en1992(f.CL_3_1_7),
            "MR,f = η αcc fck/γc × (bf - bw) hf (d - hf/2)",
            "MR,f = {eta} × {acc} × {fck} / {gc} × ({bf} - {bw}) × {hf} × ({d} - {hf} / 2)",
            {**block, "fck": ctx.fck_MPa, "bf": bf, "bw": bw, "hf": hf, "d": d},
            nmm_to_knm(m_rf),
            "kN·m",
        ),
        _k_prime_step(ctx, kp),
        k_w_step,
    ]
    if k_w_step.check is not None and k_w_step.check.status == "fail":
        return EC2FlexureResult(tuple(steps), None, 0.0, None, None)

    z_raw = _lever_arm_mm(ctx, k_w)
    z = min(z_raw, f.LEVER_ARM_MAX_RATIO * d)
    a_s = f_f / ctx.fyd_MPa + m_w / (ctx.fyd_MPa * z)
    steps += [
        ctx.step(
            "z_calc",
            "Lever arm of the web from Kw",
            ctx.en1992(f.CL_3_1_7),
            "zw = d[0.5 + √(0.25 - Kw / (2 η αcc/γc))]",
            "zw = {d} × [0.5 + √(0.25 - {K} / (2 × {eta} × {acc} / {gc}))]",
            {"d": d, "K": k_w, **_block_values(ctx)},
            z_raw,
            "mm",
            decimals=LEVER_ARM_DECIMALS,
        ),
        ctx.step(
            "z",
            "Lever arm of the web",
            f.PRACTICE_LIMIT_REF,
            "zw = min(zw, 0.95d)",
            "zw = min({z}, 0.95 × {d})",
            {"z": z_raw, "d": d},
            z,
            "mm",
            decimals=LEVER_ARM_DECIMALS,
        ),
        ctx.step(
            "As",
            "Tension reinforcement required",
            ctx.en1992(f.CL_6_1),
            "As = MR,f / (fyd (d - hf/2)) + (M - MR,f) / (fyd zw)",
            "As = {Mrf} / ({fyd} × ({d} - {hf} / 2)) + ({M} - {Mrf}) / ({fyd} × {z})",
            {"Mrf": m_rf, "fyd": ctx.fyd_MPa, "d": d, "hf": hf, "M": m, "z": z},
            a_s,
            "mm²",
        ),
    ]
    return EC2FlexureResult(tuple(steps), a_s, 0.0, None, None)


def _lever_arm_mm(ctx: _Ctx, k_ratio: float) -> float:
    """z = d[0.5 + √(0.25 - K/(2 η αcc/γc))], before the 0.95d cap."""
    return ctx.section.d_mm * (0.5 + math.sqrt(0.25 - k_ratio / (2 * ctx.block_k)))


def _block_values(ctx: _Ctx) -> dict[str, float]:
    return {
        "eta": f.STRESS_BLOCK_STRENGTH_FACTOR,
        "acc": ctx.code.alpha_cc,
        "gc": ctx.gamma_c,
        "lam": f.STRESS_BLOCK_DEPTH_FACTOR,
    }


def _k_prime_step(ctx: _Ctx, kp: float) -> CalcStep:
    return ctx.step(
        "K_prime",
        "Limit K' at x/d = 0.45",
        f"{ctx.en1992(f.CL_3_1_7)}; {f.PRACTICE_LIMIT_REF}",
        "K' = (η αcc/γc) λ(x/d) [1 - λ(x/d)/2], x/d = 0.45",
        "K' = ({eta} × {acc} / {gc}) × {lam} × {xd} × (1 - {lam} × {xd} / 2)",
        {**_block_values(ctx), "xd": f.NEUTRAL_AXIS_MAX_RATIO},
        kp,
        "-",
    )


def _rectangular(ctx: _Ctx, steps: list[CalcStep], b_mm: float) -> EC2FlexureResult:
    d = ctx.section.d_mm
    m = ctx.moment_Nmm
    k = m / (b_mm * d**2 * ctx.fck_MPa)
    kp = k_prime(ctx.code)
    doubly = k > kp
    steps += [
        ctx.step(
            "K",
            "Normalised design moment K",
            ctx.en1992(f.CL_6_1),
            "K = M / (b d² fck)",
            "K = {M} / ({b} × {d}² × {fck})",
            {"M": m, "b": b_mm, "d": d, "fck": ctx.fck_MPa},
            k,
            "-",
        ),
        _k_prime_step(ctx, kp),
        ctx.step(
            "compression_steel",
            "Compression reinforcement",
            ctx.en1992(f.CL_6_1),
            (
                "K > K' → compression reinforcement required (no redistribution)"
                if doubly
                else "K ≤ K': singly reinforced"
            ),
            "K = {K} > K' = {Kp}" if doubly else "K = {K} ≤ K' = {Kp}",
            {"K": k, "Kp": kp},
            "required" if doubly else "singly reinforced",
            "",
        ),
    ]
    if doubly:
        return _doubly(ctx, steps, b_mm, k, kp)

    z_raw = _lever_arm_mm(ctx, k)
    z = min(z_raw, f.LEVER_ARM_MAX_RATIO * d)
    x = 2 * (d - z) / f.STRESS_BLOCK_DEPTH_FACTOR
    a_s = m / (ctx.fyd_MPa * z)
    steps += [
        ctx.step(
            "z_calc",
            "Lever arm from K",
            ctx.en1992(f.CL_3_1_7),
            "z = d[0.5 + √(0.25 - K / (2 η αcc/γc))]",
            "z = {d} × [0.5 + √(0.25 - {K} / (2 × {eta} × {acc} / {gc}))]",
            {"d": d, "K": k, **_block_values(ctx)},
            z_raw,
            "mm",
            decimals=LEVER_ARM_DECIMALS,
        ),
        ctx.step(
            "z",
            "Lever arm",
            f.PRACTICE_LIMIT_REF,
            "z = min(z, 0.95d)",
            "z = min({z}, 0.95 × {d})",
            {"z": z_raw, "d": d},
            z,
            "mm",
            decimals=LEVER_ARM_DECIMALS,
        ),
        _neutral_axis_step(ctx, z, x),
        ctx.step(
            "As",
            "Tension reinforcement required",
            ctx.en1992(f.CL_6_1),
            "As = M / (fyd z)",
            "As = {M} / ({fyd} × {z})",
            {"M": m, "fyd": ctx.fyd_MPa, "z": z},
            a_s,
            "mm²",
        ),
    ]
    return EC2FlexureResult(tuple(steps), a_s, 0.0, z, x)


def _neutral_axis_step(ctx: _Ctx, z_mm: float, x_mm: float) -> CalcStep:
    return ctx.step(
        "x",
        "Neutral axis depth",
        ctx.en1992(f.CL_3_1_7),
        "x = 2(d - z) / λ",
        "x = 2 × ({d} - {z}) / {lam}",
        {"d": ctx.section.d_mm, "z": z_mm, "lam": f.STRESS_BLOCK_DEPTH_FACTOR},
        x_mm,
        "mm",
        decimals=LEVER_ARM_DECIMALS,
    )


def _doubly(ctx: _Ctx, steps: list[CalcStep], b_mm: float, k: float, kp: float) -> EC2FlexureResult:
    d = ctx.section.d_mm
    d2 = ctx.section.d2_mm
    x = f.NEUTRAL_AXIS_MAX_RATIO * d
    z = d - f.STRESS_BLOCK_DEPTH_FACTOR * x / 2
    ratio = d2 / x
    # Strain compatibility: the compression steel yields while εcu3 (1 - d2/x) ≥ fyd / Es.
    ratio_limit = 1.0 - ctx.fyd_MPa / (f.ES_MPa * f.CONCRETE_ULTIMATE_STRAIN)
    yields = ratio <= ratio_limit
    f_sc = ctx.fyd_MPa if yields else f.ES_MPa * f.CONCRETE_ULTIMATE_STRAIN * (1.0 - ratio)
    if f_sc <= 0:
        raise DesignInputError(
            f"compression steel at d2 = {d2} mm is not in the compression zone (x = {x:.1f} mm)"
        )
    base = ctx.fck_MPa * b_mm * d**2
    a_s2 = (k - kp) * base / (f_sc * (d - d2))
    a_s = kp * base / (ctx.fyd_MPa * z) + a_s2 * f_sc / ctx.fyd_MPa
    strain = {"fyd": ctx.fyd_MPa, "Es": f.ES_MPa, "ecu": f.CONCRETE_ULTIMATE_STRAIN}
    steps += [
        ctx.step(
            "x",
            "Neutral axis depth at the limit",
            f.PRACTICE_LIMIT_REF,
            "x = 0.45d",
            "x = 0.45 × {d}",
            {"d": d},
            x,
            "mm",
            decimals=LEVER_ARM_DECIMALS,
        ),
        ctx.step(
            "z",
            "Lever arm at K'",
            ctx.en1992(f.CL_3_1_7),
            "z = d - λx/2",
            "z = {d} - {lam} × {x} / 2",
            {"d": d, "lam": f.STRESS_BLOCK_DEPTH_FACTOR, "x": x},
            z,
            "mm",
            decimals=LEVER_ARM_DECIMALS,
        ),
        ctx.step(
            "d2_x_limit",
            "Limit of d2/x for yield of compression steel",
            ctx.en1992(f"{f.CL_3_2_7}, Table 3.1"),
            "(d2/x)lim = 1 - fyd / (Es εcu3)",
            "(d2/x)lim = 1 - {fyd} / ({Es} × {ecu})",
            strain,
            ratio_limit,
            "-",
        ),
        ctx.step(
            "d2_x",
            "Compression steel depth ratio",
            ctx.en1992(f.CL_6_1),
            "d2/x",
            "d2/x = {d2} / {x}",
            {"d2": d2, "x": x},
            ratio,
            "-",
        ),
        ctx.step(
            "fsc",
            "Compression steel stress",
            ctx.en1992(f"{f.CL_3_2_7}, Table 3.1"),
            "σsc = fyd if d2/x ≤ (d2/x)lim, else Es εcu3 (1 - d2/x)",
            (
                "σsc = {fyd} (d2/x ≤ {lim})"
                if yields
                else "σsc = {Es} × {ecu} × (1 - {r}) (d2/x > {lim})"
            ),
            {**strain, "lim": ratio_limit, "r": ratio},
            f_sc,
            "MPa",
        ),
        ctx.step(
            "As2",
            "Compression reinforcement required",
            ctx.en1992(f.CL_6_1),
            "As2 = (K - K') fck b d² / (σsc (d - d2))",
            "As2 = ({K} - {Kp}) × {fck} × {b} × {d}² / ({fsc} × ({d} - {d2}))",
            {"K": k, "Kp": kp, "fck": ctx.fck_MPa, "b": b_mm, "d": d, "fsc": f_sc, "d2": d2},
            a_s2,
            "mm²",
        ),
        ctx.step(
            "As",
            "Tension reinforcement required",
            ctx.en1992(f.CL_6_1),
            "As = K' fck b d² / (fyd z) + As2 σsc / fyd",
            "As = {Kp} × {fck} × {b} × {d}² / ({fyd} × {z}) + {As2} × {fsc} / {fyd}",
            {
                "Kp": kp,
                "fck": ctx.fck_MPa,
                "b": b_mm,
                "d": d,
                "fyd": ctx.fyd_MPa,
                "z": z,
                "As2": a_s2,
                "fsc": f_sc,
            },
            a_s,
            "mm²",
        ),
    ]
    return EC2FlexureResult(tuple(steps), a_s, a_s2, z, x)
