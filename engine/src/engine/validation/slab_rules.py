"""Slab rules (spec 12 step 1): a slab is kept when a later edit breaks its panel or a
cantilever slab's support (founder, unit 3.7); these rules report it. Irregular panels and
panels with an opening are errors (founder): the load takedown cannot spread their load.
Modelling rules: no code clause."""

from collections.abc import Sequence

from engine.model.cantilever_slabs import (
    back_slab,
    no_back_slab_message,
    outline,
    polygons_overlap,
)
from engine.model.elements import Beam, Slab
from engine.model.loads import AppliedLoad, LineLoad, PointLoad
from engine.model.panels import Panel, contains, slab_panel, type_problem
from engine.validation.issues import Context, Issue, element_keys
from engine.validation.slabs import broken_message


def slab_rules(ctx: Context) -> list[Issue]:
    issues: list[Issue] = []
    for slab in ctx.of(Slab):
        assert isinstance(slab, Slab)
        panels = ctx.panels(slab.storey_id)
        if slab.cantilever is not None:
            issues += _cantilever_slab(ctx, slab, panels)
            continue
        panel = slab_panel(ctx.project, slab, panels)
        issue = (
            _issue(ctx, "SLAB_BOUNDARY_BROKEN", slab, broken_message(slab.id), _rebound(slab))
            if panel is None
            else _panel_issue(ctx, slab, panel, panels)
        )
        if issue is not None:
            issues.append(issue)
    return issues


def slab_loads_not_distributed(ctx: Context) -> list[Issue]:
    """Line and point loads on a slab: the load takedown cannot spread them to the slab's
    supports yet (spec 15 step 1, founder), so they block analysis. A line load on a
    cantilever slab is along its free edge (parapet, railing) and is carried (step 3a-2)."""
    issues: list[Issue] = []
    for slab in ctx.of(Slab):
        assert isinstance(slab, Slab)
        message = not_distributed_message(ctx.project.loads.applied, slab)
        if message is not None:
            fix = "Move the load onto a beam, or remove it."
            issues.append(_issue(ctx, "SLAB_LOAD_NOT_DISTRIBUTED", slab, message, fix))
    return issues


def not_distributed_message(applied: Sequence[AppliedLoad], slab: Slab) -> str | None:
    """ "S3 has a line load that analysis can't distribute yet: …", or None. Line loads on
    a cantilever slab (along its free edge) are carried, so they are not counted."""
    slab_id = slab.id
    lines = sum(
        1
        for a in applied
        if isinstance(a, LineLoad) and a.target_id == slab_id and slab.cantilever is None
    )
    points = sum(1 for a in applied if isinstance(a, PointLoad) and a.target_id == slab_id)
    parts = [
        f"{'a' if n == 1 else n} {kind} load{'' if n == 1 else 's'}"
        for n, kind in ((lines, "line"), (points, "point"))
        if n
    ]
    if not parts:
        return None
    it = "it" if lines + points == 1 else "them"
    return (
        f"{slab_id} has {' and '.join(parts)} that analysis can't distribute yet: "
        f"move {it} onto a beam, or remove {it}"
    )


def _rebound(slab: Slab) -> str:
    return f"Restore the beams or walls round {slab.id}, or delete it and place it again."


def _issue(
    ctx: Context, rule: str, slab: Slab, message: str, fix: str, more: tuple[str, ...] = ()
) -> Issue:
    return Issue(
        rule,
        "error",
        element_keys(slab.id, *more),
        slab.storey_id,
        message,
        fix,
        extent=ctx.extent([slab.id, *more]),
    )


def _panel_issue(ctx: Context, slab: Slab, panel: Panel, panels: tuple[Panel, ...]) -> Issue | None:
    if panel.shape == "irregular":
        return _issue(
            ctx,
            "SLAB_IRREGULAR",
            slab,
            f"{slab.id}: irregular panel: design not supported in v1",
            "Add a beam to split it into rectangular panels.",
        )
    inner = _opening(panel, panels)
    if inner is not None:
        return _issue(
            ctx,
            "SLAB_OPENING",
            slab,
            f"{slab.id}: panel has an opening: design not supported in v1",
            "Connect the opening's beams to the panel edges, or split the panel.",
            inner.members,
        )
    problem = type_problem(slab.id, slab.slab_type, panel)
    if problem is not None:
        return _issue(
            ctx, "SLAB_TYPE_MISFIT", slab, problem, f"Set {slab.id} to one-way or two-way."
        )
    return None


def _opening(panel: Panel, panels: tuple[Panel, ...]) -> Panel | None:
    """Another panel inside this one that shares none of its beams or walls: a loop of
    members standing free inside the panel (an opening, founder)."""
    for other in panels:
        if other is panel or other.member_set & panel.member_set:
            continue
        if all(contains(panel.polygon, p) for p in other.polygon):
            return other
    return None


def _cantilever_slab(ctx: Context, slab: Slab, panels: tuple[Panel, ...]) -> list[Issue]:
    assert slab.cantilever is not None
    beam = ctx.elements[slab.boundary[0]]
    assert isinstance(beam, Beam)
    ring = outline(ctx.project, beam, slab.cantilever)
    issues: list[Issue] = []
    if any(polygons_overlap(ring, p.polygon) for p in panels):
        issues.append(
            _issue(
                ctx,
                "CANTILEVER_SLAB_OVERLAPS_PANEL",
                slab,
                f"{slab.id} overlaps a panel on storey {slab.storey_id}:"
                " place a slab inside the panel instead",
                f"Delete {slab.id} and place a slab in the new panel.",
            )
        )
    for other in ctx.of(Slab):
        assert isinstance(other, Slab)
        if other.cantilever is None or other.id == slab.id or other.storey_id != slab.storey_id:
            continue
        support = ctx.elements[other.boundary[0]]
        assert isinstance(support, Beam)
        if polygons_overlap(ring, outline(ctx.project, support, other.cantilever)):
            issues.append(
                _issue(
                    ctx,
                    "CANTILEVER_SLAB_OVERLAP",
                    slab,
                    f"{slab.id} overlaps cantilever slab {other.id}",
                    f"Shorten or delete {slab.id} or {other.id}.",
                    (other.id,),
                )
            )
    if back_slab(ctx.project, beam, slab.cantilever.side, panels) is None:
        issues.append(
            _issue(
                ctx,
                "CANTILEVER_SLAB_NO_BACK_SLAB",
                slab,
                no_back_slab_message(slab.id, beam.id),
                f"Place a slab in the panel behind {beam.id}, or delete {slab.id}.",
                (beam.id,),
            )
        )
    return issues
