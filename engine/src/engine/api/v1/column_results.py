"""Designed building columns (spec 20 step 2c): one column's stored design for the calc panel,
with its fixes worked out on demand, and the Columns results table and its CSV. The calc
sheet PDF is `POST /results/{id}/calc-sheet` (shared with beams and slabs).

The design is read from the stored results of the last Design run. Fixes of a failing column
that is not out of date come from `ColumnFixes` (small models in the request, large ones in a
child process: "working" until it answers; the UI asks again). Never on the session lock.
404 for a column without a stored design, 409 without an open project.
"""

import csv
import io
import re
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, JsonValue

from engine.calc_trace.display import value_text
from engine.calc_trace.schemas import DesignResultModel
from engine.model.elements import Column
from engine.model.project import Project
from engine.reports.sheet_content import utilisation_text

from .beam_results import CSV, _design, _project, natural_key, stored_at
from .project import session_of
from .slab_results import SlabSuggestionOut

router = APIRouter()

FixesStateOut = Literal["none", "out_of_date", "working", "ready", "failed"]


class ColumnStoreyOut(BaseModel):
    storey_id: str
    storey_name: str
    case: str  # the governing design case
    n_text: str  # "1550.2 kN"
    mx_text: str  # "25.3 kN·m"
    my_text: str
    slender: bool
    bars: str  # "8Y16"
    links: str  # "φ8 @ 175 (2 × 2 legs)"
    engineer_bars: bool
    utilisation_text: str
    status: str


class ColumnDesignOut(BaseModel):
    element_id: str
    size_text: str  # "300×300" (b×h, mm)
    code_label: str
    out_of_date: bool
    design: DesignResultModel
    storeys: list[ColumnStoreyOut]  # lowest first
    # none: passes; out_of_date: re-run first; working: ask again; ready / failed
    fixes_state: FixesStateOut
    fixes_error: str | None
    suggestions: list[SlabSuggestionOut]


class ColumnRowOut(ColumnStoreyOut):
    element_id: str
    size_text: str
    out_of_date: bool


class ColumnsOut(BaseModel):
    code_label: str
    rows: list[ColumnRowOut]


def size_text(design: dict[str, Any]) -> str:
    return f"{design['b_mm']:g}×{design['h_mm']:g}"


def _storey_out(row: dict[str, Any], names: dict[str, str]) -> ColumnStoreyOut:
    return ColumnStoreyOut(
        storey_id=row["storey_id"],
        storey_name=names.get(row["storey_id"], row["storey_id"]),
        case=row["case"],
        n_text=f"{value_text(row['N_kN'], 'kN')} kN",
        mx_text=f"{value_text(row['Mx_kNm'], 'kN·m')} kN·m",
        my_text=f"{value_text(row['My_kNm'], 'kN·m')} kN·m",
        slender=row["slender"],
        bars=row["bars"],
        links=row["links"],
        engineer_bars=row["engineer_bars"],
        utilisation_text=utilisation_text(row["utilisation"]),
        status=row["status"],
    )


@router.get("/results/{element_id}/column-design")
def get_column_design(request: Request, element_id: str) -> ColumnDesignOut:
    project, design, result, stale, revision = stored_at(request, element_id)
    column = next((e for e in project.elements if e.id == element_id), None)
    if not isinstance(column, Column) or "storeys" not in design:
        raise HTTPException(404, f"{element_id} has no stored column design")
    state: FixesStateOut = "none"
    fixes: tuple[JsonValue, ...] = ()
    error = None
    if result.status == "fail":
        if stale:
            state = "out_of_date"
        else:
            stored = next(r for r in project.results if r.element_id == element_id)
            key = (element_id, stored.input_hash)
            answer = session_of(request).column_fixes.get(revision, key, project)
            state, fixes, error = answer.state, answer.fixes, answer.error
    names = {s.id: s.name for s in project.storeys}
    return ColumnDesignOut(
        element_id=element_id,
        size_text=size_text(design),
        code_label=project.settings.code_label(),
        out_of_date=stale,
        design=DesignResultModel.from_domain(result),
        storeys=[_storey_out(r, names) for r in design["storeys"]],
        fixes_state=state,
        fixes_error=error,
        suggestions=[SlabSuggestionOut.model_validate(f) for f in fixes],
    )


def _rows(project: Project) -> list[ColumnRowOut]:
    names = {s.id: s.name for s in project.storeys}
    columns = {e.id for e in project.elements if isinstance(e, Column)}
    rows = []
    for r in sorted(project.results, key=lambda r: natural_key(r.element_id)):
        design = _design(r.data)
        if r.element_id not in columns or design is None or "storeys" not in design:
            continue
        for row in design["storeys"]:
            rows.append(
                ColumnRowOut(
                    **_storey_out(row, names).model_dump(),
                    element_id=r.element_id,
                    size_text=size_text(design),
                    out_of_date=r.status == "out_of_date",
                )
            )
    return rows


@router.get("/results/columns")
def get_columns(request: Request) -> ColumnsOut:
    project = _project(request)
    return ColumnsOut(code_label=project.settings.code_label(), rows=_rows(project))


def columns_csv(project: Project, today: date) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerows(
        [
            ["Columns"],
            ["Project", project.settings.name],
            ["Design code", project.settings.code_edition_text()],
            ["Date", today.isoformat()],
            ["Units", "size mm; N kN; M kN·m"],
            [],
            [
                "Column",
                "Storey",
                "Out of date",
                "b×h (mm)",
                "Case",
                "N (kN)",
                "Mx (kN·m)",
                "My (kN·m)",
                "Slender",
                "Bars",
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
                r.storey_name,
                "yes" if r.out_of_date else "no",
                r.size_text,
                r.case,
                r.n_text.removesuffix(" kN"),
                r.mx_text.removesuffix(" kN·m"),
                r.my_text.removesuffix(" kN·m"),
                "yes" if r.slender else "no",
                r.bars,
                r.links,
                r.utilisation_text,
                r.status,
            ]
        )
    return out.getvalue().encode("utf-8-sig")


@router.get(
    "/results/columns.csv",
    response_class=Response,
    responses={200: {"content": {CSV: {"schema": {"type": "string"}}}}},
)
def get_columns_csv(request: Request) -> Response:
    project = _project(request)
    name = re.sub(r"[^A-Za-z0-9._ -]", "-", f"{project.settings.name or 'project'}-columns.csv")
    disposition = {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(columns_csv(project, date.today()), media_type=CSV, headers=disposition)
