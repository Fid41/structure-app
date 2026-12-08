"""BS 8110-1 beam deflection by span/effective depth ratio (spec 04 step 3a, unit 2.5a).

Checks one span. Every quantity is a CalcStep in group "deflection".

- Basic span/d from Table 3.9: rectangular 20 / 26 / 7; flanged with bw/b ≤ 0.3
  16 / 20.8, linear in bw/b up to the rectangular value at bw/b = 1. A flanged cantilever
  has its flange (the slab on top) in tension: rectangular ratio 7 (founder).
- Spans over 10 m (cl. 3.4.6.4): basic × 10/L. Not for cantilevers: a cantilever over
  10 m fails with "calculate deflection" and the check stops there.
- Table 3.10: fs = c fy As,req / (As,prov βb), c = 5/8 (Amd 3) or 2/3 (original), βb = 1;
  MFt = 0.55 + (477 - fs) / [120 (0.9 + M/bd²)] ≤ 2.0.
- Table 3.11: MFc = 1 + ρ'/(3 + ρ') ≤ 1.5, ρ' = 100As',prov/(b d).
- Allowable span/d = basic × factor × MFt × MFc ≥ actual L/d.

`moment_Nmm` is the ultimate design moment at mid-span (at the support for a
cantilever). b in M/bd² and ρ' is the compression-face width: bf for a flanged span in
sagging, bw for a cantilever (flange in tension). As,prov is an input here; unit 2.5b
wires bar selection into it.
"""

import math
import re
from dataclasses import dataclass
from typing import Literal

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.display import (
    MODIFICATION_FACTOR_DECIMALS,
    SPAN_DEPTH_DECIMALS,
)
from engine.calc_trace.types import Comparator, ResultStatus, status_from_steps
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.beam import BeamMaterials, BeamSection
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.edition import BS8110Edition
from engine.design.errors import DesignInputError
from engine.units import mm_to_m

GROUP = "deflection"
SupportCondition = Literal["simply_supported", "continuous", "cantilever"]
_SUPPORT_LABEL = {
    "simply_supported": "simply supported",
    "continuous": "continuous",
    "cantilever": "cantilever",
}
_LOCATION = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class DeflectionResult:
    """Ratios of the check. `allowable_ratio`, `mf_tension` and `mf_compression` are None
    when a cantilever over 10 m stops the span/depth method."""

    steps: tuple[CalcStep, ...]
    basic_ratio: float
    actual_ratio: float
    allowable_ratio: float | None
    mf_tension: float | None
    mf_compression: float | None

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


def check_deflection(
    *,
    element_id: str,
    location: str,
    support: SupportCondition,
    span_mm: float,
    section: BeamSection,
    materials: BeamMaterials,
    moment_Nmm: float,
    as_req_mm2: float,
    as_prov_mm2: float,
    as2_prov_mm2: float,
    code: BS8110,
    element_kind: str = "beam",
) -> DeflectionResult:
    """Span/effective depth check of one span. Step ids are
    `beam.{element_id}.deflection.{location}.…`."""
    _validate(element_id, location, support, span_mm, moment_Nmm, as_req_mm2, as_prov_mm2)
    if not math.isfinite(as2_prov_mm2) or as2_prov_mm2 < 0:
        raise DesignInputError(f"as2_prov_mm2 must be finite and ≥ 0, got {as2_prov_mm2!r}")
    ctx = _Ctx(prefix=f"{element_kind}.{element_id}.{GROUP}.{location}", code=code)
    d = section.d_mm
    actual = span_mm / d
    steps: list[CalcStep] = []
    basic = _basic_ratio(ctx, steps, support, section)
    span_factor = _span_factor(ctx, steps, support, span_mm)
    if span_factor is None:
        return DeflectionResult(tuple(steps), basic, actual, None, None, None)

    b = _compression_width_mm(support, section)
    mft = _tension_factor(ctx, steps, b, d, materials.fy_MPa, moment_Nmm, as_req_mm2, as_prov_mm2)
    mfc = _compression_factor(ctx, steps, b, d, as2_prov_mm2)
    allowable = basic * span_factor * mft * mfc
    steps += [
        ctx.step(
            "allowable",
            "Allowable span/effective depth",
            f.DEFLECTION_CLAUSE,
            "basic × span factor × MFt × MFc",
            "{basic} × {sf} × {mft} × {mfc}",
            {"basic": basic, "sf": span_factor, "mft": mft, "mfc": mfc},
            allowable,
            "-",
            decimals=SPAN_DEPTH_DECIMALS,
        ),
        ctx.step(
            "actual",
            "Actual span/effective depth",
            f.DEFLECTION_CLAUSE,
            "L / d ≤ allowable",
            "{L} / {d}",
            {"L": span_mm, "d": d},
            actual,
            "-",
            limit=allowable,
            decimals=SPAN_DEPTH_DECIMALS,
            comparator="<=",
        ),
    ]
    return DeflectionResult(tuple(steps), basic, actual, allowable, mft, mfc)


# BS 8110-1 Table 3.10 (founder's quotation, 2026-12-08).
AS_REQ_DEFINITION = (
    "As,req is the tension reinforcement required at mid-span to resist the moment due to design"
    " ultimate loads"
)


def _validate(
    element_id: str,
    location: str,
    support: str,
    span_mm: float,
    moment_Nmm: float,
    as_req_mm2: float,
    as_prov_mm2: float,
) -> None:
    if not element_id.strip():
        raise DesignInputError("element_id must not be empty")
    if not _LOCATION.match(location):
        raise DesignInputError(f"location must be letters, digits, '_' or '-', got {location!r}")
    if support not in _SUPPORT_LABEL:
        raise DesignInputError(f"unknown support condition {support!r}")
    if not math.isfinite(moment_Nmm) or moment_Nmm < 0:
        raise DesignInputError(f"moment_Nmm must be a finite magnitude ≥ 0, got {moment_Nmm!r}")
    for name, value in (
        ("span_mm", span_mm),
        ("as_req_mm2", as_req_mm2),
        ("as_prov_mm2", as_prov_mm2),
    ):
        if not math.isfinite(value) or value <= 0:
            raise DesignInputError(f"{name} must be a positive finite number, got {value!r}")


def _compression_width_mm(support: SupportCondition, section: BeamSection) -> float:
    if section.flange is None or support == "cantilever":
        return section.b_mm
    return section.flange.bf_mm


def _basic_ratio(
    ctx: _Ctx, steps: list[CalcStep], support: SupportCondition, section: BeamSection
) -> float:
    label = _SUPPORT_LABEL[support]
    rect = f.BASIC_RATIO_RECTANGULAR[support]
    if section.flange is None or support == "cantilever":
        tension = ", flange in tension" if section.flange is not None else ""
        steps.append(
            ctx.step(
                "basic",
                "Basic span/effective depth ratio",
                f.DEFLECTION_BASIC_TABLE,
                f"rectangular, {label}{tension}",
                "basic = {r}",
                {"r": rect},
                rect,
                "-",
                decimals=SPAN_DEPTH_DECIMALS,
            )
        )
        return rect
    flanged = f.BASIC_RATIO_FLANGED[support]
    limit = f.FLANGED_WEB_RATIO_LIMIT
    ratio = section.b_mm / section.flange.bf_mm
    if ratio <= limit:
        basic = flanged
        formula, template = f"flanged, {label}, bw/b ≤ 0.3", "bw/b = {k} ≤ 0.3: basic = {fl}"
    else:
        basic = flanged + (rect - flanged) * (ratio - limit) / (1 - limit)
        formula = f"flanged, {label}: linear in bw/b from 0.3 to 1"
        template = "{fl} + ({re} - {fl}) × ({k} - 0.3) / 0.7"
    steps.append(
        ctx.step(
            "basic",
            "Basic span/effective depth ratio",
            f.DEFLECTION_BASIC_TABLE,
            formula,
            template,
            {"k": ratio, "fl": flanged, "re": rect},
            basic,
            "-",
            decimals=SPAN_DEPTH_DECIMALS,
        )
    )
    return basic


def _span_factor(
    ctx: _Ctx, steps: list[CalcStep], support: SupportCondition, span_mm: float
) -> float | None:
    """10/L for spans over 10 m; None when a cantilever over 10 m stops the method."""
    span_m = mm_to_m(span_mm)
    limit_m = f.LONG_SPAN_LIMIT_M
    if support == "cantilever":
        template = "L = {L} m, limit 10 m"
        if span_m > limit_m:
            template += f": Calculate deflection ({f.CALCULATED_DEFLECTION_REF})"
        steps.append(
            ctx.step(
                "span_limit",
                "Cantilever span for the span/depth method",
                f.DEFLECTION_LONG_SPAN_CLAUSE,
                "L ≤ 10 m, otherwise calculate deflection",
                template,
                {"L": span_m},
                span_m,
                "m",
                limit=limit_m,
                comparator="<=",
            )
        )
        return 1.0 if span_m <= limit_m else None
    if span_m <= limit_m:
        factor, template = 1.0, "L = {L} m ≤ 10 m: no adjustment"
    else:
        factor, template = limit_m / span_m, "10 / {L}"
    steps.append(
        ctx.step(
            "span_factor",
            "Long-span factor",
            f.DEFLECTION_LONG_SPAN_CLAUSE,
            "10 / L where L > 10 m, otherwise 1",
            template,
            {"L": span_m},
            factor,
            "-",
        )
    )
    return factor


def _tension_factor(
    ctx: _Ctx,
    steps: list[CalcStep],
    b_mm: float,
    d_mm: float,
    fy_MPa: float,
    moment_Nmm: float,
    as_req_mm2: float,
    as_prov_mm2: float,
) -> float:
    edition = BS8110Edition(ctx.code.edition)
    coeff = f.SERVICE_STRESS_COEFF[edition]
    coeff_label = f.SERVICE_STRESS_COEFF_LABEL[edition]
    beta_b = f.BETA_B_NO_REDISTRIBUTION
    fs = coeff * fy_MPa * as_req_mm2 / (as_prov_mm2 * beta_b)
    m_bd2 = moment_Nmm / (b_mm * d_mm**2)
    mft_raw = f.MFT_CONSTANT + (f.MFT_STRESS_MPa - fs) / (
        f.MFT_DIVISOR * (f.MFT_MOMENT_OFFSET_MPa + m_bd2)
    )
    mft = min(mft_raw, f.MFT_MAX)
    steps += [
        ctx.step(
            "m_bd2",
            "Moment ratio",
            f.DEFLECTION_TENSION_TABLE,
            "M / (b d²)",
            "{M} / ({b} × {d}²)",
            {"M": moment_Nmm, "b": b_mm, "d": d_mm},
            m_bd2,
            "MPa",
        ),
        ctx.step(
            "fs",
            "Service stress in tension steel",
            f.DEFLECTION_TENSION_TABLE,
            f"fs = {coeff_label} fy As,req / (As,prov βb), βb = 1 (no redistribution); "
            + AS_REQ_DEFINITION,
            f"fs = {coeff_label} × {{fy}} × {{asr}} / ({{asp}} × {{bb}})",
            {"fy": fy_MPa, "asr": as_req_mm2, "asp": as_prov_mm2, "bb": beta_b},
            fs,
            "MPa",
        ),
        ctx.step(
            "mft",
            "Modification factor for tension steel",
            f.DEFLECTION_TENSION_TABLE,
            "MFt = 0.55 + (477 - fs) / [120 (0.9 + M/bd²)] ≤ 2.0",
            "min(0.55 + (477 - {fs}) / (120 × (0.9 + {m})), 2)",
            {"fs": fs, "m": m_bd2},
            mft,
            "-",
            decimals=MODIFICATION_FACTOR_DECIMALS,
        ),
    ]
    return mft


def _compression_factor(
    ctx: _Ctx, steps: list[CalcStep], b_mm: float, d_mm: float, as2_prov_mm2: float
) -> float:
    rho2 = 100 * as2_prov_mm2 / (b_mm * d_mm)
    mfc = min(1 + rho2 / (f.MFC_DIVISOR_OFFSET + rho2), f.MFC_MAX)
    steps += [
        ctx.step(
            "rho2",
            "Compression steel ratio",
            f.DEFLECTION_COMPRESSION_TABLE,
            "ρ' = 100 As',prov / (b d)",
            "100 × {As2} / ({b} × {d})",
            {"As2": as2_prov_mm2, "b": b_mm, "d": d_mm},
            rho2,
            "%",
        ),
        ctx.step(
            "mfc",
            "Modification factor for compression steel",
            f.DEFLECTION_COMPRESSION_TABLE,
            "MFc = 1 + ρ'/(3 + ρ') ≤ 1.5",
            "min(1 + {r} / (3 + {r}), 1.5)",
            {"r": rho2},
            mfc,
            "-",
            decimals=MODIFICATION_FACTOR_DECIMALS,
        ),
    ]
    return mfc
