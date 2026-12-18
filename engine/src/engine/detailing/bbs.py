"""Bar bending schedule of the building's beams, slabs and columns (spec 25 step 2a, 2c).

Rows in the BS 8666 format (Member · Bar mark · Type & size · No. of members · No. in each ·
Total no. · Length of each · Shape code · A · B · C · D · E/R) from the bar runs of every
storey (`beam_runs`, `slab_runs`, `column_runs`), each bar as scheduled (`shapes.scheduled`,
rounding rule printed with the schedule). Decisions (founder, spec 25 step 2):
- bar marks per member type (beams B01 …, slabs S01 …, columns C01 …): one mark per distinct
  bar (type, size, shape code, scheduled dimensions), assigned in order of storey, member id and
  bar position (starters, bottom, top / main, then links, distribution and torsion steel), so a
  schedule built twice gets the same marks; renumbering after revisions is deferred;
- members with identical bars (same marks and numbers) form one group, listed with their
  storeys ("B1, B13, B25 (L1–L3)");
- totals: mass by bar size, by storey and in all (0.00617 d² kg/m on the length of each), and
  an optional wastage percentage on the grand total.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from engine.codes.base import DesignCode
from engine.detailing.beam_runs import storey_bar_runs
from engine.detailing.column_runs import storey_column_runs
from engine.detailing.footing_runs import footing_runs
from engine.detailing.shapes import ROUNDING_RULE, BarShape, bar_mass_kg, scheduled
from engine.detailing.slab_runs import storey_slab_runs
from engine.model.project import Project

MemberType = Literal["beam", "slab", "column", "foundation"]
MARK_PREFIX = MappingProxyType({"beam": "B", "slab": "S", "column": "C", "foundation": "F"})
FOUNDATIONS = ""  # the storey key of foundation bars: listed first, as "Foundations"
FOUNDATIONS_NAME = "Foundations"
# bar position for mark order: bottom bars, top bars, then links / distribution / torsion
_POSITION = MappingProxyType(
    {
        **{
            "bottom": 0,
            "top": 1,
            "through": 1,
            "hanger": 1,
            "link": 2,
            "distribution": 2,
            "side": 2,
        },
        **{"torsion": 3, "starter": 0, "dowel": 0, "main": 1},
    }
)
_Signature = tuple[MemberType, tuple[tuple[str, int], ...]]  # type, (mark, number)
_ID = re.compile(r"(\D*)(\d*)(.*)")


@dataclass(frozen=True)
class ScheduleRow:
    member: str  # "B1, B13, B25 (L1–L3)"
    member_type: MemberType
    mark: str
    letter: str
    bar_mm: float
    members: int
    in_each: int
    length_mm: float  # length of each (cutting length)
    shape: BarShape  # as scheduled

    @property
    def total(self) -> int:
        return self.members * self.in_each

    @property
    def type_and_size(self) -> str:
        return f"{self.letter}{self.bar_mm:g}"

    @property
    def mass_kg(self) -> float:
        return self.total * bar_mass_kg(self.bar_mm, self.length_mm)


@dataclass(frozen=True)
class Schedule:
    rows: tuple[ScheduleRow, ...]
    mass_by_size_kg: tuple[tuple[float, float], ...]  # (bar size, kg), smallest first
    mass_by_storey_kg: tuple[tuple[str, float], ...]  # (storey name, kg), lowest first
    total_kg: float
    wastage_percent: float
    rounding_rule: str = ROUNDING_RULE
    warnings: tuple[str, ...] = ()  # end anchorage (cl. 3.12.9.4) of the bar runs
    partial: str = ""  # "Partial schedule: L1, L2 – beams" when filtered, else ""
    member_ids: frozenset[str] = frozenset()  # every member scheduled

    @property
    def total_with_wastage_t(self) -> float:
        return self.total_kg * (1 + self.wastage_percent / 100) / 1000


@dataclass(frozen=True)
class _Bar:
    member_type: MemberType
    member_id: str
    storey_id: str
    role: str
    count: int
    letter: str
    shape: BarShape  # as scheduled


def building_schedule(
    project: Project,
    code: DesignCode,
    wastage_percent: float = 0.0,
    storey_ids: Sequence[str] | None = None,
    member_types: Sequence[MemberType] | None = None,
) -> Schedule:
    """The whole building's schedule, or only the bars on `storey_ids` (FOUNDATIONS for the
    foundations) of `member_types`. Marks always come from the whole building, so a partial
    schedule's marks match the full one; its totals count only the rows shown."""
    bars: list[_Bar] = []
    warnings: list[str] = []
    columns: dict[str, list[_Bar]] = {}
    for column in storey_column_runs(project, code):
        warnings += column.warnings
        for r in column.runs:
            bar = _Bar(
                "column", r.column_id, r.storey_id, r.role, r.count, r.letter, scheduled(r.shape)
            )
            columns.setdefault(r.storey_id, []).append(bar)
    for storey in project.storeys:
        found: list[_Bar] = []
        for line in storey_bar_runs(project, code, storey.id):
            warnings += line.warnings
            found += (
                _Bar("beam", r.beam_id, storey.id, r.role, r.count, r.letter, scheduled(r.shape))
                for r in line.runs
            )
        found += columns.get(storey.id, [])
        for slab in storey_slab_runs(project, code, storey.id):
            warnings += slab.warnings
            found += (
                _Bar("slab", r.slab_id, storey.id, r.role, r.count, r.letter, scheduled(r.shape))
                for r in slab.runs
            )
        order = {kind: k for k, kind in enumerate(("beam", "slab", "column"))}
        bars += sorted(
            found,
            key=lambda bar: (order[bar.member_type], natural(bar.member_id), _POSITION[bar.role]),
        )
    footings: list[_Bar] = []
    for footing in footing_runs(project, code):
        warnings += footing.warnings
        footings += (
            _Bar(
                "foundation", r.foundation_id, FOUNDATIONS, r.role, r.count, r.letter,
                scheduled(r.shape),
            )
            for r in footing.runs
        )  # fmt: skip
    bars = footings + bars
    marks = _marks(bars)
    names = {FOUNDATIONS: FOUNDATIONS_NAME, **{s.id: s.name for s in project.storeys}}
    storeys = [FOUNDATIONS, *(s.id for s in project.storeys)]
    partial = ""
    if storey_ids is not None or member_types is not None:
        at = [s for s in storeys if storey_ids is None or s in storey_ids]
        kinds = [k for k in MARK_PREFIX if member_types is None or k in member_types]
        bars = [b for b in bars if b.storey_id in at and b.member_type in kinds]
        where = "all storeys" if storey_ids is None else ", ".join(names[s] for s in at)
        what = "all members" if member_types is None else ", ".join(f"{k}s" for k in kinds)
        partial = f"Partial schedule: {where} – {what}"
    rows = _rows(bars, marks, names, storeys)
    by_size: dict[float, float] = {}
    for row in rows:
        by_size[row.bar_mm] = by_size.get(row.bar_mm, 0.0) + row.mass_kg
    by_storey = {s: 0.0 for s in storeys}
    for b in bars:
        by_storey[b.storey_id] += b.count * b.shape.mass_kg
    return Schedule(
        rows,
        tuple(sorted(by_size.items())),
        tuple((names[s], kg) for s, kg in by_storey.items() if kg),
        sum(by_size.values()),
        wastage_percent,
        warnings=tuple(warnings),
        partial=partial,
        member_ids=frozenset(b.member_id for b in bars),
    )


def natural(member_id: str) -> tuple[str, int, str]:
    """B2 before B10."""
    m = _ID.fullmatch(member_id)
    assert m is not None  # the pattern matches any text
    return m.group(1), int(m.group(2) or -1), m.group(3)


def _key(bar: _Bar) -> tuple[object, ...]:
    return (
        bar.member_type,
        bar.letter,
        bar.shape.bar_mm,
        bar.shape.code,
        tuple(bar.shape.dims.items()),
    )


def _marks(bars: Sequence[_Bar]) -> dict[tuple[object, ...], str]:
    marks: dict[tuple[object, ...], str] = {}
    used: dict[str, int] = {}
    for b in bars:
        key = _key(b)
        if key not in marks:
            used[b.member_type] = used.get(b.member_type, 0) + 1
            marks[key] = f"{MARK_PREFIX[b.member_type]}{used[b.member_type]:02d}"
    return marks


def _rows(
    bars: Sequence[_Bar],
    marks: dict[tuple[object, ...], str],
    names: dict[str, str],
    storeys: list[str],
) -> tuple[ScheduleRow, ...]:
    members: dict[tuple[MemberType, str, str], dict[str, int]] = {}
    shapes: dict[str, _Bar] = {}
    for b in bars:
        mark = marks[_key(b)]
        shapes.setdefault(mark, b)
        counts = members.setdefault((b.member_type, b.member_id, b.storey_id), {})
        counts[mark] = counts.get(mark, 0) + b.count
    groups: dict[_Signature, list[tuple[str, str]]] = {}
    for (kind, member, storey), counts in members.items():
        signature: _Signature = (kind, tuple(sorted(counts.items())))
        groups.setdefault(signature, []).append((member, storey))
    rows: list[ScheduleRow] = []
    for (kind, in_each_mark), group in groups.items():
        text = _member_text(group, names, storeys)
        for mark, in_each in sorted(in_each_mark, key=lambda c: natural(c[0])):
            b = shapes[mark]
            rows.append(
                ScheduleRow(
                    text,
                    kind,
                    mark,
                    b.letter,
                    b.shape.bar_mm,
                    len(group),
                    in_each,
                    b.shape.length_mm,
                    b.shape,
                )
            )
    return tuple(rows)


def _member_text(group: list[tuple[str, str]], names: dict[str, str], storeys: list[str]) -> str:
    """ "B1, B13, B25 (L1–L3)": the members, then their storeys (a range when consecutive)."""
    ids = ", ".join(dict.fromkeys(m for m, _ in group))
    at = sorted({s for _, s in group}, key=storeys.index)
    positions = [storeys.index(s) for s in at]
    if len(at) > 1 and positions == list(range(positions[0], positions[-1] + 1)):
        where = f"{names[at[0]]}–{names[at[-1]]}"
    else:
        where = ", ".join(names[s] for s in at)
    return f"{ids} ({where})"
