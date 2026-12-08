"""Calc sheet and results-table text for a designed slab (spec 19 step 3b-1).

Read from the stored slab design (`SlabDesign.stored()`) and its trace; nothing is designed
here. Per metre width: moments in kN·m/m, steel in mm²/m. The back-span uplift check of a back
slab is a row of its own (founder): its status never mixes with the top-steel section's.
"""

from collections.abc import Sequence
from typing import Any, cast

from engine.calc_trace.display import value_text
from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.calc_trace.types import DesignResult
from engine.model.elements import Slab
from engine.model.project import Project
from engine.reports.beam_sheet import SectionRow
from engine.reports.calc_sheet import SheetHeader, build_calc_sheet
from engine.reports.grouping import location_label
from engine.reports.sheet_content import Detail, max_utilisation, raw_location, utilisation_text
from engine.units import mm_to_m

REQUIRED_HEADING = "As,req (mm²/m)"
_KIND = {"sagging": "bottom", "hogging": "top", "uplift": "uplift"}


def moment_text(moment_kNm: float) -> str:
    return f"{value_text(moment_kNm, 'kN·m')} kN·m/m"


def steel_text(as_mm2_per_m: float | None) -> str:
    return "" if as_mm2_per_m is None else f"{value_text(as_mm2_per_m, 'mm²')} mm²/m"


def reaction_text(reaction_kN_per_m: float | None) -> str:
    return "" if reaction_kN_per_m is None else f"R = {value_text(reaction_kN_per_m, 'kN/m')} kN/m"


def loads_text(design: dict[str, Any]) -> str:
    """Characteristic area loads, e.g. "gk 5.70 kN/m² (incl. self-weight 4.20) · qk 2.50 kN/m²"."""
    gk, sw, qk = (
        value_text(design[k], "kN/m²")
        for k in ("gk_kN_per_m2", "self_weight_kN_per_m2", "qk_kN_per_m2")
    )
    return f"gk {gk} kN/m² (incl. self-weight {sw}) · qk {qk} kN/m²"


def section_label(location: str) -> str:
    return location_label(location)


def slab_section_rows(
    design: DesignResult, sections: Sequence[dict[str, Any]]
) -> tuple[SectionRow, ...]:
    """The section table: one row per designed section, and one per uplift check."""
    steps = DesignResultModel.from_domain(design).steps
    return tuple(_row(s, steps) for s in sections)


def _row(section: dict[str, Any], steps: list[CalcStepModel]) -> SectionRow:
    uplift = section["kind"] == "uplift"
    own = [
        s
        for s in steps
        if raw_location(s) == section["location"] and (uplift or s.group != "analysis")
    ]
    return SectionRow(
        location=section_label(section["location"]),
        kind=_KIND.get(section["face"], section["face"]),
        design_action=(
            reaction_text(section["reaction_kN_per_m"])
            if uplift
            else moment_text(section["moment_kNm"])
        ),
        required=steel_text(section["as_req_mm2_per_m"]),
        reinforcement=section["bars"] or "—",
        utilisation=utilisation_text(max_utilisation(own)),
        status=section["status"],
    )


def slab_element_summary(
    project: Project, slab: Slab, data: dict[str, Any]
) -> tuple[tuple[str, str], ...]:
    """Design basis rows: the slab as modelled and how it was designed."""
    s = project.settings
    design = data["design"]
    rows = [
        ("Thickness", f"{slab.thickness_mm:g} mm"),
        ("Method", design["method"]),
        ("Panel case / edges", design["edges"]),
    ]
    if "gk_kN_per_m2" in design:
        rows.append(("Loads", loads_text(design)))
    if "lx_mm" in data and "ly_mm" in data:
        lx, ly = mm_to_m(data["lx_mm"]), mm_to_m(data["ly_mm"])
        rows.append(("lx × ly", f"{value_text(lx, 'm')} × {value_text(ly, 'm')} m"))
    bs = s.code == "BS8110"
    grade = f"fcu {s.bs8110.fcu_MPa:g} N/mm²" if bs else f"fck {s.ec2.fck_MPa:g} N/mm²"
    rows += [("Concrete", grade), ("Cover", f"{s.covers.slab_mm:g} mm")]
    return tuple(rows)


def build_slab_sheet(
    project: Project, slab: Slab, header: SheetHeader, result: DesignResult, detail: Detail
) -> bytes:
    """The slab's calc sheet from its stored design (no diagrams)."""
    data = next(r.data for r in project.results if r.element_id == slab.id)
    design = cast(dict[str, Any], data["design"])
    return build_calc_sheet(
        header,
        result,
        slab_element_summary(project, slab, data),
        detail=detail,
        sections=slab_section_rows(result, design["sections"]),
        required_heading=REQUIRED_HEADING,
    )
