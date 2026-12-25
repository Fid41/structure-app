"""Slabs in the building model (spec 19 step 3a-1, unit 5.2).

The 4-storey building (2 × 6 m by 2 × 4.5 m bays, 150 mm two-way slabs, SDL 1.5, qk 2.5
kN/m²) and one-storey floors built here: one row of bays 4 m wide (lx) and 10 m long, so
one-way slabs span x and chain across the shared beams on lines x = 4000, 8000, ….
"""

import itertools
from dataclasses import replace
from typing import Literal

import pytest

from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import analysis_output, with_designs
from engine.codes.registry import get_code
from engine.codes.shared import two_way_coefficients as tw
from engine.design.slab_designer import SlabDesign, design_slabs, slab_rules
from engine.design.slab_strip import SlabStrip, design_strip
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Beam, Slab
from engine.model.geometry import Storey
from engine.model.project import Project, new_project, revalidated
from engine.model.settings import ProjectSettings, SlabDetailing
from engine.units import kn_per_m2_to_n_per_mm2
from fixtures.building_4storey import build
from model.sample import CREATED

SDL, QK = 1.5, 2.5


def ok(applied: cmd.Applied) -> Project:
    return revalidated(applied.project)


def floor(
    bays: int = 3,
    thickness: tuple[int, ...] = (),
    slab_type: str = "one_way",
    code: Literal["BS8110", "EC2"] = "BS8110",
    width_mm: float = 4000.0,
    length_mm: float = 10000.0,
) -> Project:
    """One storey, bays of `width_mm` (x) by `length_mm` (y), columns at every corner."""
    settings = ProjectSettings(name="Floor", code=code, concrete_unit_weight_kN_per_m3=24)
    storey = Storey(id="L1", name="L1", level_mm=0, height_mm=3000)
    project = new_project(settings, CREATED).model_copy(update={"storeys": (storey,)})
    xs = [i * width_mm for i in range(bays + 1)]
    for x in xs:
        for y in (0.0, length_mm):
            project = ok(cmd.add_column(project, PlanPoint(x, y), "L1", "L1", 300, 300))
    for x0, x1 in itertools.pairwise(xs):
        for y in (0.0, length_mm):
            project = ok(cmd.add_beam(project, "L1", PlanPoint(x0, y), PlanPoint(x1, y)))
    for x in xs:
        project = ok(cmd.add_beam(project, "L1", PlanPoint(x, 0), PlanPoint(x, length_mm)))
    for k in range(bays):
        h = thickness[k] if k < len(thickness) else 175
        at = PlanPoint(xs[k] + width_mm / 2, length_mm / 2)
        project = ok(cmd.add_slab(project, "L1", thickness_mm=h, at=at, slab_type=slab_type))  # type: ignore[arg-type]
    slabs = [e.id for e in project.elements if isinstance(e, Slab)]
    project = ok(load_cmd.set_load_types(project, ["dead", "superimposed_dead", "imposed"]))
    for load_type, value in (("superimposed_dead", SDL), ("imposed", QK)):
        project = ok(
            load_cmd.add_area_loads(project, slabs, load_type, kn_per_m2_to_n_per_mm2(value))  # type: ignore[arg-type]
        )
    return project


def designs(project: Project) -> dict[str, SlabDesign]:
    code = get_code(project.settings.code, project.settings.code_settings())
    return {d.slab_id: d for d in design_slabs(project, code)}


def ids(d: SlabDesign) -> dict[str, object]:
    return {s.id.split(".", 2)[2]: s.value for s in d.result.steps}


@pytest.mark.parametrize("code", ["BS8110", "EC2"])
def test_every_slab_of_the_4_storey_building_designs_as_a_two_way_panel(
    code: Literal["BS8110", "EC2"],
) -> None:
    project = build(ProjectSettings(name="B", code=code, concrete_unit_weight_kN_per_m3=24))
    found = designs(project)
    assert len(found) == 16
    for d in found.values():
        assert d.result.status == "pass", d.slab_id
        assert d.method == "two-way panel"
        assert {s.location for s in d.sections} >= {"x_span", "y_span"}
        assert all(s.bars and s.status == "pass" for s in d.sections)
        assert d.stored()["method"] == "two-way panel"


def test_corner_panel_inputs_from_the_model() -> None:
    """S1 at L1 (bay 0-6 m by 0-4.5 m): lx 4500, ly 6000, the edges along x = 6000 and
    y = 4500 continuous (S2 and S3 across, equal loads and spans: restrained), the outer two
    discontinuous: case 'two adjacent edges discontinuous'; n = 1.4 (0.15 × 24 + 1.5) + 1.6 ×
    2.5 = 11.14 kN/m² (gk + qk = 5.1 + 2.5 = 7.60);
    M = β n lx² with β at ly/lx 1.333 from the entered tables."""
    project = build()
    s1 = next(e for e in project.elements if isinstance(e, Slab) and e.storey_id == "L1")
    steps = ids(designs(project)[s1.id])
    assert (
        steps["analysis.method"] == "Table 3.14 restrained panel: two adjacent edges discontinuous"
    )
    n = 1.4 * (0.15 * 24 + 1.5) + 1.6 * 2.5
    assert steps["analysis.n"] == pytest.approx(n)
    assert steps["analysis.two_way.ratio"] == pytest.approx(6000 / 4500)
    assert tw.ENTERED_TABLES is not None
    beta = tw.restrained(tw.ENTERED_TABLES, "two adjacent edges discontinuous", 6000 / 4500)
    assert steps["analysis.x_span.M"] == pytest.approx(beta.bsx * n * 4.5**2, rel=1e-9)
    loads = [v for k, v in steps.items() if k.endswith(".load")]
    spans = [
        v for k, v in steps.items() if k.startswith("analysis.two_way.") and k.endswith(".span")
    ]
    assert loads == ["7.60 vs 7.60 kN/m²: met"] * 2
    assert sorted(map(str, spans)) == ["4500 vs 4500 mm: met", "6000 vs 6000 mm: met"]


def test_shared_top_steel_names_the_governing_slab() -> None:
    project = build()
    found = designs(project)
    d = next(iter(found.values()))
    shared = [s for s in d.result.steps if s.id.endswith(".shared_top")]
    assert len(shared) == 2  # two continuous edges
    for s in shared:
        assert isinstance(s.value, str) and " governs: " in s.value
        assert s.check is None and s.group == "detailing"


def test_a_heavier_neighbour_governs_the_shared_top_steel() -> None:
    project = floor(bays=2, slab_type="two_way", length_mm=5000.0)
    s1, s2 = sorted(e.id for e in project.elements if isinstance(e, Slab))
    heavy = kn_per_m2_to_n_per_mm2(5.0)
    project = ok(load_cmd.add_area_loads(project, [s2], "imposed", heavy))
    shared = {k: v for k, v in ids(designs(project)[s1]).items() if k.endswith("shared_top")}
    (text,) = shared.values()
    assert isinstance(text, str) and text.startswith(f"{s2} governs:")


def test_one_way_bays_form_one_continuous_strip() -> None:
    project = floor(bays=3)
    found = designs(project)
    slabs = sorted(found)
    assert {d.method for d in found.values()} == {f"one-way strip {'+'.join(slabs)}"}
    strip = SlabStrip(
        "+".join(slabs),
        (4000.0, 4000.0, 4000.0),
        "discontinuous",
        "discontinuous",
        175.0,
        kn_per_m2_to_n_per_mm2(SDL),
        kn_per_m2_to_n_per_mm2(QK),
        24.0,
        40e6,
        25.0,
        (10.0, 12.0, 16.0),
    )
    direct = design_strip(strip, slab_rules(project, get_code("BS8110")))
    expected = {s.id: s.value for s in direct.result.steps}
    for k, slab in enumerate(slabs):
        mine = {s.id: s.value for s in found[slab].result.steps if s.id in expected}
        assert all(expected[i] == v for i, v in mine.items())
        own_span = f"slab.{strip.element_id}.flexure.span{k + 1}.M"
        assert own_span in mine
        others = {f"span{j + 1}" for j in range(3) if j != k}
        assert not any(i.split(".")[3] in others for i in mine)
        assert {s.location for s in found[slab].sections} >= {f"span{k + 1}"}


def test_chain_supports_belong_to_both_slabs_beside_them() -> None:
    found = designs(floor(bays=3))
    first, middle, last = (found[k] for k in sorted(found))

    def hogging(d: SlabDesign) -> set[str]:
        return {s.location for s in d.sections if s.face == "hogging"}

    assert hogging(first) == {"supportB"}
    assert hogging(middle) == {"supportB", "supportC"}
    assert hogging(last) == {"supportC"}
    assert not any(s.id.endswith("shared_top") for d in found.values() for s in d.result.steps)


def test_a_different_thickness_still_chains_with_constant_ei() -> None:
    """Founder rule change: one-way slabs spanning the same way chain whatever their
    thickness; the strip is solved with each span's own self-weight and constant EI."""
    found = designs(floor(bays=3, thickness=(175, 175, 200)))
    a, b, c = (found[k] for k in sorted(found))
    chain = f"one-way strip {a.slab_id}+{b.slab_id}+{c.slab_id}"
    assert a.method == b.method == c.method == chain
    steps = ids(c)
    assert not any(k.startswith("analysis.end_") for k in steps)
    assert "beam solver" in str(steps["analysis.method"])
    assert "span 3 200 mm" in str(steps["analysis.assumption.constant_ei"])
    assert steps["loads.span3.sw"] == pytest.approx(0.2 * 24)  # its own self-weight
    assert ids(a)["loads.span1.sw"] == pytest.approx(0.175 * 24)
    hogging = {s.location for s in c.sections if s.face == "hogging"}
    assert hogging == {"supportC"}  # continuous over the beam between b and c


def test_different_finishes_give_continuous_top_steel_over_the_shared_beam() -> None:
    """Two 4 m one-way bays, S2 with 2.0 kN/m² more finishes. Hand calc (BS 8110, two
    equal spans, all spans loaded governs the support): gk1 = 0.175 × 24 + 1.5 = 5.7,
    gk2 = 7.7 kN/m²; w = 1.4 gk + 1.6 × 2.5: w1 11.98, w2 14.78 kN/m²;
    M_B = (w1 + w2) L² / 16 = 26.76 × 16 / 16 = 26.76 kN·m/m (three-moment equation)."""
    project = floor(bays=2)
    s2 = sorted(e.id for e in project.elements if isinstance(e, Slab))[1]
    extra = kn_per_m2_to_n_per_mm2(2.0)
    project = ok(load_cmd.add_area_loads(project, [s2], "superimposed_dead", extra))
    found = designs(project)
    a, b = (found[k] for k in sorted(found))
    assert a.method == b.method == f"one-way strip {a.slab_id}+{b.slab_id}"
    assert ids(b)["loads.span2.gk"] == pytest.approx(7.7)
    assert ids(a)["loads.span1.gk"] == pytest.approx(5.7)
    support = next(s for s in a.sections if s.location == "supportB")
    assert support.face == "hogging"
    assert support.moment_kNm == pytest.approx(26.76, rel=1e-3)
    for d in (a, b):
        steps = ids(d)
        assert "detailing.supportB.as_req" in steps  # designed top steel at B
        assert not any(k.startswith("detailing.supportB_top") for k in steps)  # not nominal


def test_a_long_two_way_slab_is_designed_one_way_with_a_note() -> None:
    found = designs(floor(bays=1, slab_type="two_way"))
    (d,) = found.values()
    assert d.method == "one-way strip"
    assert ids(d)["analysis.one_way"] == ("ly/lx = 2.50 > 2: designed as a one-way strip across lx")


def test_an_edge_override_changes_the_panel_case() -> None:
    project = build()
    s1 = next(e for e in project.elements if isinstance(e, Slab) and e.storey_id == "L1")
    beams = {e.id: e for e in project.elements if isinstance(e, Beam)}
    on_x6000 = next(
        b
        for b in s1.boundary
        if beams[b].start_node != beams[b].end_node and _on_x(project, beams[b], 6000)
    )
    project = ok(
        cmd.set_property(
            project,
            [s1.id],
            "edge_overrides",
            [{"member_id": on_x6000, "condition": "discontinuous"}],
        )
    )
    method = ids(designs(project)[s1.id])["analysis.method"]
    assert (
        method
        == "Table 3.14 restrained panel: three edges discontinuous (one long edge continuous)"
    )


def _on_x(project: Project, beam: Beam, x: float) -> bool:
    xy = {n.id: n.x_mm for n in project.nodes}
    return xy[beam.start_node] == xy[beam.end_node] == x


def test_a_failing_slab_gets_a_thickness_suggestion_for_its_strip() -> None:
    project = floor(bays=2, thickness=(100, 100), length_mm=10000.0, width_mm=5000.0)
    found = designs(project)
    d = found[sorted(found)[0]]
    assert d.result.status == "fail"
    data = [x for x in d.suggestions_data if isinstance(x, dict) and x["field"] == "thickness_mm"]
    assert data
    action = data[0]["action"]
    assert isinstance(action, dict) and action["kind"] == "set_property"
    assert action["element_ids"] == sorted(found)
    value = action["value"]
    assert isinstance(value, float)
    thicker = project
    for slab in found:
        thicker = ok(cmd.set_property(thicker, [slab], "thickness_mm", value))
    assert {x.result.status for x in designs(thicker).values()} == {"pass"}


def test_slab_bar_sizes_follow_the_setting() -> None:
    project = floor(bays=2)
    settings = project.settings.model_copy(
        update={"slab_detailing": SlabDetailing(min_bar_mm=12, max_bar_mm=12)}
    )
    found = designs(project.model_copy(update={"settings": settings}))
    labels = {s.bars for d in found.values() for s in d.sections}
    assert labels and all(str(label).startswith("Y12 @") for label in labels)


def test_slab_detailing_setting_rules() -> None:
    assert SlabDetailing().bar_sizes_mm() == (10.0, 12.0, 16.0)
    with pytest.raises(ValueError, match="largest slab bar"):
        SlabDetailing(min_bar_mm=16, max_bar_mm=10)
    with pytest.raises(ValueError, match="smallest slab bar must be 10, 12, 16 or 20 mm"):
        SlabDetailing(min_bar_mm=14)
    # Y20 may be allowed (founder, back-slab top steel fixes); Y10-Y16 stay the default
    assert SlabDetailing(max_bar_mm=20).bar_sizes_mm() == (10.0, 12.0, 16.0, 20.0)
    old, new = ProjectSettings(), ProjectSettings(slab_detailing=SlabDetailing(max_bar_mm=12))
    assert old.design_basis() != new.design_basis()


def test_a_neighbour_marks_the_slab_and_a_chain_reads_its_far_end() -> None:
    project = floor(bays=3)
    a, b, c = sorted(e.id for e in project.elements if isinstance(e, Slab))
    before = input_hashes(project)
    load = next(x for x in project.loads.applied if x.target_id == c and x.case_id == "imposed")
    after = input_hashes(ok(load_cmd.edit_loads(project, [load.id], value=4.0e-3)))
    changed = {k for k in before if before[k] != after[k]}
    assert {a, b, c} <= changed  # a reads c through the one-way strip
    xs = {n.id: n.x_mm for n in project.nodes}
    (on_x0,) = (
        e.id
        for e in project.elements
        if isinstance(e, Beam) and xs[e.start_node] == xs[e.end_node] == 0
    )
    assert on_x0 not in changed  # the beam under a's far edge does not carry c's load


def test_ec2_floor_designs() -> None:
    found = designs(floor(bays=3, code="EC2"))
    assert {d.result.status for d in found.values()} == {"pass"}
    assert all(
        "EN 1992" in s.clause
        or "EN 1990" in s.clause
        or "founder" in s.clause
        or "Concrete Centre" in s.clause
        or "Section geometry" in s.clause
        or "self-weight" in s.clause
        or "practice" in s.clause
        or "BS EN" in s.clause
        for d in found.values()
        for s in d.result.steps
        if s.clause
    )


def test_stored_summary() -> None:
    d = next(iter(designs(floor(bays=2)).values()))
    stored = d.stored()
    assert stored["method"] == d.method
    sections = stored["sections"]
    assert isinstance(sections, list) and sections
    first = sections[0]
    assert isinstance(first, dict) and set(first) == {
        "location",
        "face",
        "moment_kNm",
        "d_mm",
        "as_req_mm2_per_m",
        "bars",
        "status",
        "kind",
        "reaction_kN_per_m",
    }
    assert replace(d, warnings=("w",)).stored()["warnings"] == ["w"]


def test_slab_designs_are_stored_with_the_run() -> None:
    project = build()
    code = get_code("BS8110", project.settings.code_settings())
    slabs = design_slabs(project, code)
    output = with_designs(analysis_output(project, code), slabs)
    by_id = {r.element_id: r for r in output.results}
    for d in slabs:
        stored = by_id[d.slab_id]
        assert (stored.status, stored.run_status) == ("pass", "pass")
        design = stored.data["design"]
        assert isinstance(design, dict) and design["method"] == "two-way panel"
        assert output.steps[d.slab_id] == d.result.steps
    column = next(r for r in output.results if r.element_id.startswith("C"))
    assert column.run_status == "not_designed"  # other elements keep their analysis


@pytest.mark.parametrize("code", ["BS8110", "EC2"])
def test_slab_moments_and_forces_are_labelled_per_metre(code: Literal["BS8110", "EC2"]) -> None:
    """A slab is designed per metre width: its moments read kN·m/m and its shears, loads on
    the strip and reactions kN/m, its steel mm²/m (label only; spec 24 step 24b)."""
    two_way = build(ProjectSettings(name="B", code=code, concrete_unit_weight_kN_per_m3=24))
    for project in (two_way, floor(bays=3)):
        for d in designs(project).values():
            units = {s.unit for s in d.result.steps}
            assert not units & {"kN·m", "kN", "mm²"}, (d.slab_id, units)
            assert {"kN·m/m", "kN/m", "mm²/m"} <= units, d.slab_id
