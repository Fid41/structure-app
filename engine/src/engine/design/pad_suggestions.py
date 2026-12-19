"""Fixes for a failing pad (spec 22, founder): a pad the design sizes itself passes or cannot
pass at all, so fixes are offered only for what the engineer gave. For each overridden field
the smallest value that passes (plan in 50 mm steps, thickness in 50 mm steps, bars by area
per metre), and "clear the override (Auto)"; each re-checked by designing the pad again with
it before it is offered. Plan and thickness keep the other given dimensions.
"""

from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING

from pydantic import JsonValue

from engine.calc_trace import Suggestion
from engine.design.errors import DesignInputError
from engine.design.pad import PAD_SPACINGS_MM, MAX_PLAN_mm, PLAN_STEP_mm, THICKNESS_STEP_mm
from engine.detailing.slab_bars import BarSpacing

if TYPE_CHECKING:
    from .pad_rules import PadRequest, PadResult, PadRules

Size = tuple[float | None, float | None, float | None]
Bars = tuple[BarSpacing | None, BarSpacing | None]
Found = tuple[Suggestion, JsonValue]


def pad_fixes(rules: "PadRules", request: "PadRequest", failed: "PadResult") -> tuple[Found, ...]:
    """Re-checked fixes for a failing pad with the engineer's size or bars, with their edits."""
    failing = tuple(s.id for s in failed.steps if s.check and s.check.status == "fail")
    if not failing:
        return ()
    fid = request.element_id

    def passes(size: Size, bars: Bars) -> "PadResult | None":
        try:
            pad, _ = rules.design(replace(request, given_mm=size, given_bars=bars))
        except DesignInputError:
            return None
        return pad if _status(pad) == "pass" else None

    def fix(message: str, field: str, value: JsonValue, proposed: float | str) -> Found:
        edit: JsonValue = {
            "kind": "set_property",
            "element_ids": [fid],
            "field": field,
            "value": value,
        }
        return Suggestion(message, field, proposed, failing), edit

    size, bars = request.given_mm, request.given_bars
    found: list[Found] = []
    length, width, thickness = size
    if length is not None or width is not None:
        plan = _first(
            lambda k: (_grow(length, k), _grow(width, k), thickness),
            lambda s: passes(s, bars) is not None,
            int(MAX_PLAN_mm / PLAN_STEP_mm),
        )
        if plan is not None:
            was, now = _plan_text((length, width)), _plan_text(plan[:2])
            message = f"Increase {fid} plan from {was} to {now} mm ({fid} then passes)"
            if request.strip and length is None:  # a strip: only its width is the engineer's
                was, now = f"{width:g}", f"{plan[1]:g}"
                message = f"Widen {fid} from {was} to {now} mm ({fid} then passes)"
            found.append(fix(message, "size", _size_value(plan), now))
    if thickness is not None:
        deeper = _first(
            lambda k: (length, width, thickness + k * THICKNESS_STEP_mm),
            lambda s: passes(s, bars) is not None,
            int(((request.soil.founding_depth_mm or 0.0) - thickness) // THICKNESS_STEP_mm),
        )
        if deeper is not None:
            h = deeper[2]
            assert h is not None
            message = f"Increase {fid} thickness from {thickness:g} to {h:g} mm ({fid} then passes)"
            found.append(fix(message, "size", _size_value(deeper), h))
    for i, way in enumerate(("x", "y")):
        if bars[i] is None:
            continue
        for option in _bar_options(rules.bar_sizes_mm):
            tried: Bars = (option, bars[1]) if i == 0 else (bars[0], option)
            pad = passes(size, tried)
            if pad is not None:
                was_label, now_label = failed.bars[i], pad.bars[i]
                message = f"Use {now_label} along {way} (from {was_label}; {fid} then passes)"
                found.append(fix(message, "bars", _bars_value(tried), now_label))
                break
    if any(v is not None for v in size) and passes((None, None, None), bars) is not None:
        message = f"Clear {fid}'s size override (Auto: the design sizes the pad and passes)"
        found.append(fix(message, "size", None, "Auto"))
    if any(b is not None for b in bars) and passes(size, (None, None)) is not None:
        message = f"Clear {fid}'s bar override (Auto: the design chooses the bars and passes)"
        found.append(fix(message, "bars", None, "Auto"))
    return tuple(found)


def _status(pad: "PadResult") -> str:
    return "fail" if any(s.check and s.check.status == "fail" for s in pad.steps) else "pass"


def _first(make: Callable[[int], Size], ok: Callable[[Size], bool], most: int) -> Size | None:
    """The smallest step k (1..most) whose candidate passes: bisection over k (a pad that
    passes stays passing when larger, nearly always), then down while the step below passes,
    so one step less fails."""

    def fits(k: int) -> bool:
        candidate = make(k)
        return all(v is None or v <= MAX_PLAN_mm for v in candidate) and ok(candidate)

    hi = most
    while hi >= 1 and not fits(hi):  # the largest step tried first, then halves
        hi //= 2
    if hi < 1:
        return None
    lo = 0  # k = 0 is the failing design
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if fits(mid) else (mid, hi)
    while hi > 1 and fits(hi - 1):
        hi -= 1
    return make(hi)


def _grow(value: float | None, k: int) -> float | None:
    return None if value is None else value + k * PLAN_STEP_mm


def _plan_text(plan: tuple[float | None, float | None]) -> str:
    return " × ".join("Auto" if v is None else f"{v:g}" for v in plan)


def _size_value(size: Size) -> JsonValue:
    length, width, thickness = size
    return {"length_mm": length, "width_mm": width, "thickness_mm": thickness}


def _bars_value(bars: Bars) -> JsonValue:
    def one(spaced: BarSpacing | None) -> JsonValue:
        if spaced is None:
            return None
        return {"diameter_mm": spaced.diameter_mm, "spacing_mm": spaced.spacing_mm}

    return {"x": one(bars[0]), "y": one(bars[1])}


def _bar_options(sizes_mm: tuple[float, ...]) -> list[BarSpacing]:
    """Every size and spacing offered, least steel per metre first (ties: wider spacing)."""
    options = [BarSpacing(d, s) for d in sizes_mm for s in PAD_SPACINGS_MM]
    return sorted(options, key=lambda option: (option.area_mm2_per_m, -option.spacing_mm))
