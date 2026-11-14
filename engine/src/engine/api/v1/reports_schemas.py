"""Request model for POST /api/v1/reports/calc-sheet (spec 06 step 3)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .quick_beam_schemas import QuickBeamRequest

_CONFIG = ConfigDict(extra="forbid", frozen=True)
_TEXT = Field(default="", max_length=200)


class SheetHeaderIn(BaseModel):
    """Header fields printed on every page; blank "Made by" / "Checked by" print as lines
    to sign on. The element ID and design code come from the beam."""

    model_config = _CONFIG
    job_number: str = _TEXT
    project: str = _TEXT
    made_by: str = _TEXT
    checked_by: str = _TEXT
    date: str = _TEXT
    revision: str = _TEXT
    company: str = _TEXT


class CalcSheetRequest(BaseModel):
    """The quick beam inputs (the design is re-run, never taken from the caller), the sheet
    header and the detail level."""

    model_config = _CONFIG
    beam: QuickBeamRequest
    header: SheetHeaderIn = SheetHeaderIn()
    detail: Literal["standard", "full"] = "standard"
