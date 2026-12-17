"""Footing bar runs (spec 25 step 2d-1): pads and strip footings. BS 8110 Amd 3, fcu 30,
fy 460, foundation cover 50. Hand calculations by Claude in each test:
- tension anchorage at full stress: 400 φ / (4 × 0.5 √30): Y12 437.98, Y16 584.2;
- force based: × As,req/As,prov (the stored ratio);
- Table 2: Y16 r 32, P 130, so the bend's allowance min(4 × 32, 12 × 16) = 128."""

import pytest
from pydantic import JsonValue

from design.test_strip import long_wall
from detailing.test_column_runs import designed, founded
from engine.codes import get_code
from engine.detailing import footing_runs as fr
from engine.detailing.bbs import building_schedule
from engine.detailing.shapes import scheduled
from engine.model.elements import Foundation
from engine.model.project import Project

ANCHOR_12 = 400 * 12 / (4 * 0.5 * 30**0.5)  # 437.98
ANCHOR_16 = 400 * 16 / (4 * 0.5 * 30**0.5)  # 584.2


@pytest.fixture(scope="module")
def building() -> Project:
    return designed(founded())


def mat(axis: str, d_mm: float, bar: float, s: float, ratio: float = 1.0) -> dict[str, JsonValue]:
    return {
        "axis": axis,
        "d_mm": d_mm,
        "diameter_mm": bar,
        "spacing_mm": s,
        "zone_mm": None,
        "outside_diameter_mm": None,
        "outside_spacing_mm": None,
        "ratio": ratio,
    }


def runs_of(p: Project, foundation_id: str, design: dict[str, JsonValue]) -> fr.FootingRuns:
    code = get_code(p.settings.code, p.settings.code_settings())
    f = next(e for e in p.elements if isinstance(e, Foundation) and e.id == foundation_id)
    return fr._Footing(p, code, f, design, fr._mats(design)).build()


def f1(p: Project) -> str:
    return next(e.id for e in p.elements if isinstance(e, Foundation) and "C1" in e.supports)


def test_a_designed_pad_with_a_middle_zone(building: Project) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    pad = next(r for r in fr.footing_runs(building, code) if r.foundation_id == f1(building))
    along_x = [r for r in pad.runs if r.axis == "x"]
    # 1700 square, Y12: 1700 - 100 - 12 = 1588 across; the middle 1032 @ 250 holds
    # ⌊4.128⌋ + 1 = 5 bars; each side (1588 - 4 × 250) / 2 = 294 → 1 bar @ 300
    assert [r.count for r in along_x] == [5, 2]
    # straight: (1700 - 300) / 2 - 50 = 650 ≥ 437.98 × ratio; 1700 - 100 = 1600 long
    assert all(r.shape.code == "00" and r.shape.dims["A"] == 1600 for r in along_x)
    assert "anchorage 404" in along_x[0].rule  # 437.98 × 0.9225


def test_the_outer_layer_follows_the_larger_d_and_short_bars_get_legs(building: Project) -> None:
    # pad 1000 × 1600 × 400 on C1 (300 square), Y16 @ 200 both ways, y at the larger d (outer)
    design: dict[str, JsonValue] = {
        "kind": "pad",
        "length_mm": 1000,
        "width_mm": 1600,
        "thickness_mm": 400,
        "mats": [mat("x", 340, 16, 200), mat("y", 356, 16, 200)],
    }
    r = runs_of(building, f1(building), design)
    (x,) = [run for run in r.runs if run.axis == "x"]
    (y,) = [run for run in r.runs if run.axis == "y"]
    # x: (1000 - 300) / 2 - 50 = 300 < 584.2: leg max(130, 584.2 - 300 - 128 = 156.2)
    assert x.shape.code == "21" and x.shape.dims["A"] == pytest.approx(ANCHOR_16 - 300 - 128)
    assert scheduled(x.shape).dims == {"A": 160, "B": 900, "C": 160}  # legs up, cover to cover down
    assert x.count == 9  # 1600 - 100 - 16 = 1484 → ⌈7.42⌉ + 1
    # y: (1600 - 300) / 2 - 50 = 600 ≥ 584.2: straight, 6 bars across 1000
    assert y.shape.code == "00" and y.shape.dims["A"] == 1500 and y.count == 6
    assert not r.warnings
    # 250 thick: the inner (x) layer's leg fits 250 - 100 - 16 (the outer y bar) = 134 < 156.2
    thin = runs_of(building, f1(building), {**design, "thickness_mm": 250})
    assert thin.warnings == (
        f"{f1(building)}: bars along x need a leg of 156 mm for their anchorage; "
        "only 134 mm fits in the footing",
    )
    (x,) = [run for run in thin.runs if run.axis == "x"]
    assert scheduled(x.shape).dims["A"] == 130  # capped: fits, rounded down
    # with x the outer layer (the larger d) its legs would have 250 - 100 = 150
    swapped: dict[str, JsonValue] = {
        **design,
        "thickness_mm": 250,
        "mats": [mat("x", 356, 16, 200), mat("y", 340, 16, 200)],
    }
    assert "only 150 mm fits" in runs_of(building, f1(building), swapped).warnings[0]


def test_strip_bars_per_wall_segment() -> None:
    p = long_wall(20.0)  # W1 of two 10 m segments, 200 thick
    design: dict[str, JsonValue] = {
        "kind": "strip",
        "length_mm": 1000,
        "width_mm": 1550,
        "thickness_mm": 300,
        "mats": [mat("y", 244, 12, 200, 0.9), mat("x", 232, 10, 250)],
    }
    r = runs_of(p, "F1", design)
    across = [x for x in r.runs if x.role == "bottom"]
    along = [x for x in r.runs if x.role == "distribution"]
    # per segment 10000 + 1550 = 11550 long (B/2 past each node); across: (1550 - 200) / 2
    # - 50 = 625 ≥ 437.98 × 0.9 = 394.2, straight 1450; 11550 - 100 - 12 = 11438 → 58 + 1
    assert [(x.count, x.shape.code, x.shape.dims["A"]) for x in across] == [(59, "00", 1450)] * 2
    # distribution Y10 @ 250: 1550 - 100 - 10 = 1440 → ⌈5.76⌉ + 1 = 7, 11450 long (one piece)
    assert [(x.count, x.shape.dims["A"]) for x in along] == [(7, 11450)] * 2


def test_footings_join_the_schedule(building: Project) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    s = building_schedule(building, code)
    rows = [r for r in s.rows if r.member_type == "foundation"]
    assert rows[0].mark == "F01" and rows[0].member == "F1, F3, F7, F9 (Foundations)"
    assert s.mass_by_storey_kg[0][0] == "Foundations"
    assert s.mass_by_storey_kg[0][1] == pytest.approx(sum(r.mass_kg for r in rows))
