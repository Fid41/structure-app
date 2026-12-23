"""View scales a drawing may be printed at (spec 26 step 3, unit 6.5a).

Each view has a default scale (the builder's) and may be set to another from the list for its
kind; the engine lays the view's labels and dimensions out again at that scale. Practice values
(founder plan, 2026-12-23; VERIFY).
"""

from collections.abc import Mapping
from types import MappingProxyType

from engine.drawings.scene import DrawingKind

NO_SCALES: Mapping[str, int] = MappingProxyType({})

ELEVATIONS = (20, 25, 50, 100)
SECTIONS = (10, 20, 25)
SLAB_PLANS = (50, 100)
FOOTINGS = (20, 25, 50)


def allowed_scales(kind: DrawingKind, view_id: str) -> tuple[int, ...]:
    """The scales (1:n) offered for a view of a drawing of `kind`."""
    if kind == "foundation":
        return FOOTINGS
    if kind == "slab":
        return SLAB_PLANS
    return ELEVATIONS if view_id == "elevation" else SECTIONS


def scale_key(scales: Mapping[str, int]) -> tuple[tuple[str, int], ...]:
    return tuple(sorted(scales.items()))
