"""EN 1992-1-1 beam deflection by span/effective depth (spec 07 step 3a, unit 2.9).

Checks one span. Every quantity is a CalcStep in group "deflection" (cl. 7.4.2(2)).

- K from Table 7.4N: simply supported 1.0, end span 1.3, interior span 1.5, cantilever 0.4.
- ρ0 = √fck × 10⁻³. ρ = As,req / Ac,ref and ρ' = As2,req / Ac,ref, with Ac,ref = b d
  (rectangular, or bw d for a flanged cantilever) or bf hf + bw (d - hf) for a flanged span
  (concrete above the tension steel, PD 6687 / Concrete Centre, founder; VERIFY).
- Basic l/d: Expr. (7.16a) for ρ ≤ ρ0, Expr. (7.16b) for ρ > ρ0 (K included); where
  ρ' ≥ ρ, ρ' is taken as 0 in Expr. (7.16b) (conservative, founder to confirm).
- 310/σs = 500 / (fyk As,req/As,prov) (Expr. 7.17) ≤ 1.5 (UK NA).
- Flanged spans: × (1 - 0.1(bf/bw - 1)) ≥ 0.8 (Concrete Centre); none for a cantilever
  (its flange is in tension, founder).
- Span over 7 m with partitions liable to damage: × 7/L.
- Allowable = basic × 310/σs × flange factor × span factor ≤ 40K (UK NA), ≥ actual L/d.
- A cantilever over 7 m gets an info step: calculate deflection (cl. 7.4.3).

Inputs in N, mm and MPa; span factors with L in m.
"""

import math
import re
from dataclasses import dataclass
from typing import Literal

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.display import (
    MODIFICATION_FACTOR_DECIMALS,
    REINFORCEMENT_RATIO_DECIMALS,
    SPAN_DEPTH_DECIMALS,
)
from engine.calc_trace.types import Comparator, ResultStatus, status_from_steps
from engine.codes.ec2 import factors as f
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.design.beam_geometry import BeamSection
from engine.design.errors import DesignInputError
from engine.units import mm_to_m

GROUP = "deflection"
EC2Support = Literal["simply_supported", "end_span", "interior_span", "cantilever"]
_SUPPORT_LABEL: dict[str, str] = {
    "simply_supported": "simply supported",
    "end_span": "end span of a continuous beam",
    "interior_span": "interior span of a continuous beam",
    "cantilever": "cantilever",
}
_K_DECIMALS = 1
_LOCATION = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class EC2DeflectionResult:
    steps: tuple[CalcStep, ...]
    basic_ratio: float
    actual_ratio: float
    allowable_ratio: float
    steel_factor: float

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


def check_deflection(
    *,
    element_id: str,
    location: str,
    support: EC2Support,
    span_mm: float,
    section: BeamSection,
    materials: EC2BeamMaterials,
    as_req_mm2: float,
    as_prov_mm2: float,
    as2_req_mm2: float = 0.0,
    supports_brittle_partitions: bool = True,
    code: EC2,
    element_kind: str = "beam",
) -> EC2DeflectionResult:
    """Span/effective depth check of one span. Step ids are
    `beam.{element_id}.deflection.{location}.…`."""
    _validate(element_id, location, support, span_mm, as_req_mm2, as_prov_mm2, as2_req_mm2)
    ctx = _Ctx(prefix=f"{element_kind}.{element_id}.{GROUP}.{location}", code=code)
    d, fck = section.d_mm, materials.fck_MPa
    steps: list[CalcStep] = []
    k = f.DEFLECTION_K[support]
    steps.append(
        ctx.step(
            "K",
            "Structural system factor",
            ctx.en1992(f.CL_7_4_2_K),
            "K (Table 7.4N)",
            f"K = {{K}} ({_SUPPORT_LABEL[support]})",
            {"K": k},
            k,
            "-",
            decimals=_K_DECIMALS,
        )
    )
    rho0 = math.sqrt(fck) * f.RHO0_COEFF
    rho, rho2 = _ratios(ctx, steps, support, section, rho0, fck, as_req_mm2, as2_req_mm2)
    basic = _basic_ratio(ctx, steps, k, fck, rho0, rho, rho2)
    steel = _steel_factor(ctx, steps, materials.fyk_MPa, as_req_mm2, as_prov_mm2)
    # a cantilever's flange (the slab on top) is in tension: no flange factor (founder)
    flange = 1.0 if support == "cantilever" else _flange_factor(ctx, steps, section)
    span_factor = _span_factor(ctx, steps, span_mm, supports_brittle_partitions)
    if support == "cantilever" and mm_to_m(span_mm) > f.LONG_SPAN_LIMIT_M:
        steps.append(_long_cantilever_note(ctx, span_mm))
    factors = {"basic": basic, "steel": steel, "fl": flange, "sf": span_factor}
    allowable = _allowable(ctx, steps, k, basic * steel * flange * span_factor, factors)
    actual = span_mm / d
    steps += [
        ctx.step(
            "actual",
            "Actual span/effective depth",
            ctx.en1992(f.CL_7_4_2),
            "L / d ≤ allowable",
            "{L} / {d}",
            {"L": span_mm, "d": d},
            actual,
            "-",
            decimals=SPAN_DEPTH_DECIMALS,
            limit=allowable,
            comparator="<=",
        ),
    ]
    return EC2DeflectionResult(tuple(steps), basic, actual, allowable, steel)


def _allowable(
    ctx: _Ctx, steps: list[CalcStep], k: float, product: float, values: dict[str, float]
) -> float:
    """basic × factors, limited to 40K; the limit is shown as a step only where it governs."""
    formula = "basic l/d × 310/σs × flange factor × span factor"
    template = "{basic} × {steel} × {fl} × {sf}"
    cap = f.LD_CAP_K_MULTIPLIER * k
    if product <= cap:
        steps.append(_allowable_step(ctx, "allowable", formula, template, values, product))
        return product
    steps += [
        _allowable_step(ctx, "allowable_uncapped", formula, template, values, product),
        ctx.step(
            "allowable",
            "Allowable span/effective depth (40K limit governs)",
            ctx.en1992(f.LD_CAP_REF),
            "min(basic l/d × factors, 40K)",
            "min({p}, 40 × {K})",
            {"p": product, "K": k},
            cap,
            "-",
            decimals=SPAN_DEPTH_DECIMALS,
        ),
    ]
    return cap


def _allowable_step(
    ctx: _Ctx, key: str, formula: str, template: str, values: dict[str, float], value: float
) -> CalcStep:
    return ctx.step(
        key,
        "Allowable span/effective depth",
        ctx.en1992(f.CL_7_4_2),
        formula,
        template,
        values,
        value,
        "-",
        decimals=SPAN_DEPTH_DECIMALS,
    )


def _long_cantilever_note(ctx: _Ctx, span_mm: float) -> CalcStep:
    return ctx.step(
        "cantilever_long",
        "Long cantilever",
        ctx.en1992(f.CL_7_4_3),
        "cantilever span > 7 m: calculate deflection",
        "L = {L} m: span exceeds 7 m: calculate deflection (cl. 7.4.3)",
        {"L": mm_to_m(span_mm)},
        "calculate deflection",
        "",
    )


# EN 1992-1-1 cl. 7.4.2(2), definition of ρ.
# VERIFY: exact wording against the code text.
RHO_DEFINITION = (
    "ρ is the required tension reinforcement ratio at mid-span to resist the moment due to the"
    " design loads (at support for cantilevers)"
)


def _validate(
    element_id: str,
    location: str,
    support: str,
    span_mm: float,
    as_req_mm2: float,
    as_prov_mm2: float,
    as2_req_mm2: float,
) -> None:
    if not element_id.strip():
        raise DesignInputError("element_id must not be empty")
    if not _LOCATION.match(location):
        raise DesignInputError(f"location must be letters, digits, '_' or '-', got {location!r}")
    if support not in _SUPPORT_LABEL:
        raise DesignInputError(f"unknown support condition {support!r}")
    for name, value in (
        ("span_mm", span_mm),
        ("as_req_mm2", as_req_mm2),
        ("as_prov_mm2", as_prov_mm2),
    ):
        if not math.isfinite(value) or value <= 0:
            raise DesignInputError(f"{name} must be a positive finite number, got {value!r}")
    if not math.isfinite(as2_req_mm2) or as2_req_mm2 < 0:
        raise DesignInputError(f"as2_req_mm2 must be finite and ≥ 0, got {as2_req_mm2!r}")


def _ratios(
    ctx: _Ctx,
    steps: list[CalcStep],
    support: EC2Support,
    section: BeamSection,
    rho0: float,
    fck_MPa: float,
    as_mm2: float,
    as2_mm2: float,
) -> tuple[float, float]:
    """ρ0, ρ and (where compression steel is required) ρ' steps; returns ρ and ρ'."""
    b, d, flange = section.b_mm, section.d_mm, section.flange
    if flange is not None and support != "cantilever":
        area = flange.bf_mm * flange.hf_mm + b * (d - flange.hf_mm)
        clause = f"{ctx.en1992(f.CL_7_4_2_RHO0)}; {f.FLANGED_RHO_REF}"
        basis, template = "Ac,ref = bf hf + bw (d - hf)", "{bf} × {hf} + {b} × ({d} - {hf})"
        basis_values = {"bf": flange.bf_mm, "hf": flange.hf_mm, "b": b, "d": d}
    else:
        area = b * d
        clause = ctx.en1992(f.CL_7_4_2_RHO0)
        width = "bw" if flange is not None else "b"
        basis, template = f"Ac,ref = {width} d", "{b} × {d}"
        basis_values = {"b": b, "d": d}
    rho, rho2 = as_mm2 / area, as2_mm2 / area
    steps += [
        ctx.step(
            "rho0",
            "Reference reinforcement ratio",
            ctx.en1992(f.CL_7_4_2_RHO0),
            "ρ0 = √fck × 10⁻³",
            "ρ0 = √{fck} × 10⁻³",
            {"fck": fck_MPa},
            rho0,
            "-",
            decimals=REINFORCEMENT_RATIO_DECIMALS,
        ),
        ctx.step(
            "ac_ref",
            "Concrete area for the reinforcement ratio",
            clause,
            basis,
            "Ac,ref = " + template,
            basis_values,
            area,
            "mm²",
        ),
        ctx.step(
            "rho",
            "Tension reinforcement ratio required",
            clause,
            "ρ = As,req / Ac,ref; " + RHO_DEFINITION,
            "ρ = {As} / {A}",
            {"As": as_mm2, "A": area},
            rho,
            "-",
            decimals=REINFORCEMENT_RATIO_DECIMALS,
        ),
    ]
    if as2_mm2 > 0:
        steps.append(
            ctx.step(
                "rho2",
                "Compression reinforcement ratio required",
                clause,
                "ρ' = As2,req / Ac,ref",
                "ρ' = {As2} / {A}",
                {"As2": as2_mm2, "A": area},
                rho2,
                "-",
                decimals=REINFORCEMENT_RATIO_DECIMALS,
            )
        )
    return rho, rho2


def _basic_ratio(
    ctx: _Ctx,
    steps: list[CalcStep],
    k: float,
    fck_MPa: float,
    rho0: float,
    rho: float,
    rho2: float,
) -> float:
    root = math.sqrt(fck_MPa)
    values = {"K": k, "fck": fck_MPa, "r0": rho0, "r": rho, "r2": rho2}
    basic: float
    if rho <= rho0:
        basic = k * (
            f.LD_BASE
            + f.LD_COEFF_1 * root * rho0 / rho
            + f.LD_COEFF_A2 * root * (rho0 / rho - 1) ** f.LD_POWER_A
        )
        clause, formula = (
            f.CL_7_4_2_A,
            ("ρ ≤ ρ0: l/d = K [11 + 1.5 √fck ρ0/ρ + 3.2 √fck (ρ0/ρ - 1)^(3/2)]"),
        )
        template = "{K} × [11 + 1.5 × √{fck} × {r0} / {r} + 3.2 × √{fck} × ({r0} / {r} - 1)^1.5]"
    else:
        # ρ' ≥ ρ (compression steel below yield in a shallow section) leaves Expr. (7.16b)
        # undefined: the compression steel benefit is ignored (ρ' = 0), conservative.
        ignored = rho2 >= rho
        if ignored:
            rho2 = 0.0
            values["r2"] = 0.0
        basic = k * (
            f.LD_BASE
            + f.LD_COEFF_1 * root * rho0 / (rho - rho2)
            + f.LD_COEFF_B2 * root * math.sqrt(rho2 / rho0)
        )
        clause, formula = (
            f.CL_7_4_2_B,
            "ρ > ρ0: l/d = K [11 + 1.5 √fck ρ0/(ρ - ρ') + (1/12) √fck √(ρ'/ρ0)]",
        )
        template = (
            "{K} × [11 + 1.5 × √{fck} × {r0} / ({r} - {r2}) + (1/12) × √{fck} × √({r2} / {r0})]"
            if rho2 > 0
            else "{K} × [11 + 1.5 × √{fck} × {r0} / {r}] "
            + ("(ρ' ≥ ρ: taken as 0, conservative)" if ignored else "(ρ' = 0)")
        )
    steps.append(
        ctx.step(
            "basic",
            "Basic span/effective depth",
            ctx.en1992(clause),
            formula,
            template,
            values,
            basic,
            "-",
            decimals=SPAN_DEPTH_DECIMALS,
        )
    )
    return basic


def _steel_factor(
    ctx: _Ctx, steps: list[CalcStep], fyk_MPa: float, as_req_mm2: float, as_prov_mm2: float
) -> float:
    factor = min(
        f.STEEL_STRESS_REF_MPa / (fyk_MPa * as_req_mm2 / as_prov_mm2), f.STEEL_STRESS_FACTOR_MAX
    )
    steps.append(
        ctx.step(
            "steel_factor",
            "Steel stress factor",
            ctx.en1992(f.CL_7_4_2_STEEL),
            "310/σs = 500 / (fyk As,req/As,prov) ≤ 1.5 (UK NA)",
            "min(500 / ({fyk} × {req} / {prov}), 1.5)",
            {"fyk": fyk_MPa, "req": as_req_mm2, "prov": as_prov_mm2},
            factor,
            "-",
            decimals=MODIFICATION_FACTOR_DECIMALS,
        )
    )
    return factor


def _flange_factor(ctx: _Ctx, steps: list[CalcStep], section: BeamSection) -> float:
    if section.flange is None:
        return 1.0  # rectangular section: no flange factor (identity)
    ratio = section.flange.bf_mm / section.b_mm
    factor = max(1 - f.FLANGE_FACTOR_SLOPE * (ratio - 1), f.FLANGE_FACTOR_MIN)
    steps.append(
        ctx.step(
            "flange_factor",
            "Flanged section factor",
            f"{ctx.en1992(f.CL_7_4_2)}; {f.FLANGE_FACTOR_REF}",
            "F = 1 - 0.1 (bf/bw - 1) ≥ 0.8",
            "max(1 - 0.1 × ({bf} / {bw} - 1), 0.8)",
            {"bf": section.flange.bf_mm, "bw": section.b_mm},
            factor,
            "-",
            decimals=MODIFICATION_FACTOR_DECIMALS,
        )
    )
    return factor


def _span_factor(
    ctx: _Ctx, steps: list[CalcStep], span_mm: float, supports_brittle_partitions: bool
) -> float:
    span_m = mm_to_m(span_mm)
    if span_m <= f.LONG_SPAN_LIMIT_M:
        factor, template = 1.0, "L = {L} m ≤ 7 m: 1.0"
    elif not supports_brittle_partitions:
        factor, template = 1.0, "L = {L} m > 7 m, no partitions liable to damage: 1.0"
    else:
        factor = f.LONG_SPAN_LIMIT_M / span_m
        template = "L = {L} m > 7 m, supports partitions liable to damage: 7 / {L}"
    steps.append(
        ctx.step(
            "span_factor",
            "Long span factor",
            ctx.en1992(f.CL_7_4_2),
            "L > 7 m with partitions liable to damage: × 7/L (L in m), else 1.0",
            template,
            {"L": span_m},
            factor,
            "-",
            decimals=MODIFICATION_FACTOR_DECIMALS,
        )
    )
    return factor
