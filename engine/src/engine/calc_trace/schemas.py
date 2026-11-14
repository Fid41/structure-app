"""Pydantic mirrors of the calc trace records, used by the API."""

from typing import Self

from pydantic import BaseModel, ConfigDict

from engine.calc_trace.display import (
    UTILISATION_DECIMALS,
    check_texts,
    format_fixed,
    relation_text,
    unit_text,
    utilisation,
    value_text,
)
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
    """API form of `Check`. `limit_text` is the limit as printed, in the step's unit;
    `relation_text` the check as printed ("21.57 > 21.52" when it fails); `utilisation`
    demand/capacity, None where it means nothing (`calc_trace.display.utilisation`);
    `strength` whether it counts towards utilisation (see `Check`)."""

    model_config = _CONFIG
    limit: float
    comparator: Comparator
    status: CheckStatus
    limit_text: str
    relation_text: str
    utilisation: float | None
    strength: bool

    @classmethod
    def from_domain(cls, step: CalcStep, check: Check, value_str: str, limit_str: str) -> Self:
        ratio = (
            None
            if isinstance(step.value, str)
            else utilisation(step.value, check.comparator, check.status, check.limit)
        )
        return cls(
            limit=check.limit,
            comparator=check.comparator,
            status=check.status,
            limit_text=limit_str,
            relation_text=relation_text(
                value_str, check.comparator, check.status, limit_str, step.unit
            ),
            utilisation=ratio,
            strength=check.strength,
        )

    def to_domain(self) -> Check:
        return Check(
            limit=self.limit, comparator=self.comparator, status=self.status, strength=self.strength
        )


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
            check=None
            if step.check is None
            else CheckModel.from_domain(step, step.check, shown, limit_text),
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
    """API form of `DesignResult`. `max_utilisation` is the largest utilisation of the strength
    checks, with its text (2 dp, "" when no strength check has one) and the step it comes from
    (the governing strength check; first one on a tie)."""

    model_config = _CONFIG
    status: ResultStatus
    steps: list[CalcStepModel]
    suggestions: list[SuggestionModel]
    reinforcement: dict[str, float | str]
    max_utilisation: float | None
    max_utilisation_text: str
    governing_step_id: str | None

    @classmethod
    def from_domain(cls, result: DesignResult) -> Self:
        steps = [CalcStepModel.from_domain(s) for s in result.steps]
        rated = [
            (s.check.utilisation, s.id)
            for s in steps
            if s.check is not None and s.check.strength and s.check.utilisation is not None
        ]
        best = max(rated, key=lambda r: r[0]) if rated else None
        return cls(
            status=result.status,
            steps=steps,
            suggestions=[SuggestionModel.from_domain(s) for s in result.suggestions],
            reinforcement=dict(result.reinforcement),
            max_utilisation=None if best is None else best[0],
            max_utilisation_text=""
            if best is None
            else format_fixed(best[0], UTILISATION_DECIMALS),
            governing_step_id=None if best is None else best[1],
        )

    def to_domain(self) -> DesignResult:
        """Back to the domain record. Raises CalcTraceError if status contradicts the steps."""
        return DesignResult(
            status=self.status,
            steps=tuple(s.to_domain() for s in self.steps),
            suggestions=tuple(s.to_domain() for s in self.suggestions),
            reinforcement=dict(self.reinforcement),
        )
