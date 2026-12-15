"""Strip footings under walls (spec 22 step 2a): the wall's base reaction spread evenly along
its length (founder), per metre run, and a warning where one beam reaction is concentrated
enough that even spreading may not hold (founder: local bearing is spec 21's open item):
a beam reaction held by the wall, or the base of a column standing on a wall node (step 2d).

A reaction entering the wall at a storey spreads at 45° down to the base: over the height H
from that floor to the foundation each side of its node, cut at the wall's ends. The warning
is given when the reaction over that length exceeds `CONCENTRATION_RATIO` × the wall's
average kN/m (characteristic Gk + Qk both).
"""

import math

from engine.analysis.column_loads import QK, Combination
from engine.analysis.takedown import Section, Takedown
from engine.design.pad import PadLoads, STRIP_RUN_mm
from engine.model.elements import Column, Wall
from engine.model.project import Project
from engine.units import mm_to_m, n_to_kn

CONCENTRATION_RATIO = 1.5  # founder (spec 22 step 2a): practice limit, not a code value


def strip_loads(section: Section, combos: tuple[Combination, ...]) -> PadLoads:
    """Loads on a 1 m run: the wall's base reaction over its length, with the ULS cases
    Nmax (largest combination without wind) and Nmin (beneficial dead), as columns."""
    if not section.length_mm:
        raise ValueError(f"{section.element_id} has no length for a strip footing")
    per_run = STRIP_RUN_mm / section.length_mm
    gk, qk, qk_red = (x * per_run for x in (section.gk_N, section.qk_N, section.qk_reduced_N))
    cases = []
    for c in combos:
        used = 0.0 if c.qk_used is None else qk if c.qk_used == QK else qk_red
        cases.append(c.dead.adverse * gk + (c.imposed.adverse * used if c.imposed else 0.0))
    low = min(combos, key=lambda c: c.dead.beneficial)
    return PadLoads(gk, qk_red, (("Nmax", max(cases)), ("Nmin", low.dead.beneficial * gk)), 0, 0)


def concentrated_reactions(project: Project, takedown: Takedown, wall: Wall) -> tuple[str, ...]:
    """Warnings for the beam reactions on `wall` above `CONCENTRATION_RATIO` × its average."""
    base = next((s for s in takedown.bases if s.element_id == wall.id), None)
    if base is None or not base.length_mm:
        return ()
    average = (base.gk_N + base.qk_N) / base.length_mm  # N/mm = kN/m
    xy = {n.id: (n.x_mm, n.y_mm) for n in project.nodes}
    along = {wall.polyline[0]: 0.0}
    for a, b in zip(wall.polyline, wall.polyline[1:], strict=False):
        along[b] = along[a] + math.dist(xy[a], xy[b])
    length = along[wall.polyline[-1]]
    storeys = {s.id: s for s in project.storeys}
    order = [s.id for s in project.storeys]
    low, high = sorted((order.index(wall.storey_from), order.index(wall.storey_to)))
    bottom = storeys[order[low]].level_mm
    found = []

    def check(force_N: float, node: str, height_mm: float, what: str, storey_name: str) -> None:
        spread = min(along[node], height_mm) + min(length - along[node], height_mm)
        if spread <= 0 or force_N / spread <= CONCENTRATION_RATIO * average:
            return
        found.append(
            f"{wall.id}: {what} at {node} on {storey_name} "
            f"({n_to_kn(force_N):.1f} kN, Gk + Qk) gives {force_N / spread:.1f} kN/m over its "
            f"45° spread of {mm_to_m(spread):.2f} m, more than {CONCENTRATION_RATIO:g} × "
            f"the wall's average {average:.1f} kN/m: the strip is designed for the even "
            "spread; check local bearing in the wall (spec 21)"
        )

    for line in takedown.lines:
        storey = storeys[line.line.storey_id]
        height = storey.level_mm + storey.height_mm - bottom
        for reaction in line.reactions:
            holder, node = reaction.support.holder, reaction.support.node_id
            if holder.kind != "wall" or holder.element_id != wall.id or node not in along:
                continue
            force = sum(r.design_N for r in reaction.by_source)
            check(force, node, height, f"the reaction of {line.line.id}", storey.name)
    for column in (e for e in project.elements if isinstance(e, Column)):
        start = min(order.index(column.storey_from), order.index(column.storey_to))
        if column.node not in along or not low < start <= high + 1:
            continue  # a column standing on the wall: its base enters at its lowest floor
        storey = storeys[order[start]]
        section = takedown.section(column.id, storey.id)
        what = f"column {column.id} standing on it"
        check(section.gk_N + section.qk_N, column.node, storey.level_mm - bottom, what, storey.name)
    return tuple(found)
