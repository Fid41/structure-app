"""BS 8110-1 beam flexure design (spec 04 step 1, unit 2.3).

Designs one section for one design moment: rectangular or flanged (T/L), singly or
doubly reinforced. Every quantity is a CalcStep in group "flexure".

- Rectangular (cl. 3.4.4.4): K = M/(b d² fcu); K ≤ K' → z = d[0.5 + √(0.25 - K/0.9)]
  ≤ 0.95d, As = M/((fy/γms) z). K > K' → compression steel As' and As with z at K'.
- Flanged, sagging (cl. 3.4.4.5): M ≤ Mf = 0.45 fcu bf hf (d - hf/2) puts the stress
  block in the flange → rectangular with b = bf. Otherwise equation 1, valid while
  hf < 0.45d and M ≤ βf fcu bf d² (equation 2). Hogging puts the flange in tension →
  rectangular with b = bw.

Persistent design situation only: the 0.45 fcu stress block contains γm = 1.5.
Steel design strength is fy / code.gamma_m(STEEL); its value depends on the edition.
Inputs are in N, mm and MPa; the design moment step is shown in kN·m.
"""

import math
import re
from dataclasses import dataclass
from typing import Literal

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.display import LEVER_ARM_DECIMALS
from engine.calc_trace.types import Comparator, ResultStatus, status_from_steps
from engine.codes.base import GammaMPurpose
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.code import BS8110
from engine.design.errors import DesignInputError
from engine.units import nmm_to_knm

GROUP = "flexure"
Face = Literal["sagging", "hogging"]
_LOCATION = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class Flange:
    """Flange of a T or L beam. `bf_mm` is the effective width (cl. 3.4.1.5), as given.
    `kind` matters only for minimum steel with the flange in tension (Table 3.25)."""

    bf_mm: float
    hf_mm: float
    kind: Literal["T", "L"] = "T"


@dataclass(frozen=True)
class BeamSection:
    """`b_mm` is the width (the web width bw for a flanged beam). `d2_mm` is d', the
    depth from the compression face to the compression steel."""

    b_mm: float
    h_mm: float
    d_mm: float
    d2_mm: float
    flange: Flange | None = None

    def __post_init__(self) -> None:
        for name in ("b_mm", "h_mm", "d_mm", "d2_mm"):
            _require_positive(name, getattr(self, name))
        if self.d_mm >= self.h_mm:
            raise DesignInputError(f"d_mm ({self.d_mm}) must be less than h_mm ({self.h_mm})")
        if self.d2_mm >= self.d_mm:
            raise DesignInputError(f"d2_mm ({self.d2_mm}) must be less than d_mm ({self.d_mm})")
        if self.flange is not None:
            _require_positive("bf_mm", self.flange.bf_mm)
            _require_positive("hf_mm", self.flange.hf_mm)
            if self.flange.bf_mm < self.b_mm:
                raise DesignInputError("flange width bf_mm must not be less than web width b_mm")
            if self.flange.hf_mm >= self.h_mm:
                raise DesignInputError("flange depth hf_mm must be less than h_mm")
            if self.flange.kind not in ("T", "L"):
                raise DesignInputError(f"flange kind must be 'T' or 'L', got {self.flange.kind!r}")


@dataclass(frozen=True)
class BeamMaterials:
    fcu_MPa: float
    fy_MPa: float

    def __post_init__(self) -> None:
        _require_positive("fcu_MPa", self.fcu_MPa)
        _require_positive("fy_MPa", self.fy_MPa)


@dataclass(frozen=True)
class FlexureResult:
    """Required tension steel `as_req_mm2` and compression steel `as2_req_mm2`.

    `as_req_mm2` is None when a check fails and no valid area exists. `z_mm` and `x_mm`
    are None on the flanged equation 1 path, which does not use them.
    """

    steps: tuple[CalcStep, ...]
    as_req_mm2: float | None
    as2_req_mm2: float
    z_mm: float | None
    x_mm: float | None

    @property
    def status(self) -> ResultStatus:
        return status_from_steps(self.steps)


def _require_positive(name: str, value: float) -> None:
    if not math.isfinite(value) or value <= 0:
        raise DesignInputError(f"{name} must be a positive finite number, got {value!r}")


@dataclass(frozen=True)
class _Ctx:
    """What every step of one design needs."""

    prefix: str
    code: BS8110
    section: BeamSection
    fcu_MPa: float
    fy_MPa: float
    fyd_MPa: float
    moment_Nmm: float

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
        decimals: int | None = None,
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
            decimals=decimals,
        )


def design_flexure(
    *,
    element_id: str,
    location: str,
    face: Face,
    section: BeamSection,
    materials: BeamMaterials,
    moment_Nmm: float,
    code: BS8110,
    governing_case: str = "",
) -> FlexureResult:
    """Flexural design of one beam section for a design moment magnitude `moment_Nmm` ≥ 0.

    `face` says which face is in tension. `location` labels the step ids
    (`beam.{element_id}.flexure.{location}.…`), e.g. "span1" or "supportB".
    `governing_case` (e.g. "alternate spans 1, 3 loaded") is printed with the design moment.
    """
    if not element_id.strip():
        raise DesignInputError("element_id must not be empty")
    if not _LOCATION.match(location):
        raise DesignInputError(f"location must be letters, digits, '_' or '-', got {location!r}")
    if face not in ("sagging", "hogging"):
        raise DesignInputError(f"face must be 'sagging' or 'hogging', got {face!r}")
    if not math.isfinite(moment_Nmm) or moment_Nmm < 0:
        raise DesignInputError(f"moment_Nmm must be a finite magnitude ≥ 0, got {moment_Nmm!r}")

    gamma_ms = code.gamma_m(GammaMPurpose.STEEL)
    ctx = _Ctx(
        prefix=f"beam.{element_id}.{GROUP}.{location}",
        code=code,
        section=section,
        fcu_MPa=materials.fcu_MPa,
        fy_MPa=materials.fy_MPa,
        fyd_MPa=materials.fy_MPa / gamma_ms,
        moment_Nmm=moment_Nmm,
    )
    m_kNm = nmm_to_knm(moment_Nmm)
    steps = [
        ctx.step(
            "M",
            f"Design moment ({face})",
            f.FLEXURE_RECT_CLAUSE,
            f"M, governing: {governing_case}" if governing_case else "M",
            "",
            {},
            m_kNm,
            "kN·m",
        ),
        ctx.step(
            "fyd",
            "Design strength of reinforcement",
            f.MATERIAL_CLAUSE,
            "fy / γms",
            "fy / γms = {fy} / {gm}",
            {"fy": materials.fy_MPa, "gm": gamma_ms},
            ctx.fyd_MPa,
            "MPa",
        ),
    ]
    flange = section.flange
    if flange is None:
        return _rectangular(ctx, steps, section.b_mm, "b")
    if face == "hogging":
        steps.append(_width_step(ctx, "flange in tension: rectangular, b = bw", section.b_mm))
        return _rectangular(ctx, steps, section.b_mm, "bw")
    return _flanged_sagging(ctx, steps, flange)


def _width_step(ctx: _Ctx, text: str, width_mm: float) -> CalcStep:
    return ctx.step(
        "b",
        "Width used for flexure",
        f.FLEXURE_FLANGED_CLAUSE,
        text,
        "b = {b}",
        {"b": width_mm},
        width_mm,
        "mm",
    )


def _lever_arm_mm(d_mm: float, k_ratio: float) -> float:
    """z = d[0.5 + √(0.25 - K/0.9)] (cl. 3.4.4.4), before the 0.95d cap."""
    return d_mm * (0.5 + math.sqrt(0.25 - k_ratio / f.LEVER_ARM_K_DIVISOR))


def _rectangular(ctx: _Ctx, steps: list[CalcStep], b_mm: float, symbol: str) -> FlexureResult:
    d = ctx.section.d_mm
    m = ctx.moment_Nmm
    k = m / (b_mm * d**2 * ctx.fcu_MPa)
    steps.append(
        ctx.step(
            "K",
            "Section capacity factor K",
            f.FLEXURE_RECT_CLAUSE,
            f"K = M / ({symbol} d² fcu)",
            "K = {M} / ({b} × {d}² × {fcu})",
            {"M": m, "b": b_mm, "d": d, "fcu": ctx.fcu_MPa},
            k,
            "-",
        )
    )
    doubly = k > f.K_PRIME
    steps.append(
        ctx.step(
            "compression_steel",
            "Compression reinforcement",
            f.FLEXURE_RECT_CLAUSE,
            (
                "K > K' → compression steel required (no redistribution)"
                if doubly
                else "K ≤ K': singly reinforced"
            ),
            ("K = {K} > K' = {Kp}" if doubly else "K = {K} ≤ K' = {Kp}"),
            {"K": k, "Kp": f.K_PRIME},
            "required" if doubly else "singly reinforced",
            "",
        )
    )
    if doubly:
        return _doubly(ctx, steps, b_mm, k)

    z_raw = _lever_arm_mm(d, k)
    z_max = f.LEVER_ARM_MAX_RATIO * d
    z = min(z_raw, z_max)
    x = (d - z) / f.NEUTRAL_AXIS_LEVER_RATIO
    a_s = m / (ctx.fyd_MPa * z)
    steps += [
        ctx.step(
            "z_calc",
            "Lever arm from K",
            f.FLEXURE_RECT_CLAUSE,
            "z = d[0.5 + √(0.25 - K/0.9)]",
            "z = {d} × [0.5 + √(0.25 - {K} / 0.9)]",
            {"d": d, "K": k},
            z_raw,
            "mm",
            decimals=LEVER_ARM_DECIMALS,
        ),
        ctx.step(
            "z",
            "Lever arm",
            f.FLEXURE_RECT_CLAUSE,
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
            f.FLEXURE_RECT_CLAUSE,
            "As = M / ((fy/γms) z)",
            "As = {M} / ({fyd} × {z})",
            {"M": m, "fyd": ctx.fyd_MPa, "z": z},
            a_s,
            "mm²",
        ),
    ]
    return FlexureResult(tuple(steps), a_s, 0.0, z, x)


def _neutral_axis_step(ctx: _Ctx, z_mm: float, x_mm: float) -> CalcStep:
    return ctx.step(
        "x",
        "Neutral axis depth",
        f.FLEXURE_RECT_CLAUSE,
        "x = (d - z) / 0.45",
        "x = ({d} - {z}) / 0.45",
        {"d": ctx.section.d_mm, "z": z_mm},
        x_mm,
        "mm",
        decimals=LEVER_ARM_DECIMALS,
    )


def _doubly(ctx: _Ctx, steps: list[CalcStep], b_mm: float, k: float) -> FlexureResult:
    d = ctx.section.d_mm
    d2 = ctx.section.d2_mm
    z = _lever_arm_mm(d, f.K_PRIME)
    x = (d - z) / f.NEUTRAL_AXIS_LEVER_RATIO
    ratio = d2 / x
    # Strain compatibility: compression steel yields while εcu (1 - d'/x) ≥ (fy/γms) / Es.
    ratio_limit = 1.0 - ctx.fyd_MPa / (f.ES_MPa * f.CONCRETE_ULTIMATE_STRAIN)
    yields = ratio <= ratio_limit
    f_sc = ctx.fyd_MPa if yields else f.ES_MPa * f.CONCRETE_ULTIMATE_STRAIN * (1.0 - ratio)
    if f_sc <= 0:
        raise DesignInputError(
            f"compression steel at d' = {d2} mm is not in the compression zone (x = {x:.1f} mm)"
        )
    base = ctx.fcu_MPa * b_mm * d**2
    a_s2 = (k - f.K_PRIME) * base / (f_sc * (d - d2))
    a_s = f.K_PRIME * base / (ctx.fyd_MPa * z) + a_s2 * f_sc / ctx.fyd_MPa
    steps += [
        ctx.step(
            "z",
            "Lever arm at K'",
            f.FLEXURE_RECT_CLAUSE,
            "z = d[0.5 + √(0.25 - K'/0.9)]",
            "z = {d} × [0.5 + √(0.25 - {Kp} / 0.9)]",
            {"d": d, "Kp": f.K_PRIME},
            z,
            "mm",
            decimals=LEVER_ARM_DECIMALS,
        ),
        _neutral_axis_step(ctx, z, x),
        ctx.step(
            "d2_x_limit",
            "Limit of d'/x for yield of compression steel",
            f.FLEXURE_RECT_CLAUSE,
            "(d'/x)lim = 1 - (fy/γms) / (Es εcu)",
            "(d'/x)lim = 1 - {fyd} / ({Es} × {ecu})",
            {"fyd": ctx.fyd_MPa, "Es": f.ES_MPa, "ecu": f.CONCRETE_ULTIMATE_STRAIN},
            ratio_limit,
            "-",
        ),
        ctx.step(
            "d2_x",
            "Compression steel depth ratio",
            f.FLEXURE_RECT_CLAUSE,
            "d'/x",
            "d'/x = {d2} / {x}",
            {"d2": d2, "x": x},
            ratio,
            "-",
        ),
        ctx.step(
            "fsc",
            "Compression steel stress",
            f.FLEXURE_RECT_CLAUSE,
            "fsc = fy/γms if d'/x ≤ (d'/x)lim, else Es εcu (1 - d'/x)",
            (
                "fsc = {fyd} (d'/x ≤ {lim})"
                if yields
                else "fsc = {Es} × {ecu} × (1 - {r}) (d'/x > {lim})"
            ),
            {
                "fyd": ctx.fyd_MPa,
                "lim": ratio_limit,
                "Es": f.ES_MPa,
                "ecu": f.CONCRETE_ULTIMATE_STRAIN,
                "r": ratio,
            },
            f_sc,
            "MPa",
        ),
        ctx.step(
            "As2",
            "Compression reinforcement required",
            f.FLEXURE_RECT_CLAUSE,
            "As' = (K - K') fcu b d² / (fsc (d - d'))",
            "As' = ({K} - {Kp}) × {fcu} × {b} × {d}² / ({fsc} × ({d} - {d2}))",
            {"K": k, "Kp": f.K_PRIME, "fcu": ctx.fcu_MPa, "b": b_mm, "d": d, "fsc": f_sc, "d2": d2},
            a_s2,
            "mm²",
        ),
        ctx.step(
            "As",
            "Tension reinforcement required",
            f.FLEXURE_RECT_CLAUSE,
            "As = K' fcu b d² / ((fy/γms) z) + As' fsc / (fy/γms)",
            "As = {Kp} × {fcu} × {b} × {d}² / ({fyd} × {z}) + {As2} × {fsc} / {fyd}",
            {
                "Kp": f.K_PRIME,
                "fcu": ctx.fcu_MPa,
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
    return FlexureResult(tuple(steps), a_s, a_s2, z, x)


def _flanged_sagging(ctx: _Ctx, steps: list[CalcStep], flange: Flange) -> FlexureResult:
    d = ctx.section.d_mm
    bw = ctx.section.b_mm
    bf, hf = flange.bf_mm, flange.hf_mm
    m = ctx.moment_Nmm
    # Moment when the stress block (depth 0.9x) just fills the flange.
    m_f = f.STRESS_BLOCK_STRESS_RATIO * ctx.fcu_MPa * bf * hf * (d - hf / 2)
    in_flange = m <= m_f
    steps += [
        ctx.step(
            "Mf",
            "Moment capacity of the flange",
            f.FLEXURE_FLANGED_CLAUSE,
            "Mf = 0.45 fcu bf hf (d - hf/2)",
            "Mf = 0.45 × {fcu} × {bf} × {hf} × ({d} - {hf} / 2)",
            {"fcu": ctx.fcu_MPa, "bf": bf, "hf": hf, "d": d},
            nmm_to_knm(m_f),
            "kN·m",
        ),
        ctx.step(
            "neutral_axis",
            "Position of the neutral axis",
            f.FLEXURE_FLANGED_CLAUSE,
            "M ≤ Mf → stress block within the flange",
            "M = {M} ≤ Mf = {Mf}" if in_flange else "M = {M} > Mf = {Mf}",
            {"M": nmm_to_knm(m), "Mf": nmm_to_knm(m_f)},
            "within flange" if in_flange else "below flange",
            "",
        ),
    ]
    if in_flange:
        steps.append(_width_step(ctx, "stress block in flange: rectangular, b = bf", bf))
        return _rectangular(ctx, steps, bf, "bf")

    hf_max = f.FLANGE_DEPTH_MAX_RATIO * d
    beta_f = (
        f.FLANGED_EQ2_FLANGE_COEFF * (hf / d) * (1 - bw / bf) * (1 - hf / (2 * d))
        + f.FLANGED_EQ2_WEB_COEFF * bw / bf
    )
    m_u = beta_f * ctx.fcu_MPa * bf * d**2
    hf_step = ctx.step(
        "hf_limit",
        "Flange depth limit for equation 1",
        f.FLEXURE_FLANGED_CLAUSE,
        "hf < 0.45d",
        "hf = {hf}, 0.45d = 0.45 × {d}",
        {"hf": hf, "d": d},
        hf,
        "mm",
        limit=hf_max,
        comparator="<",
    )
    beta_step = ctx.step(
        "beta_f",
        "Flanged section factor βf",
        f.FLEXURE_FLANGED_CLAUSE,
        "βf = 0.45 (hf/d)(1 - bw/bf)(1 - hf/2d) + 0.15 bw/bf",
        "βf = 0.45 × ({hf}/{d}) × (1 - {bw}/{bf}) × (1 - {hf}/(2 × {d})) + 0.15 × {bw}/{bf}",
        {"hf": hf, "d": d, "bw": bw, "bf": bf},
        beta_f,
        "-",
    )
    mu_step = ctx.step(
        "Mu",
        "Moment limit without compression steel",
        f.FLEXURE_FLANGED_CLAUSE,
        "M ≤ βf fcu bf d²",
        "M = {M}, βf fcu bf d² = {beta} × {fcu} × {bf} × {d}²",
        {"M": nmm_to_knm(m), "beta": beta_f, "fcu": ctx.fcu_MPa, "bf": bf, "d": d},
        nmm_to_knm(m),
        "kN·m",
        limit=nmm_to_knm(m_u),
        comparator="<=",
    )
    steps += [hf_step, beta_step, mu_step]
    if status_from_steps((hf_step, mu_step)) == "fail":
        return FlexureResult(tuple(steps), None, 0.0, None, None)

    a_s = (
        m + f.FLANGED_EQ1_WEB_COEFF * ctx.fcu_MPa * bw * d * (f.FLANGED_EQ1_DEPTH_RATIO * d - hf)
    ) / (ctx.fyd_MPa * (d - hf / 2))
    steps.append(
        ctx.step(
            "As",
            "Tension reinforcement required",
            f.FLEXURE_FLANGED_CLAUSE,
            "As = [M + 0.1 fcu bw d (0.45d - hf)] / ((fy/γms)(d - 0.5hf))",
            "As = [{M} + 0.1 × {fcu} × {bw} × {d} × (0.45 × {d} - {hf})]"
            " / ({fyd} × ({d} - 0.5 × {hf}))",
            {"M": m, "fcu": ctx.fcu_MPa, "bw": bw, "d": d, "hf": hf, "fyd": ctx.fyd_MPa},
            a_s,
            "mm²",
        )
    )
    return FlexureResult(tuple(steps), a_s, 0.0, None, None)
