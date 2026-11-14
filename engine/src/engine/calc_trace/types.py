"""Calc trace records: the single source for the calc panel, PDF calc sheet and failure messages.

See spec 02 §2 and architecture-context.md §6.
"""

from dataclasses import dataclass, field
from typing import Literal

from engine.calc_trace.errors import CalcTraceError

Comparator = Literal["<=", ">=", "<", ">", "=="]
CheckStatus = Literal["pass", "fail", "info"]
ResultStatus = Literal["pass", "fail"]


@dataclass(frozen=True)
class Check:
    """A step's value compared against a limit. `strength` marks a strength check (e.g.
    As/As,prov, (Asv/sv)req/(Asv/sv)prov, v/vmax): only these count towards a section's
    utilisation and the maximum utilisation. Detailing checks (minimum steel, spacing, cover)
    and serviceability checks still pass or fail, but are not utilisations."""

    limit: float
    comparator: Comparator
    status: CheckStatus
    strength: bool = False


@dataclass(frozen=True)
class CalcStep:
    """One line of a hand calculation: clause, formula, substituted values and result.

    `decimals` overrides the unit's default display decimals (`calc_trace.display`)."""

    id: str
    group: str
    title: str
    clause: str
    formula: str
    substituted: str
    value: float | str
    unit: str
    check: Check | None
    decimals: int | None = None


@dataclass(frozen=True)
class Suggestion:
    """A proposed change for the engineer to make. Never applied automatically.

    `check_ids` are the ids of the failing steps the change was verified to fix."""

    message: str
    field: str
    proposed_value: float | str
    check_ids: tuple[str, ...] = ()


def status_from_steps(steps: tuple[CalcStep, ...]) -> ResultStatus:
    """ "fail" if any step's check fails, else "pass"."""
    failed = any(step.check is not None and step.check.status == "fail" for step in steps)
    return "fail" if failed else "pass"


@dataclass(frozen=True)
class DesignResult:
    """The outcome of designing one element. `status` always agrees with the step checks."""

    status: ResultStatus
    steps: tuple[CalcStep, ...]
    suggestions: tuple[Suggestion, ...] = ()
    reinforcement: dict[str, float | str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        expected = status_from_steps(self.steps)
        if self.status != expected:
            raise CalcTraceError(
                f"DesignResult status {self.status!r} contradicts its steps (expected {expected!r})"
            )

    @classmethod
    def from_steps(
        cls,
        steps: tuple[CalcStep, ...],
        suggestions: tuple[Suggestion, ...] = (),
        reinforcement: dict[str, float | str] | None = None,
    ) -> "DesignResult":
        """Build a result whose status is worked out from the step checks."""
        return cls(
            status=status_from_steps(steps),
            steps=steps,
            suggestions=suggestions,
            reinforcement=dict(reinforcement or {}),
        )
