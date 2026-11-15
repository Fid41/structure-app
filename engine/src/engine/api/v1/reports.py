"""POST /api/v1/reports/calc-sheet: the PDF calc sheet for one quick beam (spec 06 step 3).

The design is re-run here from the beam inputs, so the PDF can only show what the engine
computed: results are never accepted from the caller.
"""

from fastapi import APIRouter, Response

from engine.reports.beam_sheet import beam_element_summary, beam_section_rows
from engine.reports.calc_sheet import SheetHeader, build_calc_sheet
from engine.reports.diagrams import beam_diagrams

from .quick_beam import run_quick_beam
from .reports_schemas import CalcSheetRequest

router = APIRouter(prefix="/reports")

PDF = "application/pdf"


@router.post(
    "/calc-sheet",
    response_class=Response,
    responses={200: {"content": {PDF: {"schema": {"type": "string", "format": "binary"}}}}},
)
def post_calc_sheet(request: CalcSheetRequest) -> Response:
    """The calc sheet as PDF bytes. 422 with a message when the beam cannot be designed."""
    code, beam, result = run_quick_beam(request.beam)
    h = request.header
    code_label, code_short = beam.code_inputs.header_labels(code)
    header = SheetHeader(
        job_number=h.job_number,
        project=h.project,
        element_id=beam.element_id,
        code_label=code_label,
        code_short=code_short,
        made_by=h.made_by,
        checked_by=h.checked_by,
        date_text=h.date,
        revision=h.revision,
        company=h.company,
    )
    pdf = build_calc_sheet(
        header,
        result.design,
        beam_element_summary(beam),
        detail=request.detail,
        sections=beam_section_rows(result, beam.code_inputs.shear_required_key),
        diagrams=beam_diagrams(result.analysis),
        required_heading=beam.code_inputs.section_required_heading,
    )
    filename = f"{beam.element_id}-calc-sheet.pdf"
    return Response(
        pdf, media_type=PDF, headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )
