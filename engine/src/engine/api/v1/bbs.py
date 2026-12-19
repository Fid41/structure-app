"""Bar bending schedule endpoints (spec 25 step 3a): the schedule as engine text, its CSV and its
PDF, for the whole building or filtered by storey and/or member type. Built from the stored
designs; a schedule with any scheduled element out of date still exports, marked "OUT OF DATE –
NOT FOR CUTTING" (founder). Wastage (project setting) applies to the mass totals only."""

import csv
import io
import re
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from engine.codes import get_code
from engine.design.errors import DesignInputError
from engine.detailing.bbs import FOUNDATIONS, MemberType, Schedule, building_schedule
from engine.model.project import Project
from engine.reports.bbs_sheet import (
    COLUMNS,
    NOT_FOR_CUTTING,
    PROVISIONAL_MARKS,
    BbsHeader,
    build_bbs_sheet,
    row_cells,
    totals_rows,
)

from .beam_results import CSV, PDF, _project
from .reports_schemas import SheetHeaderIn

router = APIRouter()
Kind = Literal["beam", "slab", "column", "foundation"]
Storeys = Annotated[list[str] | None, Query()]  # ?storey=S1&storey=S2 ("" = foundations)
Types = Annotated[list[Kind] | None, Query()]


class BbsRowOut(BaseModel):
    member_type: Kind
    cells: list[str]  # in `columns` order, as printed
    member_ids: list[str]  # the members the row's group covers (for selection)


class BbsTotalOut(BaseModel):
    label: str
    value: str


class BbsOut(BaseModel):
    code_label: str
    columns: list[str]
    rows: list[BbsRowOut]
    totals: list[BbsTotalOut]
    partial: str  # "" for the whole building
    out_of_date: bool
    rounding_rule: str
    warnings: list[str]
    foundations_key: str  # the storey key of foundation bars in the filter


class BbsHeaderIn(SheetHeaderIn):
    """The calc sheet's header fields (project = project / site, made by = prepared by) and the
    BS 8666 schedule and drawing references; request only, never stored."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schedule_ref: str = Field(default="", max_length=200)
    drawing_ref: str = Field(default="", max_length=200)


class BbsSheetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    header: BbsHeaderIn = BbsHeaderIn()
    storey_ids: list[str] | None = None  # None: every storey ("" = the foundations)
    member_types: list[Kind] | None = None  # None: every member type


def schedule_of(
    project: Project, storey_ids: list[str] | None, member_types: list[Kind] | None
) -> tuple[Schedule, bool]:
    """The schedule, and whether any element in it is out of date; 422 with the reason when a
    member's design is missing or a filter names an unknown storey."""
    known = {FOUNDATIONS, *(s.id for s in project.storeys)}
    unknown = [s for s in storey_ids or [] if s not in known]
    if unknown:
        raise HTTPException(422, f"unknown storey: {', '.join(unknown)}")
    code = get_code(project.settings.code, project.settings.code_settings())
    types: list[MemberType] | None = list(member_types) if member_types is not None else None
    try:
        s = building_schedule(
            project, code, project.settings.bbs_wastage_percent, storey_ids, types
        )
    except DesignInputError as error:
        raise HTTPException(422, str(error)) from error
    stale = any(r.status == "out_of_date" for r in project.results if r.element_id in s.member_ids)
    return s, stale


@router.get("/results/bbs")
def get_bbs(
    request: Request,
    storey: Storeys = None,
    member_type: Types = None,
) -> BbsOut:
    project = _project(request)
    s, stale = schedule_of(project, storey, member_type)
    return BbsOut(
        code_label=project.settings.code_label(),
        columns=list(COLUMNS),
        rows=[
            BbsRowOut(member_type=r.member_type, cells=row_cells(r), member_ids=list(r.member_ids))
            for r in s.rows
        ],
        totals=[BbsTotalOut(label=a, value=b) for a, b in totals_rows(s)],
        partial=s.partial,
        out_of_date=stale,
        rounding_rule=s.rounding_rule,
        warnings=list(s.warnings),
        foundations_key=FOUNDATIONS,
    )


def bbs_csv(project: Project, s: Schedule, stale: bool, today: date) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    if stale:
        w.writerow([NOT_FOR_CUTTING])
    if s.provisional:
        w.writerow([PROVISIONAL_MARKS])
    w.writerows(
        [
            ["Bar bending schedule (BS 8666)"],
            ["Project", project.settings.name],
            ["Design code", project.settings.code_edition_text()],
            ["Date", today.isoformat()],
            ["Units", "lengths mm; mass kg"],
        ]
    )
    if s.partial:
        w.writerow([s.partial])
    w.writerows([[], list(COLUMNS), *(row_cells(r) for r in s.rows), []])
    w.writerows([[a, b] for a, b in totals_rows(s)])
    w.writerow([s.rounding_rule])
    w.writerows([["Warning", x] for x in s.warnings])
    return out.getvalue().encode("utf-8-sig")


def _file_name(project: Project, suffix: str) -> dict[str, str]:
    name = re.sub(r"[^A-Za-z0-9._ -]", "-", f"{project.settings.name or 'project'}-bbs.{suffix}")
    return {"Content-Disposition": f'attachment; filename="{name}"'}


@router.get(
    "/results/bbs.csv",
    response_class=Response,
    responses={200: {"content": {CSV: {"schema": {"type": "string"}}}}},
)
def get_bbs_csv(
    request: Request,
    storey: Storeys = None,
    member_type: Types = None,
) -> Response:
    project = _project(request)
    s, stale = schedule_of(project, storey, member_type)
    body = bbs_csv(project, s, stale, date.today())
    return Response(body, media_type=CSV, headers=_file_name(project, "csv"))


@router.post(
    "/results/bbs.pdf",
    response_class=Response,
    responses={200: {"content": {PDF: {"schema": {"type": "string", "format": "binary"}}}}},
)
def post_bbs_pdf(request: Request, body: BbsSheetRequest) -> Response:
    project = _project(request)
    s, stale = schedule_of(project, body.storey_ids, body.member_types)
    h = body.header
    header = BbsHeader(
        project=h.project or project.settings.name,
        schedule_ref=h.schedule_ref,
        drawing_ref=h.drawing_ref,
        revision=h.revision,
        date_text=h.date,
        prepared_by=h.made_by or project.settings.engineer,
        checked_by=h.checked_by,
        company=h.company,
        code_short=project.settings.code_label(),
    )
    pdf = build_bbs_sheet(header, s, stale)
    return Response(pdf, media_type=PDF, headers=_file_name(project, "pdf"))
