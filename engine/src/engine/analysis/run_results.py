"""What an analysis run stores per element (spec 17 step 2b).

Pure: the takedown (spec 15) of a project and its input hashes (step 1) become one
`ElementResult` per slab, beam, column, wall and foundation, with compact numbers in `data`
(kN, m², mm), and each element's calc steps for the traces table. After an analysis-only run
every element is "not_designed" with `run_status` "not_designed", so it goes out of date
and comes back like a designed one.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import JsonValue

from engine.analysis.calc_steps import support_label
from engine.analysis.dependencies import input_hashes
from engine.analysis.takedown import Section, Takedown, takedown
from engine.calc_trace import CalcStep
from engine.calc_trace.schemas import DesignResultModel
from engine.codes.base import DesignCode
from engine.model.elements import Foundation
from engine.model.project import ElementResult, ElementStatus, Project
from engine.units import mm2_to_m2, n_to_kn

if TYPE_CHECKING:  # design builds on analysis, not the other way round
    from engine.design.beam_designer import BeamDesign

RUN_STATUS: ElementStatus = "not_designed"


@dataclass(frozen=True)
class RunOutput:
    results: tuple[ElementResult, ...]  # model order
    steps: dict[str, tuple[CalcStep, ...]]  # element id → its calc steps
    hashes: dict[str, str]  # element id → input hash of this run


def analysis_output(project: Project, code: DesignCode) -> RunOutput:
    return output_of(project, takedown(project, code), input_hashes(project))


def with_designs(output: RunOutput, designs: Iterable["BeamDesign"]) -> RunOutput:
    """The analysis output with each designed beam's status, design summary and calc trace
    (spec 18): the design trace holds the line's load and analysis steps too."""
    by_beam = {d.beam_id: d for d in designs}
    results = []
    for r in output.results:
        d = by_beam.get(r.element_id)
        if d is None:
            results.append(r)
            continue
        design: dict[str, JsonValue] = {
            "line": d.line_id,
            "max_utilisation": DesignResultModel.from_domain(d.result).max_utilisation,
            "sections": [
                {
                    "location": x.location,
                    "kind": x.kind,
                    "design_value": x.design_value,
                    "d_mm": x.d_mm,
                    "reinforcement": x.reinforcement,
                    "status": x.status,
                    "nominal": x.nominal,
                    "element_id": x.element_id,
                }
                for x in d.sections
            ],
            "suggestions": list(d.suggestions_data),
            "warnings": list(d.warnings),
            "diagram": d.diagram,
            "bars": d.bars,
        }
        status = d.result.status
        results.append(
            r.model_copy(
                update={
                    "status": status,
                    "run_status": status,
                    "data": {**r.data, "design": design},
                }
            )
        )
    steps = {
        **output.steps,
        **{k: d.result.steps for k, d in by_beam.items() if k in output.hashes},
    }
    return RunOutput(tuple(results), steps, output.hashes)


def output_of(project: Project, result: Takedown, hashes: dict[str, str]) -> RunOutput:
    data: dict[str, dict[str, JsonValue]] = {}
    steps: dict[str, tuple[CalcStep, ...]] = {}
    for d in result.slabs:
        data[d.slab_id] = {
            "kind": "slab",
            "method": d.method,
            "lx_mm": d.lx_mm,
            "ly_mm": d.ly_mm,
            "area_m2": mm2_to_m2(d.area_mm2),
        }
        steps[d.slab_id] = d.steps
    for line in result.lines:
        reactions: list[JsonValue] = [
            {
                "support": support_label(i),
                "holder": s.support.holder.kind,
                "holder_id": s.support.holder.element_id,
                "gk_kN": n_to_kn(sum(r.design_N for r in s.by_source if r.source.symbol == "gk")),
                "qk_kN": n_to_kn(sum(r.design_N for r in s.by_source if r.source.symbol == "qk")),
            }
            for i, s in enumerate(line.reactions)
        ]
        for b in line.line.beams:
            data[b.beam_id] = {"kind": "beam", "line": line.line.id, "reactions": reactions}
            steps[b.beam_id] = line.steps
    by_element: dict[str, list[Section]] = {}
    for section in result.sections:  # top storey first
        by_element.setdefault(section.element_id, []).append(section)
    bases = {s.element_id: s for s in result.bases}
    for element_id, sections in by_element.items():
        base = bases.get(element_id)
        data[element_id] = {
            "kind": sections[0].kind,
            "sections": [_section_data(s) for s in sections],
            "base": None if base is None else _base_data(base),
        }
        steps[element_id] = tuple(step for s in sections for step in s.steps)
    for e in project.elements:
        if isinstance(e, Foundation):
            under = [bases[s] for s in e.supports if s in bases]
            data[e.id] = {"kind": "foundation", "supports": list(e.supports), **_totals(under)}
            steps[e.id] = tuple(st for s in under for st in s.steps if ".base." in st.id)
    results = tuple(
        ElementResult(
            element_id=e.id,
            status=RUN_STATUS,
            run_status=RUN_STATUS,
            input_hash=hashes[e.id],
            data=data[e.id],
        )
        for e in project.elements
        if e.id in data and e.id in hashes
    )
    kept = {r.element_id for r in results}
    return RunOutput(
        results,
        {k: v for k, v in steps.items() if k in kept},
        {k: hashes[k] for k in kept},
    )


def _section_data(s: Section) -> dict[str, JsonValue]:
    return {
        "storey_id": s.storey_id,
        "gk_kN": n_to_kn(s.gk_N),
        "qk_kN": n_to_kn(s.qk_N),
        "qk_reduced_kN": n_to_kn(s.qk_reduced_N),
        "floors": list(s.floors),
        "factor": s.factor,
    }


def _base_data(s: Section) -> dict[str, JsonValue]:
    return {
        **_totals([s]),
        "floors": list(s.floors),
        "factor": s.factor,
        "length_mm": s.length_mm,  # walls (None for columns)
        "by_source": [
            {"key": src.key, "load_type": src.load_type, "kN": n_to_kn(n)} for src, n in s.carried()
        ],
    }


def _totals(sections: Iterable[Section]) -> dict[str, JsonValue]:
    chosen = list(sections)
    return {
        "gk_kN": n_to_kn(sum(s.gk_N for s in chosen)),
        "qk_kN": n_to_kn(sum(s.qk_N for s in chosen)),
        "qk_reduced_kN": n_to_kn(sum(s.qk_reduced_N for s in chosen)),
    }
