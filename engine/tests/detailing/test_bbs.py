"""Bar bending schedule (spec 25 step 2a): the 4-storey building's beams and slabs (BS 8110 Amd 3,
230 × 450 beams, cover 30 to beams and 25 to slabs). Hand calculations by Claude from the
founder's rounding rule: dimensions to 5 mm, up where a minimum governs, down where the bar fits
within the covers; ends at least P; length of each from the rounded dimensions, up to 25 mm."""

import math
from types import MappingProxyType

import pytest

from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import Designed, output_of, with_designs
from engine.analysis.takedown import takedown
from engine.codes import get_code
from engine.design.beam_designer import design_beams
from engine.design.column_designer import design_columns
from engine.design.slab_designer import design_slabs
from engine.detailing.bbs import Schedule, _member_text, building_schedule
from engine.detailing.beam_runs import storey_bar_runs
from engine.detailing.bs8666 import bend_data
from engine.detailing.shapes import ROUNDING_RULE, BarShape, scheduled, shape
from engine.model.project import Project
from fixtures.building_4storey import build


def designed(p: Project) -> Project:
    code = get_code(p.settings.code, p.settings.code_settings())
    t = takedown(p, code)
    designs: list[Designed] = [
        *design_beams(p, code, t),
        *design_slabs(p, code),
        *design_columns(p, code, t),
    ]
    out = with_designs(output_of(p, t, input_hashes(p)), designs)
    return p.model_copy(update={"results": out.results})


@pytest.fixture(scope="module")
def building() -> Project:
    return designed(build())


def schedule(p: Project, wastage: float = 0.0) -> Schedule:
    return building_schedule(p, get_code(p.settings.code, p.settings.code_settings()), wastage)


def test_rounding_senses() -> None:
    # a link fits within the covers: A 172.5 → 170, B 391 → 390 (down)
    link = scheduled(shape("51", 10, ("A", "B"), A=172.5, B=391))
    assert dict(link.dims) == {"A": 170, "B": 390}
    # 2 × 170 + 2 × 390 + max(16 × 10, 160) = 1280 → 1300
    assert link.length_mm == 1300
    # a minimum governs (curtailment, anchorage, legs): up
    bar = scheduled(shape("11", 10, (), A=1101, B=160.1))
    assert dict(bar.dims) == {"A": 1105, "B": 165}
    r = bend_data(10).radius_mm
    exact = 1105 + 165 - 0.5 * r - 10
    assert bar.length_mm == math.ceil(exact / 25) * 25
    # fit down on the straight length, the leg still up
    bar = scheduled(shape("11", 10, ("A",), A=1104, B=160.1))
    assert dict(bar.dims) == {"A": 1100, "B": 165}
    # mass follows the length of each: 0.00617 × 10² × 1.3 m
    assert link.mass_kg == pytest.approx(0.00617 * 100 * 1.3)


def test_ends_are_raised_to_p() -> None:
    p = bend_data(16).end_projection_mm
    short = BarShape("11", 16, MappingProxyType({"A": 2000.0, "B": p - 7}), 0.0)
    assert scheduled(short).dims["B"] == math.ceil(p / 5) * 5


def test_nominal_top_leg_is_rounded_up(building: Project) -> None:
    # the Y10 nominal top bar at a 230 beam: leg 365.1 - 205 = 160.1 → 165, A 880 (fit)
    rows = [r for r in schedule(building).rows if r.shape.code == "11" and r.bar_mm == 10]
    legs = {r.shape.dims["B"] for r in rows if r.shape.dims["A"] == 880}
    assert legs == {165}


def test_rows_include_links_and_slab_steel(building: Project) -> None:
    s = schedule(building)
    links = [r for r in s.rows if r.shape.code == "51" and r.member_type == "beam"]
    # 230 × 450 beams, cover 30: A = 170, B = 390 outside, 1280 → 1300
    assert links and all(dict(r.shape.dims) == {"A": 170, "B": 390} for r in links)
    assert {r.member_type for r in s.rows} == {"beam", "slab", "column"}
    for r in s.rows:
        assert r.total == r.members * r.in_each
        assert r.length_mm % 25 == 0
        assert all(v % 5 == 0 for v in r.shape.dims.values())


def test_marks_are_deterministic_and_unique_per_member_type(building: Project) -> None:
    first, second = schedule(building), schedule(building)
    assert [(r.member, r.mark) for r in first.rows] == [(r.member, r.mark) for r in second.rows]
    # the first beam mark is the bottom bar of B1 on the lowest storey
    assert first.rows[0].mark == "B01" and first.rows[0].member.startswith("B1,")
    beams = [r.mark for r in first.rows if r.member_type == "beam"]
    slabs = [r.mark for r in first.rows if r.member_type == "slab"]
    assert all(m.startswith("B") for m in beams) and all(m.startswith("S") for m in slabs)
    # one mark, one bar: the same mark never names two different bars
    bars: dict[str, tuple[object, ...]] = {}
    for r in first.rows:
        key = (r.letter, r.bar_mm, r.shape.code, tuple(r.shape.dims.items()), r.length_mm)
        assert bars.setdefault(r.mark, key) == key


def test_identical_members_are_grouped_with_their_storeys(building: Project) -> None:
    s = schedule(building)
    # every beam and slab of the building appears in exactly one group
    listed = [m for r in s.rows for m in r.member.split(" (")[0].split(", ")]
    ids = {e.id for e in building.elements if e.id[0] in "BSC"}
    assert set(listed) == ids
    group = next(r for r in s.rows if r.member.startswith("B1,"))
    assert group.member.endswith("(L1–L3)")
    assert group.members == len(group.member.split(" (")[0].split(", "))


def test_member_text() -> None:
    names = {"S1": "L1", "S2": "L2", "S3": "L3"}
    storeys = ["S1", "S2", "S3"]
    assert _member_text([("B1", "S1")], names, storeys) == "B1 (L1)"
    assert _member_text([("B1", "S1"), ("B5", "S3")], names, storeys) == "B1, B5 (L1, L3)"
    group = [("B1", "S1"), ("B13", "S2"), ("B25", "S3")]
    assert _member_text(group, names, storeys) == "B1, B13, B25 (L1–L3)"


def test_totals(building: Project) -> None:
    s = schedule(building, wastage=5)
    rows_kg = sum(r.total * 0.00617 * r.bar_mm**2 * r.length_mm / 1000 for r in s.rows)
    assert s.total_kg == pytest.approx(rows_kg)
    assert sum(kg for _, kg in s.mass_by_size_kg) == pytest.approx(s.total_kg)
    assert sum(kg for _, kg in s.mass_by_storey_kg) == pytest.approx(s.total_kg)
    assert [name for name, _ in s.mass_by_storey_kg] == ["L1", "L2", "L3", "L4"]
    assert s.total_with_wastage_t == pytest.approx(s.total_kg * 1.05 / 1000)
    assert s.rounding_rule == ROUNDING_RULE


def test_a_bar_with_one_end_at_the_cover_rounds_up_at_the_free_end(building: Project) -> None:
    # B1+B2 bottom bar: from the outer face of C1 less cover (-(150 - 30) = -120) to half a lap
    # past B, 6000 + 1.4 × 730.3 / 2 = 6511.2 (laps 70 mm apart, × 1.4): A = 6631.2 → 6635 (up)
    code = get_code(building.settings.code, building.settings.code_settings())
    line = next(x for x in storey_bar_runs(building, code, "L1") if x.line_id == "B1+B2")
    run = next(r for r in line.runs if r.role == "bottom" and r.x_start_mm == -120)
    assert run.shape.dims["A"] == pytest.approx(6631.2, abs=0.05)
    bar = scheduled(run.shape)
    assert bar.dims["A"] == 6635 and not bar.round_down
    # the cover end stays where it was: the 5 mm goes on at the free end
    assert run.x_start_mm == -(300 / 2 - 30)


def test_a_bar_cover_to_cover_rounds_down() -> None:
    bar = scheduled(shape("00", 10, ("A",), A=9951))  # cantilever distribution, cover to cover
    assert bar.dims["A"] == 9950


def test_end_anchorage_with_the_bend_allowance() -> None:
    from engine.codes.bs8110.code import BS8110
    from engine.detailing.beam_runs import end_anchorage

    rules = BS8110().simplified_curtailment("beam")
    # Y20 into a 300 column, cover 30: the bar ends 120 past the centre-line; r 70, the bend
    # starts 120 - 20 - 70 = 30 past it: 30 + min(4 × 70, 240) = 270 ≥ 240
    ok = end_anchorage(rules, 20, 120)
    assert ok.ok and ok.value == pytest.approx(270)
    # Y32: r 112, the bend starts 120 - 32 - 112 = -24: before the centre-line, fails
    bad = end_anchorage(rules, 32, 120)
    assert not bad.ok and bad.value == pytest.approx(-24)
    # (Y25, r 87: 120 - 25 - 87 = +8 past the centre-line, 8 + min(348, 300) = 308 ≥ 300;
    # the founder's example expected a failure: reported, not asserted)
