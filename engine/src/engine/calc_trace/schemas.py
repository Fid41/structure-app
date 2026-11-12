"""Pydantic mirrors of the calc trace records, used by the API."""

from typing import Self

from pydantic import BaseModel, ConfigDict

from engine.calc_trace.types import (
    CalcStep,
    Check,
    CheckStatus,
    Comparator,
    DesignResult,
    ResultStatus,
    Suggestion,
)

_CONFIG = ConfigDict(extra="forbid", frozen=True)


class CheckModel(BaseModel):
    """API form of `Check`."""

    model_config = _CONFIG
    limit: float
    comparator: Comparator
    status: CheckStatus

    @classmethod
    def from_domain(cls, check: Check) -> Self:
        return cls(limit=check.limit, comparator=check.comparator, status=check.status)

    def to_domain(self) -> Check:
        return Check(limit=self.limit, comparator=self.comparator, status=self.status)


class CalcStepModel(BaseModel):
    """API form of `CalcStep`."""

    model_config = _CONFIG
    id: str
    group: str
    title: str
    clause: str
    formula: str
    substituted: str
    value: float | str
    unit: str
    check: CheckModel | None

    @classmethod
    def from_domain(cls, step: CalcStep) -> Self:
        return cls(
            id=step.id,
            group=step.group,
            title=step.title,
            clause=step.clause,
            formula=step.formula,
            substituted=step.substituted,
            value=step.value,
            unit=step.unit,
            check=None if step.check is None else CheckModel.from_domain(step.check),
        )

    def to_domain(self) -> CalcStep:
        return CalcStep(
            id=self.id,
            group=self.group,
            title=self.title,
            clause=self.clause,
            formula=self.formula,
            substituted=self.substituted,
            value=self.value,
            unit=self.unit,
            check=None if self.check is None else self.check.to_domain(),
        )


class SuggestionModel(BaseModel):
    """API form of `Suggestion`."""

    model_config = _CONFIG
    message: str
    field: str
    proposed_value: float | str
    check_ids: list[str] = []

    @classmethod
    def from_domain(cls, suggestion: Suggestion) -> Self:
        return cls(
            message=suggestion.message,
            field=suggestion.field,
            proposed_value=suggestion.proposed_value,
            check_ids=list(suggestion.check_ids),
        )

    def to_domain(self) -> Suggestion:
        return Suggestion(
            message=self.message,
            field=self.field,
            proposed_value=self.proposed_value,
            check_ids=tuple(self.check_ids),
        )


class DesignResultModel(BaseModel):
    """API form of `DesignResult`."""

    model_config = _CONFIG
    status: ResultStatus
    steps: list[CalcStepModel]
    suggestions: list[SuggestionModel]
    reinforcement: dict[str, float | str]

    @classmethod
    def from_domain(cls, result: DesignResult) -> Self:
        return cls(
            status=result.status,
            steps=[CalcStepModel.from_domain(s) for s in result.steps],
            suggestions=[SuggestionModel.from_domain(s) for s in result.suggestions],
            reinforcement=dict(result.reinforcement),
        )

    def to_domain(self) -> DesignResult:
        """Back to the domain record. Raises CalcTraceError if status contradicts the steps."""
        return DesignResult(
            status=self.status,
            steps=tuple(s.to_domain() for s in self.steps),
            suggestions=tuple(s.to_domain() for s in self.suggestions),
            reinforcement=dict(self.reinforcement),
        )
