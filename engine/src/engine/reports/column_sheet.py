"""Calc sheet of a designed building column (spec 20 step 2c): the stored design printed with
the shared calc sheet, one section row per storey (lowest first), storey names as headings."""

from typing import Any, cast

from engine.calc_trace.display import value_text
from engine.calc_trace.types import DesignResult
from engine.model.elements import Column
from engine.model.project import Project
from engine.reports.beam_sheet import SectionRow
from engine.reports.calc_sheet import SheetHeader, build_calc_sheet
from engine.reports.sheet_content import Detail, utilisation_text

REQUIRED_HEADING = "Governing case"
ACTION_HEADING = "Design N / M"


def column_section_rows(design: dict[str, Any], names: dict[str, str]) -> tuple[SectionRow, ...]:
    return tuple(
        SectionRow(
            location=names.get(row["storey_id"], row["storey_id"]),
            kind="slender" if row["slender"] else "short",
            design_action=(
                f"N {value_text(row['N_kN'], 'kN')} kN · "
                f"Mx {value_text(row['Mx_kNm'], 'kN·m')} · "
                f"My {value_text(row['My_kNm'], 'kN·m')} kN·m"
            ),
            required=row["case"],
            reinforcement=f"{row['bars']}, {row['links']}",
            utilisation=utilisation_text(row["utilisation"]),
            status=row["status"],
        )
        for row in design["storeys"]
    )


def column_element_summary(project: Project, column: Column) -> tuple[tuple[str, str], ...]:
    s = project.settings
    names = {st.id: st.name for st in project.storeys}
    storeys = names[column.storey_from]
    if column.storey_to != column.storey_from:
        storeys += f" to {names[column.storey_to]}"
    bs = s.code == "BS8110"
    grade = f"fcu {s.bs8110.fcu_MPa:g} N/mm²" if bs else f"fck {s.ec2.fck_MPa:g} N/mm²"
    steel = f"fy {s.bs8110.fy_MPa:g} N/mm²" if bs else f"fyk {s.ec2.fyk_MPa:g} N/mm²"
    return (
        ("Size b × h", f"{column.b_mm:g} × {column.h_mm:g} mm"),
        ("Rotation", f"{column.angle_deg:g}°"),
        ("Storeys", storeys),
        ("Concrete", grade),
        ("Steel", steel),
        ("Cover", f"{s.covers.column_mm:g} mm"),
    )


def build_column_sheet(
    project: Project, column: Column, header: SheetHeader, result: DesignResult, detail: Detail
) -> bytes:
    data = next(r.data for r in project.results if r.element_id == column.id)
    design = cast(dict[str, Any], data["design"])
    names = {s.id: s.name for s in project.storeys}
    return build_calc_sheet(
        header,
        result,
        column_element_summary(project, column),
        detail=detail,
        sections=column_section_rows(design, names),
        required_heading=REQUIRED_HEADING,
        location_names=names,
        action_heading=ACTION_HEADING,
    )
