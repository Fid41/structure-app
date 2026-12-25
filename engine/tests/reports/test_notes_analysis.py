"""Structural Notes part d (spec 24 step 24b-1): every number printed in an element's analysis
is the stored calc step's own text."""

import re
from typing import Any

import pytest

from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.io.traces import StoredTrace
from engine.model.project import Project
from engine.reports.notes.analysis import _slenderness
from engine.reports.notes.coverage import stored
from reports.test_notes_elements import designed_run, flat, notes_book, section, texts


@pytest.fixture(scope="module")
def run() -> tuple[Project, dict[str, StoredTrace]]:
    return designed_run()


@pytest.fixture(scope="module")
def book(run: tuple[Project, dict[str, StoredTrace]]) -> bytes:
    return notes_book(run)


TITLES = {
    "S1": "S1 – Slab, L1",
    "B1": "B1 – Beam, L1",
    "C5": "C5 – Column, L1 to L4",
    "F1": "F1 – Foundation, Foundations",
}


def part_d(pages: list[str], element_id: str) -> str:
    text = section(pages, TITLES[element_id])
    return text[text.index("d. Analysis") : text.index("e. Design checks")]


def steps_of(run: tuple[Project, dict[str, StoredTrace]], element_id: str) -> list[CalcStepModel]:
    project, traces = run
    result, _ = stored(project, traces, element_id)
    return DesignResultModel.from_domain(result).steps


def test_beam_diagrams_print_in_part_d_only(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    project, _ = run
    pages = texts(book)
    whole = section(pages, TITLES["B1"])
    d = part_d(pages, "B1")
    assert "Bending moment envelope (kN·m)" in d and "Shear force envelope (kN)" in d
    assert whole.count("Bending moment envelope") == 1  # no longer repeated in part e
    data: Any = next(r for r in project.results if r.element_id == "B1").data
    design = data["design"]
    for peak in design["diagram"]["peaks"]:  # every peak label is the stored text
        assert flat(peak["label"]).split(" @ ")[0] in d, peak["label"]


def test_slab_actions_per_metre_with_their_coefficients(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    d = part_d(texts(book), "S1")
    steps = steps_of(run, "S1")
    moments = [s for s in steps if re.search(r"\.flexure\.[^.]+\.M$", s.id)]
    shears = [s for s in steps if re.search(r"\.shear\.[^.]+\.V$", s.id)]
    assert len(moments) == 4 and len(shears) == 4
    for s in moments:
        assert f"{s.value_text} kN·m/m" in d, s.id
    for s in shears:
        assert f"{s.value_text} kN/m" in d, s.id
    for title in ("Short-span moment at mid-span (βsx)", "Shear at continuous edge B3 (βvx)"):
        assert title in d
    assert "Short span (lx)" in d  # locations by the calc sheet's names


def test_column_axial_moments_and_slenderness_per_storey(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    d = part_d(texts(book), "C5")
    steps = steps_of(run, "C5")
    pattern = re.compile(r"\.actions\.[^.]+\.(Nmax|Nmin|[xy]\.M_top|[xy]\.M_bottom)$")
    actions = [s for s in steps if pattern.search(s.id)]
    assert len(actions) == 4 * 6
    for s in actions:
        assert f"{s.value_text} {s.unit_text}" in d, s.id
    # governing slenderness against the classification rule, every storey (BS 8110)
    assert d.count("le/h 6.375 about x; short (short when lex/h and ley/b < 15)") == 4
    assert d.index("L4") < d.index("L1")  # top storey first
    assert "Axial load Nmax at the bottom of each storey" in d


def test_footing_pressures_and_critical_actions(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    d = part_d(texts(book), "F1")
    steps = steps_of(run, "F1")
    for s in steps:
        if re.search(r"\.sizing\.sls\d+\.(q_max|q_min)$", s.id):
            assert s.check is not None and flat(s.check.relation_text) in d, s.id
        if re.search(r"\.pad\.[xy]\.(M|shear\.V)$", s.id):
            assert f"{s.value_text} {s.unit_text}" in d, s.id
    assert "Soil pressure (service loads)" in d
    assert "Moment at the column face, bars along x" in d


def _step(step_id: str, value: float | str, text: str, formula: str = "") -> CalcStepModel:
    return CalcStepModel(
        id=step_id,
        group="column",
        title="",
        clause="",
        formula=formula,
        substituted="",
        value=value,
        unit="-",
        check=None,
        decimals=None,
        value_text=text,
        unit_text="",
    )


def test_ec2_slenderness_takes_the_lowest_limit_of_the_axis_closest_to_it() -> None:
    p = "column.C1.design.L1"
    steps = [
        _step(f"{p}.x.lambda", 30.0, "30.0"),
        _step(f"{p}.y.lambda", 40.0, "40.0"),
        _step(f"{p}.nmax_x.x.lambda_lim", 50.0, "50.0"),
        _step(f"{p}.nmin_x.x.lambda_lim", 25.0, "25.0"),  # lowest about x: 30/25 = 1.2
        _step(f"{p}.nmax_y.y.lambda_lim", 45.0, "45.0"),  # 40/45 = 0.89
        _step(f"{p}.nmin_y.y.lambda_lim", "no limit (N ≤ 0)", "no limit (N ≤ 0)"),
    ]
    text = _slenderness({s.id: s for s in steps}, p)
    assert text == "λ 30.0 about x vs λlim 25.0: slender"


def test_bs8110_slenderness_takes_the_larger_ratio() -> None:
    p = "column.C1.design.L1"
    steps = [
        _step(f"{p}.x.ratio", 9.0, "9.000"),
        _step(f"{p}.y.ratio", 17.0, "17.000"),
        _step(f"{p}.class", "slender", "slender", "short when lex/h and ley/b < 15"),
    ]
    text = _slenderness({s.id: s for s in steps}, p)
    assert text == "le/b 17.000 about y; slender (short when lex/h and ley/b < 15)"
