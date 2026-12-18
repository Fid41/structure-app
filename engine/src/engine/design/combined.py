"""Combined footings (spec 22 step 2b, unit 5.6): two columns on one rectangular base, the
geometry and analysis shared by both codes.

Axes: x along the footing from column 1's centre to column 2's (spacing s), y across it.
Column moments are given in footing axes: My bends along the footing (positive pushes the
+x side down), Mx across it. Plan length: the resultant of the SLS axial loads (Gk + Qk) at
the centroid; the column moments are not trusted to move it, but are added in the worse
sense (both signs) to the moment about the centroid for bearing and no tension (founder,
as straps), ends at least at the outer column faces, in 50 mm steps;
the engineer may fix one end (a projection beyond that column's centre, e.g. flush at a site
boundary), and then the length puts the centroid on the resultant where the far column allows.
Width: smallest in 50 mm steps passing bearing and no tension for every SLS case, as pads.

Longitudinal: the net ULS pressure (column loads alone, linear along x) gives V(x) and M(x)
exactly; sagging +. Columns act as point loads and couples at their centres; design moments
at the column faces (sagging) and the largest hogging between the inner faces. Transverse:
each column's load spread across the width, bending at its face, carried by a band of the
column width plus 1.5d each side (practice, VERIFY), cut at the footing ends and halfway to
the other column. Punching per column: perimeters open at a footing end nearer than the
perimeter distance; the reaction inside at the pressure under the column (VERIFY).
"""

import math
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import JsonValue

from engine.calc_trace import CalcStep, trace
from engine.design.errors import DesignInputError
from engine.design.pad import (
    KPA_PER_MPA,
    MOMENT_NOTE,
    PRESSURE_DECIMALS,
    SOIL_NOTE,
    Axis,
    Mat,
    MAX_PLAN_mm,
    PadLoads,
    PadSoil,
    PLAN_STEP_mm,
    pressure,
)
from engine.detailing.slab_bars import BarSpacing
from engine.units import mm_to_m, n_to_kn, nmm_to_knm

GROUP = "sizing"
TRANSVERSE_BAND_D = 1.5  # practice (VERIFY): band = column + 1.5d each side
DIAGRAM_STATIONS = 40


@dataclass(frozen=True)
class CombinedColumn:
    column_id: str
    along_mm: float  # column dimension along the footing (x)
    across_mm: float
    loads: PadLoads  # My along x, Mx across; uls cases in the same order for both columns


@dataclass(frozen=True)
class CombinedInputs:
    element_id: str
    columns: tuple[CombinedColumn, CombinedColumn]
    spacing_mm: float
    soil: PadSoil
    concrete_unit_weight_kN_per_m3: float
    cover_mm: float
    bar_sizes_mm: tuple[float, ...]
    bar_mark: str
    given_mm: tuple[float | None, float | None, float | None] = (None, None, None)  # L, B, h
    given_bars: tuple[BarSpacing | None, BarSpacing | None] = (None, None)  # bottom x, y
    fixed_end: tuple[int, float] | None = None  # column index, projection beyond its centre
    min_thickness_mm: float | None = None  # starter anchorage (spec 25 step 2c)


@dataclass(frozen=True)
class Line:
    """Net ULS line load w(u) = a + b (u - L/2) along the footing (u from the left end) with
    the column loads (u_i, N_i, couple C_i)."""

    case: str
    length_mm: float
    columns: tuple[tuple[float, float, float], ...]
    a: float  # N/mm
    b: float  # N/mm²

    def shear(self, u: float) -> float:
        half = self.length_mm / 2
        v = self.a * u + self.b * (u * u / 2 - half * u)
        return v - sum(n for ui, n, _ in self.columns if ui < u)

    def moment(self, u: float) -> float:
        half = self.length_mm / 2
        m = self.a * u * u / 2 + self.b * (u**3 / 6 - half * u * u / 2)
        return m - sum(n * (u - ui) - c for ui, n, c in self.columns if ui < u)

    def pressure_at(self, u: float, width_mm: float) -> float:
        return (self.a + self.b * (u - self.length_mm / 2)) / width_mm


@dataclass(frozen=True)
class CombinedSizing:
    steps: tuple[CalcStep, ...]
    length_mm: float
    width_mm: float
    thickness_mm: float
    centres_mm: tuple[float, float]  # column centres from the left end
    lines: tuple[Line, ...]  # one per ULS case


@dataclass(frozen=True)
class Place:
    """Bars of a combined footing for the schedule (spec 25 step 2d): a mat, and where it lies
    along the footing from the left end (a band); x mats and the rest of y span the length."""

    mat: Mat
    u0_mm: float
    u1_mm: float

    def stored(self, name: str) -> dict[str, JsonValue]:
        return {"place": name, **self.mat.stored(), "u0_mm": self.u0_mm, "u1_mm": self.u1_mm}


def take(mats: dict[Axis, Mat], axis: Axis, name: str, at: tuple[float, float]) -> dict[str, Place]:
    """The mat a helper chose for `axis`, as the place `name` (removed, so a later call that
    fits no bars leaves none behind)."""
    m = mats.pop(axis, None)
    return {name: Place(m, *at)} if m is not None else {}


@dataclass(frozen=True)
class Section:
    case: str
    u_mm: float
    value: float  # N·mm (moment, sagging +) or N (shear)


def size_combined(i: CombinedInputs, thickness_mm: float, clause: str) -> CombinedSizing:
    """Plan size for a combined footing of `thickness_mm`, its steps and ULS line loads."""
    soil, (c1, c2), s = i.soil, i.columns, i.spacing_mm
    if soil.founding_depth_mm is None:
        raise DesignInputError(f"{soil.soil_id} has no founding depth")
    depth = soil.founding_depth_mm
    if depth < thickness_mm:
        raise DesignInputError(
            f"{soil.soil_id} founding depth {depth:g} mm is less than the footing thickness "
            f"{thickness_mm:g} mm"
        )
    w_MPa = (
        thickness_mm * i.concrete_unit_weight_kN_per_m3
        + (depth - thickness_mm) * soil.unit_weight_kN_per_m3
    ) * 1e-6
    overburden_MPa = depth * soil.unit_weight_kN_per_m3 * 1e-6 if soil.basis == "net" else 0.0
    couples = sum(abs(c.loads.My_Nmm) for c in i.columns)  # in the worse sense
    n_sls = [c.loads.gk_N + c.loads.qk_N for c in i.columns]
    x_r = n_sls[1] * s / sum(n_sls)
    left = _left_end(i, x_r)
    length = i.given_mm[0] or _length(i, x_r, left)
    if left is None:
        left = x_r - length / 2
    if left > -c1.along_mm / 2 or left + length < s + c2.along_mm / 2:
        raise DesignInputError(f"{i.element_id}: the footing does not cover both columns")
    x_c = left + length / 2
    sls = (
        ("Gk + Qk", [c.loads.gk_N + c.loads.qk_N for c in i.columns]),
        ("Gk", [c.loads.gk_N for c in i.columns]),
    )
    mx = sum(abs(c.loads.Mx_Nmm) for c in i.columns)

    def fields(width_mm: float) -> list[tuple[str, float, float, float, float]]:
        out = []
        for name, (n1, n2) in sls:
            m = abs(n1 * (0 - x_c) + n2 * (s - x_c)) + couples
            p = n1 + n2 + w_MPa * length * width_mm
            f = pressure(length, width_mm, p, mx, m)
            out.append((name, p, m, f.q_max_MPa, f.q_min_MPa))
        return out

    def fits(width_mm: float) -> bool:
        return all(
            q - overburden_MPa <= soil.allowable_kPa / KPA_PER_MPA and q_min >= 0
            for _, _, _, q, q_min in fields(width_mm)
        )

    width = (
        i.given_mm[1] or math.ceil(max(c1.across_mm, c2.across_mm) / PLAN_STEP_mm) * PLAN_STEP_mm
    )
    while i.given_mm[1] is None and width < MAX_PLAN_mm and not fits(width):
        width += PLAN_STEP_mm
    centres = (-left, s - left)
    lines = tuple(
        _line(name, length, ((centres[0], n1, c1.loads.My_Nmm), (centres[1], n2, c2.loads.My_Nmm)))
        for (name, n1), (_, n2) in zip(c1.loads.uls, c2.loads.uls, strict=True)
    )
    steps = _steps(
        i,
        clause,
        (length, width, thickness_mm),
        x_r,
        centres,
        w_MPa,
        overburden_MPa,
        mx,
        fields(width),
    )
    return CombinedSizing(steps, length, width, thickness_mm, centres, lines)


def _left_end(i: CombinedInputs, x_r: float) -> float | None:
    if i.fixed_end is None:
        return None
    index, projection = i.fixed_end
    if index == 0:
        return -projection
    length = i.given_mm[0] or _length(i, x_r, None, right=i.spacing_mm + projection)
    return i.spacing_mm + projection - length


def _length(i: CombinedInputs, x_r: float, left: float | None, right: float | None = None) -> float:
    """Shortest length in 50 mm steps with the centroid on the resultant, covering both
    columns; with one end fixed, the far end reaches at least the far column's face."""
    c1, c2 = i.columns
    outer1, outer2 = -c1.along_mm / 2, i.spacing_mm + c2.along_mm / 2
    if left is not None:
        need = max(2 * (x_r - left), outer2 - left)
    elif right is not None:
        need = max(2 * (right - x_r), right - outer1)
    else:
        need = 2 * max(x_r - outer1, outer2 - x_r)
    return math.ceil(need / PLAN_STEP_mm - 1e-9) * PLAN_STEP_mm


def _line(case: str, length_mm: float, columns: tuple[tuple[float, float, float], ...]) -> Line:
    p = sum(n for _, n, _ in columns)
    m_c = sum(n * (u - length_mm / 2) + c for u, n, c in columns)
    return Line(case, length_mm, columns, p / length_mm, 12 * m_c / length_mm**3)


# --- longitudinal sections ---------------------------------------------------------------------


def faces(z: CombinedSizing, i: CombinedInputs) -> tuple[tuple[float, float], tuple[float, float]]:
    """(outer, inner) face positions from the left end for each column."""
    (u1, u2), (c1, c2) = z.centres_mm, i.columns
    return (u1 - c1.along_mm / 2, u1 + c1.along_mm / 2), (
        u2 + c2.along_mm / 2,
        u2 - c2.along_mm / 2,
    )


def sagging(z: CombinedSizing, i: CombinedInputs) -> Section:
    """Largest sagging moment at a column face (0 when none sags)."""
    points = [u for pair in faces(z, i) for u in pair if 0 < u < z.length_mm]
    best = max(((ln.case, u, ln.moment(u)) for ln in z.lines for u in points), key=lambda t: t[2])
    return Section(best[0], best[1], max(best[2], 0.0))


def hogging(z: CombinedSizing, i: CombinedInputs) -> Section:
    """Largest hogging moment between the inner faces (at zero shear), as a positive value."""
    (_, a), (_, b) = faces(z, i)
    found: list[tuple[str, float, float]] = []
    for ln in z.lines:
        points = [a, b]
        n1 = ln.columns[0][1]
        # zero shear between the columns: a u + b (u²/2 - L u/2) - N1 = 0
        k2, k1 = ln.b / 2, ln.a - ln.b * z.length_mm / 2
        roots = (
            [n1 / k1]
            if abs(k2) < 1e-15
            else [
                (-k1 + sign * math.sqrt(max(k1 * k1 + 4 * k2 * n1, 0.0))) / (2 * k2)
                for sign in (1, -1)
            ]
        )
        points += [u for u in roots if a < u < b]
        found += [(ln.case, u, -ln.moment(u)) for u in points]
    best = max(found, key=lambda t: t[2])
    return Section(best[0], best[1], max(best[2], 0.0))


def shears(z: CombinedSizing, i: CombinedInputs, d_mm: float) -> tuple[Section | None, ...]:
    """Largest |V| at d from the outer faces (towards the ends) and from the inner faces
    (towards each other); None where the section lies outside the footing or past the
    other column's face."""
    (o1, n1), (o2, n2) = faces(z, i)
    outer = [u for u in (o1 - d_mm, o2 + d_mm) if 0 < u < z.length_mm]
    inner = [u for u in (n1 + d_mm, n2 - d_mm) if n1 + d_mm < n2 - d_mm]
    out: list[Section | None] = []
    for points in (outer, inner):
        if not points:
            out.append(None)
            continue
        case, u, v = max(
            ((ln.case, u, abs(ln.shear(u))) for ln in z.lines for u in points), key=lambda t: t[2]
        )
        out.append(Section(case, u, v))
    return tuple(out)


def envelope(z: CombinedSizing) -> tuple[tuple[float, float, float, float, float], ...]:
    """BMD/SFD envelope at stations: (u, M max, M min, V max, V min), N·mm and N."""
    us = sorted({z.length_mm * k / DIAGRAM_STATIONS for k in range(DIAGRAM_STATIONS + 1)})
    rows = []
    for u in us:
        ms = [ln.moment(u) for ln in z.lines]
        vs = [ln.shear(u) for ln in z.lines]
        rows.append((u, max(ms), min(ms), max(vs), min(vs)))
    return tuple(rows)


# --- transverse and punching -----------------------------------------------------------------


def band(z: CombinedSizing, i: CombinedInputs, k: int, d_mm: float) -> float:
    """Width of the transverse band under column k along the footing."""
    lo, hi = band_range(z, i, k, d_mm)
    return hi - lo


def band_range(z: CombinedSizing, i: CombinedInputs, k: int, d_mm: float) -> tuple[float, float]:
    """Transverse band under column k, from the left end: column + 1.5d each side, cut at the
    footing ends and halfway to the other column."""
    u, col = z.centres_mm[k], i.columns[k]
    middle = sum(z.centres_mm) / 2
    reach = col.along_mm / 2 + TRANSVERSE_BAND_D * d_mm
    lo, hi = max(0.0, u - reach), min(z.length_mm, u + reach)
    return (lo, min(hi, middle)) if k == 0 else (max(lo, middle), hi)


def transverse(
    z: CombinedSizing, i: CombinedInputs, k: int, at_mm: float
) -> tuple[str, float, float]:
    """(case, moment N·mm, shear N) of column k's load beyond `at_mm` from its centreline
    across the width (the column's Mx included)."""
    col = i.columns[k]
    best = max(
        ((name, pressure(1.0, z.width_mm, n, col.loads.Mx_Nmm, 0.0)) for name, n in col.loads.uls),
        key=lambda t: t[1].moment_beyond("y", col.across_mm / 2),
    )
    f = best[1]
    if at_mm >= z.width_mm / 2:
        return best[0], f.moment_beyond("y", col.across_mm / 2), 0.0
    return best[0], f.moment_beyond("y", col.across_mm / 2), f.force_beyond("y", at_mm)


def end_projection(z: CombinedSizing, i: CombinedInputs, k: int) -> float:
    """Distance from column k's outer face to the footing end."""
    (o1, _), (o2, _) = faces(z, i)
    return o1 if k == 0 else z.length_mm - o2


def perimeter(
    z: CombinedSizing, i: CombinedInputs, k: int, t_mm: float, rounded: bool
) -> tuple[float, float, bool] | None:
    """(length, area inside, open at the end) of the perimeter at t from column k: rounded
    corners (EC2) or rectangular (BS 8110). None where it reaches the sides or the other
    column's perimeter (the longitudinal shear check covers it)."""
    col = i.columns[k]
    al, ac = col.along_mm, col.across_mm
    if (
        ac + 2 * t_mm >= z.width_mm
        or i.spacing_mm < al / 2 + i.columns[1 - k].along_mm / 2 + 2 * t_mm
    ):
        return None
    e = end_projection(z, i, k)
    if e >= t_mm:
        if rounded:
            return (
                2 * (al + ac) + 2 * math.pi * t_mm,
                al * ac + 2 * t_mm * (al + ac) + math.pi * t_mm**2,
                False,
            )
        return 2 * (al + ac + 4 * t_mm), (al + 2 * t_mm) * (ac + 2 * t_mm), False
    if rounded:
        length = ac + 2 * (al + e) + math.pi * t_mm
        return length, (al + e) * ac + 2 * t_mm * (al + e) + t_mm * ac + math.pi * t_mm**2 / 2, True
    return ac + 2 * t_mm + 2 * (al + e + t_mm), (ac + 2 * t_mm) * (al + e + t_mm), True


def reaction_inside(z: CombinedSizing, k: int, case: int, area_mm2: float) -> float:
    """Soil reaction (N) on `area_mm2` round column k at the pressure under its centre."""
    return z.lines[case].pressure_at(z.centres_mm[k], z.width_mm) * area_mm2


def settle[T](
    run_pass: Callable[[dict[str, float]], tuple[list[CalcStep], T, dict[str, float]]],
    start: dict[str, float],
    passes: int = 3,
) -> tuple[list[CalcStep], T]:
    """d from the bars chosen (as pads): pass again with the sizes chosen until they repeat;
    where they flip, keep the last pass whose bars are no larger than the sizes d assumed."""
    phi = dict(start)
    kept: tuple[list[CalcStep], T] | None = None
    last: tuple[list[CalcStep], T] | None = None
    for _ in range(passes):
        steps, labels, chosen = run_pass(phi)
        last = (steps, labels)
        settled = {a: chosen.get(a, phi[a]) for a in phi}
        if all(settled[a] <= phi[a] for a in phi):
            kept = last
        if settled == phi:
            break
        phi = settled
    assert last is not None
    return kept if kept is not None else last


# --- sizing steps ------------------------------------------------------------------------------


def _steps(
    i: CombinedInputs,
    clause: str,
    size_mm: tuple[float, float, float],
    x_r: float,
    centres: tuple[float, float],
    w_MPa: float,
    overburden_MPa: float,
    mx_Nmm: float,
    fields: list[tuple[str, float, float, float, float]],
) -> tuple[CalcStep, ...]:
    length, width, h = size_mm
    prefix = f"foundation.{i.element_id}.{GROUP}"
    soil, (c1, c2) = i.soil, i.columns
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

    basis = "net of the overburden (D γs)" if net else "gross (self-weight and backfill included)"
    fixed = (
        f"end fixed {i.fixed_end[1]:g} mm beyond {i.columns[i.fixed_end[0]].column_id}'s centre"
        if i.fixed_end
        else "centroid on the resultant, ends at least at the outer column faces"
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
            id=f"{prefix}.resultant",
            group=GROUP,
            title="Resultant of the SLS loads (Gk + Qk)",
            clause=clause,
            formula="x̄ = N2 s / (N1 + N2), from the centre of " + c1.column_id,
            template="x̄ = {N2} × {s} / ({N1} + {N2})",
            values={
                "N1": n_to_kn(c1.loads.gk_N + c1.loads.qk_N),
                "N2": n_to_kn(c2.loads.gk_N + c2.loads.qk_N),
                "s": mm_to_m(i.spacing_mm),
            },
            value=mm_to_m(x_r),
            unit="m",
        ),
        trace.step(
            id=f"{prefix}.w",
            group=GROUP,
            title="Footing self-weight and backfill",
            clause=clause,
            formula="w = h γc + (D - h) γs",
            template="w = {h} × {gc} + ({D} - {h}) × {gs}",
            values={
                "h": mm_to_m(h),
                "gc": i.concrete_unit_weight_kN_per_m3,
                "D": mm_to_m(soil.founding_depth_mm or 0.0),
                "gs": soil.unit_weight_kN_per_m3,
            },
            value=w_MPa * KPA_PER_MPA,
            unit="kN/m²",
        ),
        note(
            "plan",
            "Plan size",
            f"{length:g} × {width:g} × {h:g} mm ({fixed}); "
            f"{c1.column_id} {centres[0]:g} and {c2.column_id} {centres[1]:g} mm from the left end",
            "L × B × h",
        ),
    ]
    for k, (name, p, m, q, q_min) in enumerate(fields, start=1):
        key = f"sls{k}"
        values = {
            "P": n_to_kn(p),
            "A": length * width * 1e-6,
            "M": abs(nmm_to_knm(m)),
            "Mx": nmm_to_knm(mx_Nmm),
            "L": mm_to_m(length),
            "B": mm_to_m(width),
            "o": overburden_MPa * KPA_PER_MPA,
        }
        steps += [
            trace.step(
                id=f"{prefix}.{key}.e",
                group=GROUP,
                title=f"Moment about the centroid, {name}",
                clause=clause,
                formula="M = |Σ N (x - x̄c)| + Σ|My| (column moments in the worse sense)",
                template="",
                values={},
                value=nmm_to_knm(m),
                unit="kN·m",
            ),
            trace.step(
                id=f"{prefix}.{key}.q_max",
                group=GROUP,
                title=f"Largest bearing pressure, {name}" + (" (net)" if net else ""),
                clause=clause,
                formula="q = P/A + 6|M|/(B L²) + 6ΣMx/(L B²)" + (" - D γs" if net else ""),
                template="q = {P} / {A} + 6 × {M} / ({B} × {L}²) + 6 × {Mx} / ({L} × {B}²)"
                + (" - {o}" if net else ""),
                values=values,
                value=(q - overburden_MPa) * KPA_PER_MPA,
                unit="kN/m²",
                limit=soil.allowable_kPa,
                comparator="<=",
                decimals=PRESSURE_DECIMALS,
            ),
            trace.step(
                id=f"{prefix}.{key}.q_min",
                group=GROUP,
                title=f"Smallest corner pressure, {name} (no tension)",
                clause=clause,
                formula="q,min = P/A - 6|M|/(B L²) - 6ΣMx/(L B²)",
                template="q,min = {P} / {A} - 6 × {M} / ({B} × {L}²) - 6 × {Mx} / ({L} × {B}²)",
                values=values,
                value=q_min * KPA_PER_MPA,
                unit="kN/m²",
                limit=0.0,
                comparator=">=",
                decimals=PRESSURE_DECIMALS,
            ),
        ]
    return tuple(steps)
