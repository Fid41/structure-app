"""Project loads (spec 14). GET /project/loads/combinations (step 1a): the load types, the
concrete unit weight used for self-weight and the code's combinations for the selected
types. GET /project/loads (step 1b): the applied loads and the library in display units.
Both read only. Load commands (step 1b) run through POST /commands; this module converts
them from kN, kN/m, kN/m² and the project length unit to N and mm (the one place)."""

from collections.abc import Callable
from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, Request

from engine.calc_trace.display import length_text, value_text
from engine.codes import get_code
from engine.loads import commands as lc
from engine.loads.combinations import project_combinations
from engine.loads.plan_view import LoadsPlan, LoadTexts, loads_plan
from engine.loads.self_weight import unit_weight_kN_per_m3
from engine.model.commands import Applied
from engine.model.grid_geometry import Point
from engine.model.loads import (
    CODE_ACTION,
    LOAD_TYPE_NAMES,
    PROJECT_LOAD_TYPES,
    AppliedLoad,
    AreaLoad,
    LineLoad,
    LoadPreset,
    PresetItem,
    WallLoadInputs,
)
from engine.model.project import Project
from engine.units import (
    kn_per_m2_to_n_per_mm2,
    kn_per_m_to_n_per_mm,
    kn_to_n,
    length_to_mm,
    mm_to_length,
    n_per_mm2_to_kn_per_m2,
    n_per_mm_to_kn_per_m,
    n_to_kn,
)

from .loads_schemas import (
    AddAreaLoads,
    AddLineLoads,
    AddPointLoad,
    AddPreset,
    ApplyPreset,
    BeamLoadsOut,
    CombinationOut,
    DeleteLoads,
    DeletePreset,
    EditLoads,
    EditPreset,
    LoadCombinationsResponse,
    LoadCommand,
    LoadOut,
    LoadsPlanOut,
    LoadsResponse,
    LoadTextsOut,
    LoadTypeOut,
    PlanPointOut,
    PointLoadMarkOut,
    PresetItemIn,
    PresetItemOut,
    PresetOut,
    PresetPreviewOut,
    ReapplyPreset,
    SetLoadTypes,
    SlabLoadsOut,
    WallLoadIn,
    WallLoadOut,
)
from .project import run_session_action, session_of

router = APIRouter(tags=["loads"])


@router.get("/project/loads/combinations")
def get_load_combinations(request: Request) -> LoadCombinationsResponse:
    session = session_of(request)

    def read() -> LoadCombinationsResponse:
        with session.lock:
            project = session.current().project
        settings = project.settings
        code = get_code(settings.code, settings.code_settings())
        selected = project.loads.selected_types
        return LoadCombinationsResponse(
            code_label=settings.code_label(),
            load_types=[
                LoadTypeOut(
                    id=t,
                    name=LOAD_TYPE_NAMES[t],
                    code_action=CODE_ACTION[t],
                    selected=t in selected,
                    required=t == "dead",
                )
                for t in PROJECT_LOAD_TYPES
            ],
            concrete_unit_weight_kN_per_m3=unit_weight_kN_per_m3(settings, code),
            concrete_unit_weight_is_default=settings.concrete_unit_weight_kN_per_m3 is None,
            concrete_unit_weight_code_default_kN_per_m3=code.concrete_unit_weight_kN_per_m3,
            combinations=[
                CombinationOut.from_domain(row) for row in project_combinations(code, selected)
            ],
        )

    return run_session_action(read)


# --- load commands (POST /commands) ------------------------------------------------------


def _wall(body: WallLoadIn, project: Project) -> WallLoadInputs:
    return WallLoadInputs(
        mode=body.mode,
        height_mm=length_to_mm(body.height, project.settings.length_unit),
        thickness_mm=body.thickness_mm,
        unit_weight_kN_per_m3=body.unit_weight_kN_per_m3,
        weight_kN_per_m2=body.weight_kN_per_m2,
        openings_percent=body.openings_percent,
    )


def _items(items: list[PresetItemIn]) -> list[PresetItem]:
    return [
        PresetItem(load_type=i.load_type, value_N_per_mm2=kn_per_m2_to_n_per_mm2(i.value_kN_per_m2))
        for i in items
    ]


_TO_INTERNAL: dict[str, Callable[[float], float]] = {
    "area": kn_per_m2_to_n_per_mm2,
    "line": kn_per_m_to_n_per_mm,
    "point": kn_to_n,
}


def _edit_value(body: EditLoads, project: Project) -> float | None:
    if body.value is None:
        return None
    kinds = {a.kind for a in project.loads.applied if a.id in body.ids}
    kind = next(iter(kinds)) if len(kinds) == 1 else "area"  # mixed kinds: the command refuses
    return _TO_INTERNAL[kind](body.value)


def run_load_command(project: Project, body: LoadCommand) -> Applied:
    """Convert to N and mm and run the load command."""
    unit = project.settings.length_unit
    match body:
        case SetLoadTypes():
            return lc.set_load_types(project, body.selected)
        case AddAreaLoads():
            value = kn_per_m2_to_n_per_mm2(body.value_kN_per_m2)
            return lc.add_area_loads(
                project, body.slab_ids, body.load_type, value, body.description
            )
        case AddLineLoads():
            line = (
                None if body.value_kN_per_m is None else kn_per_m_to_n_per_mm(body.value_kN_per_m)
            )
            wall = None if body.wall is None else _wall(body.wall, project)
            return lc.add_line_loads(
                project, body.target_ids, body.load_type, line, body.description, wall
            )
        case AddPointLoad():
            position = None if body.position is None else length_to_mm(body.position, unit)
            return lc.add_point_load(
                project,
                body.target_id,
                body.load_type,
                kn_to_n(body.value_kN),
                position,
                body.storey_id,
                body.description,
            )
        case EditLoads():
            return lc.edit_loads(project, body.ids, _edit_value(body, project), body.description)
        case DeleteLoads():
            return lc.delete_loads(project, body.ids)
        case AddPreset():
            return lc.add_preset(project, body.name, _items(body.items))
        case EditPreset():
            items = None if body.items is None else _items(body.items)
            return lc.edit_preset(project, body.id, body.name, items)
        case DeletePreset():
            return lc.delete_preset(project, body.id)
        case ApplyPreset():
            return lc.apply_preset(project, body.id, body.slab_ids)
        case ReapplyPreset():
            return lc.reapply_preset(project, body.id)


def reapply_preview(project: Project, body: ReapplyPreset) -> PresetPreviewOut:
    found = lc.preview_reapply(project, body.id)
    return PresetPreviewOut(
        preset_id=found.preset_id,
        slabs=list(found.slabs),
        removed=list(found.removed),
        added=found.added,
    )


# --- GET /project/loads ------------------------------------------------------------------

LoadUnit = Literal["kN/m²", "kN/m", "kN"]
_UNIT: dict[str, LoadUnit] = {"area": "kN/m²", "line": "kN/m", "point": "kN"}


def _load_out(item: AppliedLoad, project: Project) -> LoadOut:
    unit = project.settings.length_unit
    load_type = next(c.load_type for c in project.loads.cases if c.id == item.case_id)
    position: float | None = None
    storey_id: str | None = None
    if isinstance(item, AreaLoad):
        value = n_per_mm2_to_kn_per_m2(item.value_N_per_mm2)
    elif isinstance(item, LineLoad):
        value = n_per_mm_to_kn_per_m(item.value_N_per_mm)
    else:
        value = n_to_kn(item.value_N)
        storey_id = item.storey_id
        if item.position_mm is not None:
            position = mm_to_length(item.position_mm, unit)
    return LoadOut(
        id=item.id,
        kind=item.kind,
        load_type=load_type,
        load_type_name=LOAD_TYPE_NAMES[load_type],
        target_id=item.target_id,
        value=value,
        unit=_UNIT[item.kind],
        value_text=value_text(value, _UNIT[item.kind]),
        description=item.description,
        preset_id=item.preset_id,
        position=position,
        position_text=None if position is None else length_text(position, unit),
        storey_id=storey_id,
    )


def _preset_out(preset: LoadPreset, project: Project) -> PresetOut:
    used = [a.target_id for a in project.loads.applied if a.preset_id == preset.id]
    items = []
    for i in preset.items:
        value = n_per_mm2_to_kn_per_m2(i.value_N_per_mm2)
        items.append(
            PresetItemOut(
                load_type=i.load_type,
                name=LOAD_TYPE_NAMES[i.load_type],
                value_kN_per_m2=value,
                value_text=value_text(value, "kN/m²"),
            )
        )
    return PresetOut(id=preset.id, name=preset.name, items=items, used_by=list(dict.fromkeys(used)))


def _point(p: Point) -> PlanPointOut:
    return PlanPointOut(x_mm=round(p.x_mm, PLAN_DECIMALS), y_mm=round(p.y_mm, PLAN_DECIMALS))


def _texts(t: LoadTexts) -> LoadTextsOut:
    return LoadTextsOut(**asdict(t))


def _plan_out(plan: LoadsPlan) -> LoadsPlanOut:
    return LoadsPlanOut(
        slabs=[
            SlabLoadsOut(
                slab_id=s.slab_id,
                storey_id=s.storey_id,
                label_point=_point(s.label_point),
                has_imposed=s.has_imposed,
                texts=_texts(s.texts),
            )
            for s in plan.slabs
        ],
        beams=[
            BeamLoadsOut(
                beam_id=b.beam_id,
                storey_id=b.storey_id,
                start=_point(b.start),
                end=_point(b.end),
                text_angle_deg=round(b.text_angle_deg, ANGLE_DECIMALS),
                texts=_texts(b.texts),
            )
            for b in plan.beams
        ],
        points=[
            PointLoadMarkOut(
                load_id=m.load_id,
                target_id=m.target_id,
                storey_id=m.storey_id,
                load_type=m.load_type,
                at=_point(m.at),
                text=m.text,
            )
            for m in plan.points
        ],
    )


# plan points to 1 µm, angles to 12 decimals (as the model view)
PLAN_DECIMALS = 3
ANGLE_DECIMALS = 12


@router.get("/project/loads")
def get_loads(request: Request) -> LoadsResponse:
    """The applied loads (display units), the loads library and the wall helper's last
    inputs. Reads the project only."""
    session = session_of(request)

    def read() -> LoadsResponse:
        with session.lock:
            project = session.current().project
        loads = project.loads
        unit = project.settings.length_unit
        last = loads.wall_helper_last
        helper = (
            None
            if last is None
            else WallLoadOut(
                mode=last.mode,
                height=mm_to_length(last.height_mm, unit),
                thickness_mm=last.thickness_mm,
                unit_weight_kN_per_m3=last.unit_weight_kN_per_m3,
                weight_kN_per_m2=last.weight_kN_per_m2,
                openings_percent=last.openings_percent,
            )
        )
        return LoadsResponse(
            selected_types=list(loads.selected_types),
            length_unit_label=unit,
            loads=[_load_out(a, project) for a in loads.applied],
            presets=[_preset_out(p, project) for p in loads.library],
            wall_helper_last=helper,
            plan=_plan_out(loads_plan(project)),
        )

    return run_session_action(read)
