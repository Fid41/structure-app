"""Load commands (spec 14 step 1b), pure like the element commands: project in, `Applied`
out; each is one undo step through the session. Values are characteristic, N and mm.

Founder rules: one hidden load case per load type (its id the load type, made here when a
load first needs it); loads go only on selected types; wind is calculated (spec 16), never
entered; unticking a type that loads use is refused with their count. Area loads go on
slabs, line loads on beams (full length), point loads on beams (at a distance from the
start) or on columns (at a storey). Library presets are copied onto slabs (the loads keep
the preset's id); `reapply_preset` puts a changed preset back onto the slabs that used it.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from engine.model.commands import Applied, CommandError, UnknownIdError, next_id
from engine.model.elements import Beam, Column, Element, Slab
from engine.model.loads import (
    LOAD_TYPE_NAMES,
    PROJECT_LOAD_TYPES,
    AppliedLoad,
    AreaLoad,
    LineLoad,
    LoadCase,
    LoadPreset,
    Loads,
    PointLoad,
    PresetItem,
    ProjectLoadType,
    WallLoadInputs,
)
from engine.model.project import Project
from engine.units import kn_per_m2_to_n_per_mm2, kn_per_m3_to_n_per_mm3

PERCENT = 100.0


@dataclass(frozen=True)
class PresetPreview:
    preset_id: str
    slabs: tuple[str, ...]  # slabs whose loads from the preset are replaced
    removed: tuple[str, ...]  # loads removed
    added: int  # loads added


def _with(project: Project, **changes: object) -> Project:
    return project.model_copy(update={"loads": project.loads.model_copy(update=changes)})


def _type_name(load_type: ProjectLoadType) -> str:
    return LOAD_TYPE_NAMES[load_type]


def _case_type(loads: Loads, case_id: str) -> ProjectLoadType:
    return next(c.load_type for c in loads.cases if c.id == case_id)


def _check_type(loads: Loads, load_type: ProjectLoadType) -> None:
    if load_type == "wind":
        raise CommandError("wind loads are calculated (spec 16), not entered")
    if load_type not in loads.selected_types:
        raise CommandError(f"{_type_name(load_type)} is not selected; tick it first")


def _cases_with(loads: Loads, load_type: ProjectLoadType) -> tuple[LoadCase, ...]:
    if any(c.id == load_type for c in loads.cases):
        return loads.cases
    return (*loads.cases, LoadCase(id=load_type, name=_type_name(load_type), load_type=load_type))


def _targets(
    project: Project, ids: Sequence[str], kinds: tuple[type, ...], what: str
) -> list[Element]:
    if not ids:
        raise CommandError(f"choose at least one {what}")
    elements = {e.id: e for e in project.elements}
    found: list[Element] = []
    for target_id in dict.fromkeys(ids):
        element = elements.get(target_id)
        if element is None:
            raise UnknownIdError(f"unknown element {target_id}")
        if not isinstance(element, kinds):
            raise CommandError(f"{target_id} is not a {what}")
        found.append(element)
    return found


def _add(
    project: Project, load_type: ProjectLoadType, made: Sequence[AppliedLoad], label: str
) -> Applied:
    loads = project.loads
    return Applied(
        _with(project, cases=_cases_with(loads, load_type), applied=(*loads.applied, *made)),
        label,
        tuple(m.id for m in made),
    )


def _ids(loads: Loads, count: int) -> list[str]:
    taken = {a.id for a in loads.applied}
    out: list[str] = []
    for _ in range(count):
        out.append(next_id("L", taken))
        taken.add(out[-1])
    return out


def _plural(count: int, what: str) -> str:
    return f"{count} {what}{'' if count == 1 else 's'}"


# --- load types --------------------------------------------------------------------------


def set_load_types(project: Project, selected: Sequence[ProjectLoadType]) -> Applied:
    """Tick the given load types (dead always). A type that loads use cannot be unticked."""
    chosen = tuple(t for t in PROJECT_LOAD_TYPES if t in selected or t == "dead")
    loads = project.loads
    for load_type in PROJECT_LOAD_TYPES:
        if load_type in chosen:
            continue
        users = [a for a in loads.applied if _case_type(loads, a.case_id) == load_type]
        if users:
            used = _plural(len(users), "load")
            raise CommandError(f"{_type_name(load_type)} is used by {used}; delete them first")
    cases = tuple(c for c in loads.cases if c.load_type in chosen)
    return Applied(_with(project, selected_types=chosen, cases=cases), "Change load types")


# --- assigning loads ---------------------------------------------------------------------


def add_area_loads(
    project: Project,
    slab_ids: Sequence[str],
    load_type: ProjectLoadType,
    value_N_per_mm2: float,
    description: str = "",
) -> Applied:
    _check_type(project.loads, load_type)
    _positive(value_N_per_mm2)
    slabs = _targets(project, slab_ids, (Slab,), "slab")
    ids = _ids(project.loads, len(slabs))
    made = [
        AreaLoad(
            id=i,
            case_id=load_type,
            target_id=s.id,
            value_N_per_mm2=value_N_per_mm2,
            description=description,
        )
        for i, s in zip(ids, slabs, strict=True)
    ]
    return _add(
        project,
        load_type,
        made,
        f"Add {_type_name(load_type).lower()} load to {_plural(len(slabs), 'slab')}",
    )


def wall_load_N_per_mm(wall: WallLoadInputs) -> float:
    """h × t × γ, or h × weight per m², each × (1 - openings)."""
    kept = 1 - wall.openings_percent / PERCENT
    if wall.mode == "unit_weight":
        if wall.thickness_mm is None or wall.unit_weight_kN_per_m3 is None:
            raise CommandError("a wall by unit weight needs its thickness and unit weight")
        per_height = wall.thickness_mm * kn_per_m3_to_n_per_mm3(wall.unit_weight_kN_per_m3)
    else:
        if wall.weight_kN_per_m2 is None:
            raise CommandError("a wall by weight per m² needs its weight per m²")
        per_height = kn_per_m2_to_n_per_mm2(wall.weight_kN_per_m2)
    return wall.height_mm * per_height * kept


def wall_description(wall: WallLoadInputs) -> str:
    """The helper's inputs, recorded with the load (founder)."""
    if wall.mode == "unit_weight":
        text = (
            f"Wall {wall.height_mm:g} mm × {wall.thickness_mm:g} mm"
            f" × {wall.unit_weight_kN_per_m3:g} kN/m³"
        )
    else:
        text = f"Wall {wall.height_mm:g} mm × {wall.weight_kN_per_m2:g} kN/m²"
    if wall.openings_percent > 0:
        text += f", less {wall.openings_percent:g} % openings"
    return text


def add_line_loads(
    project: Project,
    target_ids: Sequence[str],
    load_type: ProjectLoadType,
    value_N_per_mm: float | None = None,
    description: str = "",
    wall: WallLoadInputs | None = None,
) -> Applied:
    """A full-length line load on each beam, or along the free edge of each cantilever slab
    (parapet, railing): the value given, or from the wall helper."""
    if (value_N_per_mm is None) == (wall is None):
        raise CommandError("give the load value or the wall inputs, not both")
    _check_type(project.loads, load_type)
    value = wall_load_N_per_mm(wall) if wall is not None else value_N_per_mm
    assert value is not None
    _positive(value)
    if wall is not None:
        helper = wall_description(wall)
        description = f"{description}: {helper}" if description else helper
    beams = _targets(project, target_ids, (Beam, Slab), "beam or cantilever slab")
    for target in beams:
        if isinstance(target, Slab) and target.cantilever is None:
            raise CommandError(
                f"{target.id} is not a cantilever slab: line loads go on beams, or along "
                "the free edge of a cantilever slab"
            )
    ids = _ids(project.loads, len(beams))
    made = [
        LineLoad(
            id=i, case_id=load_type, target_id=b.id, value_N_per_mm=value, description=description
        )
        for i, b in zip(ids, beams, strict=True)
    ]
    applied = _add(
        project,
        load_type,
        made,
        f"Add {_type_name(load_type).lower()} load to {_line_targets(beams)}",
    )
    if wall is None:
        return applied
    return Applied(_with(applied.project, wall_helper_last=wall), applied.label, applied.created)


def _line_targets(targets: Sequence[Element]) -> str:
    slabs = sum(1 for t in targets if isinstance(t, Slab))
    if not slabs:
        return _plural(len(targets), "beam")
    if slabs == len(targets):
        return _plural(slabs, "cantilever slab")
    return f"{_plural(len(targets) - slabs, 'beam')} and {_plural(slabs, 'cantilever slab')}"


def add_point_load(
    project: Project,
    target_id: str,
    load_type: ProjectLoadType,
    value_N: float,
    position_mm: float | None = None,
    storey_id: str | None = None,
    description: str = "",
) -> Applied:
    """On a beam at `position_mm` from its start, or on a column at `storey_id`."""
    _check_type(project.loads, load_type)
    _positive(value_N)
    (target,) = _targets(project, [target_id], (Beam, Column), "beam or column")
    if isinstance(target, Beam):
        if position_mm is None or storey_id is not None:
            raise CommandError("a beam point load needs its position from the beam start")
    elif storey_id is None or position_mm is not None:
        raise CommandError("a column point load needs the storey it is applied at")
    (load_id,) = _ids(project.loads, 1)
    load = PointLoad(
        id=load_id,
        case_id=load_type,
        target_id=target.id,
        value_N=value_N,
        position_mm=position_mm,
        storey_id=storey_id,
        description=description,
    )
    return _add(
        project, load_type, [load], f"Add {_type_name(load_type).lower()} point load on {target.id}"
    )


def _positive(value: float) -> None:
    if not value > 0:
        raise CommandError(f"a load must be more than 0, got {value:g}")


# --- editing and deleting loads ----------------------------------------------------------


def edit_loads(
    project: Project,
    ids: Sequence[str],
    value: float | None = None,
    description: str | None = None,
) -> Applied:
    """Change the value (in each load's own unit: all of one kind) or the description."""
    loads = project.loads
    chosen = set(_known_loads(loads, ids))
    kinds = {a.kind for a in loads.applied if a.id in chosen}
    if value is not None:
        if len(kinds) > 1:
            raise CommandError("loads of different kinds have different units; edit them apart")
        _positive(value)
    field = {"area": "value_N_per_mm2", "line": "value_N_per_mm", "point": "value_N"}
    applied = tuple(
        a.model_copy(
            update={
                **({field[a.kind]: value} if value is not None else {}),
                **({"description": description} if description is not None else {}),
            }
        )
        if a.id in chosen
        else a
        for a in loads.applied
    )
    return Applied(_with(project, applied=applied), f"Edit {_plural(len(chosen), 'load')}")


def delete_loads(project: Project, ids: Sequence[str]) -> Applied:
    chosen = set(_known_loads(project.loads, ids))
    applied = tuple(a for a in project.loads.applied if a.id not in chosen)
    return Applied(_with(project, applied=applied), f"Delete {_plural(len(chosen), 'load')}")


def _known_loads(loads: Loads, ids: Sequence[str]) -> list[str]:
    if not ids:
        raise CommandError("choose at least one load")
    known = {a.id for a in loads.applied}
    for load_id in ids:
        if load_id not in known:
            raise UnknownIdError(f"unknown load {load_id}")
    return list(dict.fromkeys(ids))


# --- the loads library -------------------------------------------------------------------


def add_preset(project: Project, name: str, items: Sequence[PresetItem]) -> Applied:
    preset_id = next_id("LP", (p.id for p in project.loads.library))
    preset = LoadPreset(id=preset_id, name=name, items=tuple(items))
    library = (*project.loads.library, preset)
    return Applied(_with(project, library=library), f"Add load preset {name}", (preset_id,))


def edit_preset(
    project: Project,
    preset_id: str,
    name: str | None = None,
    items: Sequence[PresetItem] | None = None,
) -> Applied:
    """Change the preset only: loads copied from it keep their values (founder)."""
    old = _preset(project.loads, preset_id)
    new = LoadPreset(
        id=old.id,
        name=old.name if name is None else name,
        items=old.items if items is None else tuple(items),
    )
    library = tuple(new if p.id == preset_id else p for p in project.loads.library)
    return Applied(_with(project, library=library), f"Edit load preset {new.name}")


def delete_preset(project: Project, preset_id: str) -> Applied:
    """Remove the preset; loads copied from it stay, no longer linked."""
    old = _preset(project.loads, preset_id)
    library = tuple(p for p in project.loads.library if p.id != preset_id)
    applied = tuple(
        a.model_copy(update={"preset_id": None}) if a.preset_id == preset_id else a
        for a in project.loads.applied
    )
    return Applied(
        _with(project, library=library, applied=applied), f"Delete load preset {old.name}"
    )


def apply_preset(project: Project, preset_id: str, slab_ids: Sequence[str]) -> Applied:
    """Copy the preset's loads onto each slab (one area load per item)."""
    preset = _preset(project.loads, preset_id)
    slabs = _targets(project, slab_ids, (Slab,), "slab")
    changed, made = _place(project, preset, [s.id for s in slabs])
    return Applied(changed, f"Apply {preset.name} to {_plural(len(slabs), 'slab')}", made)


def preview_reapply(project: Project, preset_id: str) -> PresetPreview:
    preset = _preset(project.loads, preset_id)
    old = [a for a in project.loads.applied if a.preset_id == preset_id]
    slabs = tuple(dict.fromkeys(a.target_id for a in old))
    return PresetPreview(preset_id, slabs, tuple(a.id for a in old), len(slabs) * len(preset.items))


def reapply_preset(project: Project, preset_id: str) -> Applied:
    """Replace the loads copied from the preset with its current items, on the same slabs."""
    preset = _preset(project.loads, preset_id)
    preview = preview_reapply(project, preset_id)
    if not preview.slabs:
        raise CommandError(f"{preset.name} is not applied to any slab")
    gone = set(preview.removed)
    kept = _with(project, applied=tuple(a for a in project.loads.applied if a.id not in gone))
    changed, made = _place(kept, preset, list(preview.slabs))
    return Applied(changed, f"Reapply {preset.name} to {_plural(len(preview.slabs), 'slab')}", made)


def _place(
    project: Project, preset: LoadPreset, slab_ids: list[str]
) -> tuple[Project, tuple[str, ...]]:
    for item in preset.items:
        _check_type(project.loads, item.load_type)
    loads = project.loads
    ids = iter(_ids(loads, len(slab_ids) * len(preset.items)))
    cases = loads.cases
    made: list[AreaLoad] = []
    for slab_id in slab_ids:
        for item in preset.items:
            cases = _cases_with(loads.model_copy(update={"cases": cases}), item.load_type)
            made.append(
                AreaLoad(
                    id=next(ids),
                    case_id=item.load_type,
                    target_id=slab_id,
                    value_N_per_mm2=item.value_N_per_mm2,
                    description=preset.name,
                    preset_id=preset.id,
                )
            )
    changed = _with(project, cases=cases, applied=(*loads.applied, *made))
    return changed, tuple(m.id for m in made)


def _preset(loads: Loads, preset_id: str) -> LoadPreset:
    for preset in loads.library:
        if preset.id == preset_id:
            return preset
    raise UnknownIdError(f"unknown load preset {preset_id}")
