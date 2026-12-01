"""/api/v1/results/column-loads and its CSV (spec 17 step 4, 17b-2).

The Column loads table for the Results tab and the same table as a CSV file built here (UTF-8
with BOM so Excel reads ✓, ×, kN/m², γ correctly): a header block (project, code and edition,
date, units, imposed load reduction, the wind note), then one row per column and wall base.
Every number is the engine's display text. 409 when no project is open.
"""

import csv
import io
import re
from datetime import date

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from engine.analysis.column_loads import ColumnLoads, Row, Value, column_loads
from engine.codes import get_code
from engine.model.project import Project

from .project import run_session_action, session_of

router = APIRouter()
CSV = "text/csv; charset=utf-8"
UNITS = "kN; walls also kN/m (per metre of wall); length m"


class ValueOut(BaseModel):
    text: str
    per_m_text: str | None


class UlsTotalOut(BaseModel):
    combination: str
    qk_used: str | None
    total: ValueOut
    working: str


class ColumnLoadRowOut(BaseModel):
    element_id: str
    kind: str
    storey_id: str
    storey_name: str
    out_of_date: bool
    length_text: str | None
    gk: ValueOut
    qk: ValueOut
    qk_reduced: ValueOut
    uls: list[UlsTotalOut]


class CombinationOut(BaseModel):
    name: str
    clause: str
    qk_used: str | None


class ColumnLoadsOut(BaseModel):
    code_label: str
    imposed_reduction: bool
    note: str
    combinations: list[CombinationOut]
    rows: list[ColumnLoadRowOut]


def _value(v: Value) -> ValueOut:
    return ValueOut(text=v.text, per_m_text=v.per_m_text)


def table_out(project: Project, table: ColumnLoads) -> ColumnLoadsOut:
    names = {s.id: s.name for s in project.storeys}
    return ColumnLoadsOut(
        code_label=project.settings.code_label(),
        imposed_reduction=table.imposed_reduction,
        note=table.note,
        combinations=[
            CombinationOut(name=c.name, clause=c.clause, qk_used=c.qk_used)
            for c in table.combinations
        ],
        rows=[
            ColumnLoadRowOut(
                element_id=r.element_id,
                kind=r.kind,
                storey_id=r.storey_id,
                storey_name=names.get(r.storey_id, r.storey_id),
                out_of_date=r.out_of_date,
                length_text=r.length_text,
                gk=_value(r.gk),
                qk=_value(r.qk),
                qk_reduced=_value(r.qk_reduced),
                uls=[
                    UlsTotalOut(
                        combination=u.combination,
                        qk_used=u.qk_used,
                        total=_value(u.total),
                        working=u.working,
                    )
                    for u in r.uls
                ],
            )
            for r in table.rows
        ],
    )


def _table(request: Request) -> tuple[Project, ColumnLoads]:
    session = session_of(request)

    def run() -> tuple[Project, ColumnLoads]:
        with session.lock:
            project = session.current().project
        code = get_code(project.settings.code, project.settings.code_settings())
        return project, column_loads(project, code)

    return run_session_action(run)


@router.get("/results/column-loads")
def get_column_loads(request: Request) -> ColumnLoadsOut:
    return table_out(*_table(request))


def _text(text: str | None) -> str:
    return "" if text is None else text


def column_loads_csv(project: Project, table: ColumnLoads, today: date) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    settings = project.settings
    w.writerows(
        [
            ["Column loads"],
            ["Project", settings.name],
            ["Design code", settings.code_edition_text()],
            ["Date", today.isoformat()],
            ["Units", UNITS],
            ["Imposed load reduction", "On" if table.imposed_reduction else "Off"],
            ["Note", table.note],
            [],
        ]
    )
    loads = ["Gk", "Qk", "Qk,reduced"]
    combos = [f"{c.name} ({c.qk_used or 'no imposed'})" for c in table.combinations]
    w.writerow(
        ["Element", "Kind", "Storey", "Out of date", "Length (m)"]
        + [f"{x} (kN)" for x in loads + combos]
        + [f"{x} (kN/m)" for x in loads + combos]
        + [f"{c.name} working" for c in table.combinations]
    )
    names = {s.id: s.name for s in project.storeys}
    for r in table.rows:
        values = [r.gk, r.qk, r.qk_reduced, *(u.total for u in r.uls)]
        w.writerow(_csv_row(r, names, values))
    return out.getvalue().encode("utf-8-sig")


def _csv_row(r: Row, names: dict[str, str], values: list[Value]) -> list[str]:
    return (
        [
            r.element_id,
            r.kind,
            names.get(r.storey_id, r.storey_id),
            "yes" if r.out_of_date else "no",
        ]
        + [_text(r.length_text)]
        + [_text(v.text) for v in values]
        + [_text(v.per_m_text) for v in values]
        + [u.working for u in r.uls]
    )


@router.get(
    "/results/column-loads.csv",
    response_class=Response,
    responses={200: {"content": {CSV: {"schema": {"type": "string"}}}}},
)
def get_column_loads_csv(request: Request) -> Response:
    project, table = _table(request)
    body = column_loads_csv(project, table, date.today())
    # header values are latin-1: keep a plain ASCII file name
    name = re.sub(
        r"[^A-Za-z0-9._ -]", "-", f"{project.settings.name or 'project'}-column-loads.csv"
    )
    return Response(
        body, media_type=CSV, headers={"Content-Disposition": f'attachment; filename="{name}"'}
    )
