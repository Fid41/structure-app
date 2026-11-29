"""Slab → support distribution (spec 15 step 1), against hand calculations beside each test.

Two 6 × 4.5 m bays of 230 × 450 beams, 150 mm slabs (self-weight 0.15 × 24 = 3.6 kN/m²,
BS 8110 default unit weight), imposed 2.5 kN/m² on the left bay: w = 6.1 kN/m².
45° method (founder, both codes in v1): short side lx²/4, long side lx(2ly - lx)/4.
"""

import math
from collections.abc import Sequence

import pytest

from engine.analysis.errors import AnalysisInputError
from engine.analysis.slab_distribution import (
    MemberShare,
    SlabDistribution,
    distribute_slabs,
)
from engine.calc_trace.format import format_number
from engine.codes import get_code
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.loads import LineLoad
from engine.model.project import Project, revalidated
from engine.units import kn_per_m2_to_n_per_mm2, mm2_to_m2, n_per_mm2_to_kn_per_m2
from loads.test_self_weight import beam, beam_at, empty, ok, two_bays

BS = get_code("BS8110")
KN = 1e3


def by_slab(project: Project) -> dict[str, SlabDistribution]:
    return {d.slab_id: d for d in distribute_slabs(project, BS)}


def share(d: SlabDistribution, member: str) -> MemberShare:
    (found,) = [s for s in d.shares if s.member_id == member]
    return found


def step_value(d: SlabDistribution, key: str) -> float | str:
    (found,) = [s for s in d.steps if s.id == f"slab.{d.slab_id}.distribution.{key}"]
    return found.value


def flat(rows: Sequence[tuple[float, ...]]) -> list[float]:
    return [x for row in rows for x in row]


def loaded(project: Project) -> Project:
    return ok(load_cmd.add_area_loads(project, ["S1"], "imposed", kn_per_m2_to_n_per_mm2(2.5)))


def test_two_bay_two_way_hand_calc() -> None:
    project = loaded(two_bays(empty()))
    d = by_slab(project)["S1"]
    assert d.method == "two_way"
    assert (d.lx_mm, d.ly_mm, d.area_mm2) == pytest.approx((4500, 6000, 27e6))
    left = beam_at(project, 0, 0, 0, 4500)
    middle = beam_at(project, 6000, 0, 6000, 4500)
    bottom = beam_at(project, 0, 0, 6000, 0)
    top = beam_at(project, 0, 4500, 6000, 4500)
    # short sides: 4.5²/4 = 5.0625 m², × 6.1 = 30.88 kN; long sides: 4.5(12 - 4.5)/4 = 8.4375
    for member in (left, middle):
        assert share(d, member).shape == "triangular"
        assert share(d, member).area_mm2 == pytest.approx(5.0625e6)
        side = f"share.{member}.side{share(d, member).side + 1}"
        # per source, never added: gk 3.6 × 5.0625 = 18.225 kN, qk 2.5 × 5.0625 = 12.656 kN
        assert step_value(d, f"{side}.self_weight") == pytest.approx(18.225)
        assert step_value(d, f"{side}.L1") == pytest.approx(12.65625)
    for member in (bottom, top):
        assert share(d, member).shape == "trapezoidal"
        assert share(d, member).area_mm2 == pytest.approx(8.4375e6)
    # trapezoid on the bottom beam (start at x 0): width 0 → 2250 over 2.25 m, flat, back to 0
    widths = [
        (p.start_mm, p.end_mm, p.width_start_mm, p.width_end_mm) for p in share(d, bottom).pieces
    ]
    expected = [(0, 2250, 0, 2250), (2250, 3750, 2250, 2250), (3750, 6000, 2250, 0)]
    assert flat(widths) == pytest.approx(flat(expected))
    # sum checks per source: gk 27 × 3.6 = 97.2 kN, qk 27 × 2.5 = 67.5 kN, excess 0
    for key, total in (("self_weight", 97.2), ("L1", 67.5)):
        (check,) = [s for s in d.steps if s.id.endswith(f".sum.{key}")]
        assert check.value == pytest.approx(total)
        assert check.check is not None and check.check.status == "pass"
        assert check.check.limit == pytest.approx(total)
        assert "excess 0 kN" in check.substituted
    # the middle beam takes a triangle from each bay
    right = by_slab(project)["S2"]
    assert share(right, middle).area_mm2 == pytest.approx(5.0625e6)


def test_sources_stay_separate() -> None:
    d = by_slab(loaded(two_bays(empty())))["S1"]
    assert [(s.key, s.load_type) for s in d.sources] == [("self_weight", "dead"), ("L1", "imposed")]
    assert [s.pressure_N_per_mm2 * KN for s in d.sources] == pytest.approx([3.6, 2.5])
    assert step_value(d, "load.self_weight") == pytest.approx(3.6)
    assert step_value(d, "load.L1") == pytest.approx(2.5)
    assert not any(s.id.endswith("load.total") for s in d.steps)
    # the right bay has only its self-weight
    assert [s.key for s in by_slab(loaded(two_bays(empty())))["S2"].sources] == ["self_weight"]


def test_one_way_long_sides_uniform_short_sides_triangles() -> None:
    # 4.5 × 10 m one-way (founder): long sides lx/2 × ly = 22.5 m² each, short sides
    # lx²/4 = 5.0625 m² each; Σ 55.125 m² ≥ A 45 m², excess 10.125 m² × w
    project = empty()
    for x in (0, 10000):
        project = beam(project, x, 0, x, 4500)
    for y in (0, 4500):
        project = beam(project, 0, y, 10000, y)
    project = ok(cmd.add_slab(project, "S1", thickness_mm=150, at=PlanPoint(5000, 2000)))
    d = by_slab(project)["S1"]
    assert d.method == "one_way"
    w = 3.6
    for member in (beam_at(project, 0, 0, 10000, 0), beam_at(project, 0, 4500, 10000, 4500)):
        assert share(d, member).shape == "uniform"
        assert share(d, member).area_mm2 == pytest.approx(22.5e6)
        assert [p.width_start_mm for p in share(d, member).pieces] == pytest.approx([2250] * 3)
    for member in (beam_at(project, 0, 0, 0, 4500), beam_at(project, 10000, 0, 10000, 4500)):
        assert share(d, member).shape == "triangular"
        assert share(d, member).area_mm2 == pytest.approx(5.0625e6)
    assert step_value(d, "sum.self_weight") == pytest.approx(55.125 * w)
    (check,) = [s for s in d.steps if s.id.endswith(".sum.self_weight")]
    assert check.check is not None and check.check.status == "pass"
    assert check.check.limit == pytest.approx(45 * w)
    assert "excess 36.45 kN" in check.substituted  # 10.125 × 3.6


def test_skewed_panel_shares_equal_the_orthogonal_ones() -> None:
    project = empty()
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))

    def at(u: float, v: float) -> tuple[float, float]:
        return u * c - v * s, u * s + v * c

    corners = [at(0, 0), at(6000, 0), at(6000, 4500), at(0, 4500)]
    for a, b in zip(corners, corners[1:] + corners[:1], strict=True):
        project = beam(project, *a, *b)
    project = ok(cmd.add_slab(project, "S1", thickness_mm=150, at=PlanPoint(*at(3000, 2000))))
    d = by_slab(project)["S1"]
    assert sorted(round(x.area_mm2) for x in d.shares) == [5062500, 5062500, 8437500, 8437500]


def test_two_beams_along_one_side_share_it() -> None:
    # bottom side made of two beams meeting at x 3000: each carries half the trapezoid,
    # ∫0..2250 t dt + 750 × 2250 = 2.53125 + 1.6875 = 4.21875 m²
    project = empty()
    for x in (0, 6000):
        project = beam(project, x, 0, x, 4500)
    project = beam(project, 0, 4500, 6000, 4500)
    project = beam(project, 0, 0, 3000, 0)
    project = beam(project, 6000, 0, 3000, 0)  # drawn the other way
    project = ok(cmd.add_slab(project, "S1", thickness_mm=150, at=PlanPoint(3000, 2000)))
    d = by_slab(project)["S1"]
    for member in (beam_at(project, 0, 0, 3000, 0), beam_at(project, 6000, 0, 3000, 0)):
        assert share(d, member).area_mm2 == pytest.approx(4.21875e6)
        assert not share(d, member).whole_side
    pieces = share(d, beam_at(project, 6000, 0, 3000, 0)).pieces  # from its start at x 6000
    assert flat([(p.start_mm, p.width_start_mm) for p in pieces]) == pytest.approx(
        [0, 0, 2250, 2250]
    )
    assert step_value(d, "sum.self_weight") == pytest.approx(27 * 3.6)


def test_beam_along_a_wall_gives_the_side_to_the_wall() -> None:
    # wall W1 on line x 0 under the left beam (founder: the side's load goes to the wall)
    project = ok(cmd.add_wall(empty(), "S1", None, [PlanPoint(0, 0), PlanPoint(0, 4500)]))
    project = two_bays(project)
    d = by_slab(project)["S1"]
    wall = next(e.id for e in project.elements if e.kind == "wall")
    left_beam = beam_at(project, 0, 0, 0, 4500)
    assert left_beam not in [s.member_id for s in d.shares]
    assert share(d, wall).area_mm2 == pytest.approx(5.0625e6)
    assert step_value(d, f"assumption.along_wall.{left_beam}") == f"to {wall}"
    assert step_value(d, "sum.self_weight") == pytest.approx(27 * 3.6)


def test_wall_positions_run_along_its_polyline() -> None:
    # L-shaped wall (0, 4500) → (0, 0) → (6000, 0): the bottom side starts 4500 mm along it
    project = empty()
    project = ok(
        cmd.add_wall(project, "S1", None, [PlanPoint(0, 4500), PlanPoint(0, 0), PlanPoint(6000, 0)])
    )
    project = beam(project, 6000, 0, 6000, 4500)
    project = beam(project, 0, 4500, 6000, 4500)
    project = ok(cmd.add_slab(project, "S1", thickness_mm=150, at=PlanPoint(3000, 2000)))
    d = by_slab(project)["S1"]
    wall = next(e.id for e in project.elements if e.kind == "wall")
    shares = sorted(
        (s for s in d.shares if s.member_id == wall), key=lambda s: s.pieces[0].start_mm
    )
    assert [s.area_mm2 for s in shares] == pytest.approx([5.0625e6, 8.4375e6])
    assert [p.start_mm for p in shares[1].pieces] == pytest.approx([4500, 6750, 8250])


def test_cantilever_slab_uniform_on_its_beam() -> None:
    # 1.5 m cantilever off the bottom edge beam of the left bay: width 1500 uniform over 6 m,
    # A = 9 m², W = 3.6 × 1.5 × 6 = 32.4 kN = w × A
    project = two_bays(empty())
    edge = beam_at(project, 0, 0, 6000, 0)
    project = ok(
        cmd.add_cantilever_slab(project, "S1", edge, 1500, PlanPoint(3000, -500), thickness_mm=150)
    )
    d = next(x for x in distribute_slabs(project, BS) if x.method == "cantilever")
    (only,) = d.shares
    assert only.member_id == edge and only.shape == "uniform"
    assert flat([(p.start_mm, p.end_mm, p.width_start_mm) for p in only.pieces]) == pytest.approx(
        [0, 6000, 1500]
    )
    assert step_value(d, f"share.{edge}.side1.self_weight") == pytest.approx(32.4)
    assert step_value(d, "sum.self_weight") == pytest.approx(32.4)
    assert "no torsion" in str(next(s.formula for s in d.steps if s.id.endswith("method")))


def test_ec2_unit_weight_gives_25() -> None:
    d = next(x for x in distribute_slabs(two_bays(empty()), get_code("EC2")) if x.slab_id == "S1")
    assert step_value(d, "load.self_weight") == pytest.approx(3.75)


def test_line_loads_on_a_slab_raise() -> None:
    project = loaded(two_bays(empty()))
    extra = LineLoad(id="L9", case_id="imposed", target_id="S1", value_N_per_mm=1.0)
    project = revalidated(
        project.model_copy(
            update={
                "loads": project.loads.model_copy(
                    update={"applied": (*project.loads.applied, extra)}
                )
            }
        )
    )
    with pytest.raises(AnalysisInputError, match="S1 has a line load that analysis can't"):
        distribute_slabs(project, BS)


def test_no_step_value_mixes_load_types() -> None:
    # founder: every load step carries one source; its value is that source's pressure, or
    # that pressure × the share's area (share) or × Σ areas (sum check)
    project = ok(
        load_cmd.set_load_types(loaded(two_bays(empty())), ["dead", "superimposed_dead", "imposed"])
    )
    project = ok(
        load_cmd.add_area_loads(project, ["S1"], "superimposed_dead", kn_per_m2_to_n_per_mm2(1.5))
    )
    d = by_slab(project)["S1"]
    sources = {s.key: n_per_mm2_to_kn_per_m2(s.pressure_N_per_mm2) for s in d.sources}
    assert len(sources) == 3
    areas = {(s.member_id, s.side + 1): mm2_to_m2(s.area_mm2) for s in d.shares}
    numeric = [s for s in d.steps if s.unit in ("kN", "kN/m²")]
    assert numeric
    for s in numeric:
        parts = s.id.split(".")
        key = parts[-1]
        assert key in sources, s.id
        w = sources[key]
        if parts[3] == "load":
            assert s.value == pytest.approx(w)
        elif parts[3] == "share":
            area = areas[(parts[4], int(parts[5].removeprefix("side")))]
            assert s.value == pytest.approx(w * area)
            assert s.substituted.startswith(format_number(w))
        else:
            assert parts[3] == "sum"
            assert s.value == pytest.approx(w * sum(areas.values()))


def test_broken_panel_raises() -> None:
    # a beam across the left bay splits its panel: S1 no longer matches one panel
    project = beam(two_bays(empty()), 0, 2250, 6000, 2250)
    with pytest.raises(AnalysisInputError, match="S1: its beams and walls no longer close"):
        distribute_slabs(project, BS)


def test_irregular_panel_raises() -> None:
    project = empty()
    ring = [(0, 0), (6000, 0), (6000, 3000), (3000, 3000), (3000, 6000), (0, 6000)]
    for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
        project = beam(project, *a, *b)
    project = ok(cmd.add_slab(project, "S1", thickness_mm=150, at=PlanPoint(1000, 1000)))
    with pytest.raises(AnalysisInputError, match="irregular"):
        distribute_slabs(project, BS)


def test_every_step_has_a_clause_group_and_unique_id() -> None:
    project = loaded(two_bays(empty()))
    for d in distribute_slabs(project, BS):
        ids = [s.id for s in d.steps]
        assert len(ids) == len(set(ids))
        assert all(s.clause and s.group == "distribution" for s in d.steps)
        assert "45°" in d.steps[0].clause
