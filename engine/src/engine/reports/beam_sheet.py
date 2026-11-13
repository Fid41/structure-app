"""Calc sheet inputs for a quick beam (spec 06 step 2a): the section table rows.

Every string is the engine's display text: design M / V and As,req (or Asv/sv) are the step
`value_text` with its unit, bars and links the section summary the calc panel shows, and the
utilisation the largest check utilisation of the section's steps (2 dp, as
`max_utilisation_text`).
"""

from dataclasses import dataclass

from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.calc_trace.types import ResultStatus
from engine.design.quick_beam import QuickBeamResult, SectionSummary
from engine.reports.grouping import location_label
from engine.reports.sheet_content import max_utilisation, raw_location, utilisation_text

# Step keys and groups that make up each kind of section (ids `<el>.<id>.<group>.<loc>.<key>`).
_FLEXURE_GROUPS = ("geometry", "flexure", "detailing", "deflection")
_SHEAR_GROUPS = ("shear",)
_ACTION_KEY = {"sagging": ("flexure", "M"), "hogging": ("flexure", "M"), "shear": ("shear", "V")}
_REQUIRED_KEY = {
    "sagging": ("detailing", "as_design"),
    "hogging": ("detailing", "as_design"),
    "shear": ("shear", "asv_sv"),
}


@dataclass(frozen=True)
class SectionRow:
    """One row of the section table, as printed."""

    location: str
    kind: str
    design_action: str
    required: str
    reinforcement: str
    utilisation: str
    status: ResultStatus


def with_unit(step: CalcStepModel) -> str:
    return f"{step.value_text} {step.unit_text}" if step.unit_text else step.value_text


def beam_section_rows(result: QuickBeamResult) -> tuple[SectionRow, ...]:
    model = DesignResultModel.from_domain(result.design)
    return tuple(_row(section, model.steps) for section in result.sections)


def _find(steps: list[CalcStepModel], location: str, group: str, key: str) -> str:
    for step in steps:
        last = step.id.rsplit(".", 1)[-1]
        if step.group == group and raw_location(step) == location and last == key:
            return with_unit(step)
    return ""


def _row(section: SectionSummary, steps: list[CalcStepModel]) -> SectionRow:
    groups = _SHEAR_GROUPS if section.kind == "shear" else _FLEXURE_GROUPS
    own = [s for s in steps if s.group in groups and raw_location(s) == section.location]
    return SectionRow(
        location=location_label(section.location),
        kind=section.kind,
        design_action=_find(steps, section.location, *_ACTION_KEY[section.kind]),
        required=_find(steps, section.location, *_REQUIRED_KEY[section.kind]),
        reinforcement=section.reinforcement,
        utilisation=utilisation_text(max_utilisation(own)),
        status=section.status,
    )
