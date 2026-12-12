"""Designed building beams (spec 18 step 2a): one beam's stored design for the calc panel, the
Beams results table and its CSV, and the calc sheet PDF of one beam.

Everything is read from the stored results of the last Design run; nothing is designed here.
A beam whose inputs changed since is flagged out of date, and its calc sheet prints the
"OUT OF DATE" banner on every page (founder). 404 for a beam without a stored design, 409
without an open project.
"""

import csv
import io
import re
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, JsonValue

from engine.analysis.diagram import Peak
from engine.calc_trace import DesignResult
from engine.calc_trace.display import value_text
from engine.calc_trace.schemas import CalcStepModel, DesignResultModel, SuggestionModel
from engine.codes import get_code
from engine.design.beam_designer import code_inputs
from engine.design.beam_sections import SectionSummary
from engine.io.traces import decode_trace
from engine.model.elements import Beam, Column, Foundation, Slab
from engine.model.project import Project
from engine.reports.beam_sheet import section_rows
from engine.reports.calc_sheet import SheetHeader, build_calc_sheet
from engine.reports.column_sheet import build_column_sheet
from engine.reports.diagrams import BeamDiagrams, Envelope, PlotPoint
from engine.reports.foundation_sheet import build_foundation_sheet
from engine.reports.sheet_content import utilisation_text
from engine.reports.slab_sheet import build_slab_sheet

from .project import run_session_action, session_of
from .quick_beam import section_out
from .quick_beam_schemas import MomentPointOut, PeakOut, SectionOut, ShearPointOut
from .reports_schemas import SheetHeaderIn

router = APIRouter()
PDF = "application/pdf"
CSV = "text/csv; charset=utf-8"
SUGGESTION_FIELDS = ("message", "field", "proposed_value", "check_ids")


class SuggestionOut(BaseModel):
    message: str
    field: str
    proposed_value: float | str
    location: str
    action: JsonValue  # {"kind": "set_property", …} | {"kind": "settings", …} | None


class DiagramSpanOut(BaseModel):
    moment_plot: list[MomentPointOut]
    shear_plot: list[ShearPointOut]


class BeamDiagramOut(BaseModel):
    """The beam's own BMD/SFD (x from its line's start), as the calc panel draws it."""

    spans: list[DiagramSpanOut]
    peaks: list[PeakOut]


class BeamDesignOut(BaseModel):
    element_id: str
    line: str
    code_label: str
    out_of_date: bool
    design: DesignResultModel
    sections: list[SectionOut]
    suggestions: list[SuggestionOut]  # in the order of design.suggestions
    warnings: list[str]
    analysis: BeamDiagramOut


class BeamRowOut(BaseModel):
    element_id: str
    line: str
    storey_name: str
    span_text: str  # m
    size_text: str  # "230×450"
    bottom: str
    top_start: str
    top_end: str
    links: str
    utilisation_text: str
    status: str
    out_of_date: bool


class BeamsOut(BaseModel):
    code_label: str
    rows: list[BeamRowOut]


class BeamSheetRequest(BaseModel):
    header: SheetHeaderIn = SheetHeaderIn()
    detail: Literal["standard", "full"] = "standard"


def _design(data: dict[str, JsonValue]) -> dict[str, Any] | None:
    design = data.get("design")
    return design if isinstance(design, dict) else None


def _stored(
    request: Request, element_id: str
) -> tuple[Project, dict[str, Any], DesignResult, bool]:
    project, design, result, stale, _ = stored_at(request, element_id)
    return project, design, result, stale


def stored_at(
    request: Request, element_id: str
) -> tuple[Project, dict[str, Any], DesignResult, bool, int]:
    """The element's stored design, its trace, whether it is out of date, and the model
    revision of the project it was read from."""
    session = session_of(request)

    def run() -> tuple[Project, dict[str, Any], DesignResult, bool, int]:
        with session.lock:
            opened = session.current()
            trace = session.trace(element_id)
        project = opened.project
        result = next((r for r in project.results if r.element_id == element_id), None)
        design = None if result is None else _design(result.data)
        if result is None or design is None or trace is None:
            raise HTTPException(404, f"{element_id} has no stored design")
        steps = tuple(CalcStepModel.model_validate(s).to_domain() for s in decode_trace(trace))
        suggestions = tuple(  # columns store none: worked out on demand (spec 20 step 2b)
            SuggestionModel.model_validate({k: s[k] for k in SUGGESTION_FIELDS}).to_domain()
            for s in design.get("suggestions", [])
        )
        stale = result.status == "out_of_date"
        found = DesignResult.from_steps(steps, suggestions)
        return project, design, found, stale, opened.history.model_revision

    return run_session_action(run)


@router.get("/results/{element_id}/design")
def get_beam_design(request: Request, element_id: str) -> BeamDesignOut:
    project, design, result, stale = _stored(request, element_id)
    if "line" not in design:  # a slab (spec 19): /results/{id}/slab-design
        raise HTTPException(404, f"{element_id} has no stored beam design")
    return BeamDesignOut(
        element_id=element_id,
        line=design["line"],
        code_label=project.settings.code_label(),
        out_of_date=stale,
        design=DesignResultModel.from_domain(result),
        sections=[section_out(SectionSummary(**x)) for x in design["sections"]],
        suggestions=[SuggestionOut.model_validate(s) for s in design["suggestions"]],
        warnings=design["warnings"],
        analysis=_diagram_out(design["diagram"]),
    )


def _diagram_out(diagram: dict[str, Any]) -> BeamDiagramOut:
    return BeamDiagramOut(
        spans=[
            DiagramSpanOut(
                moment_plot=[
                    MomentPointOut(x_m=x, moment_max_kNm=a, moment_min_kNm=b)
                    for x, a, b in span["moment_plot"]
                ],
                shear_plot=[
                    ShearPointOut(x_m=x, shear_max_kN=a, shear_min_kN=b)
                    for x, a, b in span["shear_plot"]
                ],
            )
            for span in diagram["spans"]
        ],
        peaks=[PeakOut.model_validate(p) for p in diagram["peaks"]],
    )


def _rows(project: Project) -> list[BeamRowOut]:
    names = {s.id: s.name for s in project.storeys}
    beams = {e.id: e for e in project.elements if isinstance(e, Beam)}
    nodes = {n.id: n for n in project.nodes}
    rows = []
    for r in sorted(project.results, key=lambda x: natural_key(x.element_id)):
        design, beam = _design(r.data), beams.get(r.element_id)
        if design is None or beam is None:
            continue
        a, b = nodes[beam.start_node], nodes[beam.end_node]
        length_m = ((b.x_mm - a.x_mm) ** 2 + (b.y_mm - a.y_mm) ** 2) ** 0.5 / 1000
        bars = design["bars"]
        rows.append(
            BeamRowOut(
                element_id=beam.id,
                line=design["line"],
                storey_name=names.get(beam.storey_id, beam.storey_id),
                span_text=value_text(length_m, "m"),
                size_text=f"{beam.b_mm:g}×{beam.h_mm:g}",
                bottom=bars["bottom"],
                top_start=bars["top_start"],
                top_end=bars["top_end"],
                links=bars["links"],
                utilisation_text=utilisation_text(design["max_utilisation"]),
                status=r.run_status or r.status,
                out_of_date=r.status == "out_of_date",
            )
        )
    return rows


def natural_key(element_id: str) -> tuple[str, int, str]:
    """B1, B2, …, B10 (not B1, B10, B2)."""
    match = re.match(r"^(\D*)(\d+)(.*)$", element_id)
    if match is None:
        return (element_id, 0, "")
    return (match[1], int(match[2]), match[3])


def _project(request: Request) -> Project:
    session = session_of(request)

    def run() -> Project:
        with session.lock:
            return session.current().project

    return run_session_action(run)


@router.get("/results/beams")
def get_beams(request: Request) -> BeamsOut:
    project = _project(request)
    return BeamsOut(code_label=project.settings.code_label(), rows=_rows(project))


def beams_csv(project: Project, today: date) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerows(
        [
            ["Beams"],
            ["Project", project.settings.name],
            ["Design code", project.settings.code_edition_text()],
            ["Date", today.isoformat()],
            ["Units", "span m; size mm"],
            [],
            [
                "Beam",
                "Line",
                "Storey",
                "Out of date",
                "Span (m)",
                "b×h (mm)",
                "Bottom bars",
                "Top bars (start)",
                "Top bars (end)",
                "Links",
                "Utilisation",
                "Status",
            ],
        ]
    )
    for r in _rows(project):
        w.writerow(
            [
                r.element_id,
                r.line,
                r.storey_name,
                "yes" if r.out_of_date else "no",
                r.span_text,
                r.size_text,
                r.bottom,
                r.top_start,
                r.top_end,
                r.links,
                r.utilisation_text,
                r.status,
            ]
        )
    return out.getvalue().encode("utf-8-sig")


@router.get(
    "/results/beams.csv",
    response_class=Response,
    responses={200: {"content": {CSV: {"schema": {"type": "string"}}}}},
)
def get_beams_csv(request: Request) -> Response:
    project = _project(request)
    name = re.sub(r"[^A-Za-z0-9._ -]", "-", f"{project.settings.name or 'project'}-beams.csv")
    disposition = {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(beams_csv(project, date.today()), media_type=CSV, headers=disposition)


def _diagrams(diagram: dict[str, Any]) -> BeamDiagrams:
    def envelope(key: str, kind: str) -> Envelope:
        segments = tuple(
            tuple(PlotPoint(x, high, low) for x, high, low in span[key])
            for span in diagram["spans"]
        )
        labels = tuple(Peak(**p) for p in diagram["peaks"] if p["kind"] == kind)
        return Envelope(segments, labels)

    return BeamDiagrams(envelope("moment_plot", "moment"), envelope("shear_plot", "shear"))


@router.post(
    "/results/{element_id}/calc-sheet",
    response_class=Response,
    responses={200: {"content": {PDF: {"schema": {"type": "string", "format": "binary"}}}}},
)
def post_beam_calc_sheet(request: Request, element_id: str, body: BeamSheetRequest) -> Response:
    project, design, result, stale = _stored(request, element_id)
    code = get_code(project.settings.code, project.settings.code_settings())
    inputs = code_inputs(project)
    label, short = inputs.header_labels(code)
    h = body.header
    disposition = {"Content-Disposition": f'attachment; filename="{element_id}-calc-sheet.pdf"'}
    header = SheetHeader(
        job_number=h.job_number,
        project=h.project or project.settings.name,
        element_id=element_id,
        code_label=label,
        code_short=short,
        made_by=h.made_by or project.settings.engineer,
        checked_by=h.checked_by,
        date_text=h.date,
        revision=h.revision,
        company=h.company,
        out_of_date=stale,
    )
    slab = next((e for e in project.elements if e.id == element_id), None)
    if isinstance(slab, Slab):  # spec 19 step 3b-1
        pdf = build_slab_sheet(project, slab, header, result, body.detail)
        return Response(pdf, media_type=PDF, headers=disposition)
    if isinstance(slab, Column):  # spec 20 step 2c
        pdf = build_column_sheet(project, slab, header, result, body.detail)
        return Response(pdf, media_type=PDF, headers=disposition)
    if isinstance(slab, Foundation):  # spec 22 step 1d
        pdf = build_foundation_sheet(project, slab, header, result, body.detail)
        return Response(pdf, media_type=PDF, headers=disposition)
    sections = [SectionSummary(**x) for x in design["sections"]]
    pdf = build_calc_sheet(
        header,
        result,
        detail=body.detail,
        sections=section_rows(result, sections, inputs.shear_required_key),
        diagrams=_diagrams(design["diagram"]),
        required_heading=inputs.section_required_heading,
    )
    return Response(pdf, media_type=PDF, headers=disposition)
