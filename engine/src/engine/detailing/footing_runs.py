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
- Combined footings (VERIFY): bottom bars along the full length, anchored beyond each outer
  column face as pad bars; top bars straight, cover to cover over the full length; the bars
  across under each column over its band (`Place`), anchored beyond the column face; the
  rest of the length straight minimum steel. A stretch along the footing holds
  ⌈(length - c - φ/2 at a footing end)/s⌉ bars, one more where it reaches the far end.
- Strap footings (VERIFY): the boundary pad as a strip under the strap beam, the interior
  pad as a pad; the strap beam's top, bottom and side bars from the boundary edge to the
  interior column's far face, cover to cover, each end anchored beyond the column's inner
  face as pad bars (legs: top bars down, bottom bars up); closed links from 50 mm past
  each column face at the design spacing.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Literal

from pydantic import JsonValue

from engine.calc_trace import CalcStep, trace
from engine.codes.base import BarSurface, BondInput, BondLengths, DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.errors import DesignInputError
from engine.design.pad import STRIP_MIN_PROJECTION_mm
from engine.design.two_column_footings import column_extent
from engine.detailing.beam_runs import stock_pieces
from engine.detailing.bs8666 import bend_data
from engine.detailing.shapes import BarShape, shape
from engine.model.elements import Column, Foundation, Wall
from engine.model.project import Project

GROUP = "bbs"
MILD_LETTER = "R"
_EPS = 1e-6

Role = Literal["bottom", "top", "distribution", "link", "side"]
LINK_FIRST_FROM_FACE_mm = 50.0  # practice (as beams)


@dataclass(frozen=True)
class FootingBarRun:
    foundation_id: str
    role: Role
    axis: str  # pads: "x" / "y" (the column's axes); strips: "across" / "along" a wall
    count: int
    letter: str
    shape: BarShape
    rule: str
    # Drawing positions (spec 26, pads and strips): the layer ("B1" outer, "B2" inner), the
    # bars' spacing, where a bar lies along its own direction and where the first and last
    # bar of each band lie across it (mm from the pad's centre, or a strip segment's middle
    # and the wall's line), and the wall segment (strips). Empty for other footings.
    layer: str = ""
    spacing_mm: float = 0.0
    along_mm: tuple[float, float] | None = None
    bands_mm: tuple[tuple[float, float], ...] = ()
    segment: int = 0
    # Combined and strap footings (spec 26): the piece a run lies in ("" the footing itself;
    # a strap's "boundary" pad, "interior" pad or "beam"), positions from the first column in
    # the footing's frame (x along it), and the bars in each band where they differ.
    block: str = ""
    band_counts: tuple[int, ...] = ()
    legs_mm: tuple[float, float] | None = None  # the leg at each end, where one end has none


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
    place: str = ""  # combined footings: bottom_x, top_x, a column id (its band), rest_y
    u0_mm: float = 0.0  # where a combined footing's place lies, from the left end
    u1_mm: float = 0.0


def footing_runs(project: Project, code: DesignCode) -> tuple[FootingRuns, ...]:
    """Every designed pad and strip footing, in model order."""
    designs = {r.element_id: r.data.get("design") for r in project.results}
    out = []
    for f in (e for e in project.elements if isinstance(e, Foundation)):
        design = designs.get(f.id)
        kind = design.get("kind") if isinstance(design, dict) else None
        if not isinstance(design, dict) or kind not in ("pad", "strip", "combined", "strap"):
            continue
        stored = design.get("mats")
        mats = _mats(stored if isinstance(stored, list) else [])
        if not mats and kind in ("pad", "strip"):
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
    origin: tuple[float, float] = (0.0, 0.0)  # this piece's centre in the footing's frame
    block: str = ""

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
        kind = self.design.get("kind")
        if kind == "combined":
            self._combined()
        elif kind == "strap":
            self._strap()
        elif kind == "pad":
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

    def _column(self, k: int = 0) -> Column:
        sid = self.foundation.supports[k]
        return next(e for e in self.project.elements if isinstance(e, Column) and e.id == sid)

    def _sub(
        self, thickness_mm: float, mats: list[_Mat], origin: tuple[float, float], block: str
    ) -> "_Footing":
        """One pad of a strap footing (or its beam), adding to this footing's runs."""
        design: dict[str, JsonValue] = {"thickness_mm": thickness_mm}
        f, p, c = self.foundation, self.project, self.code
        return _Footing(p, c, f, design, mats, self.runs, self.steps, self.warnings, origin, block)

    def _frame(self) -> tuple[float, list[tuple[float, float]]]:
        """Column centres' spacing, and each column's extent along and across the footing."""
        u = self.design.get("u")
        assert isinstance(u, list)
        axis = (_float(u[0]), _float(u[1]))
        cols = (self._column(0), self._column(1))
        nodes = {n.id: n for n in self.project.nodes}
        a, b = nodes[cols[0].node], nodes[cols[1].node]
        spacing = math.hypot(b.x_mm - a.x_mm, b.y_mm - a.y_mm)
        return spacing, [column_extent(col, axis) for col in cols]

    # --- combined footings --------------------------------------------------------------------

    def _combined(self) -> None:
        spacing, ext = self._frame()
        length, width = self._number("length_mm"), self._number("width_mm")
        left = self._number("start_mm")  # the left end, from the first column
        centres = (-left, spacing - left)
        c = self.cover
        places = {m.place: m for m in self.mats}
        ends = (left + c, left + length - c)
        if (m := places.get("bottom_x")) is not None:
            outer = (centres[0] - ext[0][0] / 2 - c, length - centres[1] - ext[1][0] / 2 - c)
            legs = [self._end_leg(m, straight) for straight in outer]
            bar = self._shape(
                m.bar_mm, length - 2 * c, (legs[0][0], legs[1][0]), legs[0][1] or legs[1][1]
            )
            n = self._across(m, width)
            rule = f"{legs[0][2]} / {legs[1][2]}; {n} @ {m.spacing_mm:g} across"
            band = ((-(width - 2 * c - m.bar_mm) / 2, (width - 2 * c - m.bar_mm) / 2),)
            layer, ways = self._layer(m), (legs[0][0], legs[1][0])
            self._add(
                "bottom", "along", n, bar, rule, "", layer, m.spacing_mm, ends, band, legs_mm=ways
            )
        if (m := places.get("top_x")) is not None:
            # anchored beyond each column's inner face (the hogging lies between them)
            inner = (centres[0] + ext[0][0] / 2 - c, length - centres[1] + ext[1][0] / 2 - c)
            legs = [self._end_leg(m, straight) for straight in inner]
            rule = f"top bars over the full length: {legs[0][2]} / {legs[1][2]}"
            n = self._across(m, width)
            band = ((-(width - 2 * c - m.bar_mm) / 2, (width - 2 * c - m.bar_mm) / 2),)
            if legs[0][0] or legs[1][0]:
                capped = legs[0][1] or legs[1][1]
                bar = self._shape(m.bar_mm, length - 2 * c, (legs[0][0], legs[1][0]), capped)
                ways = (legs[0][0], legs[1][0])
                self._add(
                    "top", "along", n, bar, rule, "", "T1", m.spacing_mm, ends, band, legs_mm=ways
                )
            else:
                self._straight(m, "top", "along", length, n, rule, ("T1", left, band))
        bands = []
        for k in (0, 1):
            m = places.get(self.foundation.supports[k])
            if m is None:
                continue
            bands.append((m.u0_mm, m.u1_mm))
            bent, rule, _ = self._bars_of(m, width, ext[k][1])
            n = self._along([(m.u0_mm, m.u1_mm)], length, m)
            rule = f"{rule}; {n} @ {m.spacing_mm:g} in the band"
            under = self._stretch(m, (m.u0_mm, m.u1_mm), length, n, left)
            across = (-width / 2 + c, width / 2 - c)
            self._add(
                "bottom",
                "across",
                n,
                bent,
                rule,
                "",
                self._layer(m),
                m.spacing_mm,
                across,
                (under,),
            )
        if (m := places.get("rest_y")) is not None:
            rest, at = [], 0.0
            for lo, hi in sorted(bands):
                rest += [(at, lo)] if lo > at + _EPS else []
                at = max(at, hi)
            rest += [(at, length)] if length > at + _EPS else []
            n = self._along(rest, length, m)
            bar = shape("00", m.bar_mm, ("A",), A=width - 2 * c)
            counts = tuple(self._along([s], length, m) for s in rest)
            spread = tuple(
                self._stretch(m, s, length, k, left) for s, k in zip(rest, counts, strict=True)
            )
            rule = f"minimum steel, {n} @ {m.spacing_mm:g} outside the bands"
            across = (-width / 2 + c, width / 2 - c)
            self._add(
                "bottom",
                "across",
                n,
                bar,
                rule,
                "",
                self._layer(m),
                m.spacing_mm,
                across,
                spread,
                band_counts=counts,
            )

    def _stretch(
        self, m: _Mat, stretch: tuple[float, float], length_mm: float, n: int, left_mm: float
    ) -> tuple[float, float]:
        """The first and last of `n` bars over a stretch of a combined footing (as `_along`
        counts them), from the first column."""
        lo, hi = stretch
        end = self.cover + m.bar_mm / 2
        first = lo + (end if lo <= _EPS else 0.0)
        last = hi - end if hi >= length_mm - _EPS else first + (n - 1) * m.spacing_mm
        return left_mm + first, left_mm + max(first, last)

    def _across(self, m: _Mat, width_mm: float) -> int:
        return math.ceil((width_mm - 2 * self.cover - m.bar_mm) / m.spacing_mm - _EPS) + 1

    def _along(self, stretches: list[tuple[float, float]], length_mm: float, m: _Mat) -> int:
        """Bars at spacing s over stretches of the footing: the cover and φ/2 off a stretch at
        a footing end, one more bar at the far end."""
        n, end = 0, self.cover + m.bar_mm / 2
        for lo, hi in stretches:
            at_far = hi >= length_mm - _EPS
            run = hi - lo - (end if lo <= _EPS else 0.0) - (end if at_far else 0.0)
            n += max(0, math.ceil(run / m.spacing_mm - _EPS)) + (1 if at_far else 0)
        return n

    def _straight(
        self, m: _Mat, role: Role, axis: str, length_mm: float, n: int, rule: str,
        at: tuple[str, float, tuple[tuple[float, float], ...]],
    ) -> None:  # fmt: skip
        """Bars cover to cover, cut to stock lengths with tension laps; `at`: their layer,
        where the footing starts along them and their bands."""
        d, (layer, start, bands) = m.bar_mm, at
        lap = self._bond(d, 1.0, m.spacing_mm - 2 * d if m.spacing_mm else None).tension_lap_mm
        full = length_mm - 2 * self.cover
        for p0, p1, _, _ in stock_pieces(0.0, full, 0.0, 0.0, lap):
            whole = p0 == 0.0 and p1 >= full - _EPS
            bar = shape("00", d, ("A",) if whole else (), A=p1 - p0)
            along = (start + self.cover + p0, start + self.cover + p1)
            text = rule + ("" if whole else f", lapped {lap:.0f}")
            self._add(role, axis, n, bar, text, "", layer, m.spacing_mm, along, bands)

    # --- strap footings -----------------------------------------------------------------------

    def _strap(self) -> None:
        spacing, ext = self._frame()
        pads, mats, beam = (
            self.design.get("pads"),
            self.design.get("mats"),
            self.design.get("beam_mm"),
        )
        assert isinstance(pads, list) and isinstance(mats, dict) and isinstance(beam, list)
        (l1, b1, h1), (l2, b2, h2) = ([_float(v) for v in p] for p in pads if isinstance(p, list))
        b, h = _float(beam[0]), _float(beam[1])
        x1 = self._number("x1_mm")
        boundary = self._sub(h1, _mats(_list(mats.get("boundary"))), (l1 / 2 - x1, 0.0), "boundary")
        for m in boundary.mats:
            if m.axis == "y":
                boundary._mat(m, b1, b, l1, "boundary pad across")
            else:
                boundary._distribution(m, l1, b1)
        interior = self._sub(h2, _mats(_list(mats.get("interior"))), (spacing, 0.0), "interior")
        spans = {"x": (l2, ext[1][0], b2), "y": (b2, ext[1][1], l2)}
        for m in interior.mats:
            span, face, other = spans.get(m.axis, spans["x"])
            interior._mat(m, span, face, other, f"interior pad {m.axis}")
        bars = self.design.get("strap_bars")
        if isinstance(bars, dict):
            self._strap_beam(bars, b, h, x1, spacing, ext[0][0], ext[1][0])

    def _strap_beam(
        self, bars: Mapping[str, JsonValue], b_mm: float, h_mm: float, x1_mm: float,
        centres_mm: float, along1_mm: float, along2_mm: float,
    ) -> None:  # fmt: skip
        """Strap beam bars (x from the boundary edge); `along` are the columns' extents."""
        b, h, x1, spacing, along1, along2 = b_mm, h_mm, x1_mm, centres_mm, along1_mm, along2_mm
        c, beam = self.cover, self._sub(h, [], (0.0, 0.0), "beam")
        link_mm = _float(bars.get("link_mm"))
        length = x1 + spacing + along2 / 2 - 2 * c
        straights = (x1 + along1 / 2 - c, along2 - c)  # beyond each column's inner face
        roles: tuple[Role, ...] = ("top", "bottom")
        for role in roles:
            for g in _list(bars.get(role)):
                pair = _list(g)
                count, d = int(_float(pair[0])), _float(pair[1])
                layer = f"{role[0].upper()}{int(_float(pair[2])) if len(pair) > 2 else 1}"
                e = b / 2 - c - link_mm - d / 2  # the corner bars inside the links
                m = _Mat(f"strap {role}", 0.0, d, 0.0, None, None, None, 1.0)
                legs = [beam._end_leg(m, straight) for straight in straights]
                lap = self._bond(d, 1.0).tension_lap_mm
                rule = f"strap {role}: {legs[0][2]} / {legs[1][2]}"
                for p0, p1, g0, g1 in stock_pieces(0.0, length, legs[0][0], legs[1][0], lap):
                    bar = self._shape(d, p1 - p0, (g0, g1), legs[0][1] or legs[1][1])
                    along = (c - x1 + p0, c - x1 + p1)
                    beam._add(
                        role,
                        "strap",
                        count,
                        bar,
                        rule,
                        "",
                        layer,
                        0.0,
                        along,
                        ((-e, e),),
                        legs_mm=(g0, g1),
                    )
        side, per_face = bars.get("side_mm"), bars.get("side_per_face")
        if isinstance(side, int | float) and isinstance(per_face, int) and per_face > 0:
            m = _Mat("strap side", 0.0, float(side), 0.0, None, None, None, 1.0)
            e = b / 2 - c - link_mm - float(side) / 2
            at = ("S", -x1, ((-e, e),))
            beam._straight(
                m, "side", "strap", length + 2 * c, 2 * per_face, "side bars, each face", at
            )
        spacing_mm, legs_n, link = (
            bars.get("link_spacing_mm"),
            bars.get("link_legs"),
            bars.get("link_mm"),
        )
        if not isinstance(spacing_mm, int | float) or not spacing_mm or not isinstance(legs_n, int):
            return
        z0, z1 = (
            x1 + along1 / 2 + LINK_FIRST_FROM_FACE_mm,
            x1 + spacing - along2 / 2 - LINK_FIRST_FROM_FACE_mm,
        )
        n = math.floor((z1 - z0) / spacing_mm + _EPS) + 1
        a = b - 2 * c
        rule = f"φ{_float(link):g} @ {spacing_mm:g}, the first 50 mm from each column face"
        letter = self.project.settings.link_prefix()
        span = (z0 - x1, z0 - x1 + (n - 1) * spacing_mm)
        for k, w in enumerate([a] + [a / 2] * (math.ceil(legs_n / 2) - 1)):
            bar = shape("51", _float(link), ("A", "B"), A=w, B=h - 2 * c)
            text = rule + (" (inner link)" if k else "")
            beam._add(
                "link", "strap", n, bar, text, letter, "L", spacing_mm, (-w / 2, w / 2), (span,)
            )

    # --- bars across a face ---------------------------------------------------------------

    def _mat(
        self, mat: _Mat, span_mm: float, face_mm: float, across_mm: float, axis: str,
        segment: int = 0, straight: bool = False,
    ) -> None:  # fmt: skip
        """Bars of `mat` along `span_mm`, anchored beyond the face of a support `face_mm` wide,
        spread across `across_mm` (one pad, or a length of strip), centred on the footing."""
        if straight:  # a strip no wider than its wall: no cantilever, no legs
            bent = far = shape("00", mat.bar_mm, ("A",), A=span_mm - 2 * self.cover)
            rule = "straight cover to cover (projection too small for a cantilever)"
        else:
            bent, rule, far = self._bars_of(mat, span_mm, face_mm)
        clear = across_mm - 2 * self.cover - mat.bar_mm
        edge, half = clear / 2, span_mm / 2 - self.cover
        layer, along = self._layer(mat), (-half, half)
        if mat.zone_mm is None or mat.outside_mm is None:
            n = math.ceil(clear / mat.spacing_mm - _EPS) + 1
            rule = f"{rule}; {n} @ {mat.spacing_mm:g} across"
            band = ((-edge, edge),)
            self._add(
                "bottom", axis, n, bent, rule, "", layer, mat.spacing_mm, along, band, segment
            )
            return
        inner = math.floor(mat.zone_mm / mat.spacing_mm + _EPS) + 1
        side = max(0.0, (clear - (inner - 1) * mat.spacing_mm) / 2)
        k = math.ceil(side / mat.outside_mm - _EPS)
        mid = (inner - 1) * mat.spacing_mm / 2
        rule_in = f"{rule}; {inner} @ {mat.spacing_mm:g} in the middle"
        band = ((-mid, mid),)
        s_in = mat.spacing_mm
        self._add("bottom", axis, inner, bent, rule_in, "", layer, s_in, along, band, segment)
        if k:
            last = -edge + (k - 1) * side / k
            bands = ((-edge, last), (-last, edge))
            rule_out = f"{rule}; {2 * k} @ {mat.outside_mm:g} outside"
            s_out = mat.outside_mm
            self._add("bottom", axis, 2 * k, far, rule_out, "", layer, s_out, along, bands, segment)

    def _layer(self, mat: _Mat) -> str:
        """B1 for the outer (lowest) layer: the larger d (as `_below`)."""
        bottom = [m for m in self.mats if m.place != "top_x"]
        return "B2" if any(m.d_mm > mat.d_mm + _EPS for m in bottom) else "B1"

    def _bars_of(self, mat: _Mat, span_mm: float, face_mm: float) -> tuple[BarShape, str, BarShape]:
        """The bar of `mat` along `span_mm` (a support `face_mm` wide in the middle), its
        rule, and the bar outside a middle zone (its own size)."""
        leg, capped, rule = self._end_leg(mat, (span_mm - face_mm) / 2 - self.cover)
        length = span_mm - 2 * self.cover
        bent = self._shape(mat.bar_mm, length, (leg, leg), capped)
        out_bar = mat.outside_bar_mm or mat.bar_mm
        far = bent if out_bar == mat.bar_mm else self._shape(out_bar, length, (leg, leg), capped)
        return bent, rule, far

    def _end_leg(self, mat: _Mat, straight: float) -> tuple[float, bool, str]:
        """The leg at an end with `straight` beyond the face (0: straight), whether the
        footing capped it, and the rule."""
        d = mat.bar_mm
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

    def _shape(
        self, bar: float, length_mm: float, legs: tuple[float, float], capped: bool
    ) -> BarShape:
        """Cover to cover (rounded down); legs, unless capped by the footing (down)."""
        if legs[0] > 0 and legs[1] > 0:
            down = ("A", "B", "C") if capped else ("B",)
            return shape("21", bar, down, A=legs[0], B=length_mm, C=legs[1])
        if legs[0] > 0 or legs[1] > 0:
            return shape("11", bar, ("A", "B") if capped else ("A",), A=length_mm, B=max(legs))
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
        projection = (width - wall.thickness_mm) / 2
        straight = projection < STRIP_MIN_PROJECTION_mm - _EPS  # too short for a cantilever
        if straight and across is not None:
            self.warnings.append(
                f"{self.foundation.id}: projects {projection:g} mm beyond {wall.id}, too little "
                f"for a cantilever; transverse bars straight cover to cover at the minimum steel"
            )
        for n, (a, b) in enumerate(zip(wall.polyline, wall.polyline[1:], strict=False)):
            p, q = nodes[a], nodes[b]
            length = math.hypot(q.x_mm - p.x_mm, q.y_mm - p.y_mm) + width
            if across is not None:
                self._mat(across, width, wall.thickness_mm, length, "across", n, straight)
            if along is not None:
                self._distribution(along, length, width, n)

    def _distribution(self, mat: _Mat, length_mm: float, width_mm: float, segment: int = 0) -> None:
        d = mat.bar_mm
        length = length_mm
        clear = width_mm - 2 * self.cover - d
        n = math.ceil(clear / mat.spacing_mm - _EPS) + 1
        lap = self._bond(d, 1.0, mat.spacing_mm - 2 * d).tension_lap_mm
        start = -(length / 2 - self.cover)
        for p0, p1, _, _ in stock_pieces(0.0, length - 2 * self.cover, 0.0, 0.0, lap):
            whole = p0 == 0.0 and p1 >= length - 2 * self.cover - _EPS
            bar = shape("00", d, ("A",) if whole else (), A=p1 - p0)
            rule = f"along the wall, {n} @ {mat.spacing_mm:g} across" + (
                "" if whole else f", lapped {lap:.0f}"
            )
            self._add(
                "distribution", "along", n, bar, rule, layer=self._layer(mat),
                spacing_mm=mat.spacing_mm, along_mm=(start + p0, start + p1),
                bands_mm=((-clear / 2, clear / 2),), segment=segment,
            )  # fmt: skip

    def _add(
        self, role: Role, axis: str, count: int, bar: BarShape, rule: str, letter: str = "",
        layer: str = "", spacing_mm: float = 0.0, along_mm: tuple[float, float] | None = None,
        bands_mm: tuple[tuple[float, float], ...] = (), segment: int = 0,
        band_counts: tuple[int, ...] = (), legs_mm: tuple[float, float] | None = None,
    ) -> None:  # fmt: skip
        if count <= 0:
            return
        f, letter = self.foundation, letter or self.letter
        ox, oy = self.origin if bars_way(role, axis) == "x" else self.origin[::-1]
        along = None if along_mm is None else (along_mm[0] + ox, along_mm[1] + ox)
        bands = tuple((lo + oy, hi + oy) for lo, hi in bands_mm)
        run = FootingBarRun(f.id, role, axis, count, letter, bar, rule)
        self.runs.append(
            replace(run, layer=layer, spacing_mm=spacing_mm, along_mm=along, bands_mm=bands,
                    segment=segment, block=self.block, band_counts=band_counts,
                    legs_mm=legs_mm)
        )  # fmt: skip
        self.steps.append(
            trace.step(
                id=f"foundation.{f.id}.bbs.run{len(self.runs)}",
                group=GROUP,
                title=f"{count}{letter}{bar.bar_mm:g} {role} along {axis}, shape {bar.code}",
                clause="BS 8666:2020 Table 3",
                formula=rule,
                template="",
                values={},
                value=bar.length_mm,
                unit="mm",
            )
        )


def bars_way(role: str, axis: str) -> str:
    """A run's bars in the footing's frame: "x" (a pad's column x axis, along a combined or
    strap footing, along a wall) or "y"; a strap's links run across it."""
    return "y" if role == "link" or axis.split()[-1] in ("y", "across") else "x"


def _mats(stored: list[JsonValue]) -> list[_Mat]:
    out = []
    for m in stored:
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
                str(m.get("place", "")),
                _float(m.get("u0_mm", 0.0)),
                _float(m.get("u1_mm", 0.0)),
            )
        )
    return out


def _list(value: JsonValue | None) -> list[JsonValue]:
    return value if isinstance(value, list) else []


def _float(value: JsonValue | None) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def _optional(value: JsonValue | None) -> float | None:
    return float(value) if isinstance(value, int | float) else None
