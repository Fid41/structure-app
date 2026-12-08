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
from engine.model.elements import Beam, Slab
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


def section_label(location: str, support_beam: str | None = None) -> str:
    """As the panel and PDF name it; a cantilever slab's root support is named after its beam
    ("Support B1", not "Support B")."""
    if support_beam is not None and location.startswith("support"):
        return f"Support {support_beam}"
    return location_label(location)


def support_beam(slab: Slab) -> str | None:
    """A cantilever slab's supporting beam (its one boundary member), else None."""
    return slab.boundary[0] if slab.cantilever is not None and slab.boundary else None


def size_text(project: Project, slab: Slab, data: dict[str, Any]) -> str:
    """The slab's size: "4.50 × 6.00" (lx × ly, m) for a panel; for a cantilever slab
    "1500 projection × 10000 along B1" (mm, founder)."""
    beam = support_beam(slab)
    if beam is not None and slab.cantilever is not None:
        nodes = {n.id: n for n in project.nodes}
        b = next(e for e in project.elements if e.id == beam and isinstance(e, Beam))
        assert isinstance(b, Beam)
        a, c = nodes[b.start_node], nodes[b.end_node]
        length = ((c.x_mm - a.x_mm) ** 2 + (c.y_mm - a.y_mm) ** 2) ** 0.5
        return f"{slab.cantilever.projection_mm:g} projection × {length:.0f} along {beam}"
    lx, ly = data.get("lx_mm"), data.get("ly_mm")
    if isinstance(lx, int | float) and isinstance(ly, int | float):
        return f"{value_text(mm_to_m(lx), 'm')} × {value_text(mm_to_m(ly), 'm')}"
    return ""


def slab_section_rows(
    design: DesignResult, sections: Sequence[dict[str, Any]], beam: str | None = None
) -> tuple[SectionRow, ...]:
    """The section table: one row per designed section, and one per uplift check."""
    steps = DesignResultModel.from_domain(design).steps
    return tuple(_row(s, steps, beam) for s in sections)


def _row(section: dict[str, Any], steps: list[CalcStepModel], beam: str | None) -> SectionRow:
    uplift = section["kind"] == "uplift"
    own = [
        s
        for s in steps
        if raw_location(s) == section["location"] and (uplift or s.group != "analysis")
    ]
    return SectionRow(
        location=section_label(section["location"], beam),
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
    if size := size_text(project, slab, data):
        panel = slab.cantilever is None
        rows.append(("lx × ly" if panel else "Size", f"{size} {'m' if panel else 'mm'}"))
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
        sections=slab_section_rows(result, design["sections"], support_beam(slab)),
        required_heading=REQUIRED_HEADING,
    )
