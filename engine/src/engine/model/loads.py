"""Load types, load cases and applied loads (architecture-context.md §3, spec 14).

The project has its own load types (spec 14 §2); each is combined as one of the design
code's actions (`CODE_ACTION`). Dead is always selected: self-weight is automatic. Values
are characteristic, in N and mm (architecture-context.md §2.6).
"""

from typing import Annotated, Literal

from pydantic import Field, field_validator

from engine.calc_trace.display import value_text
from engine.codes.base import LoadType
from engine.model.base import Finite, Frozen, Id, NonNegative, Positive, Text
from engine.units import n_per_mm2_to_kn_per_m2, n_per_mm_to_kn_per_m, n_to_kn

ProjectLoadType = Literal["dead", "superimposed_dead", "imposed", "roof_imposed", "wind"]
PROJECT_LOAD_TYPES: tuple[ProjectLoadType, ...] = (
    "dead",
    "superimposed_dead",
    "imposed",
    "roof_imposed",
    "wind",
)
LOAD_TYPE_NAMES: dict[ProjectLoadType, str] = {
    "dead": "Dead",
    "superimposed_dead": "Superimposed dead",
    "imposed": "Imposed",
    "roof_imposed": "Roof imposed",
    "wind": "Wind",
}

# The code action each project load type is combined as. Superimposed dead is permanent.
# Roof imposed is combined as imposed with the floor ψ values (founder, spec 14 step 1):
# exact for BS 8110; for EC2 the accompanying ψ0 of floors is conservative against roofs.
# VERIFY: EN 1990 Table A1.1 / UK NA Table NA.A1.1 category H (roofs) ψ0, ψ1, ψ2, to be
# used once the imposed category is selectable (open item 1.4).
CODE_ACTION: dict[ProjectLoadType, LoadType] = {
    "dead": "dead",
    "superimposed_dead": "dead",
    "imposed": "imposed",
    "roof_imposed": "imposed",
    "wind": "wind",
}


class LoadCase(Frozen):
    id: Id
    name: Text
    load_type: ProjectLoadType


# Hidden load cases (founder, spec 14 step 1b): one per load type, its id the load type, made
# by the load commands; loads are named by their description.


class _Applied(Frozen):
    id: Id
    case_id: Id
    target_id: Id
    description: Text = ""  # "Finishes", "Wall 3000 mm × 225 mm × 20 kN/m³"
    preset_id: Id | None = None  # copied from this library preset (values are not linked)


class AreaLoad(_Applied):
    kind: Literal["area"] = "area"
    value_N_per_mm2: Finite  # target: slab


class LineLoad(_Applied):
    kind: Literal["line"] = "line"
    value_N_per_mm: Finite  # target: beam (full length), wall or slab


class PointLoad(_Applied):
    kind: Literal["point"] = "point"
    value_N: Finite  # target: beam, column or slab
    position_mm: NonNegative | None = None  # from the beam start; None at a node
    storey_id: Id | None = None  # a column load: applied at this storey


class PresetItem(Frozen):
    load_type: ProjectLoadType
    value_N_per_mm2: Positive


class LoadPreset(Frozen):
    """A named set of area loads (spec 14 "loads library", e.g. "Office floor")."""

    id: Id
    name: Text
    items: tuple[PresetItem, ...] = Field(min_length=1)

    @field_validator("items")
    @classmethod
    def _one_per_type(cls, items: tuple[PresetItem, ...]) -> tuple[PresetItem, ...]:
        types = [i.load_type for i in items]
        if len(set(types)) != len(types):
            raise ValueError("a preset has one value per load type")
        if "wind" in types:
            raise ValueError("wind is calculated (spec 16), not entered")
        return items


WallLoadMode = Literal["unit_weight", "area_weight"]


class WallLoadInputs(Frozen):
    """Wall-load helper inputs (founder): h × t × γ, or h × weight per m², less openings."""

    mode: WallLoadMode
    height_mm: Positive
    thickness_mm: Positive | None = None  # unit_weight mode
    unit_weight_kN_per_m3: Positive | None = None  # unit_weight mode
    weight_kN_per_m2: Positive | None = None  # area_weight mode
    openings_percent: Annotated[float, Field(ge=0, lt=100, allow_inf_nan=False)] = 0.0


AppliedLoad = Annotated[AreaLoad | LineLoad | PointLoad, Field(discriminator="kind")]


class Loads(Frozen):
    selected_types: tuple[ProjectLoadType, ...] = ("dead", "imposed")
    cases: tuple[LoadCase, ...] = ()
    applied: tuple[AppliedLoad, ...] = ()
    library: tuple[LoadPreset, ...] = ()
    # The wall-load helper's last inputs, offered next time (founder: remembered, not a default)
    wall_helper_last: WallLoadInputs | None = None

    @field_validator("selected_types")
    @classmethod
    def _dead_selected_once(cls, types: tuple[ProjectLoadType, ...]) -> tuple[ProjectLoadType, ...]:
        if "dead" not in types:
            raise ValueError("dead is always selected (self-weight is automatic)")
        if len(set(types)) != len(types):
            raise ValueError("a load type is selected twice")
        return types


def load_name(applied: AppliedLoad, load_type: ProjectLoadType) -> str:
    """An applied load by its type and value, as calc steps and reports name it, e.g.
    "superimposed dead 1.50 kN/m²" (a load id such as "L1" reads like a storey name)."""
    if isinstance(applied, AreaLoad):
        value, unit = n_per_mm2_to_kn_per_m2(applied.value_N_per_mm2), "kN/m²"
    elif isinstance(applied, LineLoad):
        value, unit = n_per_mm_to_kn_per_m(applied.value_N_per_mm), "kN/m"
    else:
        value, unit = n_to_kn(applied.value_N), "kN"
    return f"{LOAD_TYPE_NAMES[load_type].lower()} {value_text(value, unit)} {unit}"
