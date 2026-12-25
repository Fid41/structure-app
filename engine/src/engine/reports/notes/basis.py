"""Module 1 of the Structural Notes (spec 24 step 24a): the design basis, read from the project
settings and the design code. Assumptions are the engine's rules as built; nothing here is a
value of its own."""

from collections import defaultdict

from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Flowable, Spacer, Table

from engine.calc_trace.display import value_text
from engine.calc_trace.format import format_number
from engine.codes.base import DesignCode, GammaMPurpose, LoadFactor
from engine.loads.combinations import project_combinations
from engine.model.elements import Wall
from engine.model.loads import LOAD_TYPE_NAMES, AreaLoad, ProjectLoadType
from engine.model.project import Project
from engine.reports.fonts import SANS, SANS_BOLD
from engine.reports.notes.toc import heading
from engine.reports.sheet_body import key_values
from engine.reports.styles import CONTENT_WIDTH, FILL_HEAD, RULE, para, table_style
from engine.units import n_per_mm2_to_kn_per_m2

CELL_SIDE_PADDING_pt = 6.0  # ReportLab default left and right padding of a table cell
ROUNDING_pt = 0.5  # a word exactly as wide as its cell would be split by round-off
_GAMMA_NAMES = {
    GammaMPurpose.CONCRETE_FLEXURE_AXIAL: "γm concrete, flexure and axial load",
    GammaMPurpose.CONCRETE_SHEAR: "γm concrete, shear",
    GammaMPurpose.CONCRETE_BOND: "γm concrete, bond",
    GammaMPurpose.STEEL: "γm reinforcement",
}


def _materials(project: Project, code: DesignCode) -> list[tuple[str, str]]:
    s = project.settings
    if s.code == "BS8110":
        b = s.bs8110
        rows = [
            ("Concrete", f"fcu {b.fcu_MPa:g} N/mm²"),
            ("Main bars", f"fy {b.fy_MPa:g} N/mm²"),
            ("Links", f"fyv {b.fyv_MPa:g} N/mm²"),
            ("Exposure", b.exposure),
        ]
    else:
        e = s.ec2
        rows = [
            ("Concrete", f"fck {e.fck_MPa:g} N/mm²"),
            ("Main bars", f"fyk {e.fyk_MPa:g} N/mm²"),
            ("Links", f"fywk {e.fywk_MPa:g} N/mm²"),
            ("Exposure class", e.exposure_class),
            ("Cover deviation Δcdev", f"{e.delta_c_dev_mm:g} mm"),
        ]
    c = s.covers
    covers = f"slabs {c.slab_mm:g}, beams {c.beam_mm:g}, columns {c.column_mm:g}, "
    covers += f"walls {c.wall_mm:g}, foundations {c.foundation_mm:g} mm"
    weight = s.concrete_unit_weight_kN_per_m3
    unit_weight = (
        f"{code.concrete_unit_weight_kN_per_m3:g} kN/m³ (code default)"
        if weight is None
        else f"{weight:g} kN/m³"
    )
    gammas = [(name, f"{code.gamma_m(p):g}") for p, name in _GAMMA_NAMES.items()]
    return [*rows, ("Nominal cover", covers), ("Concrete unit weight", unit_weight), *gammas]


def _area_loads(project: Project) -> list[tuple[str, str]]:
    """Each load type's distinct area-load values and how many slabs carry each."""
    case_type = {c.id: c.load_type for c in project.loads.cases}
    slabs: dict[tuple[ProjectLoadType, str], set[str]] = defaultdict(set)
    for load in project.loads.applied:
        if isinstance(load, AreaLoad):
            value = value_text(n_per_mm2_to_kn_per_m2(load.value_N_per_mm2), "kN/m²")
            slabs[(case_type[load.case_id], value)].add(load.target_id)
    rows = []
    for (load_type, value), targets in sorted(slabs.items()):
        count = len(targets)
        rows.append(
            (LOAD_TYPE_NAMES[load_type], f"{value} kN/m² ({count} slab{'s' * (count > 1)})")
        )
    return rows or [("Area loads", "none applied")]


def _combinations(project: Project, code: DesignCode) -> Table:
    selected = [t for t in project.loads.selected_types]
    rows = project_combinations(code, selected)
    types = [
        t for t in ("dead", "superimposed_dead", "imposed", "roof_imposed", "wind") if t in selected
    ]
    head = ["Combination", *(LOAD_TYPE_NAMES[t] for t in types), "Clause"]
    data = [[para(h, SANS_BOLD, 8) for h in head]]
    for row in rows:
        factors = dict(row.factors)
        cells = [_factor_text(factors[t]) if t in factors else "–" for t in types]
        data.append([para(x, SANS, 8) for x in (row.name, *cells, row.clause)])
    # each load-type column at least as wide as its longest header word: wraps at spaces only
    middle = [max(word_width(LOAD_TYPE_NAMES[t], SANS_BOLD, 8), 22 * mm) for t in types]
    first = last = (CONTENT_WIDTH - sum(middle)) / 2
    table = Table(data, colWidths=[first, *middle, last], repeatRows=1)
    table.setStyle(
        table_style(
            [
                ("BACKGROUND", (0, 0), (-1, 0), FILL_HEAD),
                ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return table


def _factor_text(factor: LoadFactor) -> str:
    """The adverse factor's working, and the beneficial factor where it differs (the value a
    span takes where the load relieves the section in pattern loading)."""
    if factor.beneficial == factor.adverse:
        return factor.describe()
    return f"{factor.describe()} adverse, {format_number(factor.beneficial)} beneficial"


def word_width(text: str, font: str, size: float) -> float:
    """The narrowest column in which `text` wraps at spaces only."""
    widest = max((float(stringWidth(word, font, size)) for word in text.split()), default=0.0)
    return widest + 2 * CELL_SIDE_PADDING_pt + ROUNDING_pt


def _soils(project: Project) -> list[tuple[str, str]]:
    rows = []
    for soil in project.soils:
        depth = "not given" if soil.founding_depth_mm is None else f"{soil.founding_depth_mm:g} mm"
        water = (
            ""
            if soil.groundwater_depth_mm is None
            else f", groundwater {soil.groundwater_depth_mm:g} mm"
        )
        bearing = f"{soil.bearing_capacity_kPa:g} kN/m² ({soil.allowable_basis})"
        text = f"{bearing}, founding depth {depth}{water}"
        rows.append((f"{soil.id} {soil.name}", text))
    return rows or [("Soil profiles", "none")]


def _structure(project: Project) -> str:
    """Bracing as the model stands: walls and cores named only when the model has them."""
    text = (
        "Columns designed as braced. The engineer must confirm lateral stability is provided "
        "(shear walls, cores or infill panels). Wind and sway are not checked (spec 16)."
    )
    walls = [w for w in project.elements if isinstance(w, Wall)]
    if not walls:
        return text
    cores = [w.id for w in walls if w.is_core]
    plain = [w.id for w in walls if not w.is_core]
    named = [
        f"shear walls {', '.join(plain)}" if plain else "",
        f"cores {', '.join(cores)}" if cores else "",
    ]
    present = " and ".join(x for x in named if x)
    return f"{text} The model has {present}; walls are not designed yet (spec 21)."


def _assumptions(project: Project, code: DesignCode) -> list[tuple[str, str]]:
    a = code.analysis_clauses()
    pattern = code.beam_load_arrangements(3)[-1].clause
    reduction = code.imposed_reduction(2).clause
    on = project.settings.imposed_load_reduction
    return [
        ("Structure", _structure(project)),
        (
            "Beams",
            f"Linear elastic analysis ({a.elastic_analysis}) with pattern loading ({pattern})",
        ),
        ("Moment redistribution", f"None ({a.redistribution})"),
        (
            "Column loads",
            f"Larger of continuous and simply supported beam reactions ({a.column_loads})",
        ),
        ("Imposed load reduction", f"{'On' if on else 'Off (project setting)'} ({reduction})"),
        ("Column moments", a.column_moments),
        ("Column bases", "Fixed on pad, combined and strap footings; pinned otherwise"),
        ("Fire resistance", "Not checked by the engine"),
    ]


def design_basis(project: Project, code: DesignCode) -> list[Flowable]:
    s = project.settings
    gap = Spacer(0, 3 * mm)
    return [
        heading("Module 1 – Design basis", 0, "module-basis"),
        gap,
        key_values([("Design code", s.code_edition_text())]),
        gap,
        para("Materials and partial factors", SANS_BOLD, 10),
        key_values(_materials(project, code)),
        gap,
        para("Applied area loads", SANS_BOLD, 10),
        key_values(_area_loads(project)),
        gap,
        para("Load combinations", SANS_BOLD, 10),
        _combinations(project, code),
        gap,
        para("Soil", SANS_BOLD, 10),
        key_values(_soils(project)),
        gap,
        para("Analysis assumptions", SANS_BOLD, 10),
        key_values(_assumptions(project, code)),
    ]
