"""API models for POST /api/v1/quick/beam. Display units: kN, kN·m, m, mm, MPa."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from engine.analysis.beam_model import SupportType
from engine.calc_trace.schemas import DesignResultModel
from engine.codes.bs8110.beam_detailing import Exposure
from engine.codes.bs8110.edition import DEFAULT_EDITION, BS8110Edition
from engine.detailing.bars import DEFAULT_MIN_MAIN_BAR_MM

_CONFIG = ConfigDict(extra="forbid", frozen=True)

# A designed sagging or hogging section, e.g. "span1", "supportB" (see `sections`).
_LOCATION_PATTERN = r"^(span[1-9][0-9]*|support[A-Z]+[0-9]*)$"
SectionLocation = Annotated[str, StringConstraints(pattern=_LOCATION_PATTERN)]
# One layer, one size, e.g. "3Y25" ("R" for fy < 460).
BarLabel = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]*[RY][1-9][0-9]*$")]


class FlangeIn(BaseModel):
    model_config = _CONFIG
    bf_mm: float = Field(gt=0)
    hf_mm: float = Field(gt=0)
    kind: Literal["T", "L"] = "T"


class PointLoadIn(BaseModel):
    """Characteristic point load at `position_m` from the left support of span `span_index`."""

    model_config = _CONFIG
    span_index: int = Field(ge=0)
    position_m: float = Field(ge=0)
    dead_kN: float = 0.0
    imposed_kN: float = 0.0


class QuickBeamRequest(BaseModel):
    """One continuous beam with a uniform section. UDLs are characteristic, one per span."""

    model_config = _CONFIG
    element_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_-]+$")
    code: Literal["BS8110"] = "BS8110"
    edition: BS8110Edition = DEFAULT_EDITION
    spans_m: list[float] = Field(min_length=1)
    supports: list[SupportType]
    b_mm: float = Field(gt=0)
    h_mm: float = Field(gt=0)
    flange: FlangeIn | None = None
    fcu_MPa: float = Field(gt=0)
    fy_MPa: float = Field(gt=0)
    fyv_MPa: float = Field(gt=0)
    cover_mm: float = Field(gt=0)
    link_diameter_mm: float = Field(gt=0)
    link_legs: int = Field(ge=2)
    aggregate_mm: float = Field(gt=0)
    exposure: Exposure
    main_bar_diameter_mm: float = Field(gt=0)
    # Bar selection never picks a smaller main bar (founder setting, default Y12).
    min_main_bar_mm: float = Field(default=DEFAULT_MIN_MAIN_BAR_MM, gt=0)
    dead_udl_kN_per_m: list[float]
    imposed_udl_kN_per_m: list[float]
    point_loads: list[PointLoadIn] = []
    include_self_weight: bool = True
    # None: the code's default (BS 8110 24, EC2 25 kN/m³; VERIFY).
    concrete_unit_weight_kN_per_m3: float | None = Field(default=None, gt=0)
    # Engineer's tension bars per section; a section not listed chooses bars automatically.
    tension_bars: dict[SectionLocation, BarLabel] = {}


class CriticalPointOut(BaseModel):
    model_config = _CONFIG
    x_m: float
    moment_max_kNm: float
    moment_min_kNm: float
    moment_max_case: str
    moment_min_case: str


PeakKind = Literal["moment", "shear"]
ResultUnit = Literal["kN·m", "kN"]


class MomentPointOut(BaseModel):
    """One BMD plot point; x from the beam's left end."""

    model_config = _CONFIG
    x_m: float
    moment_max_kNm: float
    moment_min_kNm: float


class ShearPointOut(BaseModel):
    """One SFD plot point (a station); x from the beam's left end."""

    model_config = _CONFIG
    x_m: float
    shear_max_kN: float
    shear_min_kN: float


class PeakOut(BaseModel):
    """A labelled BMD/SFD peak; x from the beam's left end, `label` e.g.
    "168.5 kN·m @ 2.57 m" (shared display formatter). The same peaks as the analysis steps."""

    model_config = _CONFIG
    kind: PeakKind
    location: str
    x_m: float
    value: float
    unit: ResultUnit
    label: str


class SpanEnvelopeOut(BaseModel):
    """Envelope at each station of one span; `x_m` from the span's left support. The plot
    series (`moment_plot` adds the critical points) measure x from the beam's left end."""

    model_config = _CONFIG
    span_index: int
    length_m: float
    x_start_m: float
    x_m: list[float]
    moment_max_kNm: list[float]
    moment_min_kNm: list[float]
    shear_max_kN: list[float]
    shear_min_kN: list[float]
    critical_points: list[CriticalPointOut]
    moment_plot: list[MomentPointOut]
    shear_plot: list[ShearPointOut]


class ReactionOut(BaseModel):
    model_config = _CONFIG
    support: str
    force_max_kN: float
    force_min_kN: float
    force_max_case: str
    force_min_case: str


class AnalysisSummary(BaseModel):
    """Signs: sagging moment +, V = dM/dx, reaction up +."""

    model_config = _CONFIG
    arrangements: list[str]
    spans: list[SpanEnvelopeOut]
    reactions: list[ReactionOut]
    peaks: list[PeakOut]


class SectionOut(BaseModel):
    """A designed section: `design_value` is |M| in kN·m (sagging, hogging) or |V| in kN
    (shear)."""

    model_config = _CONFIG
    location: str
    kind: Literal["sagging", "hogging", "shear"]
    design_value: float
    unit: ResultUnit
    d_mm: float
    reinforcement: str
    status: Literal["pass", "fail"]


class QuickBeamResponse(BaseModel):
    model_config = _CONFIG
    element_id: str
    code: str
    edition: str
    analysis: AnalysisSummary
    sections: list[SectionOut]
    design: DesignResultModel
