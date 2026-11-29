"""Schemas for the project loads endpoints (spec 14). Factors are dimensionless; the
working text is the code's own (`LoadFactor.describe`)."""

from pydantic import BaseModel

from engine.codes.base import LimitState, LoadFactor, LoadType
from engine.loads.combinations import CombinationRow
from engine.model.loads import LOAD_TYPE_NAMES, ProjectLoadType


class LoadTypeOut(BaseModel):
    id: ProjectLoadType
    name: str
    code_action: LoadType  # combined as this code action
    selected: bool
    required: bool  # dead: always selected (self-weight is automatic)


class FactorOut(BaseModel):
    load_type: ProjectLoadType
    name: str
    adverse: float
    beneficial: float
    text: str  # e.g. "γQ·ψ0 = 1.5 × 0.5 = 0.75"

    @classmethod
    def from_domain(cls, load_type: ProjectLoadType, factor: LoadFactor) -> "FactorOut":
        return cls(
            load_type=load_type,
            name=LOAD_TYPE_NAMES[load_type],
            adverse=factor.adverse,
            beneficial=factor.beneficial,
            text=factor.describe(),
        )


class CombinationOut(BaseModel):
    name: str
    limit_state: LimitState
    clause: str
    factors: list[FactorOut]

    @classmethod
    def from_domain(cls, row: CombinationRow) -> "CombinationOut":
        return cls(
            name=row.name,
            limit_state=row.limit_state,
            clause=row.clause,
            factors=[FactorOut.from_domain(t, f) for t, f in row.factors],
        )


class LoadCombinationsResponse(BaseModel):
    code_label: str
    load_types: list[LoadTypeOut]
    concrete_unit_weight_kN_per_m3: float
    concrete_unit_weight_is_default: bool  # True: the design code's default
    combinations: list[CombinationOut]
