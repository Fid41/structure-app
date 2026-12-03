"""What a designed building beam stores besides its calc trace (spec 18 step 2a): its own
BMD/SFD (the line's envelopes over its spans, at the analysis stations, with the peaks at its
locations), its sections, its suggestions each with the edit that applies it, and warnings.

Suggestion actions (founder): h, b, the engineer's bars and link legs are one undoable
`set_property`; a concrete grade opens the project settings at that field (it changes every
element). Bars and link legs go on the beam whose section failed; h and b on every beam that
makes the section and is below the proposed size (at a support the smaller beam is used, so
raising one beam alone may change nothing).
"""

from collections.abc import Sequence

from pydantic import JsonValue

from engine.analysis.beam_line_analysis import LineAnalysis
from engine.analysis.calc_steps import support_label
from engine.analysis.diagram import moment_plot, peaks, shear_plot, span_starts_mm
from engine.calc_trace import Suggestion
from engine.design.beam_sections import SectionSummary
from engine.design.errors import DesignInputError
from engine.detailing.bars import BarArrangement, parse_bars
from engine.model.elements import Beam

BAR_LETTERS = "RYHT"  # bar marks and mild steel
GRADE_FIELDS = {"fcu_MPa": "bs8110.fcu_MPa", "fck_MPa": "ec2.fck_MPa"}
TOLERANCE_mm = 1.0


def diagram_data(line: LineAnalysis, spans: Sequence[int], locations: frozenset[str]) -> JsonValue:
    """The beam's spans of the line's envelopes (x from the line's start) and its peaks."""
    result = line.patterns
    lengths = list(line.model.spans_mm)
    starts = span_starts_mm(lengths)
    return {
        "spans": [
            {
                "moment_plot": [
                    [p.x_m, p.moment_max_kNm, p.moment_min_kNm]
                    for p in moment_plot(result.spans[s], starts[s])
                ],
                "shear_plot": [
                    [p.x_m, p.shear_max_kN, p.shear_min_kN]
                    for p in shear_plot(result.spans[s], starts[s])
                ],
            }
            for s in spans
        ],
        "peaks": [
            {
                "kind": p.kind,
                "location": p.location,
                "x_m": p.x_m,
                "value": p.value,
                "unit": p.unit,
                "label": p.label,
            }
            for p in peaks(result, lengths)
            if p.location in locations
        ],
    }


def suggestion_data(
    line: LineAnalysis,
    beams: dict[str, Beam],
    location: str,
    s: Suggestion,
    sized_by: Sequence[str] = (),
) -> JsonValue:
    """The suggestion as stored, with the edit that applies it (None: nothing to apply).
    `sized_by`: the beams whose b and h make the location's section."""
    owner = s.check_ids[0].split(".")[1] if s.check_ids else ""
    return {
        "message": s.message,
        "field": s.field,
        "proposed_value": s.proposed_value,
        "check_ids": list(s.check_ids),
        "location": location,
        "action": _action(line, beams, beams.get(owner), location, s, sized_by),
    }


def _action(
    line: LineAnalysis,
    beams: dict[str, Beam],
    beam: Beam | None,
    location: str,
    s: Suggestion,
    sized_by: Sequence[str],
) -> JsonValue:
    if s.field in GRADE_FIELDS:
        return {"kind": "settings", "field": GRADE_FIELDS[s.field], "value": s.proposed_value}
    if s.field in ("h_mm", "b_mm") and isinstance(s.proposed_value, float | int):
        value = float(s.proposed_value)
        ids: list[JsonValue] = [
            i for i in sized_by or ([beam.id] if beam else []) if _size(beams[i], s.field) < value
        ]
        if not ids:
            return None
        return {"kind": "set_property", "element_ids": ids, "field": s.field, "value": value}
    if beam is None:
        return None
    if s.field == "links.legs":
        return _set(beam, "link_legs", s.proposed_value)
    key = _bar_key(line, beam.id, location)
    if s.field != "tension_bars" or key is None:
        return None
    try:
        bars = parse_bars(str(s.proposed_value), BAR_LETTERS)
    except DesignInputError:
        return None
    current = beam.bars.model_dump() if beam.bars is not None else {}
    return _set(beam, "bars", {**current, key: _choice(bars)})


def _choice(bars: BarArrangement) -> JsonValue:
    """The arrangement as a `BarChoice` value."""
    return {
        "count": bars.count,
        "diameter_mm": bars.diameter_mm,
        "extra_count": bars.extra_count,
        "extra_diameter_mm": bars.extra_mm or None,
        "layer2": None if bars.layer2 is None else _choice(bars.layer2),
    }


def _size(beam: Beam, field: str) -> float:
    return beam.h_mm if field == "h_mm" else beam.b_mm


def _set(beam: Beam, field: str, value: JsonValue) -> JsonValue:
    return {"kind": "set_property", "element_ids": [beam.id], "field": field, "value": value}


def _bar_key(line: LineAnalysis, beam_id: str, location: str) -> str | None:
    """Which of the beam's bar overrides a location's tension bars are."""
    if location.startswith("span"):
        return "bottom"
    b = next(x for x in line.line.beams if x.beam_id == beam_id)
    for i, point in enumerate(line.line.supports):
        if location == f"support{support_label(i)}":
            if abs(point.x_mm - b.start_x_mm) <= TOLERANCE_mm:
                return "top_start"
            if abs(point.x_mm - b.end_x_mm) <= TOLERANCE_mm:
                return "top_end"
    return None


def bar_summary(line: LineAnalysis, beam_id: str, sections: Sequence[SectionSummary]) -> JsonValue:
    """Bottom bars, top bars over its start and end support and links, as designed."""
    out: dict[str, list[str]] = {"bottom": [], "top_start": [], "top_end": [], "links": []}
    for x in sections:
        if not x.reinforcement:
            continue
        key = "links" if x.kind == "shear" else _bar_key(line, beam_id, x.location)
        if key is not None and x.reinforcement not in out[key]:
            out[key].append(x.reinforcement)
    return {k: ", ".join(v) for k, v in out.items()}
