"""Footing bar runs (spec 25 step 2d-1): pads and strip footings. BS 8110 Amd 3, fcu 30,
fy 460, foundation cover 50. Hand calculations by Claude in each test:
- tension anchorage at full stress: 400 φ / (4 × 0.5 √30): Y12 437.98, Y16 584.2;
- force based: × As,req/As,prov (the stored ratio);
- Table 2: Y16 r 32, P 130, so the bend's allowance min(4 × 32, 12 × 16) = 128."""

from typing import Any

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
    stored = design.get("mats")
    return fr._Footing(
        p, code, f, design, fr._mats(stored if isinstance(stored, list) else [])
    ).build()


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


# --- combined and strap footings (spec 25 step 2d-2) ----------------------------------------
# On `test_two_column_footings`: BS 8110 Amd 3, cover 50. Combined C1 + C2 6300 × 1300 × 800,
# all Y20 @ 300; Y20 r 70, P 190 (Table 2), bend allowance min(4 × 70, 12 × 20) = 240; full
# anchorage 400 × 20 / (4 × 0.5 √30) = 730.3. Strap C4 + C5 (l 4500): beam 300 × 600, top
# 4Y25 / 4Y25, bottom 3Y25, links φ10 @ 50; Y25 r 87 → allowance min(348, 300) = 300,
# anchorage 912.9.


def two_column_runs(kind: str) -> tuple[fr.FootingRuns, dict[str, Any]]:
    from design.test_two_column_footings import designs, kind_of, two_column

    p = two_column(kind)
    f = kind_of(p, kind)
    design = designs(p, "BS8110")[f.id].stored()
    return runs_of(p, f.id, design), design


def test_combined_footing_runs() -> None:
    runs, design = two_column_runs("combined")
    assert not runs.warnings
    places = {m["place"]: m for m in design["mats"]}
    bottom = [r for r in runs.runs if r.role == "bottom" and r.axis == "along"]
    # across 1300: ⌈(1300 - 100 - 20) / 300⌉ + 1 = 5; length 6300 - 100 = 6200
    assert [r.count for r in bottom] == [5] and bottom[0].shape.dims["A"] == 6200
    # C1's outer face 7 mm from the end: -43 beyond the face, leg 730.3 × ratio + 43 - 240
    ratio = places["bottom_x"]["ratio"]
    assert bottom[0].shape.code == "11"
    assert bottom[0].shape.dims["B"] == pytest.approx(730.3 * ratio + 43 - 240, abs=0.5)
    top = [r for r in runs.runs if r.role == "top"]
    # anchored beyond each inner column face: C1 at 157 from the end, 157 + 150 - 50 = 257
    # < 730.3 × ratio: a leg 730.3 × ratio - 257 - 240 (228.3) at C1; C2 1743 ≥, straight
    assert [(r.count, r.shape.code, r.shape.dims["A"]) for r in top] == [(5, "11", 6200)]
    ratio_top = places["top_x"]["ratio"]
    assert top[0].shape.dims["B"] == pytest.approx(730.3 * ratio_top - 257 - 240, abs=0.5)
    assert "257 beyond the face < anchorage" in top[0].rule
    across = [r for r in runs.runs if r.axis == "across"]
    # bands from the stored stretches: C1 [0, 1386.9] ⌈(1386.9 - 60) / 300⌉ = 5; C2
    # [3426.9, 5886.9] ⌈8.2⌉ = 9; the rest [1386.9, 3426.9] 7 + [5886.9, 6300] ⌈1.18⌉ + 1 = 3
    assert [r.count for r in across] == [5, 9, 10]
    # band bars 1300 - 100 = 1200; (1300 - 300) / 2 - 50 = 450 beyond the face < 725.3:
    # legs max(P 190, 725.3 - 450 - 240 = 35.3) = 190
    assert across[0].shape.code == "21" and across[0].shape.dims["B"] == 1200
    assert across[0].shape.dims["A"] == 190
    assert across[2].shape.code == "00"


def test_strap_footing_runs() -> None:
    runs, design = two_column_runs("strap")
    assert not runs.warnings
    strap = [r for r in runs.runs if r.axis == "strap"]
    top = [r for r in strap if r.role == "top"]
    # 150 + 4500 + 150 - 100 = 4700 between the legs; 250 beyond each column's inner face
    # (150 + 150 - 50, 300 - 50) < 912.9: legs 912.9 - 250 - 300 = 362.9 ≤ 700 - 100. The
    # strap is 700 deep: at 600 its links would be @ 50 < 75 (practical minimum)
    assert design["beam_mm"] == [300, 700]
    assert [r.count for r in top] == [4, 3]
    assert all(r.shape.code == "21" and r.shape.dims["B"] == 4700 for r in top)
    assert top[0].shape.dims["A"] == pytest.approx(362.9, abs=0.5)
    bottom = [r for r in strap if r.role == "bottom"]
    # 4Y12, the hogging design's compression bars; legs max(P 125, 437.98 - 250 - 96)
    assert [(r.count, r.shape.bar_mm, r.shape.dims["A"]) for r in bottom] == [(4, 12, 125)]
    links = [r for r in strap if r.role == "link"]
    # from 150 + 150 + 50 = 350 to 150 + 4500 - 150 - 50 = 4450 at 75: ⌊54.7⌋ + 1 = 55
    assert [(r.count, r.shape.code, r.shape.dims["A"], r.shape.dims["B"]) for r in links] == [
        (55, "51", 200, 600)
    ]
    assert not [r for r in strap if r.role == "side"]  # 700 ≤ 750
    pads = [r for r in runs.runs if r.axis != "strap"]
    assert {r.axis for r in pads} == {
        "along",
        "boundary pad across",
        "interior pad x",
        "interior pad y",
    }
    (l1, b1, _), (l2, _, _) = design["pads"]
    boundary = next(r for r in pads if r.axis == "boundary pad across")
    assert boundary.shape.dims["A"] == b1 - 100  # across the strap under it
    assert next(r for r in pads if r.axis == "along").shape.dims["A"] == l1 - 100
    assert next(r for r in pads if r.axis == "interior pad x").shape.dims["A"] == l2 - 100


def test_combined_and_strap_bars_join_the_schedule() -> None:
    from design.test_two_column_footings import kind_of, two_column

    for kind in ("combined", "strap"):
        p = designed(two_column(kind))
        f = kind_of(p, kind)
        code = get_code(p.settings.code, p.settings.code_settings())
        rows = [r for r in building_schedule(p, code).rows if f.id in r.member.split(" (")[0]]
        expected = sum(
            r.count for x in fr.footing_runs(p, code) if x.foundation_id == f.id for r in x.runs
        )
        assert rows and sum(r.total for r in rows) == expected
        if kind == "strap":
            assert any(r.shape.code == "51" for r in rows)  # strap links


def test_a_strip_as_wide_as_its_wall_gets_straight_bars_and_a_warning() -> None:
    # the engineer's 200 mm strip under the 200 mm wall: projection 0, no cantilever, so the
    # transverse bars run straight cover to cover, 200 - 2 × 50 = 100 long (the design fails
    # its minimum-width check, design.test_strip); nothing raises
    from engine.model import commands as cmd

    narrow: JsonValue = {"length_mm": None, "width_mm": 200, "thickness_mm": None}
    p = designed(cmd.set_property(long_wall(20.0), ["F1"], "size", narrow).project)
    code = get_code(p.settings.code, p.settings.code_settings())
    (runs,) = fr.footing_runs(p, code)
    across = [x for x in runs.runs if x.role == "bottom"]
    assert across and all(
        (x.shape.code, dict(x.shape.dims)) == ("00", {"A": 100.0}) for x in across
    )
    assert all(x.rule.startswith("straight cover to cover") for x in across)
    assert runs.warnings == (
        "F1: projects 0 mm beyond W1, too little for a cantilever; transverse bars straight "
        "cover to cover at the minimum steel",
    )
    building_schedule(p, code)  # the schedule builds too
