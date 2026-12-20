"""Dev-only: render member drawing scenes (spec 26) to SVG for a visual check.

Not shipped and not part of the app. Builds the drawing tests' building (the designed
4-storey fixture with its grid, `tests/drawings/fixtures.py`), generates its beam, slab, column
and pad drawings, and the strip footing of the strip tests' wall (ids
"strip-building:foundation:F1"), and the two-column tests' strap and combined footings
("strap-building:foundation:F4", "combined-building:foundation:F1") and writes one SVG per
drawing id given (all drawings when none is given).

    node scripts/py.mjs ../scripts/render_drawing_svg.py OUT_DIR [DRAWING_ID ...]

Each view is placed under the previous one at paper size (mm), y up as in the scene; layers
get simple line weights; dimensions are drawn as a line with ticks and their text above.
"""

import math
from dataclasses import replace
import sys
from html import escape
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1] / "engine"
sys.path[:0] = [str(ENGINE / "src"), str(ENGINE / "tests")]

from design.test_strip import long_wall  # noqa: E402
from design.test_two_column_footings import two_column  # noqa: E402
from detailing.test_column_runs import designed  # noqa: E402
from drawings.fixtures import gridded_building  # noqa: E402
from engine.codes import get_code  # noqa: E402
from engine.drawings.beam import beam_drawings  # noqa: E402
from engine.drawings.column import column_drawings  # noqa: E402
from engine.drawings.foundation import foundation_drawings  # noqa: E402
from engine.drawings.scene import (  # noqa: E402
    Circle,
    Dimension,
    Drawing,
    Item,
    Leader,
    Polyline,
    Text,
    View,
)
from engine.drawings.slab import slab_drawings  # noqa: E402

WEIGHT = {
    "concrete": 0.35, "outline": 0.25, "grid": 0.13, "bar": 0.5, "link": 0.25,
    "dimension": 0.13, "leader": 0.13, "text": 0.13,
}  # fmt: skip
MARGIN = 10.0
GAP = 15.0  # between views
TICK = 1.0


def bounds(view: View) -> tuple[float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []
    for i in view.items:
        if isinstance(i, Polyline | Leader):
            pts = list(i.points)
        elif isinstance(i, Circle):
            pts = [(i.centre[0] - i.radius_mm, i.centre[1] - i.radius_mm),
                   (i.centre[0] + i.radius_mm, i.centre[1] + i.radius_mm)]  # fmt: skip
        elif isinstance(i, Text):
            x0, y0, x1, y1 = i.box()
            pts = [(x0, y0), (x1, y1)]
        else:
            x0, y0, x1, y1 = i.text_box()
            pts = [*i.line(), (x0, y0), (x1, y1)]
        xs += [p[0] for p in pts]
        ys += [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def item_svg(i: Item, at: tuple[float, float]) -> str:
    def p(x: float, y: float) -> str:
        return f"{x + at[0]:.3f},{at[1] - y:.3f}"

    if isinstance(i, Polyline | Leader):
        tag = "polygon" if isinstance(i, Polyline) and i.closed else "polyline"
        dash = ' stroke-dasharray="1.5,0.8"' if isinstance(i, Polyline) and i.dashed else ""
        if i.layer == "grid":
            dash = ' stroke-dasharray="4,1,0.5,1"'
        points = " ".join(p(*q) for q in i.points)
        return (
            f'<{tag} points="{points}" fill="none" stroke="black" '
            f'stroke-width="{WEIGHT[i.layer]}"{dash}/>'
        )
    if isinstance(i, Circle):
        x, y = i.centre
        fill = "black" if i.filled else "none"
        return (
            f'<circle cx="{x + at[0]:.3f}" cy="{at[1] - y:.3f}" r="{i.radius_mm:.3f}" '
            f'fill="{fill}" stroke="black" stroke-width="{WEIGHT[i.layer]}"/>'
        )
    if isinstance(i, Text):
        x, y = i.at
        return (
            f'<text x="{x + at[0]:.3f}" y="{at[1] - y:.3f}" font-size="{i.height_mm}" '
            f'text-anchor="{i.anchor}" font-family="Inter, sans-serif">{escape(i.text)}</text>'
        )
    assert isinstance(i, Dimension)
    a, b = i.line()
    length = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
    tx, ty = (b[1] - a[1]) / length * TICK, -(b[0] - a[0]) / length * TICK
    parts = [f'<polyline points="{p(*a)} {p(*b)}" stroke="black" stroke-width="0.13"/>']
    for e in (a, b):
        ends = f"{p(e[0] - tx, e[1] - ty)} {p(e[0] + tx, e[1] + ty)}"
        parts.append(f'<polyline points="{ends}" stroke="black" stroke-width="0.13"/>')
    angle = -math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    if angle < -90 or angle > 90:
        angle += 180
    mx, my = i.text_centre()
    cx, cy = mx + at[0], at[1] - my
    parts.append(
        f'<text x="{cx:.3f}" y="{cy:.3f}" font-size="{i.height_mm}" text-anchor="middle" '
        f'dominant-baseline="central" font-family="Inter, sans-serif" '
        f'transform="rotate({angle:.2f} {cx:.3f} {cy:.3f})">{escape(i.text)}</text>'
    )
    return "".join(parts)


def svg(d: Drawing) -> str:
    placed: list[tuple[View, tuple[float, float]]] = []
    y = MARGIN + 8.0 * len(d.title_lines)
    width = 0.0
    for view in d.views:
        x0, y0, x1, y1 = bounds(view)
        top = y + 6.0
        placed.append((view, (MARGIN - x0, top + y1)))
        y = top + (y1 - y0) + GAP
        width = max(width, x1 - x0)
    notes_top = y
    key_top = notes_top + 4.0 * len(d.notes) + 4.0
    lines = len(d.bar_key) + 1 if d.bar_key else 0
    height = key_top + 4.0 * (lines + len(d.warnings)) + MARGIN
    width += 2 * MARGIN
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.1f}mm" height="{height:.1f}mm" '
        f'viewBox="0 0 {width:.2f} {height:.2f}">',
        '<rect width="100%" height="100%" fill="white"/>',
    ]
    for n, line in enumerate(d.title_lines):
        out.append(
            f'<text x="{MARGIN}" y="{MARGIN + 5 + 6 * n}" font-size="5" font-weight="bold" '
            f'font-family="Inter, sans-serif">{escape(line)}</text>'
        )
    flags = [t for t, on in (("OUT OF DATE", d.out_of_date),
                              ("PROVISIONAL MARKS", d.provisional_marks)) if on]  # fmt: skip
    if flags:
        out.append(f'<text x="{width - MARGIN}" y="{MARGIN + 5}" font-size="4" fill="red" '
                   f'text-anchor="end">{" · ".join(flags)}</text>')  # fmt: skip
    for view, at in placed:
        out.append(
            f'<text x="{MARGIN}" y="{at[1] - bounds(view)[3] - 2:.2f}" font-size="3.5" '
            f'font-weight="bold" font-family="Inter, sans-serif">'
            f"{escape(view.title)} 1:{view.scale}</text>"
        )
        out += [item_svg(i, at) for i in view.items]
    for n, note in enumerate(d.notes):
        out.append(
            f'<text x="{MARGIN}" y="{notes_top + 4 * n + 3}" font-size="2.5" '
            f'font-family="Inter, sans-serif">{escape(note)}</text>'
        )
    if d.bar_key:
        out.append(
            f'<text x="{MARGIN}" y="{key_top + 3}" font-size="3" font-weight="bold" '
            f'font-family="Inter, sans-serif">Bar key</text>'
        )
        for n, (short, full) in enumerate(d.bar_key, start=1):
            out.append(
                f'<text x="{MARGIN}" y="{key_top + 4 * n + 3}" font-size="2.5" '
                f'font-family="Inter, sans-serif">{escape(short)}   =   {escape(full)}</text>'
            )
    for n, warning in enumerate(d.warnings):
        out.append(
            f'<text x="{MARGIN}" y="{key_top + 4 * (lines + n) + 3}" font-size="2.5" fill="red" '
            f'font-family="Inter, sans-serif">Warning: {escape(warning)}</text>'
        )
    out.append("</svg>")
    return "\n".join(out)


def main() -> None:
    out_dir = Path(sys.argv[1]).resolve()
    wanted = set(sys.argv[2:])
    project = gridded_building()
    code = get_code(project.settings.code, project.settings.code_settings())
    strips = designed(long_wall(300.0))  # the strip tests' wall, loaded so the strip is wider
    strap, combined = designed(two_column("strap")), designed(two_column("combined"))
    out_dir.mkdir(parents=True, exist_ok=True)
    for d in (
        *beam_drawings(project, code),
        *slab_drawings(project, code),
        *column_drawings(project, code),
        *foundation_drawings(project, code),
        *(replace(d, id=f"strip-building:{d.id}") for d in foundation_drawings(strips, code)),
        *(replace(d, id=f"strap-building:{d.id}") for d in foundation_drawings(strap, code)),
        *(replace(d, id=f"combined-building:{d.id}") for d in foundation_drawings(combined, code)),
    ):
        if wanted and d.id not in wanted:
            continue
        path = out_dir / f"{d.id.replace(':', '_')}.svg"
        path.write_text(svg(d), encoding="utf-8")
        print(path)


if __name__ == "__main__":
    main()
