"""Bar runs of building beams (spec 25 step 1c): the 4-storey building's line B1+B2 on L1
(BS 8110 Amd 3, fcu 30, fy 460, 230 × 450 beams, 300 × 300 columns, cover 30) and the same
line with the 2 m cantilever B49 of the beam verification. Hand calculations by Claude in each
test from the founder's 1c settings: top cut-offs from the face, bottom from the centre-line,
fractions rounded up with at least 2 continuing bars, laps BS 8110 eq. 48 with ×1.4 for top bars,
end anchorage 12φ beyond the centre-line (else a 90° leg of max(P, the shortfall))."""

import math
import re
from typing import Any

import pytest

from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import output_of, with_designs
from engine.analysis.takedown import takedown
from engine.codes import get_code
from engine.design.beam_designer import design_beams
from engine.design.errors import DesignInputError
from engine.detailing import beam_runs as br
from engine.detailing.bars import parse_bars
from engine.detailing.beam_runs import BarRun, LineRuns, storey_bar_runs
from engine.model.loads import PointLoad
from engine.model.project import Project
from verification.beams_4storey import project as verification_project

LAP_GOOD_20 = 400 * 20 / (4 * 0.5 * 30**0.5)  # fs = 460/1.15 = 400, fbu = 0.5 √30: 730.3 mm


def lap(bar: float, top: bool) -> float:
    found: float = (1.4 if top else 1.0) * max(400 * bar / (4 * 0.5 * 30**0.5), 15 * bar, 300)
    return found


def designed(p: Project) -> Project:
    code = get_code(p.settings.code, p.settings.code_settings())
    t = takedown(p, code)
    out = with_designs(output_of(p, t, input_hashes(p)), design_beams(p, code, t))
    return p.model_copy(update={"results": out.results})


@pytest.fixture(scope="module")
def building() -> Project:
    return designed(verification_project("BS8110"))


@pytest.fixture(scope="module")
def cantilever() -> Project:
    return designed(verification_project("BS8110", cantilever=True))


def runs_of(p: Project, line_id: str) -> LineRuns:
    code = get_code(p.settings.code, p.settings.code_settings())
    return next(x for x in storey_bar_runs(p, code, "L1") if x.line_id == line_id)


def label(p: Project, beam: str, location: str) -> str:
    r = next(x for x in p.results if x.element_id == beam)
    design: Any = r.data["design"]
    text: str = next(s["reinforcement"] for s in design["sections"] if s["location"] == location)
    return text


def with_label(p: Project, beam: str, location: str, text: str) -> Project:
    results = []
    for r in p.results:
        if r.element_id == beam:
            data: Any = r.data.copy()
            design = dict(data["design"])
            design["sections"] = [
                {**s, "reinforcement": text} if s["location"] == location else s
                for s in design["sections"]
            ]
            r = r.model_copy(update={"data": {**data, "design": design}})
        results.append(r)
    return p.model_copy(update={"results": tuple(results)})


def find(runs: LineRuns, location: str, role: str) -> list[BarRun]:
    return [r for r in runs.runs if r.location == location and r.role == role]


def test_continuous_line_hand_calc(building: Project) -> None:
    assert label(building, "B1", "supportB") == "3Y20"
    assert label(building, "B1", "span1") == "2Y20"
    runs = runs_of(building, "B1+B2")
    assert runs.simplified
    assert [s.value for s in runs.steps[:2]] == ["met", "met"]
    # support B (x 6000, faces 5850 / 6150), Fig. 3.24: 60 % → ceil(1.8) = 2 bars to 0.25l =
    # 1500 from the faces; the other bar to max(0.15l = 900, 45φ = 900) from the faces
    long, short = find(runs, "supportB", "top")
    assert (long.count, long.x_start_mm, long.x_end_mm) == (2, 4350, 7650)
    assert (short.count, short.x_start_mm, short.x_end_mm) == (1, 4950, 7050)
    assert long.shape.code == "00" and long.shape.length_mm == 3300
    # span 1 bottom 2Y20 all continue: at end A the outer face less cover is -120; 150 - 30 =
    # 120 mm beyond the centre-line < 12φ = 240 → 90° leg max(P 190, 240 - 120) = 190; at the
    # interior support B half a tension lap past the centre-line
    (bottom,) = find(runs, "span1", "bottom")
    assert bottom.shape.code == "11" and bottom.count == 2
    assert bottom.x_start_mm == -120
    # cl. 3.12.8.13 b) (founder, step 2b): the two Y20 laps sit (230 - 2 × 40 - 4 × 20) = 70 mm
    # apart < max(75, 6φ = 120): lap × 1.4, half of it past B
    assert bottom.x_end_mm == pytest.approx(6000 + 1.4 * LAP_GOOD_20 / 2)
    assert bottom.shape.dims["B"] == 190
    # through-span top: max(2, ceil(0.2 × 3)) = 2Y20 from end A, lapped (1.4 × 730.3) onto the
    # 2 long bars at 4350
    (through,) = find(runs, "span1", "through")
    assert through.count == 2 and through.shape.bar_mm == 20
    assert through.x_end_mm == pytest.approx(4350 + 1.4 * LAP_GOOD_20)
    # links φ10 @ 300: left half 150 … 3000 → floor(2800 / 300) + 1 = 10; right half 10;
    # closed link 51: A = 230 - 60 = 170, B = 450 - 60 = 390, L = 2 × 170 + 2 × 390 + 160
    left, right = find(runs, "span1-left links", "link"), find(runs, "span1-right links", "link")
    assert left[0].count == 10 and right[0].count == 10
    assert left[0].shape.length_mm == 1280 and left[0].letter == "Y"
    assert {r.beam_id for r in runs.runs if r.location.startswith("span2")} == {"B2"}


def test_bottom_bars_are_cut_by_fig_3_24(building: Project) -> None:
    p = with_label(building, "B1", "span1", "4Y16")
    (cont, cut) = find(runs_of(p, "B1+B2"), "span1", "bottom")
    # 30 % of 4 → ceil(1.2) = 2 continue; 2 stop 0.1l = 600 from end support A and
    # 0.15l = 900 from interior support B (centre-lines)
    assert cont.count == 2 and cut.count == 2
    assert (cut.x_start_mm, cut.x_end_mm) == (600, 5100)
    assert cut.shape.code == "00"


def test_point_loads_make_every_bar_run_full_length(building: Project) -> None:
    load = PointLoad(id="LP", case_id="dead", target_id="B1", value_N=1e4, position_mm=2000)
    loads = building.loads.model_copy(update={"applied": (*building.loads.applied, load)})
    runs = runs_of(building.model_copy(update={"loads": loads}), "B1+B2")
    assert not runs.simplified and runs.steps[1].value == "not met"
    # all 3Y20 over B run over both spans to the end supports (-120 … 12120, 190 mm legs):
    # 12240 + 2 × 190 > 12 m stock, so two pieces lapped by 1.4 × 730.3 = 1022.4 mm, each
    # (12240 + 1022.4) / 2 = 6631.2 long with one leg
    first, second = find(runs, "supportB", "top")
    assert first.count == second.count == 3
    assert (first.shape.code, second.shape.code) == ("11", "11")
    assert (first.x_start_mm, second.x_end_mm) == (-120, 12120)
    assert first.x_end_mm - second.x_start_mm == pytest.approx(lap(20, top=True))
    assert first.x_end_mm - first.x_start_mm == pytest.approx((12240 + lap(20, top=True)) / 2)
    assert not find(runs, "span1", "through")


def test_cantilever_line(cantilever: Project) -> None:
    runs = runs_of(cantilever, "B1+B2+B49")
    assert runs.simplified
    text = label(cantilever, "B2", "supportC")
    bars = sum(int(n) for n in re.findall(r"(\d+)[YRHT]", text))
    tops = find(runs, "supportC", "top")
    assert sum(r.count for r in tops) == bars
    # Fig. 3.24 c): the larger fraction (0.6 back span, 0.5 cantilever) continue to the tip
    # less cover (13970) and back over the whole back span to support B (cl. 3.12.10.1)
    long = [r for r in tops if r.x_end_mm == pytest.approx(13970)]
    assert sum(r.count for r in long) == max(2, math.ceil(0.6 * bars))
    assert all(r.x_start_mm == 6000 for r in long)
    # no through-span bars beside the cantilever; the cantilever's links start 50 mm from
    # the root face (12150) and run to the tip less cover
    assert not find(runs, "span2", "through")
    (bottom,) = find(runs, "span3", "bottom")
    assert bottom.x_end_mm == 13970
    links = find(runs, "span3-left links", "link")
    assert links and links[0].x_start_mm == 12150


def test_stock_lengths_and_inputs(building: Project) -> None:
    # 20 m run, lap 1000: two pieces of (20000 + 1000) / 2 = 10500 lapping by 1000
    pieces = br.stock_pieces(0, 20000, 0, 0, 1000)
    assert [(a, b) for a, b, _, _ in pieces] == [(0, 10500), (9500, 20000)]
    assert br.stock_pieces(0, 11800, 100, 100, 1000) == [(0, 11800, 100, 100)]
    assert len(br.stock_pieces(0, 11900, 100, 100, 1000)) == 2
    keep, cut = br._split(parse_bars("3Y25 / 2Y16", "Y"), 0.3)
    assert keep == [(2, 25)] and cut == [(1, 25), (2, 16)]
    code = get_code(building.settings.code, building.settings.code_settings())
    with pytest.raises(DesignInputError, match="run Design first"):
        storey_bar_runs(building.model_copy(update={"results": ()}), code, "L1")
