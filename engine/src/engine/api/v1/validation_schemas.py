"""Model validation API schemas (spec 12 step 1)."""

from typing import Literal

from pydantic import BaseModel, JsonValue

from engine.validation.issues import Issue, ValidationReport

from .plan_schemas import ExtentOut


class IssueActionOut(BaseModel):
    label: str  # "Use a combined footing for F5 + F6"
    command: dict[str, JsonValue]  # the body for POST /commands
    disabled_reason: str | None  # why it cannot be applied now; None when it can


class IssueOut(BaseModel):
    rule_id: str
    severity: Literal["error", "warning"]  # an error blocks analysis; a warning does not
    select_keys: list[str]  # "element:B4", "soil:SP1": the UI selection keys
    storey_id: str | None  # the storey to show (None: the whole building)
    message: str
    fix: str
    clause: str | None  # the code clause where one applies (modelling rules: None)
    extent: ExtentOut | None  # world mm, to zoom to
    action: IssueActionOut | None  # a fix applied as one undoable command (spec 22 step 2d)

    @staticmethod
    def from_domain(issue: Issue) -> "IssueOut":
        e = issue.extent
        a = issue.action
        return IssueOut(
            action=None
            if a is None
            else IssueActionOut(
                label=a.label, command=a.command, disabled_reason=a.disabled_reason
            ),
            rule_id=issue.rule_id,
            severity=issue.severity,
            select_keys=list(issue.select_keys),
            storey_id=issue.storey_id,
            message=issue.message,
            fix=issue.fix,
            clause=issue.clause,
            extent=None
            if e is None
            else ExtentOut(
                min_x_mm=round(e.min_x_mm, 3),
                min_y_mm=round(e.min_y_mm, 3),
                max_x_mm=round(e.max_x_mm, 3),
                max_y_mm=round(e.max_y_mm, 3),
            ),
        )


class ValidationReportOut(BaseModel):
    issues: list[IssueOut]  # errors first, then warnings
    error_count: int
    warning_count: int
    can_analyse: bool  # no errors
    summary_text: str  # "2 errors, 1 warning"

    @staticmethod
    def from_domain(report: ValidationReport) -> "ValidationReportOut":
        return ValidationReportOut(
            issues=[IssueOut.from_domain(i) for i in report.issues],
            error_count=report.error_count,
            warning_count=report.warning_count,
            can_analyse=report.can_analyse,
            summary_text=report.summary_text,
        )
