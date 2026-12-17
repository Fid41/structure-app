"""Anchorage of a column's starter bars in its footing (spec 25 step 2c follow-up, founder).

Force based (BS 8110 cl. 3.12.8.3): the bars carry fs = (fy/γms)·As,req/As,prov at the base,
As,req the least steel (the bars' area scaled) whose section still carries every stored base
case (each ULS axial force with the base moments, Mx/Mrx + My/Mry ≤ 1). The anchorage is the
compression one where every case keeps every bar in compression (ex/ex,lim + ey/ey,lim ≤ 1,
e,lim the eccentricity with the deepest bar at zero strain), else the tension one; a bend
counts only in tension (EN 1992-1-1 cl. 8.4.1(2); BS 8110 the same, VERIFY). A footing
shorter than anchorage + cover + both bottom-mat bars fails its starter check.
"""

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from pydantic import JsonValue

from engine.codes.base import BarSurface, BondInput, DesignCode, StressBlock
from engine.design.beam_designer import code_inputs
from engine.design.column_section import ColumnAxis, ColumnSection
from engine.design.section_interaction import moment_capacity, section_point
from engine.detailing.bs8666 import bend_data
from engine.model.elements import Column
from engine.model.project import Project
from engine.units import kn_to_n, knm_to_nmm

_SPACED = re.compile(r"[A-Z](\d+(?:\.\d+)?) @")
MILD_LETTER = "R"
BISECTION_STEPS = 40
MIN_RATIO = 1e-3


@dataclass(frozen=True)
class StarterAnchorage:
    count: int
    bar_mm: float
    letter: str
    ratio: float  # As,req / As,prov
    tension: bool
    anchorage_mm: float
    clause: str

    @property
    def text(self) -> str:
        kind = "tension" if self.tension else "compression"
        return (
            f"{self.count}{self.letter}{self.bar_mm:g} in {kind}, As,req/As,prov "
            f"{self.ratio:.2f}: anchorage {self.anchorage_mm:.0f}"
        )


def lowest_lift_bars(
    project: Project, column: Column, design: Mapping[str, JsonValue]
) -> tuple[int, float, str] | None:
    """The lowest lift's detailed bars: its own, or the count of the lift above where that
    has more (founder rule A), at the larger bar size (conservative for the anchorage)."""
    rows = design.get("storeys")
    if not isinstance(rows, list):
        return None
    order = [s.id for s in project.storeys]
    parsed = []
    for row in sorted(
        (r for r in rows if isinstance(r, dict)), key=lambda r: order.index(str(r["storey_id"]))
    ):
        label = str(row.get("bars"))
        digits = label.rstrip("0123456789.")
        count, letter, size = digits[:-1], digits[-1:], label[len(digits) :]
        if not count.isdigit() or not size:
            return None
        parsed.append((int(count), float(size), letter))
    if not parsed:
        return None
    n, d, letter = parsed[0]
    if len(parsed) > 1 and parsed[1][0] > n:
        return parsed[1][0], max(d, parsed[1][1]), letter
    return n, d, letter


def starter_anchorage(
    project: Project,
    code: DesignCode,
    column: Column,
    base: Mapping[str, JsonValue],
    bars: tuple[int, float, str],
) -> StarterAnchorage:
    count, bar_mm, letter = bars
    fc, fy = code_inputs(project, code).strengths_MPa
    block = code.column_stress_block(fc, fy)
    s = project.settings
    cover, link = s.covers.column_mm, s.column_detailing.link_mm
    mx, my = (abs(knm_to_nmm(_number(base.get(k)))) for k in ("Mx_kNm", "My_kNm"))
    cases = [(kn_to_n(_number(a.get("N_kN"))), mx, my) for a in _axial(base)]

    def section(k: float) -> ColumnSection:
        return ColumnSection(column.b_mm, column.h_mm, cover, link, count, bar_mm * math.sqrt(k))

    def carries(k: float) -> bool:
        return all(_ratio(section(k), block, n, x, y) <= 1.0 for n, x, y in cases)

    # As,req is never below the code's minimum column steel (VERIFY: cl. 3.12.8.3 As,req taken
    # as the design steel, which includes the minimum)
    as_prov = section(1.0).steel_area_mm2
    floor = min(1.0, _number(base.get("as_min_mm2")) / as_prov)
    ratio = 1.0
    if carries(1.0):
        lo, hi = max(MIN_RATIO, floor), 1.0
        if carries(lo):
            hi = lo
        for _ in range(BISECTION_STEPS):
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if carries(mid) else (mid, hi)
        ratio = hi
    tension = not all(_compressed(section(1.0), block, n, x, y) for n, x, y in cases)
    # the stress scales with As,req/As,prov; the bar stays the bar its grade makes it
    surface: BarSurface = "plain" if letter == MILD_LETTER else "deformed"
    bond = BondInput(
        column.id, "starters", bar_mm, fc, fy * ratio, element_kind="column", surface=surface
    )
    lengths = code.bond_lengths(bond)
    anchorage = lengths.tension_anchorage_mm if tension else lengths.compression_anchorage_mm
    clause = lengths.steps[0].clause if lengths.steps else ""
    return StarterAnchorage(count, bar_mm, letter, ratio, tension, anchorage, clause)


@dataclass(frozen=True)
class StarterFit:
    """Starters standing on a footing's bottom mat: the straight length above the foot's bend
    (plus the bend's allowance in tension) against the anchorage, and the footing depth that
    would give it."""

    embedment_mm: float
    needs_h_mm: float
    radius_mm: float
    allowance_mm: float  # the bend's allowance: min(4r, 12φ) in tension, 0 in compression


def starter_fit(
    anchorage: StarterAnchorage, h_mm: float, cover_mm: float, mats_mm: Sequence[float]
) -> StarterFit:
    """Embedment = h - cover - both mat bars - φ - r, + min(4r, 12φ) in tension only."""
    bend = bend_data(anchorage.bar_mm)
    d, r = anchorage.bar_mm, bend.radius_mm
    allowance = min(4 * r, 12 * d) if anchorage.tension else 0.0
    embedded = h_mm - cover_mm - mat_depth_mm(mats_mm) - d - r + allowance
    return StarterFit(embedded, h_mm + anchorage.anchorage_mm - embedded, r, allowance)


def mat_depth_mm(mats_mm: Sequence[float]) -> float:
    """Both bottom-mat bars (the one size twice when only one is known)."""
    return sum(mats_mm[:2]) if len(mats_mm) >= 2 else 2 * max(mats_mm, default=0.0)


def footing_seat(design: Mapping[str, JsonValue], index: int) -> tuple[float | None, list[float]]:
    """The thickness and bottom-mat bar sizes under the footing's `index`-th column: a strap's
    own pad, otherwise the footing's."""
    pads, more = design.get("pads"), design.get("bars")
    if design.get("kind") == "strap" and isinstance(pads, list) and isinstance(more, dict):
        pad = pads[index]
        side = "boundary" if index == 0 else "interior"
        labels: list[JsonValue] = [more.get(f"{side}_x"), more.get(f"{side}_y")]
        h = pad[2] if isinstance(pad, list) and isinstance(pad[2], int | float) else None
        return h, _sizes(labels)
    labels = [design.get("bars_x"), design.get("bars_y")]
    if isinstance(more, dict):
        labels += [v for k, v in more.items() if "top" not in str(k)]
    h_value = design.get("thickness_mm")
    return (float(h_value) if isinstance(h_value, int | float) else None), _sizes(labels)


def _sizes(labels: Sequence[JsonValue]) -> list[float]:
    return [float(m.group(1)) for x in labels if isinstance(x, str) and (m := _SPACED.match(x))]


def _ratio(sec: ColumnSection, block: StressBlock, n: float, mx: float, my: float) -> float:
    """Mx/Mrx + My/Mry at axial force n (infinite outside the section's range)."""
    total = 0.0
    for axis, m in _axes(mx, my):
        cap = moment_capacity(sec, axis, n, block)
        if cap is None:
            return math.inf
        if m > 0:
            total += m / abs(cap.M_Nmm) if cap.M_Nmm else math.inf
    return total


def _compressed(sec: ColumnSection, block: StressBlock, n: float, mx: float, my: float) -> bool:
    if n <= 0:
        return False
    total = 0.0
    for axis, m in _axes(mx, my):
        deepest = max(sec.bar_depths_mm(axis))
        point = section_point(sec, axis, deepest, block)
        limit = point.M_Nmm / point.N_N
        total += (m / n) / limit if limit > 0 else math.inf
    return total <= 1.0


def _axes(mx: float, my: float) -> tuple[tuple[ColumnAxis, float], ...]:
    return (("x", mx), ("y", my))


def _axial(base: Mapping[str, JsonValue]) -> list[Mapping[str, JsonValue]]:
    axial = base.get("axial")
    return [a for a in axial if isinstance(a, dict)] if isinstance(axial, list) else []


def _number(value: JsonValue) -> float:
    return float(value) if isinstance(value, int | float) else 0.0
