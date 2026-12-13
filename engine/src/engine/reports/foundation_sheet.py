"""Calc sheet of a designed pad (spec 22 step 1d) or strip footing (step 2a): the stored
design printed with the shared calc sheet; the design basis names the soil profile and its
allowable value."""

from typing import Any, cast

from engine.calc_trace.types import DesignResult
from engine.model.elements import Foundation
from engine.model.project import Project
from engine.reports.beam_sheet import SectionRow
from engine.reports.calc_sheet import SheetHeader, build_calc_sheet
from engine.reports.sheet_content import Detail, utilisation_text

REQUIRED_HEADING = "Direction"
ACTION_HEADING = "Size L × B × h (mm)"


def size_text(design: dict[str, Any]) -> str:
    if design.get("length_mm") is None:
        return "not sized"
    if design.get("kind") == "strip":
        return f"B {design['width_mm']:g} × h {design['thickness_mm']:g} per metre"
    return f"{design['length_mm']:g} × {design['width_mm']:g} × {design['thickness_mm']:g}"


def pad_element_summary(project: Project, pad: Foundation) -> tuple[tuple[str, str], ...]:
    s = project.settings
    soil = next(x for x in project.soils if x.id == pad.soil_ref)
    bs = s.code == "BS8110"
    grade = f"fcu {s.bs8110.fcu_MPa:g} N/mm²" if bs else f"fck {s.ec2.fck_MPa:g} N/mm²"
    steel = f"fy {s.bs8110.fy_MPa:g} N/mm²" if bs else f"fyk {s.ec2.fyk_MPa:g} N/mm²"
    depth = "not given" if soil.founding_depth_mm is None else f"{soil.founding_depth_mm:g} mm"
    return (
        ("Type", pad.foundation_type),
        ("Supports", ", ".join(pad.supports)),
        ("Soil profile", f"{soil.id} ({soil.name})"),
        ("Allowable bearing", f"{soil.bearing_capacity_kPa:g} kN/m² ({soil.allowable_basis})"),
        ("Founding depth", depth),
        ("Concrete", grade),
        ("Steel", steel),
        ("Cover", f"{s.covers.foundation_mm:g} mm"),
    )


def build_foundation_sheet(
    project: Project, pad: Foundation, header: SheetHeader, result: DesignResult, detail: Detail
) -> bytes:
    data = next(r.data for r in project.results if r.element_id == pad.id)
    design = cast(dict[str, Any], data["design"])
    size = size_text(design)
    rows = tuple(
        SectionRow(
            location=f"Bars along {axis}",
            kind="bottom",
            design_action=size,
            required=axis,
            reinforcement=design[f"bars_{axis}"] or "none",
            utilisation=utilisation_text(design["max_utilisation"]),
            status=result.status,
        )
        for axis in ("x", "y")
    )
    return build_calc_sheet(
        header,
        result,
        pad_element_summary(project, pad),
        detail=detail,
        sections=rows,
        required_heading=REQUIRED_HEADING,
        action_heading=ACTION_HEADING,
    )
