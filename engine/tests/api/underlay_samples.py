"""A small, byte-for-byte deterministic DXF for underlay tests (spec 11 step 2).

Hand-written ASCII (no timestamps or GUIDs, unlike files ezdxf writes), so its SHA-256 and
the recorded UI fixture never change. Layers: A-WALL (12 000 × 9 000 mm outline), A-DOOR
(one line), Hidden (off in the file: negative colour, one line); text "LIVING" on A-WALL.
"""

from pathlib import Path

INSUNITS_MM = 4


def _pairs(*items: object) -> list[str]:
    return [str(item) for item in items]


def _layer(name: str, colour: int) -> list[str]:
    return _pairs(0, "LAYER", 2, name, 70, 0, 62, colour, 6, "CONTINUOUS")


def _line(layer: str, x0: float, y0: float, x1: float, y1: float) -> list[str]:
    return _pairs(0, "LINE", 8, layer, 10, x0, 20, y0, 30, 0, 11, x1, 21, y1, 31, 0)


def plan_dxf_text(insunits: int | None = INSUNITS_MM) -> str:
    header = _pairs(0, "SECTION", 2, "HEADER")
    if insunits is not None:
        header += _pairs(9, "$INSUNITS", 70, insunits)
    header += _pairs(0, "ENDSEC")
    tables = _pairs(0, "SECTION", 2, "TABLES", 0, "TABLE", 2, "LAYER", 70, 4)
    tables += _layer("0", 7) + _layer("A-WALL", 7) + _layer("A-DOOR", 3) + _layer("Hidden", -1)
    tables += _pairs(0, "ENDTAB", 0, "ENDSEC")
    outline = _pairs(0, "POLYLINE", 8, "A-WALL", 66, 1, 70, 1)
    for x, y in ((0, 0), (12000, 0), (12000, 9000), (0, 9000)):
        outline += _pairs(0, "VERTEX", 8, "A-WALL", 10, x, 20, y, 30, 0)
    outline += _pairs(0, "SEQEND", 8, "A-WALL")
    entities = _pairs(0, "SECTION", 2, "ENTITIES") + outline
    entities += _line("A-DOOR", 1000, 0, 1000, 900)
    entities += _line("Hidden", 0, 4500, 12000, 4500)
    entities += _pairs(0, "TEXT", 8, "A-WALL", 10, 2000, 20, 3000, 30, 0, 40, 250, 1, "LIVING")
    entities += _pairs(0, "ENDSEC", 0, "EOF")
    return "\n".join(header + tables + entities) + "\n"


def write_plan_dxf(path: Path, insunits: int | None = INSUNITS_MM) -> Path:
    path.write_text(plan_dxf_text(insunits), encoding="ascii", newline="\n")
    return path
