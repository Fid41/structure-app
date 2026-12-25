"""A stored element's calc sheet parts, by kind (spec 24 step 24a): one place shared by the
single-element calc sheet route and the Structural Notes."""

from typing import Any

from engine.analysis.diagram import Peak
from engine.calc_trace.types import DesignResult
from engine.design.beam_designer import code_inputs
from engine.design.beam_sections import SectionSummary
from engine.model.elements import Column, Foundation, Slab
from engine.model.project import Project
from engine.reports.beam_sheet import section_rows
from engine.reports.calc_sheet import SheetHeader, build_calc_sheet
from engine.reports.column_sheet import column_parts
from engine.reports.diagrams import BeamDiagrams, Envelope, PlotPoint
from engine.reports.foundation_sheet import foundation_parts
from engine.reports.parts import SheetParts
from engine.reports.sheet_content import Detail
from engine.reports.slab_sheet import slab_parts


def stored_diagrams(diagram: dict[str, Any]) -> BeamDiagrams:
    """A building beam's BMD/SFD from its stored diagram (spec 18 step 2a)."""

    def envelope(key: str, kind: str) -> Envelope:
        segments = tuple(
            tuple(PlotPoint(x, high, low) for x, high, low in span[key])
            for span in diagram["spans"]
        )
        labels = tuple(Peak(**p) for p in diagram["peaks"] if p["kind"] == kind)
        return Envelope(segments, labels)

    return BeamDiagrams(envelope("moment_plot", "moment"), envelope("shear_plot", "shear"))


def element_parts(
    project: Project, element_id: str, result: DesignResult, design: dict[str, Any]
) -> SheetParts:
    element = next((e for e in project.elements if e.id == element_id), None)
    if isinstance(element, Slab):  # spec 19 step 3b-1
        return slab_parts(project, element, result)
    if isinstance(element, Column):  # spec 20 step 2c
        return column_parts(project, element)
    if isinstance(element, Foundation):  # spec 22 step 1d
        return foundation_parts(project, element, result)
    inputs = code_inputs(project)  # a beam (spec 18)
    sections = [SectionSummary(**x) for x in design["sections"]]
    return SheetParts(
        sections=section_rows(result, sections, inputs.shear_required_key),
        diagrams=stored_diagrams(design["diagram"]),
        required_heading=inputs.section_required_heading,
    )


def sheet_from_parts(
    header: SheetHeader, result: DesignResult, parts: SheetParts, detail: Detail
) -> bytes:
    return build_calc_sheet(
        header,
        result,
        parts.element_summary,
        detail=detail,
        sections=parts.sections,
        diagrams=parts.diagrams,
        required_heading=parts.required_heading,
        location_names=parts.location_names,
        action_heading=parts.action_heading,
    )
