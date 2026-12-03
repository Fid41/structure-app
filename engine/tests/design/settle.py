"""Re-designing a section the way the real design does (spec 18 follow-up, founder): d and d'
recomputed for the bars chosen, at most 3 designs. Written here, apart from the engine's
suggestion code, so the suggestion tests check the engine independently."""

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from engine.design.beam_geometry import BeamSection

PASSES = 3  # as `beam_sections.MAX_DEPTH_PASSES`


def centroid(bars: Any, to_bars_mm: float, layer_gap_mm: float) -> float:
    """Depth of the tension steel centroid from the face, by hand: every bar of a layer on
    the links, a second layer on the first's corner bars plus the gap (spec 18 step 4)."""
    groups = [
        (bars.count, bars.diameter_mm, to_bars_mm),
        (bars.extra_count, bars.extra_mm, to_bars_mm),
    ]
    if bars.layer2 is not None:
        base, top = to_bars_mm + bars.diameter_mm + layer_gap_mm, bars.layer2
        groups += [(top.count, top.diameter_mm, base), (top.extra_count, top.extra_mm, base)]
    area = sum(n * phi**2 for n, phi, _ in groups)
    return float(sum(n * phi**2 * (at + phi / 2) for n, phi, at in groups) / area)


def settled_status(
    section: BeamSection,
    cover_mm: float,
    link_mm: float,
    design: Callable[[BeamSection], Any],
    layer_gap_mm: float = 25.0,
) -> str:
    """Status of `design(section)` once d and d' sit on the bars it chose."""
    result = design(section)
    for _ in range(PASSES - 1):
        detailing = result.detailing
        if detailing is None:
            break
        to_bars = cover_mm + link_mm
        d, d2 = section.d_mm, section.d2_mm
        bars = detailing.tension_bars
        if bars is not None:
            d = section.h_mm - centroid(bars, to_bars, layer_gap_mm)
        if detailing.compression_bars is not None:
            d2 = to_bars + detailing.compression_bars.diameter_mm / 2
        if (d, d2) == (section.d_mm, section.d2_mm):
            break
        section = replace(section, d_mm=d, d2_mm=d2)
        result = design(section)
    return str(result.status)
