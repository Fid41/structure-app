"""Pad footing sizing and soil pressures (spec 22 step 1a), shared by both codes.

Plan size at SLS from the characteristic column load (Gk + Qk,reduced, and Gk alone) with
the ULS base moments (founder: conservative, the moments are small), plus the pad's
self-weight and the backfill over it, against the soil's allowable bearing pressure, gross
(the default) or net of the overburden removed. The pressure under the pad is linear; no
tension is allowed (a corner pressure below zero fails). The ULS pressure for the section
design (22-1b/c) comes from the column loads alone: self-weight and backfill press down as
much as the soil pushes back, so they cause no bending or shear.

Axes: length L along the column's own x axis, width B along its y axis; Mx (about x) makes
the pressure vary across B, My across L. Moments of either sign: the worst corner is used.
Square pads in 50 mm steps (founder); a size the engineer gives is checked as given.
"""

import math
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import JsonValue

from engine.calc_trace import CalcStep, trace
from engine.design.errors import DesignInputError
from engine.detailing.slab_bars import BarSpacing
from engine.model.elements import AllowableBasis
from engine.units import mm_to_m, n_to_kn, nmm_to_knm

GROUP = "sizing"
PLAN_STEP_mm = 50.0  # practice (founder, spec 22)
MAX_PLAN_mm = 10_000.0  # search limit (practice)
# A strip footing projects at least this far beyond each face of its wall (founder, spec 22:
# practice, VERIFY), so its transverse bars work as cantilevers.
STRIP_MIN_PROJECTION_mm = 150.0
MIN_WIDTH_CLAUSE = "Strip footing projection (practice, founder)"
PRESSURE_DECIMALS = 1
KPA_PER_MPA = 1000.0  # 1 N/mm² = 1000 kN/m²
# Default bearing note (EC2 projects); each code passes its own to `size_pad` (founder).
SIZING_CLAUSE = "Allowable bearing pressure method (EN 1997 partial factors not applied in v1)"
SOIL_NOTE = (
    "Allowable value from the geotechnical report, taken to include groundwater effects and "
    "settlement limits; settlement is not checked by the engine"
)
MOMENT_NOTE = "ULS base moments used with the characteristic loads (conservative)"
THICKNESS_START_mm = 300.0  # founder (spec 22): thickness from 300 mm in 50 mm steps
THICKNESS_STEP_mm = 50.0
THICKNESS_MAX_mm = 2000.0  # search limit (practice)
# Bottom bar spacings offered (practice range, founder): 75 to 300 mm in 25 mm steps.
PAD_SPACINGS_MM = tuple(75.0 + 25.0 * i for i in range(10))
Axis = Literal["x", "y"]


@dataclass(frozen=True)
class Mat:
    """One direction of a footing's bottom mat (spec 25 step 2d): bars along `axis`, spread
    across the other side, at the design's effective depth `d_mm` (the larger d is the outer
    layer); `middle` are all the bars when uniform, else those in the middle `zone_mm`
    (BS 8110 cl. 3.11.3.2) with `outside` beyond it."""

    axis: Axis
    d_mm: float
    middle: BarSpacing
    zone_mm: float | None = None
    outside: BarSpacing | None = None
    ratio: float = 1.0  # As,req / As,prov, for the bars' anchorage (force based)

    def stored(self) -> dict[str, JsonValue]:
        out = self.outside
        return {
            "axis": self.axis,
            "d_mm": self.d_mm,
            "diameter_mm": self.middle.diameter_mm,
            "spacing_mm": self.middle.spacing_mm,
            "zone_mm": self.zone_mm,
            "outside_diameter_mm": out.diameter_mm if out else None,
            "outside_spacing_mm": out.spacing_mm if out else None,
            "ratio": self.ratio,
        }


def thickness_candidates(
    given_mm: float | None, founding_depth_mm: float | None, min_mm: float | None = None
) -> list[float]:
    """The engineer's thickness, else 300, 350, … mm up to the founding depth (the pad
    cannot be thicker than the depth it is founded at) and the search limit; with `min_mm`
    (the starter bars' anchorage, spec 25 step 2c) from the first 50 mm step not below it."""
    if given_mm is not None:
        return [given_mm]
    first = THICKNESS_START_mm
    if min_mm is not None and min_mm > first:
        first += math.ceil((min_mm - first) / THICKNESS_STEP_mm) * THICKNESS_STEP_mm
    top = min(THICKNESS_MAX_mm, founding_depth_mm or THICKNESS_MAX_mm)
    count = int((top - first) // THICKNESS_STEP_mm) + 1
    return [first + THICKNESS_STEP_mm * i for i in range(max(count, 1))]


@dataclass(frozen=True)
class PadLoads:
    """Characteristic loads at the column base and its ULS cases, with the ULS base
    moments (stored by the column design, spec 20 step 2a)."""

    gk_N: float
    qk_N: float  # Qk,reduced where the project reduces imposed load
    uls: tuple[tuple[str, float], ...]  # (case name, NEd)
    Mx_Nmm: float
    My_Nmm: float


@dataclass(frozen=True)
class PadSoil:
    soil_id: str
    name: str
    allowable_kPa: float
    basis: AllowableBasis
    unit_weight_kN_per_m3: float
    founding_depth_mm: float | None


@dataclass(frozen=True)
class PressureField:
    """Linear pressure q(x, y) = q0 + ax|x| + ay|y| in N/mm² over L × B centred on the
    column, x along L, y along B, signs taken at the worst corner (moments of either
    sign). `force_beyond` and `moment_beyond` integrate it beyond a line x = c (or y = c)
    on the high-pressure side, over the full width: exact for a linear field."""

    length_mm: float
    width_mm: float
    q0_MPa: float
    ax: float  # N/mm³
    ay: float

    @property
    def q_max_MPa(self) -> float:
        return self.q0_MPa + self.ax * self.length_mm / 2 + self.ay * self.width_mm / 2

    @property
    def q_min_MPa(self) -> float:
        return self.q0_MPa - self.ax * self.length_mm / 2 - self.ay * self.width_mm / 2

    def at(self, x_mm: float, y_mm: float) -> float:
        return self.q0_MPa + self.ax * x_mm + self.ay * y_mm

    def _strip(self, axis: Axis) -> tuple[float, float, float]:
        """(span along the axis, width across it, slope along it)."""
        if axis == "x":
            return self.length_mm, self.width_mm, self.ax
        return self.width_mm, self.length_mm, self.ay

    def force_beyond(self, axis: Axis, c_mm: float) -> float:
        """Soil force (N) on the part beyond the line at c (0 ≤ c ≤ half the span)."""
        span, across, a = self._strip(axis)
        end = span / 2
        return across * (self.q0_MPa * (end - c_mm) + a * (end**2 - c_mm**2) / 2)

    def moment_beyond(self, axis: Axis, c_mm: float) -> float:
        """Moment (N·mm) about the line at c of the soil pressure beyond it."""
        span, across, a = self._strip(axis)
        t = span / 2 - c_mm  # cantilever length
        return across * (self.q0_MPa * t**2 / 2 + a * (c_mm * t**2 / 2 + t**3 / 3))

    def force_in(self, x0: float, x1: float, y0: float, y1: float) -> float:
        """Soil force (N) on the rectangle x0..x1 × y0..y1 (exact: q at its centroid × area)."""
        return self.at((x0 + x1) / 2, (y0 + y1) / 2) * (x1 - x0) * (y1 - y0)


def pressure(
    length_mm: float, width_mm: float, n_N: float, mx_Nmm: float, my_Nmm: float
) -> PressureField:
    """The linear pressure of N with moments Mx (varies across B) and My (across L)."""
    area = length_mm * width_mm
    return PressureField(
        length_mm,
        width_mm,
        n_N / area,
        12 * abs(my_Nmm) / (width_mm * length_mm**3),
        12 * abs(mx_Nmm) / (length_mm * width_mm**3),
    )


@dataclass(frozen=True)
class PadSizing:
    steps: tuple[CalcStep, ...]
    length_mm: float
    width_mm: float
    thickness_mm: float
    uls: tuple[tuple[str, PressureField], ...]  # net ULS pressure per case

    @property
    def status(self) -> str:
        return "fail" if any(s.check and s.check.status == "fail" for s in self.steps) else "pass"


def size_pad(
    element_id: str,
    loads: PadLoads,
    soil: PadSoil,
    column_mm: tuple[float, float],
    thickness_mm: float,
    concrete_unit_weight_kN_per_m3: float,
    given_mm: tuple[float | None, float | None] = (None, None),
    clause: str = SIZING_CLAUSE,
    sized_text: str = "smallest square in 50 mm steps",
    min_width_mm: float | None = None,
) -> PadSizing:
    """Plan size for a pad of `thickness_mm` (smallest square in 50 mm steps passing bearing
    and no tension, each given dimension kept), with its calc steps and ULS pressures."""
    if soil.founding_depth_mm is None:
        raise DesignInputError(f"{soil.soil_id} has no founding depth")
    depth = soil.founding_depth_mm
    if depth < thickness_mm:
        raise DesignInputError(
            f"{soil.soil_id} founding depth {depth:g} mm is less than the pad thickness "
            f"{thickness_mm:g} mm"
        )
    w_MPa = (
        thickness_mm * concrete_unit_weight_kN_per_m3
        + (depth - thickness_mm) * soil.unit_weight_kN_per_m3
    ) * 1e-6  # kN/m³ × mm → N/mm²
    overburden_MPa = depth * soil.unit_weight_kN_per_m3 * 1e-6
    allowable_MPa = soil.allowable_kPa / KPA_PER_MPA
    cases = (("Gk + Qk", loads.gk_N + loads.qk_N), ("Gk", loads.gk_N))

    def worst(length_mm: float, width_mm: float) -> tuple[float, float]:
        """Largest bearing pressure (as checked) and smallest corner pressure."""
        fields = [
            pressure(
                length_mm, width_mm, n + w_MPa * length_mm * width_mm, loads.Mx_Nmm, loads.My_Nmm
            )
            for _, n in cases
        ]
        net = overburden_MPa if soil.basis == "net" else 0.0
        return max(f.q_max_MPa for f in fields) - net, min(f.q_min_MPa for f in fields)

    def fits(length_mm: float, width_mm: float) -> bool:
        q, q_min = worst(length_mm, width_mm)
        return q <= allowable_MPa and q_min >= 0

    given_l, given_b = given_mm
    side = math.ceil(max(*column_mm, min_width_mm or 0.0) / PLAN_STEP_mm - 1e-9) * PLAN_STEP_mm
    while side < MAX_PLAN_mm and not fits(given_l or side, given_b or side):
        side += PLAN_STEP_mm
    length, width = given_l or side, given_b or side
    steps = _sizing_steps(
        element_id,
        loads,
        soil,
        (length, width, thickness_mm),
        w_MPa,
        overburden_MPa,
        cases,
        given_mm,
        concrete_unit_weight_kN_per_m3,
        (clause, sized_text),
    )
    if min_width_mm is not None:  # a wall strip: the width it needs to project 150 each side
        wall = column_mm[1]
        steps = (
            *steps,
            trace.step(
                id=f"foundation.{element_id}.{GROUP}.min_width",
                group=GROUP,
                title=f"Strip width: at least {STRIP_MIN_PROJECTION_mm:g} mm beyond each wall face",
                clause=MIN_WIDTH_CLAUSE,
                formula="B ≥ t + 2 × projection",
                template="B ≥ {t} + 2 × {p}",
                values={"t": wall, "p": STRIP_MIN_PROJECTION_mm},
                value=width,
                unit="mm",
                limit=min_width_mm,
                comparator=">=",
            ),
        )
    uls = tuple(
        (name, pressure(length, width, n, loads.Mx_Nmm, loads.My_Nmm)) for name, n in loads.uls
    )
    return PadSizing(steps, length, width, thickness_mm, uls)


def _sizing_steps(
    element_id: str,
    loads: PadLoads,
    soil: PadSoil,
    size_mm: tuple[float, float, float],
    w_MPa: float,
    overburden_MPa: float,
    cases: tuple[tuple[str, float], ...],
    given_mm: tuple[float | None, float | None],
    gamma_c: float,
    texts: tuple[str, str],  # clause, how the plan was sized
) -> tuple[CalcStep, ...]:
    length, width, h = size_mm
    clause, sized_text = texts
    prefix = f"foundation.{element_id}.{GROUP}"
    kpa = KPA_PER_MPA
    net = soil.basis == "net"

    def note(key: str, title: str, value: str, formula: str = "") -> CalcStep:
        return trace.step(
            id=f"{prefix}.{key}",
            group=GROUP,
            title=title,
            clause=clause,
            formula=formula,
            template="",
            values={},
            value=value,
            unit="-",
        )

    basis = (
        "net: the overburden removed (D γs) is taken off the pressure"
        if net
        else "gross: total pressure under the pad, self-weight and backfill included"
    )
    steps = [
        note(
            "soil",
            f"Soil profile {soil.soil_id} ({soil.name})",
            f"allowable {soil.allowable_kPa:g} kN/m², {basis}",
        ),
        note("soil_note", "Allowable bearing pressure", SOIL_NOTE),
        note("moments", "Moments for sizing", MOMENT_NOTE),
        trace.step(
            id=f"{prefix}.w",
            group=GROUP,
            title="Pad self-weight and backfill",
            clause=clause,
            formula="w = h γc + (D - h) γs",
            template="w = {h} × {gc} + ({D} - {h}) × {gs}",
            values={
                "h": mm_to_m(h),
                "gc": gamma_c,
                "D": mm_to_m(soil.founding_depth_mm or 0.0),
                "gs": soil.unit_weight_kN_per_m3,
            },
            value=w_MPa * kpa,
            unit="kN/m²",
        ),
    ]
    sized = "given" if given_mm == (length, width) else sized_text
    steps.append(
        note("plan", "Plan size", f"{length:g} × {width:g} × {h:g} mm ({sized})", "L × B × h")
    )
    area = length * width
    for i, (name, n) in enumerate(cases, start=1):
        p = n + w_MPa * area
        f = pressure(length, width, p, loads.Mx_Nmm, loads.My_Nmm)
        key = f"{prefix}.sls{i}"
        steps.append(
            trace.step(
                id=f"{key}.P",
                group=GROUP,
                title=f"Load on the soil, {name}",
                clause=clause,
                formula="P = N + w A",
                template="P = {N} + {w} × {A}",
                values={"N": n_to_kn(n), "w": w_MPa * kpa, "A": area * 1e-6},
                value=n_to_kn(p),
                unit="kN",
            )
        )
        q = f.q_max_MPa - (overburden_MPa if net else 0.0)
        steps.append(
            trace.step(
                id=f"{key}.q_max",
                group=GROUP,
                title=f"Largest bearing pressure, {name}" + (" (net)" if net else ""),
                clause=clause,
                formula="q = P/A + 6|My|/(B L²) + 6|Mx|/(L B²)" + (" - D γs" if net else ""),
                template="q = {P} / {A} + 6 × {My} / ({B} × {L}²) + 6 × {Mx} / ({L} × {B}²)"
                + (" - {o}" if net else ""),
                values={
                    "P": n_to_kn(p),
                    "A": area * 1e-6,
                    "My": abs(nmm_to_knm(loads.My_Nmm)),
                    "Mx": abs(nmm_to_knm(loads.Mx_Nmm)),
                    "L": mm_to_m(length),
                    "B": mm_to_m(width),
                    "o": overburden_MPa * kpa,
                },
                value=q * kpa,
                unit="kN/m²",
                limit=soil.allowable_kPa,
                comparator="<=",
                decimals=PRESSURE_DECIMALS,
            )
        )
        steps.append(
            trace.step(
                id=f"{key}.q_min",
                group=GROUP,
                title=f"Smallest corner pressure, {name} (no tension)",
                clause=clause,
                formula="q,min = P/A - 6|My|/(B L²) - 6|Mx|/(L B²)",
                template="q,min = {P} / {A} - 6 × {My} / ({B} × {L}²) - 6 × {Mx} / ({L} × {B}²)",
                values={
                    "P": n_to_kn(p),
                    "A": area * 1e-6,
                    "My": abs(nmm_to_knm(loads.My_Nmm)),
                    "Mx": abs(nmm_to_knm(loads.Mx_Nmm)),
                    "L": mm_to_m(length),
                    "B": mm_to_m(width),
                },
                value=f.q_min_MPa * kpa,
                unit="kN/m²",
                limit=0.0,
                comparator=">=",
                decimals=PRESSURE_DECIMALS,
            )
        )
    return tuple(steps)


# --- strip footings (spec 22 step 2a): a 1 m run along the wall, sized and designed as a pad
# whose "column" is the wall (1000 mm long, the wall thickness wide) ---------------------------

STRIP_RUN_mm = 1000.0
STRIP_TEXT = (
    "1 m run along the wall: transverse bars along y across the width (bending at the wall "
    "faces), distribution bars along the wall (x); designed per metre"
)


class PadPlan(Protocol):
    @property
    def element_id(self) -> str: ...
    @property
    def loads(self) -> PadLoads: ...
    @property
    def soil(self) -> PadSoil: ...
    @property
    def column_mm(self) -> tuple[float, float]: ...
    @property
    def concrete_unit_weight_kN_per_m3(self) -> float: ...
    @property
    def given_mm(self) -> tuple[float | None, float | None, float | None]: ...
    @property
    def strip(self) -> bool: ...
    @property
    def min_width_mm(self) -> float | None: ...


def plan_inputs(
    inputs: PadPlan, thickness_mm: float
) -> tuple[
    str,
    PadLoads,
    PadSoil,
    tuple[float, float],
    float,
    float,
    tuple[float | None, float | None],
]:
    """`size_pad`'s first arguments: a strip is a 1 m run whose width starts at the wall."""
    given_l, given_b, _ = inputs.given_mm
    t = inputs.column_mm[1]
    return (
        inputs.element_id,
        inputs.loads,
        inputs.soil,
        (t, t) if inputs.strip else inputs.column_mm,
        thickness_mm,
        inputs.concrete_unit_weight_kN_per_m3,
        (STRIP_RUN_mm, given_b) if inputs.strip else (given_l, given_b),
    )


def plan_text(strip: bool) -> str:
    if strip:
        return "1 m run along the wall, width in 50 mm steps"
    return "smallest square in 50 mm steps"
