"""Development-only routes. Mounted only when the engine runs with --dev."""

from fastapi import APIRouter

from engine.calc_trace import DesignResult, Suggestion, trace
from engine.calc_trace.schemas import DesignResultModel

router = APIRouter(prefix="/dev")


def sample_trace() -> DesignResult:
    """Fixed sample data for UI development. Not a design and not checked engineering.

    The first step copies the illustrative example in architecture-context.md §6.
    The second is a made-up failing check so the UI can show a failure.
    """
    k_step = trace.step(
        id="sample.B1.flexure.span1.K",
        group="flexure",
        title="Section capacity factor K",
        clause="BS 8110-1:1997 cl. 3.4.4.4",
        formula="K = M / (b d² fcu)",
        template="K = {M} / ({b} × {d}² × {fcu})",
        values={"M": 185.0e6, "b": 300, "d": 540, "fcu": 30},
        value=0.0705,
        unit="-",
        limit=0.156,
        comparator="<=",
    )
    failing_step = trace.step(
        id="sample.B1.sample.ratio",
        group="sample",
        title="Sample failing check (sample data)",
        clause="n/a (sample data)",
        formula="x = a / b",
        template="x = {a} / {b}",
        values={"a": 6, "b": 2},
        value=3.0,
        unit="-",
        limit=2.0,
        comparator="<=",
    )
    suggestion = Suggestion(message="Sample suggestion: reduce a to 4", field="a", proposed_value=4)
    return DesignResult.from_steps(steps=(k_step, failing_step), suggestions=(suggestion,))


@router.get("/sample-trace", response_model=DesignResultModel)
def get_sample_trace() -> DesignResultModel:
    """A fixed sample DesignResult: one passing step, one failing step and one suggestion."""
    return DesignResultModel.from_domain(sample_trace())
