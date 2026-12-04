"""Beams in the building model (spec 18 step 1b).

Parity: a building beam line and the quick beam fed the same spans, loads and sections give
the same design, number for number, in both codes. Flanged line: an edge beam line (L) with
a flanged sagging span and a rectangular hogging section, against a hand calc.
"""

import math

import pytest

from engine.analysis.beam_model import SupportType
from engine.analysis.takedown import takedown
from engine.calc_trace import CalcStep
from engine.calc_trace.schemas import DesignResultModel
from engine.codes import DesignCode, get_code
from engine.design.beam_designer import BeamDesign, code_inputs, design_beams
from engine.design.errors import DesignInputError
from engine.design.quick_beam import QuickBeamInput, design_quick_beam
from engine.loads import commands as load_cmd
from engine.loads.self_weight import unit_weight_kN_per_m3
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from fixtures.building_4storey import build
from loads.test_self_weight import beam_at, empty, ok

DESIGN_GROUPS = ("geometry", "flexure", "shear", "deflection", "detailing")


def with_code(project: Project, code: str) -> Project:
    data = project.settings.model_dump()
    data["code"] = code
    return project.model_copy(update={"settings": ProjectSettings.model_validate(data)})


def code_of(project: Project) -> DesignCode:
    return get_code(project.settings.code, project.settings.code_settings())


def designed(project: Project) -> dict[str, BeamDesign]:
    code = code_of(project)
    return {d.beam_id: d for d in design_beams(project, code, takedown(project, code))}


def columns(project: Project, *points: tuple[float, float]) -> Project:
    for x, y in points:
        project = ok(cmd.add_column(project, PlanPoint(x, y), "S1"))
    return project


def keyed(steps: tuple[CalcStep, ...]) -> dict[tuple[str, ...], CalcStep]:
    """Design steps by (group, location, key), without the element id."""
    out = {}
    for s in steps:
        parts = s.id.split(".")
        if len(parts) >= 5 and parts[2] in DESIGN_GROUPS:
            out[(parts[2], parts[3], *parts[4:])] = s
    return out


# --- parity with the quick beam -------------------------------------------------------------


def line_frame(code: str) -> Project:
    """Columns at x = 0, 6000, 10000; B1 (6 m) and B2 (4 m), 300 × 600, line loads."""
    project = columns(with_code(empty(), code), (0, 0), (6000, 0), (10000, 0))
    project = ok(cmd.add_beam(project, "S1", PlanPoint(0, 0), PlanPoint(6000, 0), 300, 600))
    project = ok(cmd.add_beam(project, "S1", PlanPoint(6000, 0), PlanPoint(10000, 0), 300, 600))
    project = ok(load_cmd.set_load_types(project, ["dead", "superimposed_dead", "imposed"]))
    for beam_id, sdl, qk in (("B1", 15.0, 8.0), ("B2", 10.0, 5.0)):
        project = ok(load_cmd.add_line_loads(project, [beam_id], "superimposed_dead", sdl))
        project = ok(load_cmd.add_line_loads(project, [beam_id], "imposed", qk))
    return project


@pytest.mark.parametrize("code", ["BS8110", "EC2"])
def test_building_line_equals_the_quick_beam_number_for_number(code: str) -> None:
    project = line_frame(code)
    beams = designed(project)
    design = get_code(project.settings.code, project.settings.code_settings())
    d = project.settings.beam_detailing
    quick = design_quick_beam(
        QuickBeamInput(
            element_id="Q",
            spans_mm=(6000.0, 4000.0),
            supports=(SupportType.PINNED,) * 3,
            b_mm=300.0,
            h_mm=600.0,
            flange=None,
            cover_mm=project.settings.covers.beam_mm,
            link_diameter_mm=d.link_diameter_mm,
            link_legs=d.link_legs,
            aggregate_mm=d.aggregate_mm,
            main_bar_diameter_mm=d.assumed_main_bar_mm,
            dead_udl_N_per_mm=(15.0, 10.0),
            imposed_udl_N_per_mm=(8.0, 5.0),
            point_loads=(),
            include_self_weight=True,
            concrete_unit_weight_kN_per_m3=unit_weight_kN_per_m3(project.settings, design),
            code=design,
            code_inputs=code_inputs(project),
            min_main_bar_mm=d.min_main_bar_mm,
            bar_mark=project.settings.bar_mark,
        )
    )
    expected = keyed(quick.design.steps)
    got = keyed((*beams["B1"].result.steps, *beams["B2"].result.steps))
    assert set(got) == set(expected)
    # every design number: As req/prov, bars, links, deflection allowable/actual, checks
    for key, step in expected.items():
        mine = got[key]
        assert (mine.value, mine.unit, mine.decimals, mine.substituted, mine.check) == (
            step.value,
            step.unit,
            step.decimals,
            step.substituted,
            step.check,
        ), key
    sections = {(x.location, x.kind): x for b in beams.values() for x in b.sections}
    for x in quick.sections:
        section = sections[(x.location, x.kind)]
        assert (section.design_value, section.d_mm, section.reinforcement, section.status) == (
            x.design_value,
            x.d_mm,
            x.reinforcement,
            x.status,
        )
    # utilisation: the quick beam's maximum is the larger of the two beams'
    utilisations = [DesignResultModel.from_domain(b.result).max_utilisation for b in beams.values()]
    assert max(u for u in utilisations if u is not None) == (
        DesignResultModel.from_domain(quick.design).max_utilisation
    )


# --- flanges ----------------------------------------------------------------------------------


def bays(code: str = "BS8110", depth_mm: float = 4500) -> Project:
    """Two bays (0-6000-12000 by 0-depth) of 230 × 450 beams on columns, 150 slabs."""
    pts = [(x, y) for x in (0, 6000, 12000) for y in (0, depth_mm)]
    project = columns(with_code(empty(), code), *pts)
    for x in (0, 6000, 12000):
        project = ok(cmd.add_beam(project, "S1", PlanPoint(x, 0), PlanPoint(x, depth_mm), 230, 450))
    for y in (0, depth_mm):
        for x in (0, 6000):
            project = ok(
                cmd.add_beam(project, "S1", PlanPoint(x, y), PlanPoint(x + 6000, y), 230, 450)
            )
    for x in (3000, 9000):
        project = ok(cmd.add_slab(project, "S1", thickness_mm=150, at=PlanPoint(x, 100)))
    project = ok(load_cmd.set_load_types(project, ["dead", "superimposed_dead", "imposed"]))
    slabs = [e.id for e in project.elements if e.kind == "slab"]
    return ok(load_cmd.add_area_loads(project, slabs, "imposed", 5.0e-3))


def step(design: BeamDesign, suffix: str) -> CalcStep:
    return next(s for s in design.result.steps if s.id.endswith(suffix))


def test_edge_line_flanged_sagging_and_rectangular_hogging_hand_calc() -> None:
    project = bays()
    edge = beam_at(project, 0, 0, 6000, 0)
    b = designed(project)[edge]
    # flange (BS 8110 cl. 3.4.1.5, L-beam, end span of a continuous line):
    # lz = 0.7 × 6000 = 4200; bw + lz/10 = 230 + 420 = 650;
    # actual = 230 + (4500 - 115 - 115)/2 = 230 + 2135 = 2365 → bf = 650
    assert step(b, "span1.lz").value == pytest.approx(4200.0)
    assert step(b, "span1.bf_rule").value == pytest.approx(650.0)
    assert step(b, "span1.bf_actual").value == pytest.approx(2365.0)
    assert step(b, "span1.bf").value == pytest.approx(650.0)
    # sagging: K = M/(bf d² fcu) with bf = 650; z = d(0.5 + √(0.25 - K/0.9)) ≤ 0.95 d;
    # As = M/((fy/γms) z), fy 460, γms 1.15, fcu 30 (project defaults)
    m = abs(float(step(b, "flexure.span1.M").value)) * 1e6  # kN·m → N·mm
    d = float(step(b, "geometry.span1.d").value)
    k = m / (650 * d**2 * 30)
    assert float(step(b, "flexure.span1.K").value) == pytest.approx(k, rel=1e-9)
    z = min(d * (0.5 + math.sqrt(0.25 - k / 0.9)), 0.95 * d)
    assert float(step(b, "flexure.span1.As").value) == pytest.approx(m / (460 / 1.15 * z), rel=1e-6)
    # hogging over support B: rectangular, b = bw = 230
    mh = abs(float(step(b, "flexure.supportB.M").value)) * 1e6
    dh = float(step(b, "geometry.supportB.d").value)
    kh = mh / (230 * dh**2 * 30)
    assert float(step(b, "flexure.supportB.K").value) == pytest.approx(kh, rel=1e-9)
    assert not any(s.id.endswith("supportB.bf") for s in b.result.steps)


def test_internal_line_is_a_t_beam_and_ec2_uses_bi() -> None:
    project = bays("EC2")
    inner = designed(project)[beam_at(project, 6000, 0, 6000, 4500)]
    # single span 4500, simply supported, T: l0 = 4500; bi = (6000 - 115 - 115)/2 = 2885;
    # beff,i = min(0.2 × 2885 + 450, 900, 2885) = 900; beff = 230 + 1800 = 2030
    assert [step(inner, f"span1.{k}").value for k in ("l0", "beff_1", "beff_2", "bf")] == (
        pytest.approx([4500.0, 900.0, 900.0, 2030.0])
    )


def test_flange_width_never_exceeds_half_the_clear_distance() -> None:
    # bays 1000 deep: actual = 230 + (1000 - 230)/2 = 615 < 650 by rule
    project = bays(depth_mm=1000)
    edge = designed(project)[beam_at(project, 0, 0, 6000, 0)]
    assert step(edge, "span1.bf_actual").value == pytest.approx(615.0)
    assert step(edge, "span1.bf").value == pytest.approx(615.0)


def test_cantilever_slab_is_not_a_flange_and_an_explicit_flange_wins() -> None:
    # the edge beam keeps one outstand (its back slab): an L-beam, not a T-beam
    project = bays()
    edge = beam_at(project, 0, 0, 6000, 0)
    project = ok(cmd.add_cantilever_slab(project, "S1", edge, 1500, PlanPoint(3000, -500), 150))
    b = designed(project)[edge]
    assert step(b, "span1.bf_rule").title == "Flange width by rule (L-beam)"
    assert step(b, "span1.bf").value == pytest.approx(650.0)
    flanged = ok(cmd.set_property(project, [edge], "flange", {"bf_mm": 800, "hf_mm": 120}))
    d = designed(flanged)[edge]
    assert not any(s.id.endswith(".bf") for s in d.result.steps)  # the engineer's flange
    flexure = [s for s in d.result.steps if ".flexure.span1." in s.id]
    assert any("800" in s.substituted for s in flexure)  # bf = 800 from the beam


# --- mixed sizes, d with the chosen bars, the whole building ------------------------------------


def test_a_span_of_two_beam_sizes_is_refused() -> None:
    project = columns(empty(), (0, 0), (6000, 0))
    project = ok(cmd.add_beam(project, "S1", PlanPoint(0, 0), PlanPoint(3000, 0), 230, 450))
    project = ok(cmd.add_beam(project, "S1", PlanPoint(3000, 0), PlanPoint(6000, 0), 300, 600))
    with pytest.raises(DesignInputError, match="B1 and B2 share span 1 of B1\\+B2"):
        designed(project)


def test_the_smaller_section_designs_a_support_between_two_sizes() -> None:
    project = columns(empty(), (0, 0), (6000, 0), (12000, 0))
    project = ok(cmd.add_beam(project, "S1", PlanPoint(0, 0), PlanPoint(6000, 0), 230, 450))
    project = ok(cmd.add_beam(project, "S1", PlanPoint(6000, 0), PlanPoint(12000, 0), 300, 600))
    b = designed(project)
    note = "beam.B1.geometry.supportB.smaller_section"
    for beam_id in ("B1", "B2"):  # the support's design is in both beams' traces
        ids = {s.id for s in b[beam_id].result.steps}
        assert note in ids and "beam.B1.flexure.supportB.K" in ids
    assert step(b["B1"], "geometry.supportB.d").substituted.startswith("d = 450")
    assert {x.location for x in b["B2"].sections} >= {"span2", "supportB", "span2-left"}
    assert "span1" not in {x.location for x in b["B2"].sections}


def test_d_is_recomputed_with_the_bars_chosen() -> None:
    project = build()
    b = designed(project)
    small = next(
        (d, x)
        for d in b.values()
        for x in d.sections
        if x.kind == "sagging" and x.reinforcement and not x.reinforcement.endswith("20")
    )
    design, section = small
    phi = float(section.reinforcement.split("Y")[1])
    d = step(design, f"geometry.{section.location}.d")
    assert d.value == pytest.approx(450 - 30 - 10 - phi / 2)  # not with the assumed 20 mm
    check = step(design, f"geometry.{section.location}.bar_size").check
    assert check is not None and check.status == "pass"


@pytest.mark.parametrize("code", ["BS8110", "EC2"])
def test_every_beam_of_the_4_storey_building_designs(code: str) -> None:
    project = with_code(build(), code)
    b = designed(project)
    beams = [e.id for e in project.elements if e.kind == "beam"]
    assert sorted(b) == sorted(beams) and len(beams) == 48
    # Every beam passes (spec 18 step 4): support B of the internal x lines B3+B4 on L1-L3
    # needs more than 3Y25, the most one layer of Y25 fits in a 230 web; two layers do.
    assert {i for i, d in b.items() if d.result.status != "pass"} == set()
    for d in b.values():
        assert d.sections and all(x.status == "pass" for x in d.sections)
        assert any(s.group == "loads" for s in d.result.steps)  # its line's load sources
        assert any(s.id.endswith(".bf") for s in d.result.steps)  # every beam has a slab


def test_two_layers_at_b3_support_b_hand_calc() -> None:
    """BS 8110, L1 B3+B4 support B (M 184.47 kN·m, b 230, h 450, c 30, link 10, gap 25):
    2Y25 at y = 40 + 12.5 = 52.5, 2Y20 at y = 40 + 25 + 25 + 10 = 100;
    ȳ = (981.75 × 52.5 + 628.32 × 100) / 1610.07 = 71.04, d = 378.96;
    K = 184.47e6 / (230 × 378.96² × 30) = 0.1862 > 0.156 (compression steel);
    z = d(0.5 + √(0.25 - 0.156/0.9)) = 294.41; d' = 30 + 10 + 6 = 46 (Y12);
    As' = (K - 0.156) 30 × 230 × d² / (400 (d - 46)) = 224.4;
    As = 0.156 × 30 × 230 × d² / (400 z) + As' = 1312.6 + 224.4 = 1537.0 ≤ 1610.1."""
    d = designed(build())["B3"]
    st = {s.id.split(".", 2)[2]: s for s in d.result.steps}

    def value(key: str) -> float:
        found = st[key].value
        assert isinstance(found, float)
        return found

    support = next(x for x in d.sections if x.location == "supportB")
    assert support.reinforcement == "2Y25 / 2Y20 (2 layers)"
    a1, a2 = 2 * math.pi * 25**2 / 4, 2 * math.pi * 20**2 / 4
    y = (a1 * 52.5 + a2 * 100.0) / (a1 + a2)
    assert y == pytest.approx(71.04, abs=0.01)
    assert value("geometry.supportB.d") == pytest.approx(450 - y)
    assert value("flexure.supportB.K") == pytest.approx(0.18616, rel=1e-4)
    assert value("flexure.supportB.z") == pytest.approx(294.41, rel=1e-4)
    assert value("flexure.supportB.As") == pytest.approx(1537.0, rel=1e-4)
    assert value("detailing.supportB.as_prov") == pytest.approx(a1 + a2)
    layer_gap = st["detailing.supportB.layer_gap"].check
    assert layer_gap is not None and layer_gap.status == "pass"
    assert layer_gap.limit == pytest.approx(2 * 20 / 3)


def test_building_minimum_steel_follows_table_3_25_where_the_tension_is() -> None:
    """Founder (2026-12-04), BS 8110-1 Table 3.25 (docs/verification/bs8110-tables.md), fy
    460, beams 230 × 450 (bw h = 103 500 mm²), L1 of the 4-storey building:
      over supports the slab flange is in tension (designed as bw): edge L-beam B1+B2
      0.20 % → 207.0, internal T-beam B3+B4 0.26 % → 269.1 mm² (was rectangular 0.13 %:
      134.55); at mid-span the web is in tension, bw/b < 0.4 (230/650 and 230/1070):
      0.18 % → 186.3 mm². EC2 keeps bt = bw over supports (open item)."""
    bs = designed(build())

    def as_min(beam: str, location: str, designs: dict[str, BeamDesign]) -> float:
        step = next(s for s in designs[beam].result.steps if s.id.endswith(f"{location}.as_min"))
        assert isinstance(step.value, float)
        return step.value

    assert as_min("B1", "supportB", bs) == pytest.approx(207.0)
    assert as_min("B3", "supportB", bs) == pytest.approx(269.1)
    assert as_min("B1", "span1", bs) == pytest.approx(186.3)
    assert as_min("B3", "span1", bs) == pytest.approx(186.3)
    ec2 = designed(with_code(build(), "EC2"))
    formula = next(s.formula for s in ec2["B3"].result.steps if s.id.endswith("supportB.as_min"))
    assert "bt = bw (flange in tension" in formula
