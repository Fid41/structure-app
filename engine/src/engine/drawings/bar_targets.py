"""Which bar override a drawing label stands for (spec 26 step 2, unit 6.4b-3).

A bar change made on a drawing goes through the existing overrides: a beam's bottom bars (the
beams that make the span) or top bars (the beams ending at the support), a column's bars or
link size on one storey, a pad's or strip's bars each way. On a grouped drawing it applies to
every member of the group by default, or to one member only (which splits the group: the new
drawing inherits the edits). Slab labels, links of beams, through, hanger and starter bars,
combined and strap footings are not changed here (said why).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from engine.analysis.beam_lines import BeamLine, beam_lines
from engine.analysis.calc_steps import support_label
from engine.drawings.scene import DrawingHead
from engine.model.elements import Beam, Column, Foundation
from engine.model.project import Project

# Line positions closer than this are the same point (as the beam designer's overrides).
SAME_POINT_mm = 1.0

Form = str  # "bars" (3Y20), "spaced" (Y16 @ 200) or "link" (8)


@dataclass(frozen=True)
class BarPlace:
    element_id: str
    field: str  # set_property field: "bars" or "link_mm"
    key: str  # beam: bottom / top_start / top_end; column: storey id; footing: x / y
    member: str  # the group member it belongs to (a beam line or an element)


@dataclass(frozen=True)
class BarTarget:
    what: str  # "Bottom bars, span 1"
    form: Form
    places: tuple[BarPlace, ...]
    current: str  # the engineer's override on the first place, "" = Auto (the design's)


class NotEditableError(ValueError):
    """The label is not changed from the drawing (the message says why)."""


def bar_target(project: Project, head: DrawingHead, item_id: str) -> BarTarget:
    parts = item_id[item_id.index("label:") :].split(":")[1:] if "label:" in item_id else []
    if head.kind == "beam" and len(parts) >= 2:
        return _beam(project, head.members, parts[0], parts[1])
    if head.kind == "column" and len(parts) >= 2:
        return _column(project, head.members, parts[0], parts[1])
    if head.kind == "foundation" and len(parts) >= 3 and parts[1] == "bottom":
        return _footing(project, head.members, parts[2])
    if head.kind == "slab":
        raise NotEditableError(
            "slab bars are read-only on drawings (slab bar overrides come later)"
        )
    raise NotEditableError(f"{item_id} is not changed from the drawing")


def _lines(project: Project, ids: Sequence[str]) -> list[BeamLine]:
    wanted, found = set(ids), dict[str, BeamLine]()
    for storey in project.storeys:
        found |= {line.id: line for line in beam_lines(project, storey.id) if line.id in wanted}
    return [found[i] for i in ids if i in found]


def _beam(project: Project, members: Sequence[str], location: str, role: str) -> BarTarget:
    places: list[BarPlace] = []
    if role == "bottom" and location.startswith("span"):
        span = int(location.removeprefix("span")) - 1
        what = f"Bottom bars, span {span + 1}"
        for line in _lines(project, members):
            a, b = line.supports[span].x_mm, line.supports[span + 1].x_mm
            places += [
                BarPlace(x.beam_id, "bars", "bottom", line.id)
                for x in line.beams
                if min(x.start_x_mm, x.end_x_mm) < b - SAME_POINT_mm
                and max(x.start_x_mm, x.end_x_mm) > a + SAME_POINT_mm
            ]
    elif role == "top" and location.startswith("support"):
        letter = location.removeprefix("support")
        what = f"Top bars, support {letter}"
        for line in _lines(project, members):
            i = next(k for k in range(len(line.supports)) if support_label(k) == letter)
            x0 = line.supports[i].x_mm
            for x in line.beams:
                for key, at in (("top_start", x.start_x_mm), ("top_end", x.end_x_mm)):
                    if abs(at - x0) <= SAME_POINT_mm:
                        places.append(BarPlace(x.beam_id, "bars", key, line.id))
    else:
        raise NotEditableError(
            "only bottom bars of a span and top bars over a support are changed here"
            " (link legs in Properties)"
        )
    return BarTarget(what, "bars", tuple(places), _current(project, places[0]) if places else "")


def _column(project: Project, members: Sequence[str], storey: str, role: str) -> BarTarget:
    if role not in ("main", "link"):
        raise NotEditableError("starter bars follow the column's bars at its lowest storey")
    field = "bars" if role == "main" else "link_mm"
    places = tuple(BarPlace(c, field, storey, c) for c in members)
    name = next((s.name for s in project.storeys if s.id == storey), storey)
    what = f"{'Bars' if role == 'main' else 'Link size'}, {name}"
    return BarTarget(
        what, "bars" if role == "main" else "link", places, _current(project, places[0])
    )


def _footing(project: Project, members: Sequence[str], axis: str) -> BarTarget:
    footings = [e for e in project.elements if isinstance(e, Foundation) and e.id in members]
    if any(f.foundation_type not in ("pad", "strip") for f in footings):
        raise NotEditableError("combined and strap footing bars are changed in Properties")
    places = tuple(BarPlace(f.id, "bars", axis, f.id) for f in footings)
    return BarTarget(f"Bottom bars along {axis}", "spaced", places, _current(project, places[0]))


def _current(project: Project, place: BarPlace) -> str:
    """The engineer's override at the place as typed text, "" when the design chooses."""
    element = next(e for e in project.elements if e.id == place.element_id)
    letter = project.settings.bar_prefix()
    if isinstance(element, Beam):
        choice = getattr(element.bars, place.key) if element.bars else None
        return choice.arrangement().label(letter) if choice else ""
    if isinstance(element, Column):
        if place.field == "link_mm":
            link = next((x for x in element.link_mm if x.storey_id == place.key), None)
            return f"{link.link_mm:g}" if link else ""
        bars = next((x for x in element.bars if x.storey_id == place.key), None)
        return f"{bars.count}{letter}{bars.diameter_mm:g}" if bars else ""
    assert isinstance(element, Foundation)
    spaced = getattr(element.bars, place.key) if element.bars else None
    return f"{letter}{spaced.diameter_mm:g} @ {spaced.spacing_mm:g}" if spaced else ""


def bar_values(
    project: Project, places: Sequence[BarPlace], text: str
) -> dict[str, dict[str, object]]:
    """The set_property value for each element: its stored overrides with these places set to
    `text` ("" = back to the design's choice), the others kept."""
    values: dict[str, dict[str, object]] = {}
    for place in places:
        element = next(e for e in project.elements if e.id == place.element_id)
        given: object = text or None
        if place.field == "link_mm" and text:
            given = float(text)
        if isinstance(element, Column):  # merged by storey by the command
            values.setdefault(place.element_id + "|" + place.field, {})[place.key] = given
            continue
        stored = getattr(element, "bars", None)
        base = stored.model_dump() if stored is not None else {}
        entry = values.setdefault(place.element_id + "|" + place.field, dict(base))
        entry[place.key] = given
    return values
