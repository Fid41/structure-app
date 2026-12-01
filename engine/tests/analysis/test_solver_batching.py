"""Batched beam solves (spec 17 step 2a): the new paths against today's single-case `solve`.

`reactions_many` (coarse mesh: nodes only at supports and load breaks, one solve for every
source of a line) must give the reactions of `solve` (21 stations per span) to floating-point
round-off: Hermite elements with consistent loads are exact for loads varying linearly
between nodes. `solve_many` (one mesh and stiffness, each case solved on its own) must be
bit-identical to `solve`. Checked on every beam line of the 4- and 15-storey models.
"""

import time

import pytest

from api.test_validation_speed import building as building_15  # noqa: F401 (fixture)
from engine.analysis.beam_line_analysis import LineAnalysis
from engine.analysis.beam_model import LoadCase
from engine.analysis.beam_solver import solve, solve_many
from engine.analysis.patterns import combine
from engine.analysis.takedown import takedown
from engine.codes import DesignCode, get_code
from engine.model.project import Project
from fixtures.building_4storey import build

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


def test_fifteen_storey_reactions_equal_the_single_case_solve(
    building_15: Project,  # noqa: F811
) -> None:
    lines = takedown(building_15, code_of(building_15)).lines
    assert len(lines) == 210
    assert assert_reactions_match_solve(lines) > 1000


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


def test_fifteen_storey_takedown_is_under_10_s(building_15: Project) -> None:  # noqa: F811
    code = code_of(building_15)
    started = time.perf_counter()
    takedown(building_15, code)
    elapsed = time.perf_counter() - started
    print(f"takedown, 15 storeys: {elapsed:.2f} s")
    assert elapsed < 10.0
