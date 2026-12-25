"""What a stored element's calc sheet prints besides its steps (spec 24 step 24a): the same
parts make the single-element calc sheet and the element's section in the Structural Notes."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from engine.reports.beam_sheet import SectionRow
from engine.reports.diagrams import BeamDiagrams
from engine.reports.sheet_body import DEFAULT_ACTION_HEADING, DEFAULT_REQUIRED_HEADING


@dataclass(frozen=True)
class SheetParts:
    element_summary: Sequence[tuple[str, str]] = ()
    sections: Sequence[SectionRow] = ()
    diagrams: BeamDiagrams | None = None
    required_heading: str = DEFAULT_REQUIRED_HEADING
    action_heading: str = DEFAULT_ACTION_HEADING
    location_names: Mapping[str, str] = field(default_factory=dict)
