"""Calc sheet inputs for a quick beam: the section table rows (spec 06 step 2a) and the
design basis rows (step 3).

Every string is the engine's display text: design M / V and As,req (or Asv/sv) are the step
`value_text` with its unit, bars and links the section summary the calc panel shows, and the
utilisation the largest strength-check utilisation of the section's steps (2 dp, as
`max_utilisation_text`): flexure As/As,prov, shear (Asv/sv)req/(Asv/sv)prov and v/vmax.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from engine.analysis.calc_steps import support_label
from engine.calc_trace.format import format_number
from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.calc_trace.types import DesignResult, ResultStatus
from engine.design.quick_beam import QuickBeamInput, QuickBeamResult, SectionSummary
from engine.reports.grouping import location_label
from engine.reports.sheet_content import max_utilisation, raw_location, utilisation_text
from engine.units import mm_to_m, n_per_mm_to_kn_per_m, n_to_kn

# Step keys and groups that make up each kind of section (ids `<el>.<id>.<group>.<loc>.<key>`).
_FLEXURE_GROUPS = ("geometry", "flexure", "detailing", "deflection")
_SHEAR_GROUPS = ("shear",)
_ACTION_KEY = {"sagging": ("flexure", "M"), "hogging": ("flexure", "M"), "shear": ("shear", "V")}
_FLEXURE_REQUIRED = ("detailing", "as_design")
# Printed as "Span 2 (bottom, nominal)", as in the calc panel summary.
NOMINAL_KIND = "bottom, nominal"


@dataclass(frozen=True)
class SectionRow:
    """One row of the section table, as printed."""

    location: str
    kind: str
    design_action: str
    required: str
    reinforcement: str
    utilisation: str
    status: ResultStatus


def with_unit(step: CalcStepModel) -> str:
    return f"{step.value_text} {step.unit_text}" if step.unit_text else step.value_text


def beam_section_rows(
    result: QuickBeamResult, required_links_key: str = "asv_sv"
) -> tuple[SectionRow, ...]:
    """`required_links_key`: the code's required-links step (BS 8110 "asv_sv", EC2 "asw_s",
    `QuickBeamCode.shear_required_key`)."""
    return section_rows(result.design, result.sections, required_links_key)


def section_rows(
    design: DesignResult, sections: Sequence[SectionSummary], required_links_key: str
) -> tuple[SectionRow, ...]:
    """The section table of any designed beam (quick beam or building beam, spec 18)."""
    model = DesignResultModel.from_domain(design)
    return tuple(_row(section, model.steps, required_links_key) for section in sections)


def _find(steps: list[CalcStepModel], location: str, group: str, key: str) -> str:
    for step in steps:
        last = step.id.rsplit(".", 1)[-1]
        if step.group == group and raw_location(step) == location and last == key:
            return with_unit(step)
    return ""


def _row(section: SectionSummary, steps: list[CalcStepModel], links_key: str) -> SectionRow:
    groups = _SHEAR_GROUPS if section.kind == "shear" else _FLEXURE_GROUPS
    required = ("shear", links_key) if section.kind == "shear" else _FLEXURE_REQUIRED
    own = [s for s in steps if s.group in groups and raw_location(s) == section.location]
    return SectionRow(
        location=location_label(section.location),
        kind=NOMINAL_KIND if section.nominal else section.kind,
        design_action=_find(steps, section.location, *_ACTION_KEY[section.kind]),
        required=_find(steps, section.location, *required),
        reinforcement=section.reinforcement,
        utilisation=utilisation_text(max_utilisation(own)),
        status=section.status,
    )


def _n(x: float) -> str:
    return format_number(x)


def beam_element_summary(beam: QuickBeamInput) -> tuple[tuple[str, str], ...]:
    """Design basis rows: the inputs as entered, in display units (m, mm, N/mm², kN/m, kN),
    numbers printed as in the substituted values (`format_number`). Self-weight is not
    repeated here: its calc step follows in the design basis table."""
    spans = ", ".join(_n(mm_to_m(s)) for s in beam.spans_mm)
    supports = " · ".join(f"{support_label(i)} {t}" for i, t in enumerate(beam.supports))
    rows = [
        ("Spans", f"{spans} m"),
        ("Supports", supports),
        ("Section", f"b × h = {_n(beam.b_mm)} × {_n(beam.h_mm)} mm"),
    ]
    if beam.flange is not None:
        f = beam.flange
        rows.append(("Flange", f"{f.kind}-beam, bf × hf = {_n(f.bf_mm)} × {_n(f.hf_mm)} mm"))
    concrete, steel, *rest = beam.code_inputs.basis_rows(beam.code, beam.aggregate_mm)
    rows += [
        concrete,
        steel,
        ("Cover", f"{_n(beam.cover_mm)} mm (nominal, to links)"),
        ("Links", f"φ{_n(beam.link_diameter_mm)}, {beam.link_legs} legs"),
        ("Main bar size assumed", f"φ{_n(beam.main_bar_diameter_mm)}"),
        ("Smallest main bar", f"φ{_n(beam.min_main_bar_mm)}"),
        *rest,
        ("Characteristic UDL", _udls(beam)),
    ]
    for p in beam.point_loads:
        at = f"Span {p.span_index + 1}, {_n(mm_to_m(p.position_mm))} m from its left support"
        loads = f"Gk {_n(n_to_kn(p.dead_N))} kN, Qk {_n(n_to_kn(p.imposed_N))} kN"
        rows.append(("Point load", f"{at}: {loads}"))
    if beam.tension_bars:
        given = ", ".join(
            f"{location_label(loc)} {bars.label(beam.bar_prefix)}"
            for loc, bars in beam.tension_bars.items()
        )
        rows.append(("Tension bars given by engineer", given))
    return tuple(rows)


def _udls(beam: QuickBeamInput) -> str:
    return "; ".join(
        f"Span {i + 1}: gk {_n(n_per_mm_to_kn_per_m(g))}, qk {_n(n_per_mm_to_kn_per_m(q))} kN/m"
        for i, (g, q) in enumerate(
            zip(beam.dead_udl_N_per_mm, beam.imposed_udl_N_per_mm, strict=True)
        )
    )
