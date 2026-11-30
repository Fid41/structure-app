"""Beam lines solved and reactions passed down (spec 15 step 2b), against hand calculations.

Rule (founder): per support and per load source, the reaction passed down is the larger of
the continuous (all spans loaded) and the simply supported reaction. Beams 230 × 450 on S1,
columns on S1 only; bare beam self-weight 0.23 × 0.45 × 24 = 2.484 kN/m (BS 8110 default).
"""

import pytest

from engine.analysis.beam_line_analysis import LineAnalysis
from engine.analysis.beam_model import DistributedLoad
from engine.analysis.takedown import takedown
from engine.calc_trace import CalcStep
from engine.codes import get_code
from engine.codes.base import DesignCode
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import FreeEnd, PlanPoint
from engine.model.project import Project
from loads.test_self_weight import beam, beam_at, empty, ok, two_bays


def analyse_beam_lines(project: Project, code: DesignCode) -> tuple[LineAnalysis, ...]:
    """Every storey's beam lines, as solved by the takedown (spec 15 step 3)."""
    return takedown(project, code).lines


BS = get_code("BS8110")
EC2 = get_code("EC2")
KN = 1e3
BARE_SW_kN_per_m = 0.23 * 0.45 * 24  # 2.484


def columns(project: Project, *points: tuple[float, float]) -> Project:
    for x, y in points:
        project = ok(cmd.add_column(project, PlanPoint(x, y), "S1"))
    return project


def line_load(project: Project, beam_ids: list[str], kn_per_m: float) -> Project:
    project = ok(load_cmd.set_load_types(project, ["dead", "superimposed_dead", "imposed"]))
    return ok(load_cmd.add_line_loads(project, beam_ids, "superimposed_dead", kn_per_m))


def analysis_of(project: Project, beam_id: str, code: DesignCode = BS) -> LineAnalysis:
    (result,) = [a for a in analyse_beam_lines(project, code) if beam_id in a.line.id]
    return result


def design_kN(result: LineAnalysis, source_key: str) -> list[float]:
    """Design reaction per held support from one source, kN."""
    out = []
    for support in result.reactions:
        rs = [r for r in support.by_source if r.source.key == source_key]
        out.append(rs[0].design_N / KN if rs else 0.0)
    return out


def step(result: LineAnalysis, key: str) -> CalcStep:
    (found,) = [s for s in result.steps if s.id == f"beam.{result.line.id}.loads.{key}"]
    return found


def two_spans() -> Project:
    """2 × 6 m line B1+B2 on three columns, 10 kN/m superimposed dead on both beams (L1, L2)."""
    project = columns(empty(), (0, 0), (6000, 0), (12000, 0))
    project = beam(beam(project, 0, 0, 6000, 0), 6000, 0, 12000, 0)
    return line_load(project, ["B1", "B2"], 10)


def test_two_spans_ends_take_wl_over_2_and_middle_1_25_wl() -> None:
    # w = 10 kN/m per beam, L = 6 m. Continuous: ends 3wL/8 = 22.5, middle 10wL/8 = 75.
    # Simply supported: ends wL/2 = 30, middle wL = 60 (two sources, one per beam).
    result = analysis_of(two_spans(), "B1")
    assert result.line.id == "B1+B2"
    # L1 on span 1 alone: continuous A 7/16 wL = 26.25, B 5/8 wL = 37.5, C -wL/16 = -3.75;
    # simple A 30, B 30, C 0 → design 30, 37.5, 0
    assert design_kN(result, "L1") == pytest.approx([30.0, 37.5, 0.0])
    assert design_kN(result, "L2") == pytest.approx([0.0, 37.5, 30.0])
    # both together: ends wL/2 = 30, middle 1.25wL = 75
    ends_and_middle = [
        a + b for a, b in zip(design_kN(result, "L1"), design_kN(result, "L2"), strict=True)
    ]
    assert ends_and_middle == pytest.approx([30.0, 75.0, 30.0])


def test_beam_self_weight_is_its_own_source() -> None:
    result = analysis_of(two_spans(), "B1")
    w, span = BARE_SW_kN_per_m, 6.0
    # B1 self-weight on span 1 alone, as L1: max(7/16, 1/2) wL, 5/8 wL, max(-1/16, 0)
    assert design_kN(result, "B1.self_weight") == pytest.approx([w * span / 2, 5 / 8 * w * span, 0])
    assert {s.key for s in result.sources} == {"B1.self_weight", "B2.self_weight", "L1", "L2"}


def test_reaction_step_shows_both_reactions_and_the_larger() -> None:
    result = analysis_of(two_spans(), "B1")
    a = step(result, "reaction.A.L1")
    assert a.formula == "R = max(R continuous, R simply supported)"
    assert a.substituted == "max(26.25, 30)"
    assert a.value == pytest.approx(30.0)
    assert a.clause == BS.analysis_clauses().column_loads
    assert "cl. 3.8.2.3" in a.clause


def test_sum_check_states_the_excess_per_source() -> None:
    # L1: applied 60 kN; passed 30 + 37.5 + 0 = 67.5; excess 7.5
    s = step(analysis_of(two_spans(), "B1"), "sum.L1")
    assert s.value == pytest.approx(67.5)
    assert s.check is not None
    assert s.check.limit == pytest.approx(60.0)
    assert s.check.status == "pass"
    assert s.substituted == "67.5 ≥ 60; excess 7.5 kN"


def test_point_load_on_a_single_span() -> None:
    # 6 m span, 30 kN at 2 m from B1's start: R_A = 30 × 4/6 = 20, R_B = 10 (both methods)
    project = columns(empty(), (0, 0), (6000, 0))
    project = beam(project, 0, 0, 6000, 0)
    project = ok(load_cmd.add_point_load(project, "B1", "imposed", 30 * KN, position_mm=2000))
    result = analysis_of(project, "B1")
    assert design_kN(result, "L1") == pytest.approx([20.0, 10.0])
    r = result.reactions[0].by_source
    (l1,) = [x for x in r if x.source.key == "L1"]
    assert l1.continuous_N == pytest.approx(l1.simple_N)
    assert l1.source.symbol == "qk"


def test_point_load_position_follows_a_beam_drawn_backwards() -> None:
    # B1 drawn from (6000, 0) to (0, 0): 30 kN at 2 m from its start is at x = 4 m on the line
    project = columns(empty(), (0, 0), (6000, 0))
    project = beam(project, 6000, 0, 0, 0)
    project = ok(load_cmd.add_point_load(project, "B1", "imposed", 30 * KN, position_mm=2000))
    result = analysis_of(project, "B1")
    xs = [s.x_mm for s in result.line.supports]
    by_x = dict(zip(xs, design_kN(result, "L1"), strict=True))
    # the load sits 2 m from (6000, 0): 20 kN to the column at (6000, 0)
    far = result.line.node_x_mm
    six = next(n.id for n in project.nodes if (n.x_mm, n.y_mm) == (6000, 0))
    assert by_x[far[six]] == pytest.approx(20.0)


def test_cantilever_root_takes_the_continuous_reaction() -> None:
    # 6 m span + 1.5 m cantilever, 10 kN/m on both (L1 span, L2 cantilever).
    # L2 (cantilever only): simple A 0, B 15; continuous M_B = 10 × 1.5²/2 = 11.25 kN·m,
    # A = -11.25/6 = -1.875, B = 15 + 1.875 = 16.875 → design A 0, B 16.875
    project = columns(empty(), (0, 0), (6000, 0))
    project = beam(project, 0, 0, 6000, 0)
    tip = cmd.add_beam(
        project, "S1", PlanPoint(6000, 0), FreeEnd(PlanPoint(8000, 0), 1500), 230, 450
    )
    project = line_load(ok(tip), ["B1", "B2"], 10)
    result = analysis_of(project, "B1")
    assert len(result.reactions) == 3
    assert result.reactions[2].by_source == ()  # free tip: nothing passed down
    assert design_kN(result, "L1") == pytest.approx([30.0, 30.0, 0.0])
    assert design_kN(result, "L2") == pytest.approx([0.0, 16.875, 0.0])


def test_secondary_reaction_arrives_on_the_primary_with_its_source() -> None:
    # secondary B2 4.5 m from B1's mid-span to a column, 10 kN/m (L1): 22.5 kN onto B1 at 6 m.
    # Primary B1 12 m single span: 11.25 kN to each column from L1.
    project = columns(empty(), (0, 0), (12000, 0), (6000, 4500))
    project = beam(beam(project, 0, 0, 12000, 0), 6000, 0, 6000, 4500)
    project = line_load(project, ["B2"], 10)
    lines = analyse_beam_lines(project, BS)
    assert [a.line.id for a in lines] == ["B2", "B1"]
    secondary, primary = lines
    assert design_kN(secondary, "L1") == pytest.approx([22.5, 22.5])
    assert design_kN(primary, "L1") == pytest.approx([11.25, 11.25])
    # B2's self-weight travels too: 2.484 × 4.5 / 2 onto B1, then half to each column
    assert design_kN(primary, "B2.self_weight") == pytest.approx([BARE_SW_kN_per_m * 4.5 / 4] * 2)


def test_slab_shares_are_separate_sources_and_uplift_is_not_passed_down() -> None:
    # Two 6 × 4.5 m bays with columns at the corners; bottom line B?+B? spans 2 × 6 m.
    # S1 self-weight 3.6 kN/m² on its long side: trapezoid p = 3.6 × 2.25 = 8.1 kN/m, ramps
    # 2.25 m, W = 3.6 × 8.4375 = 30.375 kN on span 1 only. Three-moment equation (hand,
    # integrated separately): M_B = 14.0603 kN·m, m = M_B/L = 2.34338 kN.
    # Continuous A = W/2 - m = 12.8441, B = W/2 + 2m = 19.8743, C = -m (uplift).
    # Simple A = B = 15.1875, C = 0 → design 15.1875, 19.8743, 0.
    project = two_bays(
        columns(empty(), (0, 0), (6000, 0), (12000, 0), (0, 4500), (6000, 4500), (12000, 4500))
    )
    bottom = beam_at(project, 0, 0, 6000, 0)
    result = analysis_of(project, bottom)
    assert design_kN(result, "S1.self_weight") == pytest.approx([15.1875, 19.8743, 0.0], abs=1e-3)
    assert design_kN(result, "S2.self_weight") == pytest.approx([0.0, 19.8743, 15.1875], abs=1e-3)
    # edge beam self-weight (b·h - b/2 · hs)·γ = 2.070 kN/m: ends wL/2 = 6.21, middle 5/8 wL
    first = result.line.beams[0].beam_id
    assert design_kN(result, f"{first}.self_weight") == pytest.approx([6.21, 7.7625, 0.0])
    # no source mixes slabs or load types
    assert all("+" not in s.key for s in result.sources)


def test_imposed_slab_load_stays_qk() -> None:
    project = two_bays(
        columns(empty(), (0, 0), (6000, 0), (12000, 0), (0, 4500), (6000, 4500), (12000, 4500))
    )
    project = ok(load_cmd.add_area_loads(project, ["S1"], "imposed", 2.5e-3))
    result = analysis_of(project, beam_at(project, 0, 0, 6000, 0))
    (q,) = [s for s in result.sources if s.load_type == "imposed"]
    assert (q.key, q.symbol) == ("S1.L1", "qk")
    # 2.5 × 8.4375 = 21.09375 kN on span 1: simple end 10.547
    assert design_kN(result, "S1.L1")[0] == pytest.approx(21.09375 / 2)


def test_patterns_use_permanent_and_variable_sums() -> None:
    result = analysis_of(two_spans(), "B1")
    # dead case = self-weight + superimposed dead (L1, L2); imposed case empty
    pieces = [x for k in ("B1.self_weight", "B2.self_weight", "L1", "L2") for x in result.loads[k]]
    assert all(isinstance(x, DistributedLoad) for x in pieces)
    dead_total = sum(
        (x.load_start_N_per_mm + x.load_end_N_per_mm) / 2 * (x.end_mm - x.start_mm)
        for x in pieces
        if isinstance(x, DistributedLoad)
    )
    assert dead_total / KN == pytest.approx((BARE_SW_kN_per_m + 10) * 12)
    assert len(result.patterns.reactions) == 3


def test_steps_have_unique_ids_clauses_and_one_source_each() -> None:
    result = analysis_of(two_spans(), "B1")
    ids = [s.id for s in result.steps]
    assert len(ids) == len(set(ids))
    assert all(s.clause.strip() for s in result.steps)
    reaction_steps = [s for s in result.steps if ".loads.reaction." in s.id]
    assert len(reaction_steps) == 4 * 3  # 4 sources × 3 supports


def test_ec2_states_its_column_load_practice() -> None:
    result = analysis_of(two_spans(), "B1", EC2)
    a = step(result, "reaction.A.L1")
    assert a.clause == EC2.analysis_clauses().column_loads
    assert "practice" in a.clause
    # the rule does not depend on the code: characteristic loads, same reactions
    assert design_kN(result, "L1") == pytest.approx([30.0, 37.5, 0.0])


def test_storey_without_beams_gives_nothing() -> None:
    project = columns(empty(), (0, 0))
    assert analyse_beam_lines(project, BS) == ()
