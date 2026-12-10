"""Batched beam solves (spec 17 step 2a): the new paths against today's single-case `solve`.

`reactions_many` (coarse mesh: nodes only at supports and load breaks, one solve for every
source of a line) must give the reactions of `solve` (21 stations per span) to floating-point
round-off: Hermite elements with consistent loads are exact for loads varying linearly
between nodes. `solve_many` (one mesh and stiffness, each case solved on its own) must be
bit-identical to `solve`. Checked on every line of the 4-storey model, a fixed sample of 20
lines of the 15-storey model, and a transfer column and a secondary beam.
"""

import time

import pytest

from analysis.test_takedown import transfer_frame
from engine.analysis.beam_line_analysis import LineAnalysis
from engine.analysis.beam_model import LoadCase
from engine.analysis.beam_solver import solve, solve_many
from engine.analysis.patterns import combine
from engine.analysis.takedown import takedown
from engine.codes import DesignCode, get_code
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.project import Project
from fixtures.building_4storey import build
from loads.test_self_weight import beam, empty, ok

ROUND_OFF = 1e-9  # of the source's largest reaction


def code_of(project: Project) -> DesignCode:
    return get_code(project.settings.code, project.settings.code_settings())


def assert_reactions_match_solve(lines: tuple[LineAnalysis, ...]) -> int:
    checked = 0
    for line in lines:
        for source in line.sources:
            old = solve(line.model, LoadCase(source.key, line.loads[source.key])).reactions
            scale = max(abs(r.force_N) for r in old) or 1.0
            held = [i for i, s in enumerate(line.line.supports) if s.support != "free"]
            new = [
                next(r for r in line.reactions[i].by_source if r.source.key == source.key)
                for i in held
            ]
            for i, r in zip(held, new, strict=True):
                assert r.continuous_N == pytest.approx(old[i].force_N, abs=ROUND_OFF * scale)
            checked += 1
    return checked


def test_four_storey_reactions_equal_the_single_case_solve() -> None:
    project = build()
    assert assert_reactions_match_solve(takedown(project, code_of(project)).lines) > 100


def sample(lines: tuple[LineAnalysis, ...]) -> tuple[LineAnalysis, ...]:
    """A fixed sample of 20 lines: 4 per storey on 5 storeys spread over the height."""
    by_storey: dict[str, list[LineAnalysis]] = {}
    for line in lines:
        by_storey.setdefault(line.line.storey_id, []).append(line)
    chosen = []
    for storey in ("S1", "S4", "S8", "S11", "S15"):
        on = sorted(by_storey[storey], key=lambda a: a.line.id)
        chosen += [on[0], on[len(on) // 3], on[2 * len(on) // 3], on[-1]]
    return tuple(chosen)


def test_fifteen_storey_sample_reactions_equal_the_single_case_solve(
    building_15storey: Project,
) -> None:
    lines = takedown(building_15storey, code_of(building_15storey)).lines
    assert len(lines) == 210
    chosen = sample(lines)
    assert len(chosen) == 20
    assert assert_reactions_match_solve(chosen) > 100


def test_transfer_and_secondary_reactions_equal_the_single_case_solve() -> None:
    # transfer: a column on S2 at the mid-span of a 12 m primary on S1 (its loads arrive
    # as point loads); secondary: a beam from the primary's mid-span to a column
    transfer = transfer_frame()
    secondary = ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1"))
    secondary = ok(cmd.add_column(secondary, PlanPoint(12000, 0), "S1"))
    secondary = ok(cmd.add_column(secondary, PlanPoint(6000, 4500), "S1"))
    secondary = beam(beam(secondary, 0, 0, 12000, 0), 6000, 0, 6000, 4500)
    secondary = ok(load_cmd.set_load_types(secondary, ["dead", "superimposed_dead", "imposed"]))
    secondary = ok(load_cmd.add_line_loads(secondary, ["B2"], "superimposed_dead", 10))
    for project in (transfer, secondary):
        lines = takedown(project, code_of(project)).lines
        assert assert_reactions_match_solve(lines) >= 3
    resting = takedown(secondary, code_of(secondary)).lines[1]
    assert {r.source.key for s in resting.reactions for r in s.by_source} >= {"L1"}


def test_pattern_cases_are_bit_identical_to_single_solves() -> None:
    project = build()
    code = code_of(project)
    for line in takedown(project, code).lines:
        p = line.patterns
        dead = LoadCase(
            "dead", tuple(x for s in line.sources if s.symbol == "gk" for x in line.loads[s.key])
        )
        imposed = LoadCase(
            "imposed", tuple(x for s in line.sources if s.symbol == "qk" for x in line.loads[s.key])
        )
        combined = [combine(dead, imposed, a) for a in p.arrangements]
        assert solve_many(line.model, combined) == tuple(solve(line.model, c) for c in combined)
        assert p.cases == tuple(solve(line.model, c) for c in combined)


@pytest.mark.timing
def test_fifteen_storey_takedown_is_under_20_s(building_15storey: Project) -> None:
    # bound 20 s (founder, 2026-12-10: best of 3 still failed 15 s under load); the target
    # stays 10 s (measured 8.5-9.4 s)
    # best of 3 (founder): one slow run on a busy machine does not fail the bound
    code = code_of(building_15storey)
    times = []
    for _ in range(3):
        started = time.perf_counter()
        takedown(building_15storey, code)
        times.append(time.perf_counter() - started)
    print(f"takedown, 15 storeys: {', '.join(f'{t:.2f}' for t in times)} s")
    assert min(times) < 20.0
