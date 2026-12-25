"""Slabs in the building model (spec 19 step 3a-1, founder decisions).

Every slab in a rectangular panel is designed from the model: two-way slabs as restrained
panels (`slab_panel`), one-way slabs (and two-way slabs with ly/lx > 2, with a note) as 1 m
strips across lx. One-way slabs spanning the same way that share a whole continuous long
edge are one continuous strip (a chain; differing loads or thicknesses are analysed span by
span); any other end is a simple support, its top steel taken from the larger of the slabs
either side. Top steel over an edge between two slabs is reported in both traces with the
slab that governs. Loads: area loads on the slab (dead and superimposed dead as gk, imposed
and roof imposed as qk) and its self-weight.

Cantilever slabs (step 3a-2) are 1 m cantilever strips over the code's effective span, with
line loads along the free edge (parapet, railing) at the tip; the back slab gets a hogging
section over the beam for the cantilever's root moment at full ULS, with no relief of its
span moments (founder). Step 3a-3 checks the back span at its favourable dead load
(`back_span`): uplift at the far support and the length of top steel into the back slab.
"""

import math
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace

from pydantic import JsonValue

from engine.analysis.calc_steps import support_label
from engine.calc_trace import CalcStep, DesignResult, Suggestion, trace
from engine.calc_trace.schemas import DesignResultModel
from engine.codes.base import DesignCode
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.slab import BS8110SlabRules
from engine.codes.bs8110.slab_two_way import BS8110PanelRules
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.codes.ec2.slab import EC2SlabRules
from engine.codes.ec2.slab_two_way import EC2PanelRules
from engine.design.back_span import PROJECTION_STEP_MM, BackSpan, check_back_span
from engine.design.errors import DesignInputError
from engine.design.slab_edges import SlabEdge, panel_case_text, storey_slab_edges
from engine.design.slab_panel import (
    TWO_WAY_MAX_RATIO,
    PanelEdge,
    PanelRules,
    SlabPanel,
    design_panel,
)
from engine.design.slab_strip import (
    MAX_SUGGESTED_THICKNESS_MM,
    THICKNESS_STEP_MM,
    MomentAction,
    SlabRules,
    SlabSection,
    SlabStrip,
    SpanLoad,
    TipLoad,
    design_strip,
    hogging_moment_Nmm,
    settle_section,
)
from engine.detailing.slab_bars import SLAB_BAR_OPTIONS_MM
from engine.loads.self_weight import unit_weight_kN_per_m3
from engine.model.cantilever_slabs import back_slab
from engine.model.cantilever_slabs import outline as cantilever_outline
from engine.model.elements import Beam, Slab
from engine.model.loads import CODE_ACTION, AreaLoad, LineLoad, load_name
from engine.model.panels import detect_panels, signed_area_mm2
from engine.model.project import NODE_MERGE_TOLERANCE_mm, Project
from engine.units import kn_per_m3_to_n_per_mm3, m_to_mm, n_per_mm2_to_kn_per_m2, nmm_to_knm

GRADE_FIELDS = {"fcu_MPa": "bs8110.fcu_MPa", "fck_MPa": "ec2.fck_MPa"}
BAR_SETTING = "slab_detailing.max_bar_mm"
CHAIN_CLAUSE = "Continuity of one-way slabs (founder rule, spec 19 step 3)"
SHARED_TOP_CLAUSE = "Top steel over a shared support: the larger of the slabs (founder rule)"
BACK_SLAB_CLAUSE = "Cantilever moment carried by the back slab (founder rule, spec 19 step 3)"
# Table 3.12 bay area of a chain: its smallest panel (founder, VERIFY)
_LOCATION = re.compile(r"(span(\d+)(-\w+)?|support([A-Z]+)(_top)?)")


@dataclass(frozen=True)
class SlabSectionSummary:
    """One row of a slab's results: a designed section (kind "section") or the back-span
    uplift check of a back slab (kind "uplift": moment = the cantilever root moment,
    reaction at the far support, no d or bars)."""

    location: str
    face: str
    moment_kNm: float  # per metre width
    d_mm: float | None
    as_req_mm2_per_m: float | None
    bars: str | None
    status: str
    kind: str = "section"
    reaction_kN_per_m: float | None = None


@dataclass(frozen=True)
class ExtraSteel:
    """Steel the design sets outside its sections (spec 25 step 1d): nominal top steel at a
    simple edge ("edge_B1_top", "supportA_top"), distribution steel ("distribution"), corner
    torsion steel ("corner_B1_B12"), each with its bars and extent (mm); a back span's top
    steel length from the beam centre-line ("edge_B3_uplift", no bars)."""

    location: str
    bars: str | None
    extent_mm: float | None


@dataclass(frozen=True)
class SlabDesign:
    slab_id: str
    method: str  # "two-way panel", "one-way strip S1+S2"
    result: DesignResult
    sections: tuple[SlabSectionSummary, ...]
    warnings: tuple[str, ...] = ()
    suggestions_data: tuple[JsonValue, ...] = ()
    edges_text: str = ""
    # characteristic area loads (kN/m²): gk incl. self-weight, the self-weight, qk
    loads_kN_per_m2: tuple[float, float, float] = (0.0, 0.0, 0.0)
    extra: tuple[ExtraSteel, ...] = ()
    edge_locations: tuple[tuple[str, str], ...] = ()  # edge key → its location in the trace
    single_load_case: bool = False

    @property
    def element_id(self) -> str:
        return self.slab_id

    def stored(self) -> dict[str, JsonValue]:
        return {
            "method": self.method,
            "edges": self.edges_text,
            "gk_kN_per_m2": self.loads_kN_per_m2[0],
            "self_weight_kN_per_m2": self.loads_kN_per_m2[1],
            "qk_kN_per_m2": self.loads_kN_per_m2[2],
            "max_utilisation": DesignResultModel.from_domain(self.result).max_utilisation,
            "sections": [
                {
                    "location": s.location,
                    "face": s.face,
                    "moment_kNm": s.moment_kNm,
                    "d_mm": s.d_mm,
                    "as_req_mm2_per_m": s.as_req_mm2_per_m,
                    "bars": s.bars,
                    "status": s.status,
                    "kind": s.kind,
                    "reaction_kN_per_m": s.reaction_kN_per_m,
                }
                for s in self.sections
            ],
            "suggestions": list(self.suggestions_data),
            "warnings": list(self.warnings),
            "extra_steel": [
                {"location": x.location, "bars": x.bars, "extent_mm": x.extent_mm}
                for x in self.extra
            ],
            "edge_locations": dict(self.edge_locations),
            "single_load_case": self.single_load_case,
        }


@dataclass(frozen=True)
class _Inputs:
    """What one slab brings: its rectangle, loads (gk besides self-weight) and edges."""

    slab: Slab
    edges: tuple[SlabEdge, ...]
    gk_N_per_mm2: float
    qk_N_per_mm2: float

    @property
    def lx_mm(self) -> float:
        return min(e.length_mm for e in self.edges)

    @property
    def ly_mm(self) -> float:
        return max(e.length_mm for e in self.edges)

    @property
    def one_way(self) -> bool:
        return self.slab.slab_type == "one_way" or self.ly_mm / self.lx_mm > TWO_WAY_MAX_RATIO


def slab_rules(project: Project, code: DesignCode) -> SlabRules:
    """The design code's one-way slab rules with the project's materials."""
    s = project.settings
    if isinstance(code, EC2):
        materials = EC2BeamMaterials(fck_MPa=s.ec2.fck_MPa, fyk_MPa=s.ec2.fyk_MPa)
        partitions = s.beam_detailing.supports_brittle_partitions
        return EC2SlabRules(code, materials, s.ec2.delta_c_dev_mm, partitions)
    if isinstance(code, BS8110):
        return BS8110SlabRules(
            code, BeamMaterials(fcu_MPa=s.bs8110.fcu_MPa, fy_MPa=s.bs8110.fy_MPa)
        )
    raise DesignInputError(f"no slab rules for {code.name}")


def panel_rules(rules: SlabRules) -> PanelRules:
    if isinstance(rules, EC2SlabRules):
        return EC2PanelRules(rules)
    if isinstance(rules, BS8110SlabRules):
        return BS8110PanelRules(rules)
    raise DesignInputError("no two-way slab rules for this code")


def edge_key(edge: SlabEdge) -> str:
    return "+".join(edge.members) or "side"


def _area_loads(project: Project) -> tuple[dict[str, float], dict[str, float]]:
    """gk (dead, superimposed dead) and qk (imposed, roof imposed) area loads per slab."""
    types = {c.id: c.load_type for c in project.loads.cases}
    gk: dict[str, float] = {}
    qk: dict[str, float] = {}
    for load in project.loads.applied:
        if isinstance(load, AreaLoad):
            action = CODE_ACTION[types[load.case_id]]
            if action in ("dead", "imposed"):
                into = gk if action == "dead" else qk
                into[load.target_id] = into.get(load.target_id, 0.0) + load.value_N_per_mm2
    return gk, qk


def _inputs(project: Project) -> dict[str, _Inputs]:
    gk, qk = _area_loads(project)
    found: dict[str, _Inputs] = {}
    for storey in project.storeys:
        edges = storey_slab_edges(project, storey.id)
        for slab in project.elements:
            if isinstance(slab, Slab) and slab.id in edges:
                found[slab.id] = _Inputs(
                    slab, edges[slab.id], gk.get(slab.id, 0.0), qk.get(slab.id, 0.0)
                )
    return found


def design_slabs(project: Project, code: DesignCode) -> tuple[SlabDesign, ...]:
    """Design every slab in a rectangular panel (two-way panels, one-way chains), then
    report the top steel over each edge shared with another slab."""
    inputs = _inputs(project)
    rules = slab_rules(project, code)
    gamma = kn_per_m3_to_n_per_mm3(unit_weight_kN_per_m3(project.settings, code))
    common = _Common(
        project.settings.covers.slab_mm,
        gamma / kn_per_m3_to_n_per_mm3(1.0),
        project.settings.slab_detailing.bar_sizes_mm(),
        project.settings.slab_detailing.assumed_bar_mm,
        project.settings.bar_mark,
    )
    designs: dict[str, _Designed] = {}
    for i in inputs.values():
        if not i.one_way:
            designs[i.slab.id] = _two_way(i, inputs, gamma, common, rules)
    done: set[str] = set()
    for i in inputs.values():
        if i.one_way and i.slab.id not in done:
            chain = _chain(i, inputs)
            done.update(c.slab.id for c, _, _ in chain)
            designs.update(_one_way(chain, common, rules))
    designs.update(_cantilevers(project, common, rules, designs, inputs))
    slabs = [e for e in project.elements if isinstance(e, Slab)]
    thickness = {e.id: e.thickness_mm for e in slabs}
    gk, qk = _area_loads(project)

    def loads(e: Slab) -> tuple[float, float, float]:
        sw = e.thickness_mm * gamma
        kn = n_per_mm2_to_kn_per_m2
        return kn(gk.get(e.id, 0.0) + sw), kn(sw), kn(qk.get(e.id, 0.0))

    by_id = {e.id: e for e in slabs}
    return tuple(
        replace(_finish(designs[k], designs, inputs, thickness), loads_kN_per_m2=loads(by_id[k]))
        for k in sorted(designs)
    )


@dataclass(frozen=True)
class _Common:
    cover_mm: float
    unit_weight_kN_per_m3: float
    bar_sizes_mm: tuple[float, ...]
    assumed_bar_mm: float
    bar_mark: str


@dataclass(frozen=True)
class _Designed:
    """A slab's own part of a design: its steps, sections and where its edges' top steel
    is (location in its trace per edge key)."""

    slab_id: str
    method: str
    result: DesignResult
    sections: tuple[SlabSection, ...]
    edge_locations: dict[str, str]
    owners: tuple[str, ...]  # slabs a thickness suggestion changes
    warnings: tuple[str, ...] = ()
    actions: tuple[tuple[Suggestion, JsonValue], ...] = ()  # suggestions with their own edit
    uplift: tuple[SlabSectionSummary, ...] = ()  # back-span checks, rows of their own
    edges_text: str = ""  # panel case or end conditions, for the results table
    single_load_case: bool = False  # a strip analysed with coefficients (all spans loaded)


def _facing(other: _Inputs, slab_id: str) -> SlabEdge | None:
    """The edge of `other` that `slab_id` covers most of."""
    best = [(c, e) for e in other.edges for s, c in e.across if s == slab_id]
    return max(best, key=lambda x: x[0])[1] if best else None


def _neighbour(i: _Inputs, edge: SlabEdge, inputs: dict[str, _Inputs]) -> tuple[_Inputs, SlabEdge]:
    """The slab covering most of a continuous edge and its edge facing this slab."""
    other_id = max(edge.across, key=lambda a: a[1])[0]
    other = inputs.get(other_id)
    facing = _facing(other, i.slab.id) if other else None
    if other is None or facing is None:
        raise DesignInputError(
            f"{i.slab.id}: slab {other_id} across edge {edge_key(edge)} is not a rectangular panel"
        )
    return other, facing


def _two_way(
    i: _Inputs, inputs: dict[str, _Inputs], gamma: float, common: _Common, rules: SlabRules
) -> _Designed:
    edges: list[PanelEdge] = []
    for e in i.edges:
        if e.condition != "continuous" or not e.across:
            edges.append(PanelEdge(edge_key(e), e.is_short, "discontinuous"))
            continue
        other, facing = _neighbour(i, e, inputs)
        span = other.ly_mm if facing.is_short else other.lx_mm
        gk = other.gk_N_per_mm2 + other.slab.thickness_mm * gamma
        edges.append(PanelEdge(edge_key(e), e.is_short, "continuous", gk, other.qk_N_per_mm2, span))
    panel = SlabPanel(
        i.slab.id,
        i.lx_mm,
        i.ly_mm,
        tuple(edges),
        i.slab.thickness_mm,
        i.gk_N_per_mm2,
        i.qk_N_per_mm2,
        common.unit_weight_kN_per_m3,
        common.cover_mm,
        common.bar_sizes_mm,
        assumed_bar_mm=common.assumed_bar_mm,
        bar_mark=common.bar_mark,
    )
    design = design_panel(panel, panel_rules(rules))
    locations = {edge_key(e): f"edge_{edge_key(e)}" for e in i.edges}
    return _Designed(
        i.slab.id,
        "two-way panel",
        design.result,
        design.sections,
        locations,
        (i.slab.id,),
        design.warnings,
        edges_text=panel_case_text(i.edges),
    )


def _ends_text(continuous_ends: int) -> str:
    return {
        2: "One-way, continuous both ends",
        1: "One-way, continuous one end",
        0: "One-way, simply supported both ends",
    }[continuous_ends]


def _info(
    slab_id: str, key: str, title: str, value: str, group: str = "analysis", clause: str = ""
) -> CalcStep:
    return trace.step(
        id=f"slab.{slab_id}.{group}.{key}",
        group=group,
        title=title,
        clause=clause or CHAIN_CLAUSE,
        formula=title,
        template="",
        values={},
        value=value,
        unit="-",
    )


def _long(i: _Inputs) -> tuple[SlabEdge, SlabEdge]:
    first, second = (e for e in i.edges if not e.is_short)
    return first, second


def _whole(edge: SlabEdge) -> bool:
    return len(edge.across) == 1 and edge.across[0][1] >= edge.length_mm - NODE_MERGE_TOLERANCE_mm


def _link(a: _Inputs, edge: SlabEdge, inputs: dict[str, _Inputs]) -> _Inputs | None:
    """The one-way slab that continues `a`'s strip across `edge`: it covers the whole long
    edge and its own facing edge is a whole long edge (founder: thickness and loads may
    differ; the strip is then analysed with each span's own)."""
    if edge.is_short or edge.condition != "continuous" or not _whole(edge):
        return None
    b = inputs.get(edge.across[0][0])
    facing = _facing(b, a.slab.id) if b and b.one_way else None
    if b is None or facing is None or facing.is_short or facing.condition != "continuous":
        return None
    return b if _whole(facing) else None


def _chain(i: _Inputs, inputs: dict[str, _Inputs]) -> list[tuple[_Inputs, SlabEdge, SlabEdge]]:
    """The one-way slabs `i` is continuous with, in order, each with its edge toward the
    previous slab (or the chain's start) and toward the next (or the chain's end)."""
    found, todo = {i.slab.id: i}, [i]
    while todo:
        a = todo.pop()
        for e in _long(a):
            b = _link(a, e, inputs)
            if b is not None and b.slab.id not in found:
                found[b.slab.id] = b
                todo.append(b)

    def links(a: _Inputs) -> list[int]:
        return [k for k, e in enumerate(_long(a)) if _link(a, e, inputs) is not None]

    ends = [a for a in found.values() if len(links(a)) < 2]
    cur: _Inputs | None = min(ends, key=lambda a: a.slab.id) if ends else i
    order: list[tuple[_Inputs, SlabEdge, SlabEdge]] = []
    previous = ""
    while cur is not None and len(order) < len(found):
        long, a = _long(cur), cur
        back = next(
            (k for k in (0, 1) if (b := _link(a, long[k], inputs)) and b.slab.id == previous),
            None,
        )
        if back is None:
            back = 1 - links(a)[0] if links(a) else 0
        order.append((a, long[back], long[1 - back]))
        previous, cur = a.slab.id, _link(a, long[1 - back], inputs)
    return order


def _owned(location: str, k: int) -> bool:
    """Whether a strip location belongs to the chain's k-th slab (span k + 1, its supports);
    analysis, loads and other shared steps belong to every slab."""
    m = _LOCATION.fullmatch(location)
    if m is None:
        return True
    if m.group(2):
        return int(m.group(2)) == k + 1
    return m.group(4) in (support_label(k), support_label(k + 1))


def _one_way(
    chain: Sequence[tuple[_Inputs, SlabEdge, SlabEdge]], common: _Common, rules: SlabRules
) -> dict[str, _Designed]:
    ids = tuple(c.slab.id for c, _, _ in chain)
    first = chain[0][0]
    loads = tuple(
        SpanLoad(c.slab.thickness_mm, c.gk_N_per_mm2, c.qk_N_per_mm2) for c, _, _ in chain
    )
    strip = SlabStrip(
        "+".join(ids),
        tuple(c.lx_mm for c, _, _ in chain),
        "discontinuous",
        "discontinuous",
        first.slab.thickness_mm,
        first.gk_N_per_mm2,
        first.qk_N_per_mm2,
        common.unit_weight_kN_per_m3,
        min(c.lx_mm * c.ly_mm for c, _, _ in chain),
        common.cover_mm,
        common.bar_sizes_mm,
        assumed_bar_mm=common.assumed_bar_mm,
        bar_mark=common.bar_mark,
        span_loads=loads if len(set(loads)) > 1 else (),
    )
    design = design_strip(strip, rules)
    method = f"one-way strip {strip.element_id}" if len(ids) > 1 else "one-way strip"
    out: dict[str, _Designed] = {}
    for k, (c, back, forward) in enumerate(chain):
        notes = _one_way_notes(c, k, len(chain), back, forward)
        steps = (
            *notes,
            *(s for s in design.result.steps if _owned(_location_of(s.id), k)),
        )
        mine = {loc: v for loc, v in design.result.reinforcement.items() if _owned(loc, k)}
        result = DesignResult.from_steps(steps, (), mine)
        if result.status == "fail":
            result = replace(result, suggestions=design.result.suggestions)
        locations = {
            edge_key(back): f"support{support_label(k)}",
            edge_key(forward): f"support{support_label(k + 1)}",
        }
        sections = tuple(s for s in design.sections if _owned(s.action.location, k))
        ends = _ends_text((k > 0) + (k < len(chain) - 1))
        out[c.slab.id] = _Designed(
            c.slab.id,
            method,
            result,
            sections,
            locations,
            ids,
            edges_text=ends,
            single_load_case=design.single_load_case,
        )
    return out


def _tips(project: Project) -> dict[str, list[TipLoad]]:
    """Line loads on cantilever slabs: along the free edge (dead or imposed), per slab."""
    types = {c.id: c.load_type for c in project.loads.cases}
    found: dict[str, list[TipLoad]] = {}
    for load in project.loads.applied:
        action = CODE_ACTION[types[load.case_id]]
        if isinstance(load, LineLoad) and action in ("dead", "imposed"):
            name = load_name(load, types[load.case_id])
            tip = TipLoad(load.id, action, load.value_N_per_mm, load.description, name)
            found.setdefault(load.target_id, []).append(tip)
    return found


def _cantilevers(
    project: Project,
    common: _Common,
    rules: SlabRules,
    designs: dict[str, _Designed],
    inputs: dict[str, _Inputs],
) -> dict[str, _Designed]:
    """Each cantilever slab as a cantilever strip over the code's effective span; its root
    moment also goes to the back slab (a hogging section over the beam, in `designs`)."""
    gk, qk = _area_loads(project)
    tips = _tips(project)
    beams = {e.id: e for e in project.elements if isinstance(e, Beam)}
    panels = {s.id: detect_panels(project, s.id) for s in project.storeys}
    out: dict[str, _Designed] = {}
    for slab in (e for e in project.elements if isinstance(e, Slab) and e.cantilever):
        assert slab.cantilever is not None
        beam, projection = beams[slab.boundary[0]], slab.cantilever.projection_mm
        area = abs(signed_area_mm2(cantilever_outline(project, beam, slab.cantilever)))
        base = SlabStrip(
            slab.id,
            (projection,),
            "free",
            "continuous",
            slab.thickness_mm,
            gk.get(slab.id, 0.0),
            qk.get(slab.id, 0.0),
            common.unit_weight_kN_per_m3,
            area,
            common.cover_mm,
            common.bar_sizes_mm,
            assumed_bar_mm=common.assumed_bar_mm,
            bar_mark=common.bar_mark,
            tip_loads=tuple(tips.get(slab.id, ())),
        )

        def respan(
            s: SlabStrip, projection_mm: float = projection, width_mm: float = beam.b_mm
        ) -> SlabStrip:
            return replace(s, spans_mm=(rules.cantilever_span(s, projection_mm, width_mm)[1],))

        span_steps, _ = rules.cantilever_span(base, projection, beam.b_mm)
        strip = respan(base)
        design = design_strip(strip, rules, respan)
        result = replace(design.result, steps=(*span_steps, *design.result.steps))
        warnings: tuple[str, ...] = ()
        back = back_slab(project, beam, slab.cantilever.side, panels[slab.storey_id])
        root = next((s for s in design.sections if s.action.face == "hogging"), None)
        if back in designs and root is not None:

            def root_at(projection_mm: float, own: SlabStrip = base) -> float:
                return hogging_moment_Nmm(respan(own, projection_mm), rules.code)

            cantilever = _Cantilever(slab.id, beam.id, projection, slab.cantilever.side, root_at)
            designs[back] = _back_hogging(
                designs[back], cantilever, strip, root, rules, inputs[back].slab.thickness_mm
            )
            span = _back_span(inputs[back], slab, beam, strip, common)
            if span is not None:
                designs[back], warning = _with_back_span(designs[back], span, rules.code)
                warnings = (warning,) if warning else ()
        out[slab.id] = _Designed(
            slab.id,
            "cantilever slab",
            result,
            design.sections,
            {beam.id: "supportB"},
            (slab.id,),
            warnings,
            edges_text=f"Cantilever off {beam.id}",
        )
    return out


def _back_span(
    back: _Inputs, cantilever: Slab, beam: Beam, strip: SlabStrip, common: _Common
) -> BackSpan | None:
    """The back slab's strip from the cantilever's beam to the opposite side."""
    sides = [k for k, e in enumerate(back.edges) if beam.id in e.members]
    if not sides or cantilever.cantilever is None:
        return None
    k = sides[0]
    gamma = kn_per_m3_to_n_per_mm3(common.unit_weight_kN_per_m3)
    return BackSpan(
        back_id=back.slab.id,
        cantilever_id=cantilever.id,
        beam_id=beam.id,
        far_ids=back.edges[(k + 2) % 4].members,
        span_mm=back.edges[(k + 1) % 4].length_mm,
        back_thickness_mm=back.slab.thickness_mm,
        back_gk_N_per_mm2=back.gk_N_per_mm2,
        back_qk_N_per_mm2=back.qk_N_per_mm2,
        unit_weight_N_per_mm3=gamma,
        leff_mm=strip.spans_mm[0],
        projection_mm=cantilever.cantilever.projection_mm,
        side=cantilever.cantilever.side,
        cantilever_gk_N_per_mm2=strip.gk_N_per_mm2 + strip.thickness_mm * gamma,
        cantilever_qk_N_per_mm2=strip.qk_N_per_mm2,
        tips=strip.tip_loads,
    )


def _with_back_span(
    back: _Designed, back_span: BackSpan, code: DesignCode
) -> tuple[_Designed, str | None]:
    """The back span check (uplift, hogging length) added to the back slab's design."""
    location = f"edge_{back_span.beam_id}_uplift"
    check = check_back_span(back_span, code, location)
    failing = any(s.check is not None and s.check.status == "fail" for s in check.steps)
    values = {s.id.rsplit(".", 1)[-1]: s.value for s in check.steps}
    m_root, r_far = values["m_root"], values["r_far"]
    row = SlabSectionSummary(
        location,
        "uplift",
        float(m_root) if isinstance(m_root, int | float) else 0.0,
        None,
        None,
        None,
        "fail" if failing else "pass",
        "uplift",
        float(r_far) if isinstance(r_far, int | float) else None,
    )
    steps = (*back.result.steps, *check.steps)
    suggestions = (*back.result.suggestions, *(s for s, _ in check.suggestions))
    result = DesignResult.from_steps(steps, suggestions, back.result.reinforcement)
    warnings = (*back.warnings, check.warning) if check.warning else back.warnings
    return (
        replace(
            back,
            result=result,
            warnings=warnings,
            actions=(*back.actions, *check.suggestions),
            uplift=(*back.uplift, row),
        ),
        check.warning,
    )


@dataclass(frozen=True)
class _Cantilever:
    """A cantilever slab as its back slab sees it; `root_at(projection)` re-works its root
    moment for another projection (effective span recomputed)."""

    slab_id: str
    beam_id: str
    projection_mm: float
    side: str
    root_at: Callable[[float], float]


def _back_hogging(
    back: _Designed,
    cantilever: _Cantilever,
    strip: SlabStrip,
    root: SlabSection,
    rules: SlabRules,
    thickness_mm: float,
) -> _Designed:
    """The back slab's top steel over the beam for the cantilever's root moment at full
    ULS, designed with the back slab's thickness; its span moments are not relieved. A
    failing section gets re-checked fixes (`_hogging_fixes`)."""
    cantilever_id, beam_id = cantilever.slab_id, cantilever.beam_id
    location = f"edge_{beam_id}_cantilever"
    action = MomentAction(
        location, "hogging", -1, None, root.action.moment_Nmm, f"cantilever slab {cantilever_id}"
    )
    here = replace(strip, element_id=back.slab_id, thickness_mm=thickness_mm, tip_loads=())
    section = settle_section(here, rules, action, 0.0)
    m = nmm_to_knm(root.action.moment_Nmm)
    note = _info(
        back.slab_id,
        f"{location}.note",
        f"Hogging over {beam_id} from cantilever slab {cantilever_id}",
        f"M = {m:.1f} kN·m/m ({cantilever_id} root at full ULS), top steel across {beam_id} "
        f"into {back.slab_id}; no relief of {back.slab_id}'s span moments",
        "detailing",
        BACK_SLAB_CLAUSE,
    )
    reinforcement = dict(back.result.reinforcement)
    if section.bars:
        reinforcement[location] = section.bars.label(rules.bar_prefix(strip.bar_mark))
    steps = (*back.result.steps, note, *section.steps)
    fixes = _hogging_fixes(back.slab_id, cantilever, here, section, rules)
    suggestions = (*back.result.suggestions, *(f for f, _ in fixes))
    result = DesignResult.from_steps(steps, suggestions, reinforcement)
    return replace(
        back,
        result=result,
        sections=(*back.sections, section),
        actions=(*back.actions, *fixes),
    )


def _passes(section: SlabSection) -> bool:
    checks = [s.check for s in section.steps if s.check is not None]
    return section.bars is not None and all(c.status != "fail" for c in checks)


def _hogging_fixes(
    back_id: str,
    cantilever: _Cantilever,
    here: SlabStrip,
    section: SlabSection,
    rules: SlabRules,
) -> tuple[tuple[Suggestion, JsonValue], ...]:
    """Fixes for a failing top-steel section of the back slab over the cantilever's beam,
    each re-checked by designing that section again with it: the thinnest thicker back
    slab (25 mm steps, ≤ 400 mm), the longest shorter projection (25 mm steps, root moment
    re-worked) and a larger slab bar allowed in the settings."""
    if _passes(section):
        return ()
    failing = tuple(s.id for s in section.steps if s.check and s.check.status == "fail")
    action, where = section.action, f"top steel over {cantilever.beam_id}"
    found: list[tuple[Suggestion, JsonValue]] = []

    def again(strip: SlabStrip, a: MomentAction = action) -> bool:
        return _passes(settle_section(strip, rules, a, 0.0))

    h = here.thickness_mm + THICKNESS_STEP_MM
    while h <= MAX_SUGGESTED_THICKNESS_MM and not again(replace(here, thickness_mm=h)):
        h += THICKNESS_STEP_MM
    if h <= MAX_SUGGESTED_THICKNESS_MM:
        message = (
            f"Increase {back_id} thickness from {here.thickness_mm:g} to {h:g} mm "
            f"({where} then passes); re-run design"
        )
        found.append(
            (
                Suggestion(message, "thickness_mm", h, failing),
                _set([back_id], "thickness_mm", h),
            )
        )
    p = (math.ceil(cantilever.projection_mm / PROJECTION_STEP_MM) - 1) * PROJECTION_STEP_MM
    while p >= PROJECTION_STEP_MM:
        if again(here, replace(action, moment_Nmm=cantilever.root_at(p))):
            message = (
                f"Reduce {cantilever.slab_id} projection from {cantilever.projection_mm:g} to "
                f"{p:g} mm ({where} then passes); re-run design"
            )
            value: JsonValue = {"projection_mm": p, "side": cantilever.side}
            found.append(
                (
                    Suggestion(message, "cantilever", p, failing),
                    _set([cantilever.slab_id], "cantilever", value),
                )
            )
            break
        p -= PROJECTION_STEP_MM
    smallest, largest = min(here.bar_sizes_mm), max(here.bar_sizes_mm)
    for size in (d for d in SLAB_BAR_OPTIONS_MM if d > largest):
        sizes = tuple(d for d in SLAB_BAR_OPTIONS_MM if smallest <= d <= size)
        if again(replace(here, bar_sizes_mm=sizes)):
            label = f"{rules.bar_prefix(here.bar_mark)}{size:g}"
            message = f"Allow {label} slab bars (largest slab bar setting; {where} then passes)"
            settings: JsonValue = {"kind": "settings", "field": BAR_SETTING, "value": size}
            found.append((Suggestion(message, "max_bar_mm", size, failing), settings))
            break
    return tuple(found)


def _set(ids: list[str], field: str, value: JsonValue) -> JsonValue:
    element_ids: list[JsonValue] = list(ids)
    return {"kind": "set_property", "element_ids": element_ids, "field": field, "value": value}


def _location_of(step_id: str) -> str:
    parts = step_id.split(".")
    return parts[3] if len(parts) > 3 else ""


def _one_way_notes(
    c: _Inputs, k: int, count: int, back: SlabEdge, forward: SlabEdge
) -> tuple[CalcStep, ...]:
    notes: list[CalcStep] = []
    if c.slab.slab_type != "one_way":
        ratio = c.ly_mm / c.lx_mm
        text = f"ly/lx = {ratio:.2f} > {TWO_WAY_MAX_RATIO:g}: designed as a one-way strip across lx"
        notes.append(_info(c.slab.id, "one_way", "Two-way slab designed one-way", text))
    for edge, is_end in ((back, k == 0), (forward, k == count - 1)):
        if is_end and edge.condition == "continuous" and edge.across:
            across = ", ".join(s for s, _ in edge.across)
            text = (
                f"slab {across} across {edge_key(edge)} does not continue this strip (not a "
                "one-way slab spanning the same way across the whole edge): "
                "designed as a simple support; top steel from the larger of the slabs"
            )
            notes.append(_info(c.slab.id, f"end_{edge_key(edge)}", "Strip end", text))
    return tuple(notes)


def _top(designed: _Designed, location: str) -> tuple[float, str] | None:
    """The top steel required at a location (hogging section or nominal top steel) and its
    bars, from the slab's steps."""
    req: float | None = None
    bars = "no bars"
    for s in designed.result.steps:
        if s.group == "detailing" and _location_of(s.id) in (location, f"{location}_top"):
            key = s.id.rsplit(".", 1)[-1]
            if key == "as_req" and isinstance(s.value, int | float):
                req = float(s.value)
            elif key == "bars" and isinstance(s.value, str):
                bars = s.value
    return None if req is None else (req, bars)


def _shared_top(
    designed: _Designed, designs: dict[str, _Designed], inputs: dict[str, _Inputs]
) -> list[CalcStep]:
    steps: list[CalcStep] = []
    if designed.slab_id not in inputs:  # a cantilever slab: its back slab reports it
        return steps
    for e in inputs[designed.slab_id].edges:
        others = [s for s, _ in e.across if s in designs and s not in designed.owners]
        if not others:
            continue
        found: dict[str, tuple[float, str]] = {}
        # a one-way slab has trace locations at its two supports only: elsewhere no top steel
        if own := _top(designed, designed.edge_locations.get(edge_key(e), "")):
            found[designed.slab_id] = own
        for s in others:
            facing = _facing(inputs[s], designed.slab_id)
            other = designs[s]
            if facing and (top := _top(other, other.edge_locations.get(edge_key(facing), ""))):
                found[s] = top
        if not found:
            continue
        governing = max(found, key=lambda s: found[s][0])
        listed = "; ".join(f"{s} {a:.0f} mm²/m ({b})" for s, (a, b) in found.items())
        steps.append(
            _info(
                designed.slab_id,
                f"edge_{edge_key(e)}.shared_top",
                f"Top steel over {edge_key(e)}: the larger of the slabs either side",
                f"{governing} governs: {listed}",
                "detailing",
                SHARED_TOP_CLAUSE,
            )
        )
    return steps


# A slab is designed per metre width (a 1 m strip, or a panel per metre), so its moments and
# forces are per metre: the unit says so (label only; values unchanged).
PER_METRE_UNITS = {"kN·m": "kN·m/m", "kN": "kN/m"}


def _per_metre(step: CalcStep) -> CalcStep:
    unit = PER_METRE_UNITS.get(step.unit)
    return step if unit is None else replace(step, unit=unit)


def _finish(
    designed: _Designed,
    designs: dict[str, _Designed],
    inputs: dict[str, _Inputs],
    thickness_mm: dict[str, float],
) -> SlabDesign:
    steps = (*designed.result.steps, *_shared_top(designed, designs, inputs))
    result = replace(designed.result, steps=tuple(_per_metre(s) for s in steps))
    failing = {
        _location_of(s.id).removesuffix("_top")
        for s in result.steps
        if s.check is not None and s.check.status == "fail"
    }
    sections = (
        tuple(
            SlabSectionSummary(
                s.action.location,
                s.action.face,
                nmm_to_knm(s.action.moment_Nmm),
                s.d_mm,
                s.as_req_mm2,
                str(result.reinforcement[s.action.location])
                if s.action.location in result.reinforcement
                else None,
                "fail" if s.action.location in failing or s.bars is None else "pass",
            )
            for s in designed.sections
        )
        + designed.uplift
    )
    own = dict(designed.actions)
    data = tuple(
        _with_action(s, own[s])
        if s in own
        else _suggestion(s, _thinner(s, designed.owners, thickness_mm))
        for s in result.suggestions
    )
    return SlabDesign(
        designed.slab_id,
        designed.method,
        result,
        sections,
        designed.warnings,
        data,
        designed.edges_text,
        extra=_extra_steel(result.steps, {s.action.location for s in designed.sections}),
        edge_locations=tuple(sorted(designed.edge_locations.items())),
        single_load_case=designed.single_load_case,
    )


_EXTRA = re.compile(r"slab\.[^.]+\.(detailing|analysis)\.([\w+]+)\.(bars|extent)")


def _extra_steel(steps: Sequence[CalcStep], designed: set[str]) -> tuple[ExtraSteel, ...]:
    """Nominal top, distribution and torsion steel and back span top lengths, from the
    steps that set them (`….<key>.bars`, `….<key>.extent`)."""
    found: dict[str, dict[str, float | str]] = {}
    for step in steps:
        m = _EXTRA.fullmatch(step.id)
        uplift = m is not None and m.group(1) == "analysis" and m.group(2).endswith("_uplift")
        if m is None or (m.group(1) == "analysis" and not uplift) or m.group(2) in designed:
            continue
        value = step.value
        if uplift and isinstance(value, int | float):
            value = m_to_mm(value)
        found.setdefault(m.group(2), {})[m.group(3)] = value
    out: list[ExtraSteel] = []
    for key, v in found.items():
        bars, extent = v.get("bars"), v.get("extent")
        label = bars if isinstance(bars, str) and "@" in bars else None
        length = float(extent) if isinstance(extent, int | float) else None
        out.append(ExtraSteel(key, label, length))
    return tuple(out)


def _thinner(s: Suggestion, owners: Iterable[str], thickness_mm: dict[str, float]) -> list[str]:
    """The owners a thickness suggestion raises: those thinner than it (never thinned)."""
    value = s.proposed_value
    if not isinstance(value, int | float):
        return list(owners)
    return [o for o in owners if thickness_mm[o] < value]


def _with_action(s: Suggestion, action: JsonValue) -> JsonValue:
    return {
        "message": s.message,
        "field": s.field,
        "proposed_value": s.proposed_value,
        "check_ids": list(s.check_ids),
        "action": action,
    }


def _suggestion(s: Suggestion, owners: Iterable[str]) -> JsonValue:
    action: JsonValue = None
    if s.field in GRADE_FIELDS:
        action = {"kind": "settings", "field": GRADE_FIELDS[s.field], "value": s.proposed_value}
    elif s.field == "thickness_mm":
        ids: list[JsonValue] = list(owners)
        action = {
            "kind": "set_property",
            "element_ids": ids,
            "field": s.field,
            "value": s.proposed_value,
        }
    return _with_action(s, action)
