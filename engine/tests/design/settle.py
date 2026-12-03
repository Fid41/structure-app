"""Re-designing a section the way the real design does (spec 18 follow-up, founder): d and d'
recomputed for the bars chosen, at most 3 designs. Written here, apart from the engine's
suggestion code, so the suggestion tests check the engine independently."""

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from engine.design.beam_geometry import BeamSection

PASSES = 3  # as `beam_sections.MAX_DEPTH_PASSES`


def settled_status(
    section: BeamSection, cover_mm: float, link_mm: float, design: Callable[[BeamSection], Any]
) -> str:
    """Status of `design(section)` once d and d' sit on the bars it chose."""
    result = design(section)
    for _ in range(PASSES - 1):
        detailing = result.detailing
        if detailing is None:
            break
        to_bars = cover_mm + link_mm
        d, d2 = section.d_mm, section.d2_mm
        if detailing.tension_bars is not None:
            d = section.h_mm - to_bars - detailing.tension_bars.diameter_mm / 2
        if detailing.compression_bars is not None:
            d2 = to_bars + detailing.compression_bars.diameter_mm / 2
        if (d, d2) == (section.d_mm, section.d2_mm):
            break
        section = replace(section, d_mm=d, d2_mm=d2)
        result = design(section)
    return str(result.status)
