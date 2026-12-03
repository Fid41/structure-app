"""Building-beam suggestions checked on the whole line (spec 18 follow-up, founder): each
suggestion's edit is applied to the project, the line is re-analysed (the resized beams'
self-weight changed) and re-designed, and the checks the suggestion was made for must pass.
Where one still fails, the suggestion is kept and labelled partial ("Partial: …"); nothing
is applied to the model here.

A section's suggestion is verified on that section alone; on the line the edit can do less:
at a support the smaller of two beams is used, a resized beam carries more self-weight than
the section check assumed, and the bars chosen at a support move the d its span-end shear
uses.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import TYPE_CHECKING

from pydantic import JsonValue

from engine.analysis.beam_line_analysis import LineAnalysis
from engine.analysis.beam_model import DistributedLoad, LoadCase
from engine.analysis.patterns import analyse_patterns
from engine.calc_trace import DesignResult
from engine.codes.base import DesignCode
from engine.design.errors import DesignInputError
from engine.model import commands as cmd
from engine.model.elements import Beam
from engine.model.project import Project
from engine.units import kn_per_m3_to_n_per_mm3

if TYPE_CHECKING:
    from engine.design.beam_designer import BeamDesign

PARTIAL_PREFIX = "Partial:"
Redesign = Callable[[Project, LineAnalysis], "tuple[BeamDesign, ...]"]


def checked_line(
    project: Project,
    code: DesignCode,
    unit_weight_kN_per_m3: float,
    line: LineAnalysis,
    designs: "tuple[BeamDesign, ...]",
    redesign: Redesign,
) -> "tuple[BeamDesign, ...]":
    """`designs` with every suggestion whose edit leaves a targeted check failing on the
    re-designed line labelled partial."""
    gamma = kn_per_m3_to_n_per_mm3(unit_weight_kN_per_m3)
    outcomes: dict[str, frozenset[str] | str] = {}  # action → failing step keys, or why not
    out = []
    for d in designs:
        data: list[JsonValue] = []
        suggestions = []
        for s, stored in zip(d.result.suggestions, d.suggestions_data, strict=True):
            assert isinstance(stored, dict)
            action = stored.get("action")
            note = None
            if isinstance(action, dict) and action.get("kind") == "set_property":
                key = json.dumps(action, sort_keys=True)
                if key not in outcomes:
                    outcomes[key] = _failing_after(project, code, gamma, line, action, redesign)
                note = _note(outcomes[key], s.check_ids, d.result)
            if note is None:
                data.append(stored)
                suggestions.append(s)
                continue
            message = f"{s.message} {PARTIAL_PREFIX} {note}"
            data.append({**stored, "message": message, "partial": True})
            suggestions.append(replace(s, message=message))
        result = DesignResult.from_steps(d.result.steps, tuple(suggestions))
        out.append(replace(d, result=result, suggestions_data=tuple(data)))
    return tuple(out)


def _failing_after(
    project: Project,
    code: DesignCode,
    gamma_N_per_mm3: float,
    line: LineAnalysis,
    action: Mapping[str, JsonValue],
    redesign: Redesign,
) -> frozenset[str] | str:
    ids = action["element_ids"]
    assert isinstance(ids, list) and isinstance(action["field"], str)
    try:
        after = cmd.set_property(
            project, [str(i) for i in ids], action["field"], action["value"]
        ).project
        designs = redesign(after, _reanalysed(project, after, code, gamma_N_per_mm3, line))
    except (DesignInputError, ValueError) as error:  # CommandError and pydantic's are ValueErrors
        return f"it cannot be applied on its own ({error})."
    return frozenset(
        _key(s.id)
        for d in designs
        for s in d.result.steps
        if s.check is not None and s.check.status == "fail"
    )


def _note(
    outcome: frozenset[str] | str, check_ids: tuple[str, ...], result: DesignResult
) -> str | None:
    if isinstance(outcome, str):
        return outcome
    titles = {_key(s.id): s.title for s in result.steps}
    still = [titles.get(_key(i), i) for i in check_ids if _key(i) in outcome]
    if not still:
        return None
    return f"re-designed with this change, {', '.join(dict.fromkeys(still))} still fails."


def _key(step_id: str) -> str:
    """A step id without its beam id: "detailing.supportB.as_prov" (the beam that designs a
    support can change when sizes change)."""
    return step_id.split(".", 2)[2]


def _reanalysed(
    before: Project, after: Project, code: DesignCode, gamma_N_per_mm3: float, line: LineAnalysis
) -> LineAnalysis:
    """The line with the resized beams' self-weight changed and the patterns run again.
    Net self-weight is (b·h - covered)·γ, the covered part (slab over the beam) in proportion
    to b, as in `loads/self_weight.py`."""
    old = {e.id: e for e in before.elements if isinstance(e, Beam)}
    new = {e.id: e for e in after.elements if isinstance(e, Beam)}
    loads = dict(line.loads)
    for b in line.line.beams:
        x, y = old[b.beam_id], new[b.beam_id]
        key = f"{b.beam_id}.self_weight"
        if (x.b_mm, x.h_mm) == (y.b_mm, y.h_mm) or key not in loads:
            continue
        pieces = [p for p in loads[key] if isinstance(p, DistributedLoad)]
        w = pieces[0].load_start_N_per_mm if pieces else 0.0
        covered = x.b_mm * x.h_mm - w / gamma_N_per_mm3
        w_new = max(y.b_mm * y.h_mm - covered * y.b_mm / x.b_mm, 0.0) * gamma_N_per_mm3
        loads[key] = tuple(
            replace(p, load_start_N_per_mm=w_new, load_end_N_per_mm=w_new)
            if isinstance(p, DistributedLoad)
            else p
            for p in loads[key]
        )
    cases = [
        LoadCase(name, tuple(p for s in line.sources if s.symbol == symbol for p in loads[s.key]))
        for name, symbol in (("dead", "gk"), ("imposed", "qk"))
    ]
    patterns = analyse_patterns(line.model, cases[0], cases[1], code)
    return replace(line, loads=loads, patterns=patterns)
