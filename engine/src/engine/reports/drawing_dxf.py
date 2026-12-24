"""Member drawings to DXF (spec 26 step 3, unit 6.6): one drawing per file, model space at 1:1
in mm (ezdxf, R2010 ASCII).

Every view is drawn full size: its paper coordinates times its scale, so a 1:50 elevation and a
1:20 section are both real size, set side by side. Texts are their paper height times the
view's scale (they plot at the PDF's size at that scale). Dimensions are native linear
dimensions, one dimension style per scale with architectural ticks, figured with the engine's
text. Six layers; black, line weights as the PDF. Text style Arial only (founder; the engine
measures with Inter: VERIFY labels stay clear in CAD). Identical inputs give identical bytes.
Paper-space layouts (sheet, title block, viewports) are a later step. Every document is
stamped with fixed metadata of its own (no process-wide option), so exports and DXF underlay
reading can run at the same time.
"""

import io
import re
import zipfile
from collections.abc import Callable, Sequence
from datetime import datetime

from ezdxf.document import CREATED_BY_EZDXF, WRITTEN_BY_EZDXF
from ezdxf.document import Drawing as DxfDocument
from ezdxf.enums import TextEntityAlignment
from ezdxf.filemanagement import new as new_dxf
from ezdxf.layouts.layout import Modelspace
from ezdxf.sections.classes import REQ_R2004, REQUIRED_CLASSES
from ezdxf.tools.codepage import tocodepage
from ezdxf.tools.juliandate import juliandate

from engine.drawings.scene import (
    Circle,
    Dimension,
    Drawing,
    Item,
    Leader,
    Point,
    Polyline,
    Text,
    TICK_mm,
    View,
)
from engine.reports.drawing_pdf import DASH_mm, GRID_DASH_mm, THIN_mm, WEIGHT_mm

Place = Callable[[Point], tuple[float, float]]

LAYERS = {  # scene layer → DXF layer
    "concrete": "S-OUTLINE",
    "outline": "S-OUTLINE",
    "bar": "S-BARS",
    "link": "S-BARS",
    "dimension": "S-DIMENSIONS",
    "text": "S-TEXT",
    "leader": "S-LEADERS",
    "grid": "S-GRID",
}
STYLE = "S-ARIAL"
TEXT_GAP_mm = 0.6  # paper: figure above the dimension line (as the scene's)
VIEW_GAP_mm = 20.0  # paper: between views, at the larger of the two scales
TITLE_HEIGHT_mm = 3.5
NOTES_HEIGHT_mm = 2.5
ALIGN = {
    "start": TextEntityAlignment.LEFT,
    "middle": TextEntityAlignment.CENTER,
    "end": TextEntityAlignment.RIGHT,
}


def build_drawing_dxf(drawing: Drawing, engineer_notes: Sequence[str] = ()) -> bytes:
    """The drawing as shown (its scales and edits), every view in model space at 1:1."""
    doc = _new_document()
    msp = doc.modelspace()
    x, largest = 0.0, max((v.scale for v in drawing.views), default=1)
    previous = 0
    for view in drawing.views:
        x0, y0, x1, _ = view.bounds()
        s = view.scale
        if previous:
            x += VIEW_GAP_mm * max(s, previous)
        origin = (x - x0 * s, -y0 * s)  # the view's bottom left at (x, 0)
        _view(doc, msp, view, origin)
        title = f"{view.title} 1:{s}"
        msp.add_text(
            title,
            height=TITLE_HEIGHT_mm * s,
            dxfattribs={"layer": "S-TEXT", "style": STYLE},
        ).set_placement((x, -2 * TITLE_HEIGHT_mm * s), align=TextEntityAlignment.LEFT)
        x += (x1 - x0) * s
        previous = s
    lines = ["NOTES", *(f"{i}. {n}" for i, n in enumerate([*drawing.notes, *engineer_notes], 1))]
    if drawing.bar_key:
        lines += ["", "BAR KEY", *(f"{mark} = {full}" for mark, full in drawing.bar_key)]
    notes = msp.add_mtext(
        "\\P".join(_mtext(line) for line in lines),
        dxfattribs={"layer": "S-TEXT", "style": STYLE, "char_height": NOTES_HEIGHT_mm * largest},
    )
    notes.set_location((x + VIEW_GAP_mm * largest, 0.0))
    notes.dxf.attachment_point = 7  # bottom left
    out = io.StringIO()
    doc.write(out)
    return out.getvalue().encode("utf-8")


def build_drawings_zip(files: Sequence[tuple[str, bytes]]) -> bytes:
    """One DXF per drawing in a .zip, in order; names made unique; fixed dates."""
    out = io.BytesIO()
    taken: set[str] = set()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for title, data in files:
            name, n = file_stem(title), 1
            while f"{name}.dxf".lower() in taken:
                n += 1
                name = f"{file_stem(title)} ({n})"
            taken.add(f"{name}.dxf".lower())
            info = zipfile.ZipInfo(f"{name}.dxf", date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    return out.getvalue()


def file_stem(title: str) -> str:
    """A drawing title as a file name: no characters Windows rejects."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", title).strip(" .") or "drawing"


def _mtext(line: str) -> str:
    return line.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


FIXED_MARKER = "ezdxf (fixed for identical files)"
FIXED_GUID = "{00000000-0000-0000-0000-000000000000}"
FIXED_DATE = juliandate(datetime(2026, 1, 1))


# Depends on ezdxf internals, pinned exactly in pyproject.toml (ezdxf==1.4.5): the private
# method Drawing._update_metadata (called by Drawing.write after the classes are added), the
# OrderedDict ClassesSection.classes keyed (name, cpp class), REQUIRED_CLASSES / REQ_R2004,
# and CREATED_BY_EZDXF / WRITTEN_BY_EZDXF. Guarded by tests/reports/test_drawing_dxf.py:
# test_identical_inputs_give_identical_bytes, test_identical_bytes_whatever_the_hash_seed,
# test_ezdxf_process_wide_option_is_never_set, test_export_and_underlay_reading_run_together
# and test_every_drawing_is_audit_clean_and_recovers. Re-run them on any ezdxf upgrade.
def _fixed_metadata(doc: DxfDocument) -> None:
    """Stamp this document only with fixed dates, GUIDs and markers (identical bytes for
    identical drawings, thread-safe: ezdxf's process-wide test option is never touched).
    Replaces the document's own metadata update before writing, as ezdxf's fixed-metadata
    branch does, keeping the handle seed and code page it sets, and orders the CLASSES
    section (ezdxf builds part of it from a set: its order would follow the hash seed)."""

    def update() -> None:
        # ezdxf adds a class per DXF type in use from a set: put them in a fixed order (its
        # required classes first, as it lists them, then by name), whatever the hash seed.
        rank = {name: i for i, name in enumerate(REQUIRED_CLASSES.get(doc.dxfversion, REQ_R2004))}
        classes = doc.classes.classes
        ordered = sorted(classes.items(), key=lambda kv: (rank.get(kv[0][0], len(rank)), kv[0]))
        classes.clear()
        classes.update(ordered)
        doc.ezdxf_metadata()[WRITTEN_BY_EZDXF] = FIXED_MARKER
        header = doc.header
        for key in ("$TDCREATE", "$TDUCREATE", "$TDUPDATE", "$TDUUPDATE"):
            header[key] = FIXED_DATE
        header["$VERSIONGUID"] = FIXED_GUID
        header["$FINGERPRINTGUID"] = FIXED_GUID
        header["$HANDSEED"] = str(doc.entitydb.handles)  # next handle
        header["$DWGCODEPAGE"] = tocodepage(doc.encoding)

    doc.ezdxf_metadata()[CREATED_BY_EZDXF] = FIXED_MARKER
    doc._update_metadata = update  # type: ignore[method-assign]


def _new_document() -> DxfDocument:
    doc = new_dxf("R2010", setup=False, units=4)  # 4 = mm
    _fixed_metadata(doc)
    header = doc.header
    header["$MEASUREMENT"] = 1  # metric
    header["$INSUNITS"] = 4
    doc.styles.add(STYLE, font="arial.ttf")
    doc.linetypes.add("S-DASHED", pattern=[sum(DASH_mm), DASH_mm[0], -DASH_mm[1]])
    a, b, c, d = GRID_DASH_mm
    doc.linetypes.add("S-CENTER", pattern=[a + b + c + d, a, -b, c, -d])
    weights = {
        "S-OUTLINE": WEIGHT_mm["concrete"],
        "S-BARS": WEIGHT_mm["bar"],
        "S-DIMENSIONS": THIN_mm,
        "S-TEXT": THIN_mm,
        "S-LEADERS": THIN_mm,
        "S-GRID": THIN_mm,
    }
    for name, weight in weights.items():
        doc.layers.add(name, color=7, lineweight=round(weight * 100))
    doc.layers.get("S-GRID").dxf.linetype = "S-CENTER"
    return doc


def _dimstyle(doc: DxfDocument, scale: int) -> str:
    name = f"S-1-{scale}"
    if name not in doc.dimstyles:
        style = doc.dimstyles.new(name)
        style.dxf.dimscale = scale
        style.dxf.dimtsz = TICK_mm  # architectural ticks (oblique strokes)
        style.dxf.dimtxt = 2.0
        style.dxf.dimgap = TEXT_GAP_mm
        style.dxf.dimtad = 1  # figure above the line
        style.dxf.dimse1 = 1  # no extension lines, as the PDF
        style.dxf.dimse2 = 1
        style.dxf.dimtxsty = STYLE
        style.dxf.dimclrd = 7
        style.dxf.dimclre = 7
        style.dxf.dimclrt = 7
        style.dxf.dimlwd = round(THIN_mm * 100)
        style.dxf.dimdec = 0
    return name


def _view(doc: DxfDocument, msp: Modelspace, view: View, origin: tuple[float, float]) -> None:
    s = view.scale

    def at(p: tuple[float, float]) -> tuple[float, float]:
        return origin[0] + p[0] * s, origin[1] + p[1] * s

    for item in view.items:
        _item(doc, msp, item, at, s)


def _item(doc: DxfDocument, msp: Modelspace, item: Item, place: Place, s: int) -> None:
    layer = LAYERS[item.layer]
    if isinstance(item, Polyline):
        attribs: dict[str, object] = {"layer": layer, "lineweight": _weight(item.layer)}
        if item.dashed:
            attribs |= {"linetype": "S-DASHED", "ltscale": float(s)}
        elif item.layer == "grid":
            attribs |= {"ltscale": float(s)}
        points = [place(p) for p in item.points]
        msp.add_lwpolyline(points, close=item.closed, dxfattribs=attribs)
        if item.solid:
            msp.add_hatch(color=7, dxfattribs={"layer": layer}).paths.add_polyline_path(
                points, is_closed=True
            )
    elif isinstance(item, Circle):
        centre = place(item.centre)
        radius = item.radius_mm * s
        msp.add_circle(centre, radius, dxfattribs={"layer": layer, "lineweight": 18})
        if item.filled:
            hatch = msp.add_hatch(color=7, dxfattribs={"layer": layer})
            edges = hatch.paths.add_edge_path()
            edges.add_arc(centre, radius, 0.0, 360.0)
    elif isinstance(item, Leader):
        points = [place(p) for p in item.points]
        msp.add_lwpolyline(points, dxfattribs={"layer": layer, "lineweight": 18})
    elif isinstance(item, Dimension):
        dim = msp.add_aligned_dim(
            p1=place(item.start),
            p2=place(item.end),
            distance=item.offset_mm * s,
            text=item.text,
            dimstyle=_dimstyle(doc, s),
            dxfattribs={"layer": layer},
        )
        if item.along_mm:  # the engineer's moved figure keeps its place
            dim.set_location(place(item.text_centre()), leader=False)
        dim.render()
    elif isinstance(item, Text):
        text = msp.add_text(
            item.text,
            height=item.height_mm * s,
            rotation=item.angle_deg,
            dxfattribs={"layer": layer, "style": STYLE},
        )
        text.set_placement(place(item.at), align=ALIGN[item.anchor])


def _weight(layer: str) -> int:
    return round(WEIGHT_mm.get(layer, THIN_mm) * 100)
