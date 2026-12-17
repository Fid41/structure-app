"""Spec 25 step 2b: the 4-storey fixture's bar bending schedule (BS 8110 Amd 3) against the
independent script `bbs_hand_calc` (imports nothing from the engine), within 2 % on the total
mass and on the mass of each bar size. The glue here only reads the design's bar labels and
names them by position (line and span, panel side, corner) for the script."""

import re
from typing import Any

import pytest

from detailing.test_bbs import designed, schedule
from engine.model.elements import Beam, Column, Foundation, Slab
from engine.model.project import Project
from fixtures.building_4storey import STOREYS, XS, YS, build
from verification import bbs_hand_calc as h

TOLERANCE = 0.02


@pytest.fixture(scope="module")
def building() -> Project:
    return designed(build())


def _labels(p: Project) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    design = {
        r.element_id: r.data["design"] for r in p.results if isinstance(r.data.get("design"), dict)
    }
    xy = {n.id: (n.x_mm, n.y_mm) for n in p.nodes}
    beams = {e.id: e for e in p.elements if isinstance(e, Beam)}
    slabs = [e for e in p.elements if isinstance(e, Slab)]
    return design, xy, {"beams": beams, "slabs": slabs}


def hand_schedule(p: Project) -> list[h.Bar]:
    design, xy, el = _labels(p)
    beams, bars = el["beams"], []
    h.WARNINGS.clear()

    def ends(b: Beam) -> tuple[tuple[float, float], tuple[float, float]]:
        return xy[b.start_node], xy[b.end_node]

    for storey in STOREYS:
        here = [b for b in beams.values() if b.storey_id == storey]
        for axis, at, span in (("x", YS, 6000.0), ("y", XS, 4500.0)):
            for c in at:
                k = 1 if axis == "x" else 0
                line = sorted(
                    (b for b in here if all(pt[k] == c for pt in ends(b))),
                    key=lambda b: min(pt[1 - k] for pt in ends(b)),
                )
                labels: dict[str, str] = {}
                for b in line:
                    labels.update(
                        {s["location"]: s["reinforcement"] for s in design[b.id]["sections"]}
                    )
                bars += h.beam_line(f"{storey} {axis}={c:g}", span, labels)
        panels = [s for s in el["slabs"] if s.storey_id == storey]
        for slab in panels:
            d = design[slab.id]
            sec = {s["location"]: s["bars"] for s in d["sections"]}
            extra = {x["location"]: x["bars"] for x in d["extra_steel"]}
            pts = [pt for m in slab.boundary for pt in ends(beams[m])]
            x0, x1 = min(p_[0] for p_ in pts), max(p_[0] for p_ in pts)
            y0, y1 = min(p_[1] for p_ in pts), max(p_[1] for p_ in pts)

            def side(m: str, x0: float = x0, y0: float = y0) -> str:
                (ax, ay), (_, by) = ends(beams[m])
                if ay == by:
                    return "S" if ay == y0 else "N"
                return "W" if ax == x0 else "E"

            continuous = {
                s
                for s, ok in (("S", y0 > 0), ("N", y1 < YS[-1]), ("W", x0 > 0), ("E", x1 < XS[-1]))
                if ok
            }
            labels = {"x_span": sec["x_span"], "y_span": sec["y_span"]}
            for m in slab.boundary:
                s_ = side(m)
                if s_ in continuous:
                    labels[f"top_{s_}"] = sec[f"edge_{m}"]
                    other = next(o for o in panels if o.id != slab.id and m in o.boundary)
                    labels[f"other_{s_}"] = {
                        x["location"]: x["bars"] for x in design[other.id]["sections"]
                    }[f"edge_{m}"]
                else:
                    labels[f"nominal_{s_}"] = extra[f"edge_{m}_top"]
            for key, value in extra.items():
                if key.startswith("corner_"):
                    a, b = key.split("_")[1:]
                    labels[f"corner_{side(a)}_{side(b)}"] = value
            owns = {s for s in continuous if s in ("N", "E")}  # each shared edge once
            bars += h.slab_panel(f"{storey} {slab.id}", labels, continuous, owns)
    return bars


def by_size(rows: list[tuple[int, float]]) -> dict[int, float]:
    out: dict[int, float] = {}
    for d, kg in rows:
        out[d] = out.get(d, 0.0) + kg
    return out


def test_total_and_each_size_within_2_percent(building: Project) -> None:
    engine = schedule(building)
    hand = hand_schedule(building)
    rows = [r for r in engine.rows if r.member_type in ("beam", "slab")]
    mine = by_size([(int(r.bar_mm), r.mass_kg) for r in rows])
    theirs = by_size([(b.size, b.kg) for b in hand])
    assert set(mine) == set(theirs)
    for d in mine:
        assert mine[d] == pytest.approx(theirs[d], rel=TOLERANCE), d
    assert sum(r.mass_kg for r in rows) == pytest.approx(sum(b.kg for b in hand), rel=TOLERANCE)


def test_end_anchorage_warnings_agree(building: Project) -> None:
    engine = schedule(building)
    hand_schedule(building)
    assert len([w for w in engine.warnings if not w.startswith("C")]) == len(h.WARNINGS)


@pytest.fixture(scope="module")
def founded_building() -> Project:
    from detailing.test_column_runs import designed as designed_all
    from detailing.test_column_runs import founded

    return designed_all(founded(1800))


def hand_columns(p: Project) -> list[h.Bar]:
    design: dict[str, Any] = {
        r.element_id: r.data["design"] for r in p.results if isinstance(r.data.get("design"), dict)
    }
    bars: list[h.Bar] = []
    for e in p.elements:
        if not isinstance(e, Column):
            continue
        rows = sorted(design[e.id]["storeys"], key=lambda r: STOREYS.index(r["storey_id"]))
        lifts = [(r["bars"], r["links"]) for r in rows]
        footing = next(f for f in p.elements if isinstance(f, Foundation) and e.id in f.supports)
        fd = design[footing.id]
        mats = [float(re.findall(r"[A-Z](\d+)", fd[k])[0]) for k in ("bars_x", "bars_y")]
        bars += h.column(e.id, lifts, (fd["thickness_mm"], *mats), 1800.0)
    return bars


def test_columns_by_size_within_2_percent(founded_building: Project) -> None:
    engine = schedule(founded_building)
    rows = [r for r in engine.rows if r.member_type == "column"]
    hand = hand_columns(founded_building)
    mine = by_size([(int(r.bar_mm), r.mass_kg) for r in rows])
    theirs = by_size([(b.size, b.kg) for b in hand])
    assert set(mine) == set(theirs)
    for d in mine:
        assert mine[d] == pytest.approx(theirs[d], rel=TOLERANCE), d
    assert sum(r.total for r in rows) == sum(b.count for b in hand)


def hand_pads(p: Project) -> list[h.Bar]:
    design: dict[str, Any] = {
        r.element_id: r.data["design"] for r in p.results if isinstance(r.data.get("design"), dict)
    }
    bars: list[h.Bar] = []
    for f in p.elements:
        if isinstance(f, Foundation) and design.get(f.id, {}).get("kind") == "pad":
            d = design[f.id]
            mats = [{k: m[k] for k in m} for m in d["mats"]]
            bars += h.pad(f.id, d["length_mm"], d["width_mm"], d["thickness_mm"], 300.0, mats)
    return bars


def test_pads_by_size_within_2_percent(founded_building: Project) -> None:
    engine = schedule(founded_building)
    rows = [r for r in engine.rows if r.member_type == "foundation"]
    hand = hand_pads(founded_building)
    mine = by_size([(int(r.bar_mm), r.mass_kg) for r in rows])
    theirs = by_size([(b.size, b.kg) for b in hand])
    assert set(mine) == set(theirs)
    for d in mine:
        assert mine[d] == pytest.approx(theirs[d], rel=TOLERANCE), d
    assert sum(r.total for r in rows) == sum(b.count for b in hand)
