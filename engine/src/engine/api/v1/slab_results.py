"""Designed building slabs (spec 19 step 3b-1): one slab's stored design for the calc panel,
the Slabs results table and its CSV. The calc sheet PDF is `POST /results/{id}/calc-sheet`
(shared with beams).

Everything is read from the stored results of the last Design run; nothing is designed here.
Per metre width (kN·m/m, mm²/m). The back-span uplift check of a back slab is a row of its
own, with its own status (founder). 404 for a slab without a stored design, 409 without an
open project.
"""

import csv
import io
import re
from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, JsonValue

from engine.calc_trace.schemas import DesignResultModel
from engine.model.elements import Slab
from engine.model.project import Project
from engine.reports.sheet_content import utilisation_text
from engine.reports.slab_sheet import (
    moment_text,
    reaction_text,
    section_label,
    size_text,
    steel_text,
    support_beam,
)

from .beam_results import CSV, _design, _project, _stored, natural_key

router = APIRouter()


class SlabSectionOut(BaseModel):
    location: str
    label: str  # "Short span (lx)", "Edge B3", "Back span uplift (B4)"
    kind: str  # "section" | "uplift"
    face: str  # "sagging" | "hogging" | "uplift"
    moment_text: str  # "15.9 kN·m/m" (uplift: the cantilever root moment)
    d_text: str  # "145 mm", "" for uplift
    as_req_text: str  # "289 mm²/m", "" for uplift
    bars: str  # "Y10 @ 250", "" for uplift
    reaction_text: str  # uplift only: "R = -1.8 kN/m"
    status: str


class SlabSuggestionOut(BaseModel):
    message: str
    field: str
    proposed_value: float | str
    check_ids: list[str]  # the failing steps it fixes
    action: JsonValue  # {"kind": "set_property", …} | {"kind": "settings", …} | None


class SlabDesignOut(BaseModel):
    element_id: str
    method: str
    edges_text: str  # "Case 4 — two adjacent edges discontinuous"
    code_label: str
    out_of_date: bool
    design: DesignResultModel
    sections: list[SlabSectionOut]
    suggestions: list[SlabSuggestionOut]  # in the order of design.suggestions
    warnings: list[str]


class SlabRowOut(BaseModel):
    element_id: str
    storey_name: str
    method: str
    edges_text: str
    thickness_text: str  # mm
    size_text: str  # "4.50 × 6.00" (lx × ly, m); "1500 projection × 10000 along B1" (mm)
    bottom_x: str  # short span (one-way: the span)
    bottom_y: str  # long span (two-way only)
    top: str  # "B3: Y12 @ 300 · B9: Y10 @ 300"
    uplift_text: str  # "R = 0.9 kN/m", "" without a back span
    uplift_status: str  # "pass" | "fail" | ""
    utilisation_text: str
    status: str
    out_of_date: bool


class SlabsOut(BaseModel):
    code_label: str
    rows: list[SlabRowOut]


def _section_out(s: dict[str, Any], beam: str | None) -> SlabSectionOut:
    uplift = s["kind"] == "uplift"
    return SlabSectionOut(
        location=s["location"],
        label=section_label(s["location"], beam),
        kind=s["kind"],
        face=s["face"],
        moment_text=moment_text(s["moment_kNm"]),
        d_text="" if s["d_mm"] is None else f"{s['d_mm']:g} mm",
        as_req_text=steel_text(s["as_req_mm2_per_m"]),
        bars=s["bars"] or "",
        reaction_text=reaction_text(s["reaction_kN_per_m"]) if uplift else "",
        status=s["status"],
    )


@router.get("/results/{element_id}/slab-design")
def get_slab_design(request: Request, element_id: str) -> SlabDesignOut:
    project, design, result, stale = _stored(request, element_id)
    slab = next((e for e in project.elements if e.id == element_id), None)
    if "edges" not in design or not isinstance(slab, Slab):
        raise HTTPException(404, f"{element_id} has no stored slab design")
    beam = support_beam(slab)
    return SlabDesignOut(
        element_id=element_id,
        method=design["method"],
        edges_text=design["edges"],
        code_label=project.settings.code_label(),
        out_of_date=stale,
        design=DesignResultModel.from_domain(result),
        sections=[_section_out(s, beam) for s in design["sections"]],
        suggestions=[SlabSuggestionOut.model_validate(s) for s in design["suggestions"]],
        warnings=design["warnings"],
    )


def _bars(sections: list[dict[str, Any]], locations: tuple[str, ...]) -> str:
    return " · ".join(
        dict.fromkeys(s["bars"] for s in sections if s["location"] in locations and s["bars"])
    )


def _row(project: Project, slab: Slab, r: Any, design: dict[str, Any]) -> SlabRowOut:
    names = {s.id: s.name for s in project.storeys}
    sections: list[dict[str, Any]] = design["sections"]
    sagging = [s for s in sections if s["face"] == "sagging"]
    two_way = any(s["location"] == "x_span" for s in sagging)
    spans = ("x_span",) if two_way else tuple(s["location"] for s in sagging)
    top = " · ".join(
        f"{section_label(s['location'], support_beam(slab))}: {s['bars'] or '—'}"
        for s in sections
        if s["face"] == "hogging"
    )
    uplift = [s for s in sections if s["kind"] == "uplift"]
    return SlabRowOut(
        element_id=slab.id,
        storey_name=names.get(slab.storey_id, slab.storey_id),
        method=design["method"],
        edges_text=design["edges"],
        thickness_text=f"{slab.thickness_mm:g}",
        size_text=size_text(project, slab, r.data),
        bottom_x=_bars(sections, spans),
        bottom_y=_bars(sections, ("y_span",)) if two_way else "",
        top=top,
        uplift_text=" · ".join(reaction_text(s["reaction_kN_per_m"]) for s in uplift),
        uplift_status=(
            "" if not uplift else "fail" if any(s["status"] == "fail" for s in uplift) else "pass"
        ),
        utilisation_text=utilisation_text(design["max_utilisation"]),
        status=r.run_status or r.status,
        out_of_date=r.status == "out_of_date",
    )


def _rows(project: Project) -> list[SlabRowOut]:
    slabs = {e.id: e for e in project.elements if isinstance(e, Slab)}
    rows = []
    for r in sorted(project.results, key=lambda x: natural_key(x.element_id)):
        design, slab = _design(r.data), slabs.get(r.element_id)
        if design is not None and slab is not None and "edges" in design:
            rows.append(_row(project, slab, r, design))
    return rows


@router.get("/results/slabs")
def get_slabs(request: Request) -> SlabsOut:
    project = _project(request)
    return SlabsOut(code_label=project.settings.code_label(), rows=_rows(project))


_HEADINGS = (
    "Slab",
    "Storey",
    "Out of date",
    "Method",
    "Panel case / edges",
    "Thickness (mm)",
    "lx × ly (m)",
    "Bottom bars (x)",
    "Bottom bars (y)",
    "Top bars",
    "Back span uplift",
    "Uplift status",
    "Utilisation",
    "Status",
)


def slabs_csv(project: Project, today: date) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerows(
        [
            ["Slabs"],
            ["Project", project.settings.name],
            ["Design code", project.settings.code_edition_text()],
            ["Date", today.isoformat()],
            ["Units", "thickness mm; lx × ly m; bars per metre width"],
            [],
            list(_HEADINGS),
        ]
    )
    for r in _rows(project):
        w.writerow(
            [
                r.element_id,
                r.storey_name,
                "yes" if r.out_of_date else "no",
                r.method,
                r.edges_text,
                r.thickness_text,
                r.size_text,
                r.bottom_x,
                r.bottom_y,
                r.top,
                r.uplift_text,
                r.uplift_status,
                r.utilisation_text,
                r.status,
            ]
        )
    return out.getvalue().encode("utf-8-sig")


@router.get(
    "/results/slabs.csv",
    response_class=Response,
    responses={200: {"content": {CSV: {"schema": {"type": "string"}}}}},
)
def get_slabs_csv(request: Request) -> Response:
    project = _project(request)
    name = re.sub(r"[^A-Za-z0-9._ -]", "-", f"{project.settings.name or 'project'}-slabs.csv")
    disposition = {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(slabs_csv(project, date.today()), media_type=CSV, headers=disposition)
