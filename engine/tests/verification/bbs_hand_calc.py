"""Independent bar bending schedule of the 4-storey fixture (spec 25 step 2b), by Claude.

Imports nothing from the engine. Built only from the fixture geometry (grid 2 × 6 m by 2 × 4.5 m,
300 × 300 columns, 230 × 450 beams, 150 mm two-way slabs, covers 30 beams / 25 slabs, BS 8110
Amd 3, fcu 30, fy 460), docs/verification/bs8666-shapes.md (Table 2 radii and P, Table 3 length
formulas, mass 0.00617 d²) and the BS 8110 anchorage formula of docs/verification/
bs8110-detailing.md (l = fs φ / (4 fbu), fs = fy/1.15, fbu = 0.5 √fcu, tension lap ×1.4 for top
bars, at least 15φ and 300). The design's bar choices are inputs (plain labels): this checks the
schedule, not the design. Rules are the founder's spec 25 settings (1c, 1d, 2a), written out here
from the settings, not from the engine's code.
"""

import math
import re
from dataclasses import dataclass
from typing import Any

XS, YS = (0.0, 6000.0, 12000.0), (0.0, 4500.0, 9000.0)
COLUMN, BEAM_B, BEAM_H, SLAB_H = 300.0, 230.0, 450.0, 150.0
COVER_BEAM, COVER_SLAB = 30.0, 25.0
FCU, FY, GAMMA_S = 30.0, 460.0, 1.15
WARNINGS: list[str] = []
TABLE_2 = {6: (12, 110), 8: (16, 115), 10: (20, 120), 12: (24, 125), 16: (32, 130),
           20: (70, 190), 25: (87, 240), 32: (112, 305), 40: (140, 380)}  # d: (r, P)  # fmt: skip


@dataclass(frozen=True)
class Bar:
    member: str
    what: str
    count: int
    size: int
    code: str
    dims: dict[str, float]  # rounded
    length: float  # length of each, rounded
    working: str

    @property
    def kg(self) -> float:
        return self.count * 0.00617 * self.size**2 * self.length / 1000


# --- BS 8110 bond and BS 8666 -----------------------------------------------------------------


def anchorage(d: float) -> float:
    return (FY / GAMMA_S) * d / (4 * 0.5 * math.sqrt(FCU))


def lap(d: float, top: bool, cover: float, clear: float | None, corner: bool) -> float:
    """cl. 3.12.8.13: × 1.4 for a) top as cast with cover < 2φ, b) at a corner with cover < 2φ or
    laps closer than max(75, 6φ); × 2.0 for both."""
    a = top and cover < 2 * d
    b = (corner and cover < 2 * d) or (clear is not None and clear < max(75.0, 6 * d))
    factor = 2.0 if a and b else 1.4 if a or b else 1.0
    return max(factor * anchorage(d), 15 * d, 300.0)


def beam_lap(d: float, top: bool, n: int) -> float:
    """n corner bars lapped side by side in a 230 web; cover to them 30 + 10 (Y10 links)."""
    cover = COVER_BEAM + 10
    inner = BEAM_B - 2 * cover
    clear = (inner - 2 * n * d) / (n - 1) if n > 1 else None
    return lap(d, top, cover, clear, True)


def end_check(d: int, room: float) -> str | None:
    """cl. 3.12.9.4 a) + 3.12.8.23: bend starts room - d - r past the centre-line (not before);
    anchorage = that + min(4r, 12φ) ≥ 12φ. A failure text, else None."""
    r = TABLE_2[d][0]
    start = room - d - r
    if start < 0:
        return f"Y{d}: bend starts {-start:g} before the centre-line"
    total = start + min(4 * r, 12 * d)
    return None if total >= 12 * d else f"Y{d}: {total:g} < {12 * d:g}"


def length_of(code: str, d: int, dims: dict[str, float]) -> float:
    r = TABLE_2[d][0]
    if code == "00":
        return dims["A"]
    if code == "11":
        return dims["A"] + dims["B"] - 0.5 * r - d
    if code == "21":
        return dims["A"] + dims["B"] + dims["C"] - r - 2 * d
    return 2 * dims["A"] + 2 * dims["B"] + max(16 * d, 160)  # 51


def schedule(member: str, what: str, count: int, d: int, code: str, exact: dict[str, float],
             down: tuple[str, ...], why: str) -> Bar:  # fmt: skip
    dims: dict[str, float] = {}
    for k, v in exact.items():
        dims[k] = (math.floor(v / 5 + 1e-9) if k in down else math.ceil(v / 5 - 1e-9)) * 5
        ends = {"11": ("A", "B"), "21": ("A", "C")}.get(code, ())
        if k in ends and dims[k] < TABLE_2[d][1]:  # each end at least P
            dims[k] = TABLE_2[d][1]
    raw = length_of(code, d, dims)
    length = math.ceil(raw / 25 - 1e-9) * 25
    if code == "00":  # A printed = the length of each (down to 25 only cover to cover)
        a = exact["A"] / 25
        length = (math.floor(a + 1e-9) if "A" in down else math.ceil(a - 1e-9)) * 25
        dims = {"A": float(length)}
    shown = ", ".join(f"{k} {v:g} → {dims[k]:g}" for k, v in exact.items())
    working = f"{why}; {shown}; L = {raw:g} → {length:g}"
    return Bar(member, what, count, d, code, dims, length, working)


def straight(member: str, what: str, count: int, d: int, x0: float, x1: float, leg0: float,
             leg1: float, cover_ends: int, why: str) -> Bar:  # fmt: skip
    """A bar from x0 to x1 with legs; rounds down only cover to cover (both ends)."""
    a = x1 - x0
    if leg0 and leg1:
        return schedule(member, what, count, d, "21", {"A": leg0, "B": a, "C": leg1},
                        ("B",) if cover_ends == 2 else (), why)  # fmt: skip
    if leg0 or leg1:
        return schedule(member, what, count, d, "11", {"A": a, "B": leg0 or leg1},
                        ("A",) if cover_ends == 2 else (), why)  # fmt: skip
    return schedule(member, what, count, d, "00", {"A": a}, ("A",) if cover_ends == 2 else (), why)


# --- labels -----------------------------------------------------------------------------------


def groups(label: str) -> list[tuple[int, int]]:
    """'2Y25 / 2Y20 (2 layers)' → [(2, 25), (2, 20)]; '2Y25 + 1Y20' → [(2, 25), (1, 20)]."""
    return [(int(n), int(d)) for n, d in re.findall(r"(\d+)[A-Z](\d+)", label)]


def split(label: str, fraction: float) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Continuing bars (corner bars first, at least 2) and the rest."""
    found = groups(label)
    left = min(sum(n for n, _ in found), max(2, math.ceil(fraction * sum(n for n, _ in found))))
    keep, cut = [], []
    for n, d in found:
        take = min(n, left)
        left -= take
        if take:
            keep.append((take, d))
        if n - take:
            cut.append((n - take, d))
    return keep, cut


def spaced(label: str) -> tuple[int, float]:
    m = re.fullmatch(r"[A-Z](\d+) @ (\d+)", label)
    assert m, label
    return int(m.group(1)), float(m.group(2))


def count(clear: float, s: float) -> int:
    return math.ceil((clear - 100) / s - 1e-9) + 1


# --- beams: a two-span line on columns (Figure 3.24, equal spans, no point loads) --------------


def beam_line(name: str, span: float, labels: dict[str, str]) -> list[Bar]:
    xs, face = (0.0, span, 2 * span), COLUMN / 2
    WARNINGS.extend(w for w in (end_check(d, COLUMN / 2 - COVER_BEAM) for k in (1, 2)
                    for _, d in split(labels[f"span{k}"], 0.3)[0]
                    if 12 * d > COLUMN / 2 - COVER_BEAM) if w)  # fmt: skip
    out_face = COLUMN / 2 - COVER_BEAM  # end support: outer face less cover, from the centre-line
    bars: list[Bar] = []

    def end_leg(d: int) -> float:
        need = 12 * d
        return 0.0 if out_face >= need else max(TABLE_2[d][1], need - out_face)

    # top bars over B: 60 % to 0.25l, all to max(0.15l, 45φ), from the faces
    long, short = split(labels["supportB"], 0.6)
    long_ends = (0.0, 0.0)
    for group, part in ((long, True), (short, False)):
        for n, d in group:
            ext = max(0.15 * span, 45 * d)
            ext = max(0.25 * span, ext) if part else ext
            x0, x1 = span - face - ext, span + face + ext
            if part:
                long_ends = (x0, x1)
            why = f"top over B, {ext:g} from the faces either side"
            bars.append(straight(name, "top B", n, d, x0, x1, 0, 0, 0, why))
    for k in (0, 1):
        s = labels[f"span{k + 1}"]
        # bottom: 30 % (at least 2) continue, laps half a lap past B, end anchored at the cover
        keep, cut = split(s, 0.3)
        for n, d in keep:
            half = beam_lap(d, False, n) / 2
            x0, x1 = (-out_face, span + half) if k == 0 else (span - half, 2 * span + out_face)
            legs = (end_leg(d), 0.0) if k == 0 else (0.0, end_leg(d))
            why = f"bottom span {k + 1}, lap/2 = {half:.1f} past B, end at the cover"
            bars.append(straight(name, "bottom", n, d, x0, x1, *legs, 1, why))
        for n, d in cut:
            a0, a1 = (0.1, 0.15) if k == 0 else (0.15, 0.1)
            x0, x1 = xs[k] + a0 * span, xs[k + 1] - a1 * span
            why = f"bottom span {k + 1} cut {a0:g}l / {a1:g}l"
            bars.append(straight(name, "bottom cut", n, d, x0, x1, 0, 0, 0, why))
        # through-span top: max(2, ceil(0.2n)) of B's first bar size, lapped 1.4× onto B's
        # long bars; the end support end at the cover
        total = sum(n for n, _ in groups(labels["supportB"]))
        d = groups(labels["supportB"])[0][1]
        n = max(2, math.ceil(0.2 * total))
        laps = beam_lap(d, True, n)
        if k == 0:
            x0, x1, legs = -out_face, long_ends[0] + laps, (end_leg(d), 0.0)
        else:
            x0, x1, legs = long_ends[1] - laps, 2 * span + out_face, (0.0, end_leg(d))
        why = f"through-span top, lap {laps:.1f} onto B's long bars"
        bars.append(straight(name, "through", n, d, x0, x1, *legs, 1, why))
        # links per half span from the faces, the first 50 from the face
        f0, f1 = xs[k] + face, xs[k + 1] - face
        mid = (f0 + f1) / 2
        for end, z in (("left", mid - f0), ("right", f1 - mid)):
            m = re.search(r"φ(\d+) (\d+) legs @ (\d+)", labels[f"span{k + 1}-{end}"])
            assert m
            d, pitch = int(m.group(1)), float(m.group(3))
            n = (
                math.floor((z - 50) / pitch + 1e-9) + 1
                if end == "left"
                else math.ceil((z - 50) / pitch)
            )
            a, b = BEAM_B - 2 * COVER_BEAM, BEAM_H - 2 * COVER_BEAM
            why = f"links @ {pitch:g} over {z:g}, closed {a:g} × {b:g} outside"
            bars.append(schedule(name, "link", n, d, "51", {"A": a, "B": b}, ("A", "B"), why))
    return bars


# --- slabs: two-way corner panels 6000 × 4500 (lx 4500) on 230 beams --------------------------


def slab_panel(
    name: str, labels: dict[str, str], continuous: set[str], owns: set[str]
) -> list[Bar]:
    """`labels`: x_span, y_span, top_<side> (continuous), nominal_<side>, corner_<a>_<b>;
    sides S, N (long, along x) and W, E (short); `owns`: continuous sides scheduled here."""
    lx, ly, half = 4500.0, 6000.0, BEAM_B / 2
    room = half - COVER_SLAB
    bars: list[Bar] = []

    def end(side: str, d: int) -> tuple[float, float, int]:
        need = 12 * d
        if side in continuous:
            return need, 0.0, 0
        return room, max(TABLE_2[d][1], need - room), 1

    for location, sides, span, clear in (("x_span", ("S", "N"), lx, ly - BEAM_B),
                                          ("y_span", ("W", "E"), ly, lx - BEAM_B)):  # fmt: skip
        d, s = spaced(labels[location])
        (b0, l0, c0), (b1, l1, c1) = end(sides[0], d), end(sides[1], d)
        why = f"bottom {location} over {span:g}, {count(clear, s)} over {clear:g}"
        bars.append(straight(name, "bottom", count(clear, s), d, -b0, span + b1, l0, l1,
                             c0 + c1, why))  # fmt: skip
    for side in ("S", "N", "W", "E"):
        long_edge = side in ("S", "N")
        perpendicular, edge_clear = (lx, ly - BEAM_B) if long_edge else (ly, lx - BEAM_B)
        if side in continuous:
            if side not in owns:
                continue
            options = [labels[k] for k in (f"top_{side}", f"other_{side}") if k in labels]
            d, s = max(map(spaced, options), key=lambda o: o[0] ** 2 / o[1])  # larger area
            n = count(edge_clear, s)
            full = max(0.15 * perpendicular, 45 * d)
            part = max(0.3 * perpendicular, full)
            many = math.ceil(0.5 * n)
            for k, ext in ((many, part), (n - many, full)):
                why = f"top over {side}, {ext:g} from the faces, l = {perpendicular:g}"
                bars.append(straight(name, "top", k, d, -half - ext, half + ext, 0, 0, 0, why))
        else:
            d, s = spaced(labels[f"nominal_{side}"])
            extent = max(0.15 * perpendicular, 45 * d)
            straight_length = BEAM_B - COVER_SLAB
            leg = 0.0
            if straight_length < anchorage(d):
                leg = max(TABLE_2[d][1], anchorage(d) - straight_length)
            why = (f"nominal top {side} to {extent:g} from the face; {straight_length:g} < "
                   f"anchorage {anchorage(d):.1f} → leg {leg:.2f}")  # fmt: skip
            bars.append(straight(name, "nominal", count(edge_clear, s), d, -room, half + extent,
                                 leg, 0, 1, why))  # fmt: skip
    for key, label in labels.items():
        if not key.startswith("corner_"):
            continue
        d, s = spaced(label)
        extent = lx / 5
        for side in key.split("_")[1:]:
            x0 = 0.0 if side in continuous else -room
            why = f"torsion at {key}, {extent:g} from the face of {side}, top and bottom"
            n = 2 * count(extent, s)
            bars.append(straight(name, "torsion", n, d, x0, half + extent, 0, 0, 0, why))
    return bars


# --- columns: lifts of 3 m on 300 × 300 columns, 450 beams at every floor (spec 25 step 2c) -----

COLUMN_SIDE, COVER_COLUMN, COVER_FOUNDATION, LINK = 300.0, 40.0, 50.0, 8.0
KICKER, AGGREGATE, STOREY, BEAM_DEPTH = 75.0, 20.0, 3000.0, 450.0
FACES = {4: (2, 2), 6: (3, 2), 8: (3, 3), 12: (4, 4)}  # bars along the b and h faces


def compression_anchorage(d: float) -> float:
    return (FY / GAMMA_S) * d / (4 * 0.63 * math.sqrt(FCU))  # β 0.63, type 2 in compression


def column_lap(d: float, n: int) -> float:
    """Laps of n bars side by side round the column, at its corners (cover = 40 + 8 link)."""
    cover = COVER_COLUMN + LINK
    k = max(FACES[n])
    clear = (COLUMN_SIDE - 2 * cover - k * 2 * d) / (k - 1)
    return lap(d, False, cover, clear, True)


def column(name: str, lifts: list[tuple[str, str]], footing: tuple[float, float, float],
           founding: float) -> list[Bar]:  # fmt: skip
    """`lifts`: (bars, links) per storey from the bottom; `footing`: (h, mat bar x, mat bar y)."""
    bars: list[Bar] = []
    parsed = []
    for label, links in lifts:
        m = re.fullmatch(r"(\d+)Y(\d+)", label)
        assert m, label
        parsed.append((int(m.group(1)), int(m.group(2)), links))
    h, mx, my = footing
    top_of_footing = -founding + h
    for k, (n, d, links) in enumerate(parsed):
        base = top_of_footing if k == 0 else k * STOREY
        top = (k + 1) * STOREY
        nxt = parsed[k + 1] if k + 1 < len(parsed) else None
        total = max(n, nxt[0]) if nxt else n  # the upper count where it has more
        if k == 0:  # starters, foot on the bottom mat, as many as the lift's detailed bars
            foot_level = -founding + COVER_FOUNDATION + mx + my
            sets = [(n, d)] + ([(nxt[0] - n, nxt[1])] if nxt and nxt[0] > n else [])
            for count_, size in sets:
                laps = column_lap(size, total)
                a = top_of_footing + KICKER + laps - foot_level
                foot = max(TABLE_2[size][1], 12 * size)
                why = f"starters Y{size}, foot {foot:g} on the mat, lap {laps:.1f}"
                bars.append(schedule(name, "starter", count_, size, "11", {"A": a, "B": foot},
                                     (), why))  # fmt: skip
        z0 = base + KICKER
        groups = [(n, d)] + ([(nxt[0] - n, nxt[1])] if nxt and nxt[0] > n else [])
        through = nxt[0] if nxt else 0  # bars lapping onto the next lift, own bars first
        for count_, size in groups:
            lapped, through = min(count_, through), through - min(count_, through)
            if lapped and nxt:
                laps = column_lap(min(size, nxt[1]), nxt[0])
                why = f"lift {k + 1} Y{size} through the floor, lap {laps:.1f}"
                a = top + KICKER + laps - z0
                bars.append(schedule(name, "main", lapped, size, "00", {"A": a}, (), why))
            if count_ - lapped:
                roof = nxt is None
                cover = COVER_BEAM if roof else COVER_SLAB
                above = BEAM_DEPTH - cover
                need = anchorage(size) if roof else compression_anchorage(size)
                r = TABLE_2[size][0]
                a = top - cover - z0
                left = count_ - lapped
                if not roof:
                    # bends do not count in compression (founder): straight until the bar has
                    # its compression anchorage above the beam soffit, past the slab if need be
                    a = max(a, top - BEAM_DEPTH + need - z0)
                    bars.append(schedule(name, "stop", left, size, "00", {"A": a}, (), "straight"))
                else:
                    leg = max(TABLE_2[size][1], need - above - min(4 * r, 12 * size) + 4 * size)
                    why = f"bent at the top, leg {leg:.1f}"
                    bars.append(schedule(name, "stop", left, size, "11", {"A": a, "B": leg},
                                         (), why))  # fmt: skip
        m = re.search(r"φ(\d+) @ (\d+)", links)
        assert m
        ld, s = int(m.group(1)), float(m.group(2))
        count_links = math.floor((top - (base + 50)) / s + 1e-9) + 1
        side = COLUMN_SIDE - 2 * COVER_COLUMN
        why = f"links @ {s:g} from {base + 50:g} to {top:g}"
        bars.append(schedule(name, "link", count_links, ld, "51", {"A": side, "B": side},
                             ("A", "B"), why))  # fmt: skip
    return bars


# --- pads (spec 25 step 2d): each direction of the bottom mat --------------------------------

COVER_FOUNDATION = 50.0


def pad(name: str, length: float, width: float, h: float, column: float,
        mats: list[dict[str, Any]]) -> list[Bar]:  # fmt: skip
    """Bars cover to cover along each side; straight when the length beyond the column face
    gives the anchorage at fy/1.15 × As,req/As,prov, else a 90° leg up each end
    max(P, shortfall - min(4r, 12φ)) within h - 2c (less the lower layer's bar for the upper
    layer); across: first and last bar at the cover, a middle zone ⌊zone/s⌋ + 1 bars, the rest
    at the outside spacing each side."""
    bars: list[Bar] = []
    deepest = max(float(m["d_mm"] or 0) for m in mats)
    for m in mats:
        d, s, ratio = (
            int(m["diameter_mm"] or 0),
            float(m["spacing_mm"] or 0),
            float(m["ratio"] or 1),
        )
        side_along, side_across = (length, width) if m["axis"] == "x" else (width, length)
        beyond = (side_along - column) / 2 - COVER_FOUNDATION
        need = anchorage(d) * ratio
        a = side_along - 2 * COVER_FOUNDATION
        leg = 0.0
        if beyond < need:
            r, p = TABLE_2[d]
            leg = max(p, need - beyond - min(4 * r, 12 * d))
            lower = 0.0 if float(m["d_mm"] or 0) >= deepest else max(
                int(x["diameter_mm"] or 0) for x in mats if x is not m
            )  # fmt: skip
            leg = min(leg, h - 2 * COVER_FOUNDATION - lower)
        clear = side_across - 2 * COVER_FOUNDATION - d
        zone, outside = m["zone_mm"], m["outside_spacing_mm"]
        if zone is None or outside is None:
            counts = [math.ceil(clear / s - 1e-9) + 1]
        else:
            middle = math.floor(zone / s + 1e-9) + 1
            rest = (clear - (middle - 1) * s) / 2
            counts = [middle, 2 * math.ceil(rest / outside - 1e-9)]
        why = f"pad bars along {m['axis']}, {beyond:.0f} beyond the face vs {need:.0f}"
        for n in counts:
            if leg:
                bars.append(schedule(name, "mat", n, d, "21", {"A": leg, "B": a, "C": leg},
                                     ("B",), why))  # fmt: skip
            else:
                bars.append(schedule(name, "mat", n, d, "00", {"A": a}, ("A",), why))
    return bars


# --- combined and strap footings (spec 25 step 2d-2) ------------------------------------------


def kg_per_m(d: float) -> float:
    return 0.00617 * d**2 / 1000


def end_leg(d: int, beyond: float, need: float, room: float) -> float:
    """A 90° leg where the straight length beyond the face is short of the anchorage:
    max(P, shortfall - min(4r, 12φ)), at most `room` (the depth inside the covers)."""
    if beyond >= need:
        return 0.0
    r, p = TABLE_2[d]
    return min(max(p, need - beyond - min(4 * r, 12 * d)), room)


def two_legged(name: str, what: str, n: int, d: int, a: float, legs: tuple[float, float],
               why: str) -> Bar:  # fmt: skip
    if legs[0] and legs[1]:
        return schedule(name, what, n, d, "21", {"A": legs[0], "B": a, "C": legs[1]}, ("B",), why)
    if legs[0] or legs[1]:
        return schedule(name, what, n, d, "11", {"A": a, "B": max(legs)}, ("A",), why)
    return schedule(name, what, n, d, "00", {"A": a}, ("A",), why)


def stretch_count(stretches: list[tuple[float, float]], length: float, d: int, s: float) -> int:
    """Bars at s along stretches of a footing: cover + φ/2 off at a footing end, one more
    at the far end."""
    n, end = 0, COVER_FOUNDATION + d / 2
    for lo, hi in stretches:
        far = hi >= length - 1e-6
        run = hi - lo - (end if lo <= 1e-6 else 0) - (end if far else 0)
        n += max(0, math.ceil(run / s - 1e-9)) + (1 if far else 0)
    return n


def combined(name: str, length: float, width: float, h: float, first_centre: float,
             spacing: float, column: float,
             places: dict[str, dict[str, Any]]) -> list[Bar]:  # fmt: skip
    """Bottom bars along cover to cover anchored beyond each outer column face; top bars
    anchored beyond each inner face; band bars across under each column; the rest straight."""
    c, bars = COVER_FOUNDATION, []
    centres = (first_centre, first_centre + spacing)
    room = h - 2 * c
    for key, past in (
        ("bottom_x", (centres[0] - column / 2 - c, length - centres[1] - column / 2 - c)),
        ("top_x", (centres[0] + column / 2 - c, length - centres[1] + column / 2 - c)),
    ):
        if key not in places:
            continue
        m = places[key]
        d, s = int(m["diameter_mm"]), float(m["spacing_mm"])
        need = anchorage(d) * float(m["ratio"])
        legs = (end_leg(d, past[0], need, room), end_leg(d, past[1], need, room))
        n = math.ceil((width - 2 * c - d) / s - 1e-9) + 1
        bars.append(two_legged(name, key, n, d, length - 2 * c, legs, f"{key} {past}"))
    bands: list[tuple[float, float]] = []
    lower = int(places["bottom_x"]["diameter_mm"])
    for place in ("C1", "C2"):  # the band under each column of the fixture's footing
        if place not in places:
            continue
        m = places[place]
        bands.append((float(m["u0_mm"]), float(m["u1_mm"])))
        d, s = int(m["diameter_mm"]), float(m["spacing_mm"])
        beyond = (width - column) / 2 - c
        leg = end_leg(d, beyond, anchorage(d) * float(m["ratio"]), room - lower)
        n = stretch_count([bands[-1]], length, d, s)
        bars.append(two_legged(name, "band", n, d, width - 2 * c, (leg, leg), "band"))
    if "rest_y" in places:
        m = places["rest_y"]
        d, s = int(m["diameter_mm"]), float(m["spacing_mm"])
        rest: list[tuple[float, float]] = []
        at = 0.0
        for lo, hi in sorted(bands):
            if lo > at:
                rest.append((at, lo))
            at = max(at, hi)
        if length > at:
            rest.append((at, length))
        n = stretch_count(rest, length, d, s)
        bars.append(schedule(name, "rest", n, d, "00", {"A": width - 2 * c}, ("A",), "rest"))
    return bars


def strap(name: str, pads: list[list[float]], beam: list[float], spacing: float, column: float,
          mats: dict[str, list[dict[str, Any]]],
          strap_bars: dict[str, Any]) -> list[Bar]:  # fmt: skip
    """Boundary pad: a strip under the strap (bars across B1 anchored beyond the strap's
    faces, distribution along L1); interior pad as a pad; strap bars from the boundary edge
    to the interior column's far face anchored beyond each column's inner face; links from
    50 mm past each column face."""
    c, bars = COVER_FOUNDATION, []
    (l1, b1, h1), (l2, b2, h2) = pads
    b, h = beam
    for m in mats["boundary"]:
        d, s = int(m["diameter_mm"]), float(m["spacing_mm"])
        if m["axis"] == "y":
            beyond = (b1 - b) / 2 - c
            leg = end_leg(d, beyond, anchorage(d) * float(m["ratio"]), h1 - 2 * c)
            n = math.ceil((l1 - 2 * c - d) / s - 1e-9) + 1
            bars.append(two_legged(name, "boundary", n, d, b1 - 2 * c, (leg, leg), "boundary"))
        else:
            n = math.ceil((b1 - 2 * c - d) / s - 1e-9) + 1
            bars.append(schedule(name, "dist", n, d, "00", {"A": l1 - 2 * c}, ("A",), "dist"))
    bars += pad(name, l2, b2, h2, column, mats["interior"])
    length = column / 2 + spacing + column / 2 - 2 * c
    beyond = column - c  # x1 + c/2 - cover at the boundary, c - cover at the interior
    for role in ("top", "bottom"):
        for n, d, *_layer in strap_bars[role]:  # [count, size, layer]
            leg = end_leg(int(d), beyond, anchorage(d), h - 2 * c)
            bars.append(two_legged(name, role, int(n), int(d), length, (leg, leg), role))
    if strap_bars["side_mm"]:
        d = int(strap_bars["side_mm"])
        n = 2 * int(strap_bars["side_per_face"])
        bars.append(schedule(name, "side", n, d, "00", {"A": length}, ("A",), "side"))
    s = strap_bars["link_spacing_mm"]
    if s:
        n = math.floor((spacing - 2 * column / 2 - 2 * 50) / s + 1e-9) + 1
        d = int(strap_bars["link_mm"])
        widths = [b - 2 * c] + [(b - 2 * c) / 2] * (math.ceil(strap_bars["link_legs"] / 2) - 1)
        for w in widths:
            bars.append(schedule(name, "link", n, d, "51", {"A": w, "B": h - 2 * c}, ("A", "B"),
                                 "link"))  # fmt: skip
    return bars
