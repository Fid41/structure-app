"""The starter bar check in footing designs (spec 25 step 2c follow-up, founder): one check
per supported column that the footing anchors its starters. A thickness the design chooses
rises until the starters fit; an engineer's thickness is never changed: the check fails and
a re-checked thickness fix is offered (pads through their fix engine).
"""

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace

from pydantic import JsonValue

from engine.calc_trace import CalcStep, trace
from engine.codes.base import DesignCode
from engine.design.combined import CombinedInputs
from engine.design.errors import DesignInputError
from engine.design.pad import Mat
from engine.design.pad_rules import CombinedResult, PadRequest, PadResult, PadRules
from engine.detailing.starters import (
    footing_seat,
    lowest_lift_bars,
    mat_depth_mm,
    starter_anchorage,
    starter_fit,
)
from engine.model.elements import Column, Foundation
from engine.model.project import Project

RAISE_PASSES = 3  # the plan (and so the mats) can change with the thickness

# index of the supporting column → the footing thickness its starters need
Needs = dict[int, float]


@dataclass(frozen=True)
class StarterCheck:
    project: Project
    code: DesignCode
    foundation: Foundation
    columns: Mapping[str, Mapping[str, JsonValue]]  # stored column designs

    def steps(self, stored: Mapping[str, JsonValue]) -> tuple[tuple[CalcStep, ...], Needs]:
        """The checks for the footing as `stored`, and what each short column needs."""
        f, cover = self.foundation, self.project.settings.covers.foundation_mm
        steps: list[CalcStep] = []
        needs: Needs = {}
        for index, column_id in enumerate(f.supports):
            column = next((e for e in self.project.elements if e.id == column_id), None)
            col = self.columns.get(column_id)
            if not isinstance(column, Column) or col is None:
                continue
            bars, base = lowest_lift_bars(self.project, column, col), col.get("base")
            h, mats = footing_seat(stored, index)
            if bars is None or not isinstance(base, dict) or h is None:
                continue
            need = starter_anchorage(self.project, self.code, column, base, bars)
            fit = starter_fit(need, h, cover, mats)
            allowance = "+ min(4r, 12φ) (tension)" if need.tension else "(no bend in compression)"
            formula = f"h - c - mats - φ - r {allowance} ≥ anchorage; {need.text}"
            if fit.embedment_mm < need.anchorage_mm:
                needs[index] = fit.needs_h_mm
                formula += f"; starter anchorage needs h ≥ {math.ceil(fit.needs_h_mm):.0f} mm"
            steps.append(
                trace.step(
                    id=f"foundation.{f.id}.detailing.starters_{column_id}",
                    group="detailing",
                    title=f"Starter bar anchorage, {column_id}",
                    clause=need.clause,
                    formula=formula,
                    template="{h} - {c} - {mat} - {d} - {r} + {bend}",
                    values={
                        "h": h,
                        "c": cover,
                        "mat": mat_depth_mm(mats),
                        "d": need.bar_mm,
                        "r": fit.radius_mm,
                        "bend": fit.allowance_mm,
                    },
                    value=fit.embedment_mm,
                    unit="mm",
                    limit=need.anchorage_mm,
                    comparator=">=",
                )
            )
        return tuple(steps), needs


@dataclass(frozen=True)
class _CheckedPad:
    steps: tuple[CalcStep, ...]
    bars: tuple[str, str]
    utilisation: float | None
    mats: tuple[Mat, ...]


@dataclass(frozen=True)
class StarterPadRules:
    """The pad rules with the starter check after each design (pads and strip runs): what
    the pad fix engine and the building design both use, so a fix is re-checked with it."""

    rules: PadRules
    check: StarterCheck

    @property
    def bar_sizes_mm(self) -> tuple[float, ...]:
        return self.rules.bar_sizes_mm

    @property
    def cover_mm(self) -> float:
        return self.rules.cover_mm

    @property
    def bar_mark(self) -> str:
        return self.rules.bar_mark

    @property
    def unit_weight_kN_per_m3(self) -> float:
        return self.rules.unit_weight_kN_per_m3

    def combined(self, inputs: CombinedInputs) -> CombinedResult:
        return self.rules.combined(inputs)

    def design(self, request: PadRequest) -> tuple[PadResult, tuple[float, float, float]]:
        pad, size = self.rules.design(request)
        steps, needs = self.check.steps(_pad_stored(pad, size))
        for _ in range(RAISE_PASSES):
            if not needs or request.given_mm[2] is not None:
                break
            need = max(needs.values())
            if request.min_thickness_mm is not None and need <= request.min_thickness_mm:
                break
            raised = replace(request, min_thickness_mm=need)
            try:
                pad, size = self.rules.design(raised)
            except DesignInputError:  # deeper than the founding depth: keep the failing check
                break
            request = raised
            steps, needs = self.check.steps(_pad_stored(pad, size))
        return _CheckedPad((*pad.steps, *steps), pad.bars, pad.utilisation, pad.mats), size


def _pad_stored(pad: PadResult, size: tuple[float, float, float]) -> dict[str, JsonValue]:
    return {"kind": "pad", "thickness_mm": size[2], "bars_x": pad.bars[0], "bars_y": pad.bars[1]}


Mins = tuple[float | None, float | None]


def raise_two_column(
    design: Callable[[Mins], Mapping[str, JsonValue]],
    check: StarterCheck,
    given_h: tuple[float | None, float | None],
) -> tuple[Mins, Mapping[str, JsonValue], tuple[CalcStep, ...], Needs]:
    """Combined (one thickness) or strap (a thickness per pad) footing: raise each thickness
    the design chooses until its columns' starters fit. `given_h` per column (the same
    footing thickness twice for a combined footing)."""
    mins: Mins = (None, None)
    stored = design(mins)
    steps, needs = check.steps(stored)
    for _ in range(RAISE_PASSES):
        raised = list(mins)
        for index, need in needs.items():
            if given_h[index] is None and (mins[index] is None or need > (mins[index] or 0.0)):
                raised[index] = need
        if tuple(raised) == mins:
            break
        try:
            stored = design((raised[0], raised[1]))
        except DesignInputError:
            break
        mins = (raised[0], raised[1])
        steps, needs = check.steps(stored)
    return mins, stored, steps, needs
