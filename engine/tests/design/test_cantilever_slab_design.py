"""Cantilever slabs in the building model (spec 19 step 3a-2, unit 5.2, founder decisions).

Floor: one one-way bay 4 m (x) by 10 m (y), 175 mm, SDL 1.5 / qk 2.5 kN/m², beams 230 wide;
a cantilever slab off the beam on line x = 0 (10 m long), clear projection 1500 mm, 175 mm,
SDL 1.5 / qk 2.5, γc 24 kN/m³.

Hand calcs:
- BS 8110 leff = projection + b/2 = 1500 + 115 = 1615 mm (cl. 3.4.1.4, to the support
  centre); n = 1.4 × (0.175 × 24 + 1.5) + 1.6 × 2.5 = 11.98 kN/m²;
  M = n leff²/2 = 11.98 × 1.615² / 2 = 15.623 kN·m/m.
- EC2 leff = ln + min(h/2, t/2) = 1500 + min(87.5, 115) = 1587.5 mm (VERIFY);
  n (6.10) = 1.35 × 5.7 + 1.5 × 2.5 = 11.445 kN/m²; M = 11.445 × 1.5875² / 2 = 14.421 kN·m/m.
- Back span (step 3a-3), 2.5 m back slab at 1.0 Gk = 5.7 kN/m (γG,inf 1.0 both codes):
  BS: R = 5.7 × 2.5/2 - 15.623/2.5 = 0.876 kN/m, hogging x = 2.5 - 2 × 0.876/5.7 = 2.193 m;
  EC2: R = 7.125 - 14.421/2.5 = 1.356 kN/m, x = 2.5 - 2 × 1.356/5.7 = 2.024 m;
  BS with a 3 kN/m dead tip load: M = 15.623 + 1.4 × 3 × 1.615 = 22.406 kN·m/m,
  R = 7.125 - 22.406/2.5 = -1.837 kN/m (uplift), x = L = 2.5 m. Fixes: back slab
  w ≥ 2M/L² = 7.170 → h ≥ (7.170 - 1.5)/24 = 0.236 m → 250 mm; projection: 5.99 l² + 4.2 l
  ≤ 17.8125 → l ≤ 1.409 m → projection ≤ 1294 → 1275 mm (1300 gives 17.94 > 17.81).
- Tip line load 3 kN/m on a 1.5 m cantilever: +3 × 1.5 = 4.5 kN·m/m characteristic at the
  root (founder); at ULS × 1.4 (BS) = 6.3, × 1.35 (EC2 6.10) = 6.075 kN·m/m.
"""

from typing import Any, Literal, cast

import pytest

from design.test_slab_designer import designs, floor, ids, ok
from engine.analysis.slab_distribution import distribute_slabs
from engine.analysis.takedown import takedown
from engine.codes.registry import get_code
from engine.design.slab_designer import SlabDesign, slab_rules
from engine.design.slab_strip import SlabStrip, SlabStripDesign, TipLoad, design_strip
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Beam, Slab
from engine.model.project import Project
from engine.units import kn_per_m2_to_n_per_mm2
from engine.validation.rules import validate

Code = Literal["BS8110", "EC2"]


def with_cantilever(
    code: Code = "BS8110", projection_mm: float = 1500.0, back_span_mm: float = 4000.0
) -> Project:
    project = floor(bays=1, code=code, width_mm=back_span_mm)
    beam = next(
        e
        for e in project.elements
        if isinstance(e, Beam) and _x(project, e.start_node) == _x(project, e.end_node) == 0
    )
    project = ok(
        cmd.add_cantilever_slab(
            project, "L1", beam.id, projection_mm, PlanPoint(-1000, 5000), thickness_mm=175
        )
    )
    cantilever = cantilever_id(project)
    for load_type, value in (("superimposed_dead", 1.5), ("imposed", 2.5)):
        project = ok(
            load_cmd.add_area_loads(
                project,
                [cantilever],
                load_type,  # type: ignore[arg-type]
                kn_per_m2_to_n_per_mm2(value),
            )
        )
    return project


def _x(project: Project, node: str) -> float:
    return next(n.x_mm for n in project.nodes if n.id == node)


def cantilever_id(project: Project) -> str:
    return next(e.id for e in project.elements if isinstance(e, Slab) and e.cantilever)


def back_id(project: Project) -> str:
    return next(e.id for e in project.elements if isinstance(e, Slab) and not e.cantilever)


def root(d: SlabDesign) -> float:
    return next(s.moment_kNm for s in d.sections if s.face == "hogging")


def with_tip(project: Project, value_kN_per_m: float = 3.0) -> Project:
    # 1 kN/m = 1 N/mm
    return ok(
        load_cmd.add_line_loads(
            project, [cantilever_id(project)], "dead", value_kN_per_m, "Parapet"
        )
    )


@pytest.mark.parametrize(
    ("code", "leff", "moment"), [("BS8110", 1615.0, 15.623), ("EC2", 1587.5, 14.421)]
)
def test_cantilever_effective_span_and_root_moment(code: Code, leff: float, moment: float) -> None:
    project = with_cantilever(code)
    d = designs(project)[cantilever_id(project)]
    assert d.method == "cantilever slab"
    assert ids(d)["geometry.span1.leff"] == pytest.approx(leff)
    assert root(d) == pytest.approx(moment, rel=1e-3)
    failing = {
        x.id.split(".", 2)[2] for x in d.result.steps if x.check and x.check.status == "fail"
    }
    # BS: leff/d = 1615 / 145 = 11.14 > 7 × MFt 1.52 = 10.65 (cantilever span/depth)
    assert failing == ({"deflection.span1.actual"} if code == "BS8110" else set())
    clause = next(s.clause for s in d.result.steps if s.id.endswith("geometry.span1.leff"))
    assert ("cl. 3.4.1.4" if code == "BS8110" else "cl. 5.3.2.2(1)") in clause


@pytest.mark.parametrize(("code", "factor"), [("BS8110", 1.4), ("EC2", 1.35)])
def test_tip_load_adds_its_moment_at_the_root(code: Code, factor: float) -> None:
    """A 1.5 m cantilever strip, 3 kN/m along the free edge: +4.5 kN·m/m characteristic."""
    rules = slab_rules(floor(bays=1, code=code), get_code(code))
    base = SlabStrip("S9", (1500.0,), "free", "continuous", 175, 1.5e-3, 2.5e-3, 24, 1.5e7, 25)
    tip = (TipLoad("L9", "dead", 3.0, "Parapet"),)
    bare = design_strip(base, rules)
    loaded = design_strip(SlabStrip(**{**base.__dict__, "tip_loads": tip}), rules)

    def m(d: SlabStripDesign) -> float:
        return next(s.action.moment_Nmm for s in d.sections if s.action.face == "hogging")

    assert (m(loaded) - m(bare)) / 1e6 == pytest.approx(factor * 4.5, rel=1e-6)
    step = next(s for s in loaded.result.steps if s.id == "slab.S9.loads.tip.L9")
    assert step.value == pytest.approx(3.0) and step.unit == "kN/m" and "Parapet" in step.title


def test_tip_load_on_a_cantilever_slab_is_carried_through_the_model() -> None:
    project = with_tip(with_cantilever())
    cantilever = cantilever_id(project)
    load = next(a for a in project.loads.applied if a.target_id == cantilever and a.kind == "line")
    rules = {i.rule_id for i in validate(project).issues}
    assert "SLAB_LOAD_NOT_DISTRIBUTED" not in rules
    before = root(designs(with_cantilever())[cantilever])
    d = designs(project)[cantilever]
    assert root(d) - before == pytest.approx(1.4 * 3.0 * 1.615, rel=1e-3)  # tip at leff
    assert f"loads.tip.{load.id}" in ids(d)
    (dist,) = (x for x in distribute_slabs(project, get_code("BS8110")) if x.slab_id == cantilever)
    assert any(s.id.endswith(f"tip.{load.id}") for s in dist.steps)
    # the beam carries 3 kN/m over its 10 m: 30 kN of reactions from that source
    beam = next(e for e in project.elements if isinstance(e, Slab) and e.id == cantilever)
    line = next(
        a for a in takedown(project, get_code("BS8110")).lines if beam.boundary[0] in a.line.id
    )
    total = sum(r.design_N for s in line.reactions for r in s.by_source if r.source.key == load.id)
    assert total == pytest.approx(30e3, rel=1e-6)


def test_line_loads_go_only_on_cantilever_slabs_among_slabs() -> None:
    project = with_cantilever()
    with pytest.raises(cmd.CommandError, match="not a cantilever slab"):
        load_cmd.add_line_loads(project, [back_id(project)], "dead", 3.0)
    applied = load_cmd.add_line_loads(project, [cantilever_id(project)], "dead", 3.0)
    assert applied.label == "Add dead load to 1 cantilever slab"


@pytest.mark.parametrize("code", ["BS8110", "EC2"])
def test_back_slab_carries_the_cantilever_root_moment(code: Code) -> None:
    project = with_cantilever(code)
    found = designs(project)
    cantilever, back = found[cantilever_id(project)], found[back_id(project)]
    beam = next(e.boundary[0] for e in project.elements if e.id == cantilever.slab_id)  # type: ignore[union-attr]
    location = f"edge_{beam}_cantilever"
    section = next(s for s in back.sections if s.location == location)
    assert section.face == "hogging"
    assert section.moment_kNm == pytest.approx(root(cantilever))  # full ULS, no relief
    steps = ids(back)
    assert f"detailing.{location}.note" in steps
    assert "no relief" in str(steps[f"detailing.{location}.note"])
    assert f"detailing.{location}.as_req" in steps or f"flexure.{location}.As" in steps
    assert back.result.reinforcement[location]


def test_thin_cantilever_gets_a_thickness_that_passes() -> None:
    project = with_cantilever(projection_mm=2500.0)
    cantilever = cantilever_id(project)
    project = ok(cmd.set_property(project, [cantilever], "thickness_mm", 100))
    d = designs(project)[cantilever]
    assert d.result.status == "fail"
    (thick,) = (cast(dict[str, Any], s) for s in d.suggestions_data if _field(s) == "thickness")
    action = cast(dict[str, Any], thick["action"])
    assert action["element_ids"] == [cantilever]
    fixed = ok(cmd.set_property(project, [cantilever], "thickness_mm", action["value"]))
    assert designs(fixed)[cantilever].result.status == "pass"


def _field(data: object) -> str:
    return "thickness" if isinstance(data, dict) and data.get("field") == "thickness_mm" else ""


def back_span(d: SlabDesign, key: str) -> object:
    return next(v for k, v in ids(d).items() if k.startswith("analysis.edge_") and k.endswith(key))


def back_steps(d: SlabDesign) -> list[str]:
    return [s.id for s in d.result.steps if ".analysis.edge_" in s.id]


@pytest.mark.parametrize(
    ("code", "reaction", "extent"), [("BS8110", 0.87575, 2.19272), ("EC2", 1.35644, 2.02406)]
)
def test_back_span_hand_check(code: Code, reaction: float, extent: float) -> None:
    project = with_cantilever(code, back_span_mm=2500.0)
    found = designs(project)
    back = found[back_id(project)]
    assert back_span(back, ".w_back") == pytest.approx(5.7)
    assert back_span(back, ".r_far") == pytest.approx(reaction, rel=1e-4)
    assert back_span(back, ".extent") == pytest.approx(extent, rel=1e-4)
    r_far = next(s for s in back.result.steps if s.id.endswith(".r_far"))
    assert r_far.check is not None and r_far.check.status == "pass"
    assert not back.warnings and not found[cantilever_id(project)].warnings
    far = next(
        e.id
        for e in project.elements
        if isinstance(e, Beam) and _x(project, e.start_node) == _x(project, e.end_node) == 2500
    )
    assert far in str(back_span(back, ".assumption"))


def test_uplift_fails_warns_and_suggests_fixes_that_pass() -> None:
    project = with_tip(with_cantilever(back_span_mm=2500.0))
    back, cantilever = back_id(project), cantilever_id(project)
    found = designs(project)
    d = found[back]
    assert back_span(d, ".m_root") == pytest.approx(22.406, rel=1e-4)
    assert back_span(d, ".r_far") == pytest.approx(-1.8374, rel=1e-4)
    assert back_span(d, ".extent") == pytest.approx(2.5)
    assert d.result.status == "fail"
    # Uplift has its own row; the top-steel section over the beam keeps its own status
    # (founder, spec 19 step 3b-1).
    uplift = next(s for s in d.sections if s.kind == "uplift")
    assert (uplift.location, uplift.status) == (f"edge_{beam_of(d)}_uplift", "fail")
    assert uplift.reaction_kN_per_m == pytest.approx(-1.8374, rel=1e-4)
    assert uplift.moment_kNm == pytest.approx(22.406, rel=1e-4)
    assert (uplift.d_mm, uplift.bars, uplift.as_req_mm2_per_m) == (None, None, None)
    assert top_steel(d).status == "pass" and top_steel_passes(d)
    assert any("Uplift at" in w and "takedown" in w for w in d.warnings)
    assert found[cantilever].warnings == d.warnings
    actions = {
        cast(dict[str, Any], s)["field"]: cast(dict[str, Any], s)["action"]
        for s in d.suggestions_data
    }
    assert actions["thickness_mm"] == {
        "kind": "set_property",
        "element_ids": [back],
        "field": "thickness_mm",
        "value": 250.0,
    }
    assert actions["cantilever"]["element_ids"] == [cantilever]
    assert actions["cantilever"]["value"]["projection_mm"] == 1275.0
    for field, action in actions.items():
        fixed = ok(cmd.set_property(project, action["element_ids"], field, action["value"]))
        again = designs(fixed)[back]
        step = next(s for s in again.result.steps if s.id.endswith(".r_far"))
        assert step.check is not None and step.check.status == "pass", field
        assert not again.warnings
    shorter = {"projection_mm": 1300.0, "side": actions["cantilever"]["value"]["side"]}
    still = designs(ok(cmd.set_property(project, [cantilever], "cantilever", shorter)))[back]
    assert cast(float, back_span(still, ".r_far")) < 0  # one step less fails


# --- top steel of the back slab over the beam (founder, after step 3a-3) ---------------
#
# BS 8110, 4 m back slab 175 mm, cover 25, a 40 kN/m dead tip load on the 1.5 m cantilever:
# M = 15.623 + 1.4 × 40 × 1.615 = 106.063 kN·m/m. Y16 (d = 175 - 25 - 8 = 142): the most
# Y16 gives is Y16 @ 100 = 2011 mm²/m, enough for M ≤ ~90.3 kN·m/m (z from K; at 90.5,
# K 0.1496, z 112.1, As 2018 > 2011). Y20 alone (d 140): K = 106.063e6 / (30e3 × 140²)
# = 0.180 > K' 0.156: still fails (compression steel), so Y20 is not offered.
# Thicker: 200 mm (d 167): K 0.1268, z 138.7, As 1912 ≤ 2011 → Y16 @ 100 passes.
# Shorter: 5.99 l² + 56 l ≤ 90.3 → l ≤ 1.402 m → projection ≤ 1287 → 1275 mm
# (1275: M 89.41, As 1985 passes; 1300: M 91.23, As 2040 > 2011 fails).
#
# Y20 case: back slab 200 mm, tip 45 kN/m: M = 15.623 + 1.4 × 45 × 1.615 = 117.368.
# Y16 (d 167): K 0.1403, z 134.7, As 2178 > 2011 fails. Y20 (d 165): K 0.14370,
# z = 165 × (0.5 + √(0.25 - 0.14370/0.9)) = 132.09, As = 117.368e6 / (400 × 132.09)
# = 2221 mm²/m → Y20 @ 125 (2513; @ 150 gives 2094).


def beam_of(d: SlabDesign) -> str:
    return cast(str, top_steel(d).location).removeprefix("edge_").removesuffix("_cantilever")


def top_steel(d: SlabDesign) -> Any:
    return next(s for s in d.sections if s.location.endswith("_cantilever"))


def top_steel_passes(d: SlabDesign) -> bool:
    """The top-steel section's own checks (flexure, bars, d); the uplift check shares its
    location but is a back-span check (group "analysis")."""
    location = top_steel(d).location
    own = [
        x
        for x in d.result.steps
        if x.check and x.id.split(".")[3:4] == [location] and x.group != "analysis"
    ]
    return bool(own) and all(x.check and x.check.status == "pass" for x in own)


def top_fixes(d: SlabDesign) -> dict[str, dict[str, Any]]:
    data = [cast(dict[str, Any], s) for s in d.suggestions_data]
    return {s["field"]: s for s in data if "top steel over" in s["message"]}


def with_max_bar(project: Project, max_bar_mm: float) -> Project:
    detailing = project.settings.slab_detailing.model_copy(update={"max_bar_mm": max_bar_mm})
    settings = project.settings.model_copy(update={"slab_detailing": detailing})
    return project.model_copy(update={"settings": settings})


def test_back_slab_top_steel_fixes_are_rechecked() -> None:
    project = with_tip(with_cantilever(), 40.0)
    back, cantilever = back_id(project), cantilever_id(project)
    d = designs(project)[back]
    section = top_steel(d)
    assert section.moment_kNm == pytest.approx(106.063, rel=1e-4)
    assert section.status == "fail"
    fixes = top_fixes(d)
    assert set(fixes) == {"thickness_mm", "cantilever"}  # no Y20: it does not clear it
    assert fixes["thickness_mm"]["action"] == {
        "kind": "set_property",
        "element_ids": [back],
        "field": "thickness_mm",
        "value": 200.0,
    }
    assert fixes["cantilever"]["action"]["element_ids"] == [cantilever]
    assert fixes["cantilever"]["action"]["value"]["projection_mm"] == 1275.0
    assert fixes["cantilever"]["check_ids"]  # paired with the failing top-steel steps
    for field, fix in fixes.items():
        action = fix["action"]
        fixed = ok(cmd.set_property(project, action["element_ids"], field, action["value"]))
        assert top_steel_passes(designs(fixed)[back]), field
    side = fixes["cantilever"]["action"]["value"]["side"]
    longer = ok(
        cmd.set_property(
            project, [cantilever], "cantilever", {"projection_mm": 1300.0, "side": side}
        )
    )
    assert not top_steel_passes(designs(longer)[back])
    assert not top_steel_passes(designs(with_max_bar(project, 20.0))[back])  # Y20 alone


def test_back_slab_top_steel_offers_y20_where_it_clears_it() -> None:
    base = with_cantilever()
    base = ok(cmd.set_property(base, [back_id(base)], "thickness_mm", 200.0))
    project = with_tip(base, 45.0)
    back = back_id(project)
    section = top_steel(designs(project)[back])
    assert section.moment_kNm == pytest.approx(117.368, rel=1e-4)
    assert section.status == "fail"
    fix = top_fixes(designs(project)[back])["max_bar_mm"]
    assert fix["proposed_value"] == 20.0 and "Allow Y20 slab bars" in fix["message"]
    assert fix["action"] == {
        "kind": "settings",
        "field": "slab_detailing.max_bar_mm",
        "value": 20.0,
    }
    assert not top_steel_passes(designs(project)[back])
    again = designs(with_max_bar(project, 20.0))[back]
    assert top_steel_passes(again)
    allowed = top_steel(again)
    assert allowed.d_mm == pytest.approx(165.0)
    assert allowed.as_req_mm2_per_m == pytest.approx(2221.4, rel=1e-3)
    assert allowed.bars == "Y20 @ 125"
