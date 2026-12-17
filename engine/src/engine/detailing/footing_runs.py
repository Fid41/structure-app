"""Footing bar runs (spec 25 step 2d): the bottom mats of pads and strip footings from their
stored designs (`Mat`: direction, d, bars, middle zone, As,req/As,prov).

- Layers: the direction the design took at the larger d is the outer (lowest) layer; the
  inner layer's legs are shorter by the outer bar.
- Bars run cover to cover; each is anchored beyond the column (wall) face at a force-based
  stress fs = (fy/γms)·As,req/As,prov (founder, as the starters). Short of it: a 90° leg up at
  each end, max(P, shortfall - min(4r, 12φ)) (the bend counts in tension), capped at the
  depth inside the covers, with a warning if that is still short (VERIFY).
- Count across: first and last bar at the cover, n = ⌈(width - 2c - φ)/s⌉ + 1; a middle zone
  (BS 8110 cl. 3.11.3.2) holds ⌊zone/s⌋ + 1 bars, the rest at the outside spacing each side
  (practice, VERIFY).
- Strips: per wall segment, the strip running B/2 past each end node, square ends (VERIFY;
  corners and junctions open); transverse bars as pad bars, distribution bars along the
  wall cut to stock lengths with tension laps (cl. 3.12.8.13).
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from pydantic import JsonValue

from engine.calc_trace import CalcStep, trace
from engine.codes.base import BarSurface, BondInput, BondLengths, DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.errors import DesignInputError
from engine.detailing.beam_runs import stock_pieces
from engine.detailing.bs8666 import bend_data
from engine.detailing.shapes import BarShape, shape
from engine.model.elements import Column, Foundation, Wall
from engine.model.project import Project

GROUP = "bbs"
MILD_LETTER = "R"
_EPS = 1e-6

Role = Literal["bottom", "distribution"]


@dataclass(frozen=True)
class FootingBarRun:
    foundation_id: str
    role: Role
    axis: str  # pads: "x" / "y" (the column's axes); strips: "across" / "along" a wall
    count: int
    letter: str
    shape: BarShape
    rule: str


@dataclass(frozen=True)
class FootingRuns:
    foundation_id: str
    runs: tuple[FootingBarRun, ...]
    steps: tuple[CalcStep, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class _Mat:
    axis: str
    d_mm: float
    bar_mm: float
    spacing_mm: float
    zone_mm: float | None
    outside_mm: float | None  # outside spacing (same bar size)
    outside_bar_mm: float | None
    ratio: float


def footing_runs(project: Project, code: DesignCode) -> tuple[FootingRuns, ...]:
    """Every designed pad and strip footing, in model order."""
    designs = {r.element_id: r.data.get("design") for r in project.results}
    out = []
    for f in (e for e in project.elements if isinstance(e, Foundation)):
        design = designs.get(f.id)
        if not isinstance(design, dict) or design.get("kind") not in ("pad", "strip"):
            continue
        mats = _mats(design)
        if not mats:
            continue
        out.append(_Footing(project, code, f, design, mats).build())
    return tuple(out)


@dataclass
class _Footing:
    project: Project
    code: DesignCode
    foundation: Foundation
    design: Mapping[str, JsonValue]
    mats: list[_Mat]
    runs: list[FootingBarRun] = field(default_factory=list)
    steps: list[CalcStep] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def cover(self) -> float:
        return self.project.settings.covers.foundation_mm

    @property
    def letter(self) -> str:
        return self.project.settings.bar_prefix()

    def _number(self, key: str) -> float:
        value = self.design.get(key)
        if not isinstance(value, int | float):
            raise DesignInputError(f"{self.foundation.id}: stored design has no {key}")
        return float(value)

    def build(self) -> FootingRuns:
        f = self.foundation
        if self.design.get("kind") == "pad":
            column = self._column()
            spans = {"x": self._number("length_mm"), "y": self._number("width_mm")}
            faces = {"x": column.b_mm, "y": column.h_mm}
            for mat in self.mats:
                across = spans["y" if mat.axis == "x" else "x"]
                self._mat(mat, spans[mat.axis], faces[mat.axis], across, mat.axis)
        else:
            for wall in (w for w in self.project.elements if isinstance(w, Wall)):
                if wall.id in f.supports:
                    self._strip(wall)
        return FootingRuns(f.id, tuple(self.runs), tuple(self.steps), tuple(self.warnings))

    def _column(self) -> Column:
        sid = self.foundation.supports[0]
        return next(e for e in self.project.elements if isinstance(e, Column) and e.id == sid)

    # --- bars across a face ---------------------------------------------------------------

    def _mat(self, mat: _Mat, span_mm: float, face_mm: float, across_mm: float, axis: str) -> None:
        """Bars of `mat` along `span_mm`, anchored beyond the face of a support `face_mm` wide,
        spread across `across_mm` (one pad, or a length of strip)."""
        legs, capped, rule = self._legs(mat, span_mm, face_mm)
        length = span_mm - 2 * self.cover
        bent = self._shape(mat.bar_mm, length, legs, capped)
        clear = across_mm - 2 * self.cover - mat.bar_mm
        if mat.zone_mm is None or mat.outside_mm is None:
            n = math.ceil(clear / mat.spacing_mm - _EPS) + 1
            self._add("bottom", axis, n, bent, f"{rule}; {n} @ {mat.spacing_mm:g} across")
            return
        inner = math.floor(mat.zone_mm / mat.spacing_mm + _EPS) + 1
        side = max(0.0, (clear - (inner - 1) * mat.spacing_mm) / 2)
        outer = 2 * math.ceil(side / mat.outside_mm - _EPS)
        self._add(
            "bottom", axis, inner, bent, f"{rule}; {inner} @ {mat.spacing_mm:g} in the middle"
        )
        if outer:
            out_bar = mat.outside_bar_mm or mat.bar_mm
            far = bent if out_bar == mat.bar_mm else self._shape(out_bar, length, legs, capped)
            self._add("bottom", axis, outer, far, f"{rule}; {outer} @ {mat.outside_mm:g} outside")

    def _legs(self, mat: _Mat, span_mm: float, face_mm: float) -> tuple[float, bool, str]:
        """The leg at each end (0: straight), whether the footing capped it, and the rule."""
        d = mat.bar_mm
        straight = (span_mm - face_mm) / 2 - self.cover
        need = self._bond(d, mat.ratio).tension_anchorage_mm
        if straight >= need - _EPS:
            return 0.0, False, f"straight: {straight:.0f} beyond the face ≥ anchorage {need:.0f}"
        bend = bend_data(d)
        leg = max(bend.end_projection_mm, need - straight - min(4 * bend.radius_mm, 12 * d))
        cap = self._number("thickness_mm") - 2 * self.cover - self._below(mat)
        rule = f"{straight:.0f} beyond the face < anchorage {need:.0f}: leg {leg:.0f}"
        if leg > cap + _EPS:
            self.warnings.append(
                f"{self.foundation.id}: bars along {mat.axis} need a leg of {leg:.0f} mm "
                f"for their anchorage; only {cap:.0f} mm fits in the footing"
            )
            return cap, True, rule + f", capped at {cap:.0f} (short)"
        return leg, False, rule

    def _below(self, mat: _Mat) -> float:
        """The outer layer's bar under an inner-layer bar."""
        deeper = [m for m in self.mats if m.d_mm > mat.d_mm + _EPS]
        return max((m.bar_mm for m in deeper), default=0.0)

    def _shape(self, bar: float, length_mm: float, leg: float, capped: bool) -> BarShape:
        """Cover to cover (rounded down); legs up, unless capped by the footing (down)."""
        if leg > 0:
            down = ("A", "B", "C") if capped else ("B",)
            return shape("21", bar, down, A=leg, B=length_mm, C=leg)
        return shape("00", bar, ("A",), A=length_mm)

    def _bond(self, bar: float, ratio: float, clear: float | None = None) -> BondLengths:
        fc, fy = code_inputs(self.project, self.code).strengths_MPa
        surface: BarSurface = "plain" if self.letter == MILD_LETTER else "deformed"
        return self.code.bond_lengths(
            BondInput(
                self.foundation.id,
                "mat",
                bar,
                fc,
                fy * ratio,
                element_kind="foundation",
                surface=surface,
                cover_mm=self.cover,
                lap_clear_mm=clear,
            )
        )

    # --- strips -----------------------------------------------------------------------------

    def _strip(self, wall: Wall) -> None:
        width = self._number("width_mm")
        nodes = {n.id: n for n in self.project.nodes}
        across = next((m for m in self.mats if m.axis == "y"), None)
        along = next((m for m in self.mats if m.axis == "x"), None)
        for a, b in zip(wall.polyline, wall.polyline[1:], strict=False):
            p, q = nodes[a], nodes[b]
            length = math.hypot(q.x_mm - p.x_mm, q.y_mm - p.y_mm) + width
            if across is not None:
                self._mat(across, width, wall.thickness_mm, length, "across")
            if along is not None:
                self._distribution(along, length, width)

    def _distribution(self, mat: _Mat, length_mm: float, width_mm: float) -> None:
        d = mat.bar_mm
        length = length_mm
        clear = width_mm - 2 * self.cover - d
        n = math.ceil(clear / mat.spacing_mm - _EPS) + 1
        lap = self._bond(d, 1.0, mat.spacing_mm - 2 * d).tension_lap_mm
        for p0, p1, _, _ in stock_pieces(0.0, length - 2 * self.cover, 0.0, 0.0, lap):
            whole = p0 == 0.0 and p1 >= length - 2 * self.cover - _EPS
            bar = shape("00", d, ("A",) if whole else (), A=p1 - p0)
            rule = f"along the wall, {n} @ {mat.spacing_mm:g} across" + (
                "" if whole else f", lapped {lap:.0f}"
            )
            self._add("distribution", "along", n, bar, rule)

    def _add(self, role: Role, axis: str, count: int, bar: BarShape, rule: str) -> None:
        if count <= 0:
            return
        f = self.foundation
        self.runs.append(FootingBarRun(f.id, role, axis, count, self.letter, bar, rule))
        self.steps.append(
            trace.step(
                id=f"foundation.{f.id}.bbs.run{len(self.runs)}",
                group=GROUP,
                title=f"{count}{self.letter}{bar.bar_mm:g} {role} along {axis}, shape {bar.code}",
                clause="BS 8666:2020 Table 3",
                formula=rule,
                template="",
                values={},
                value=bar.length_mm,
                unit="mm",
            )
        )


def _mats(design: Mapping[str, JsonValue]) -> list[_Mat]:
    stored = design.get("mats")
    out = []
    for m in stored if isinstance(stored, list) else []:
        if not isinstance(m, dict):
            continue
        out.append(
            _Mat(
                str(m["axis"]),
                _float(m["d_mm"]),
                _float(m["diameter_mm"]),
                _float(m["spacing_mm"]),
                _optional(m.get("zone_mm")),
                _optional(m.get("outside_spacing_mm")),
                _optional(m.get("outside_diameter_mm")),
                _float(m.get("ratio", 1.0)),
            )
        )
    return out


def _float(value: JsonValue | None) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def _optional(value: JsonValue | None) -> float | None:
    return float(value) if isinstance(value, int | float) else None
