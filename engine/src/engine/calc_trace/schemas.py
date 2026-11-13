"""Pydantic mirrors of the calc trace records, used by the API."""

from typing import Self

from pydantic import BaseModel, ConfigDict

from engine.calc_trace.display import check_texts, unit_text, value_text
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
    """API form of `Check`. `limit_text` is the limit as printed, in the step's unit."""

    model_config = _CONFIG
    limit: float
    comparator: Comparator
    status: CheckStatus
    limit_text: str

    @classmethod
    def from_domain(cls, check: Check, limit_text: str) -> Self:
        return cls(
            limit=check.limit,
            comparator=check.comparator,
            status=check.status,
            limit_text=limit_text,
        )

    def to_domain(self) -> Check:
        return Check(limit=self.limit, comparator=self.comparator, status=self.status)


class CalcStepModel(BaseModel):
    """API form of `CalcStep`.

    `value_text` and `unit_text` are the result as printed (`calc_trace.display`): the panel and
    the PDF show them as they are and never round `value` themselves."""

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
    decimals: int | None
    value_text: str
    unit_text: str

    @classmethod
    def from_domain(cls, step: CalcStep) -> Self:
        shown, limit_text = _texts(step)
        return cls(
            id=step.id,
            group=step.group,
            title=step.title,
            clause=step.clause,
            formula=step.formula,
            substituted=step.substituted,
            value=step.value,
            unit=step.unit,
            check=None if step.check is None else CheckModel.from_domain(step.check, limit_text),
            decimals=step.decimals,
            value_text=shown,
            unit_text=unit_text(step.unit),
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
            decimals=self.decimals,
        )


def _texts(step: CalcStep) -> tuple[str, str]:
    """Value and limit text; a check prints both with enough decimals to tell them apart."""
    if step.check is None or isinstance(step.value, str):
        limit = "" if step.check is None else value_text(step.check.limit, step.unit, step.decimals)
        return value_text(step.value, step.unit, step.decimals), limit
    return check_texts(step.value, step.check.limit, step.unit, step.decimals)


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
