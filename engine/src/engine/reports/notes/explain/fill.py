"""Choosing and filling the explanations of one element (spec 24 step 24d).

Results and checks are explained; the intermediate steps that lead to them are named in the
`covers` of the result's template (founder). Each kind of step is explained once per element,
at the governing section of its group (else where it first appears), and wherever it fails.
"""

import re
from collections.abc import Mapping, Sequence

from engine.calc_trace.display import format_fixed
from engine.calc_trace.schemas import CalcStepModel, CheckModel
from engine.reports.grouping import group_steps
from engine.reports.notes.explain import beam_bs8110, beam_ec2, beam_shared, foundation, slab
from engine.reports.notes.explain.template import Library, Template, for_code
from engine.reports.sheet_content import ANALYSIS_GROUP, governing_locations, raw_location

# element kind → design code → library (a code's own template comes before the shared one)
LIBRARIES: dict[str, dict[str, Library]] = {
    "beam": {
        "BS8110": {**for_code(beam_shared.TEXTS, "BS8110"), **beam_bs8110.TEXTS},
        "EC2": {**for_code(beam_shared.TEXTS, "EC2"), **beam_ec2.TEXTS},
    },
    "slab": {
        "BS8110": for_code({**slab.SHARED, **slab.BS8110}, "BS8110"),
        "EC2": for_code({**slab.SHARED, **slab.EC2}, "EC2"),
    },
    "foundation": {
        "BS8110": for_code({**foundation.SHARED, **foundation.BS8110}, "BS8110"),
        "EC2": for_code({**foundation.SHARED, **foundation.EC2}, "EC2"),
    },
}
_PLACE = re.compile(r"\{(\w+)\}")
_OUTCOME = {
    ("<=", "pass"): "Here {value} is within the {limit} allowed.",
    ("<=", "fail"): "Here {value} is more than the {limit} allowed, so this check is not met.",
    (">=", "pass"): "Here {value} meets the {limit} needed.",
    (">=", "fail"): "Here {value} is less than the {limit} needed, so this check is not met.",
    ("==", "pass"): "Here both are {value}.",
    ("==", "fail"): "Here {value} was used but {limit} was chosen, so this check is not met.",
}
NONE = "Here there is none."  # a moment the engine found nowhere (a cantilever never sags)
_COMPARATORS = {"<": "<=", ">": ">="}


def kind(step_id: str) -> str:
    """The kind of a step, "<group>.<key>": its id without the element, the section and any
    count ("beam.B1.flexure.span1.K" → "flexure.K"). Beam-line loads are named by source:
    every source's step is of one kind."""
    element, _, group, *rest = step_id.split(".")
    if element == "slab":
        return f"{group}.{_slab_key(rest)}"
    if element == "foundation":
        return _foundation_kind([group, *rest])
    if group == "strap":  # "beam.F4.strap.flexure.…": a strap beam, explained as a beam; its
        group, *rest = rest  # shear is taken at the column face ("strap.V"), not at a support
        if group == "shear" and rest[-1] == "V":
            return "shear.strap_V"
    if rest[0] == "assumption":
        return f"{group}.assumption.{rest[1]}"
    if group == "loads":
        if rest[0] in ("sum", "reaction"):
            return f"loads.{rest[0]}"
        return f"loads.{rest[-1] if rest[-1] in ('gk', 'qk') else 'source'}"
    key = re.sub(r"^beff_\d+$", "beff", rest[-1])
    return f"{group}.{key}"


def _slab_key(rest: Sequence[str]) -> str:
    """Conditions and strip ends are of one kind each; the steel of distribution bars, simple
    edges and corners is told apart from the main bars'."""
    first, last = rest[0], rest[-1]
    if first in ("assumption", "coefficients", "two_way", "tip"):
        return f"assumption.{last}" if first == "assumption" and len(rest) > 1 else first
    if last.startswith("end_"):
        return "end"
    if last not in ("as_min", "as_req", "bars", "as_prov", "extent", "torsion"):
        return last
    if first == "distribution" or first.startswith("corner_"):
        return f"{first.partition('_')[0]}.{last}"
    return f"top.{last}" if first.endswith("_top") else last


def _foundation_kind(path: Sequence[str]) -> str:
    """A strap footing's two pads are footings like any other. Shear across the footing and
    punching around the column are told apart."""
    if path[0] in ("boundary", "interior"):
        path = path[1:]
    form, last = path[0], path[-1]
    if form in ("sizing", "flexure"):
        return f"{form}.{last}"
    if form == "detailing":
        return f"detailing.{last.partition('_')[0]}"
    if form == "strap":
        return f"strap.{last}"
    where = path[1:-1]
    if any("punching" in x for x in where):
        return f"punching.{last}"
    if any(x.startswith("shear") for x in where):
        return f"shear.{last}"
    return f"footing.top.{last}" if last == "M" and "top_x" in where else f"footing.{last}"


def template_for(step_id: str, code: str) -> Template | None:
    library = LIBRARIES.get(step_id.split(".")[0], {}).get(code, {})
    return library.get(kind(step_id))


def explain_steps(
    steps: Sequence[CalcStepModel], code: str, printed: Sequence[CalcStepModel]
) -> dict[str, str]:
    """Step id → its paragraph, for the printed steps of one element that get one. `steps`:
    all of the element's steps (the governing sections and the values named)."""
    by_id = {s.id: s for s in steps}
    checks = [(name, s) for name, s in group_steps(steps) if name != ANALYSIS_GROUP]
    governing = {name: where for name, (where, _) in governing_locations(checks).items()}
    chosen: dict[tuple[str, str], CalcStepModel] = {}
    for s in printed:
        if template_for(s.id, code) is None:
            continue
        name, here = (s.id.partition(".")[0], kind(s.id)), raw_location(s)
        first = chosen.setdefault(name, s)
        if here == governing.get(s.group) and raw_location(first) != here:
            chosen[name] = s
    failing = [s for s in printed if s.check is not None and s.check.status == "fail"]
    out = {}
    for s in [*chosen.values(), *failing]:
        template = template_for(s.id, code)
        text = None if template is None else filled(template, s, by_id)
        if text is not None:
            out[s.id] = text
    return out


def filled(
    template: Template, step: CalcStepModel, by_id: Mapping[str, CalcStepModel]
) -> str | None:
    """The paragraph, or None when a value it names is not in this section's steps."""
    result = NONE if step.value_text == "none" else template.result
    if step.check is not None and step.check.status != "info":
        outcome = _COMPARATORS.get(step.check.comparator, step.check.comparator)
        sentence = _OUTCOME[(outcome, step.check.status)]
        if template.failed and step.check.status == "fail":
            sentence = template.failed
        result = f"{sentence} {_share(step.check)} {result}"
    prefix = step.id.rpartition(".")[0]
    texts = {"value": with_unit(step.value_text, step)}
    if step.check is not None:
        texts["limit"] = with_unit(step.check.limit_text, step)
    text = f"{template.why} {result}"
    for name in _PLACE.findall(text):
        if name not in texts:
            other = by_id.get(f"{prefix}.{name}")
            if other is None:
                return None
            texts[name] = with_unit(other.value_text, other)
    return " ".join(_PLACE.sub(lambda m: texts[m[1]], text).split())


def with_unit(text: str, step: CalcStepModel) -> str:
    return f"{text} {step.unit_text}".strip()


def _share(check: CheckModel) -> str:
    """ "It uses 88 % of the allowed value." from the stored utilisation of an upper limit
    that passes (a ratio checked against one says so itself)."""
    if check.comparator not in ("<=", "<") or check.status != "pass" or check.limit == 1:
        return ""
    if check.utilisation is None:
        return ""
    return f"It uses {format_fixed(check.utilisation * 100, 0)} % of the allowed value."
