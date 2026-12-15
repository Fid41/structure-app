"""Designed pads (spec 22 step 1d): one pad's stored design for the calc panel, and the
Foundations results table and its CSV. The calc sheet PDF is `POST /results/{id}/calc-sheet`
(shared with beams, slabs and columns). 404 for a foundation without a stored pad design,
409 without an open project.
"""

import csv
import io
import re
from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from engine.calc_trace.schemas import DesignResultModel
from engine.model.elements import Foundation
from engine.model.project import Project
from engine.reports.foundation_sheet import bar_rows, size_text
from engine.reports.sheet_content import utilisation_text

from .beam_results import CSV, _design, _project, natural_key, stored_at
from .slab_results import SlabSuggestionOut

router = APIRouter()
KINDS = ("pad", "strip", "combined", "strap")  # designed foundation kinds


class FoundationRowOut(BaseModel):
    element_id: str
    kind: str  # "pad" | "strip" | "combined" | "strap"
    supports: list[str]
    soil_id: str
    size_text: str  # "2500 × 2500 × 450" (L × B × h mm), strip "B 1550 × h 300 per metre"
    bars_x: str | None
    bars_y: str | None
    bars_more: str  # combined: top and band bars; strap: interior pad and strap beam
    utilisation_text: str | None
    status: str
    out_of_date: bool


class FoundationDesignOut(FoundationRowOut):
    code_label: str
    design: DesignResultModel
    suggestions: list[SlabSuggestionOut]  # in the order of design.suggestions, with edits
    warnings: list[str]  # strips: concentrated wall reactions (spec 22 step 2a)


class FoundationsOut(BaseModel):
    code_label: str
    rows: list[FoundationRowOut]


def _row(project: Project, element_id: str, design: dict[str, Any]) -> FoundationRowOut:
    stored = next(r for r in project.results if r.element_id == element_id)
    found = next(e for e in project.elements if e.id == element_id)
    assert isinstance(found, Foundation)
    return FoundationRowOut(
        element_id=element_id,
        kind=design["kind"],
        supports=list(found.supports),
        soil_id=design["soil_id"],
        size_text=size_text(design),
        bars_x=design["bars_x"],
        bars_y=design["bars_y"],
        bars_more="; ".join(f"{p} {b}" for p, b in bar_rows(design, found.supports)[2:] if b),
        utilisation_text=utilisation_text(design["max_utilisation"]),
        status=stored.run_status or stored.status,
        out_of_date=stored.status == "out_of_date",
    )


@router.get("/results/{element_id}/foundation-design")
def get_foundation_design(request: Request, element_id: str) -> FoundationDesignOut:
    project, design, result, _stale, _revision = stored_at(request, element_id)
    found = next((e for e in project.elements if e.id == element_id), None)
    if not isinstance(found, Foundation) or design.get("kind") not in KINDS:
        raise HTTPException(404, f"{element_id} has no stored foundation design")
    return FoundationDesignOut(
        **_row(project, element_id, design).model_dump(),
        code_label=project.settings.code_label(),
        design=DesignResultModel.from_domain(result),
        suggestions=[SlabSuggestionOut.model_validate(s) for s in design.get("suggestions", [])],
        warnings=[str(w) for w in design.get("warnings", [])],
    )


def _rows(project: Project) -> list[FoundationRowOut]:
    foundations = {e.id for e in project.elements if isinstance(e, Foundation)}
    rows = []
    for r in sorted(project.results, key=lambda r: natural_key(r.element_id)):
        design = _design(r.data)
        if r.element_id in foundations and design is not None and design.get("kind") in KINDS:
            rows.append(_row(project, r.element_id, design))
    return rows


@router.get("/results/foundations")
def get_foundations(request: Request) -> FoundationsOut:
    project = _project(request)
    return FoundationsOut(code_label=project.settings.code_label(), rows=_rows(project))


def foundations_csv(project: Project, today: date) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerows(
        [
            ["Foundations"],
            ["Project", project.settings.name],
            ["Design code", project.settings.code_edition_text()],
            ["Date", today.isoformat()],
            ["Units", "size mm (L × B × h; strips B × h per metre; straps both pads and the beam)"],
            [],
            [
                "Foundation",
                "Type",
                "Supports",
                "Soil",
                "Out of date",
                "Size (mm)",
                "Bars along x",
                "Bars along y",
                "Other bars",
                "Utilisation",
                "Status",
            ],
        ]
    )
    for r in _rows(project):
        w.writerow(
            [
                r.element_id,
                r.kind,
                " ".join(r.supports),
                r.soil_id,
                "yes" if r.out_of_date else "no",
                r.size_text,
                r.bars_x or "",
                r.bars_y or "",
                r.bars_more,
                r.utilisation_text or "",
                r.status,
            ]
        )
    return out.getvalue().encode("utf-8-sig")


@router.get(
    "/results/foundations.csv",
    response_class=Response,
    responses={200: {"content": {CSV: {"schema": {"type": "string"}}}}},
)
def get_foundations_csv(request: Request) -> Response:
    project = _project(request)
    name = re.sub(r"[^A-Za-z0-9._ -]", "-", f"{project.settings.name or 'project'}-foundations.csv")
    disposition = {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(foundations_csv(project, date.today()), media_type=CSV, headers=disposition)
