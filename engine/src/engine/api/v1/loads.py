"""GET /api/v1/project/loads/combinations (spec 14 step 1): the load types, the concrete
unit weight used for self-weight and the code's load combinations for the selected load
types, read-only. Reads the project only; nothing changes and nothing is recorded."""

from fastapi import APIRouter, Request

from engine.codes import get_code
from engine.loads.combinations import project_combinations
from engine.loads.self_weight import unit_weight_kN_per_m3
from engine.model.loads import CODE_ACTION, LOAD_TYPE_NAMES, PROJECT_LOAD_TYPES

from .loads_schemas import CombinationOut, LoadCombinationsResponse, LoadTypeOut
from .project import run_session_action, session_of

router = APIRouter(tags=["loads"])


@router.get("/project/loads/combinations")
def get_load_combinations(request: Request) -> LoadCombinationsResponse:
    session = session_of(request)

    def read() -> LoadCombinationsResponse:
        with session.lock:
            project = session.current().project
        settings = project.settings
        code = get_code(settings.code, settings.code_settings())
        selected = project.loads.selected_types
        return LoadCombinationsResponse(
            code_label=settings.code_label(),
            load_types=[
                LoadTypeOut(
                    id=t,
                    name=LOAD_TYPE_NAMES[t],
                    code_action=CODE_ACTION[t],
                    selected=t in selected,
                    required=t == "dead",
                )
                for t in PROJECT_LOAD_TYPES
            ],
            concrete_unit_weight_kN_per_m3=unit_weight_kN_per_m3(settings, code),
            concrete_unit_weight_is_default=settings.concrete_unit_weight_kN_per_m3 is None,
            combinations=[
                CombinationOut.from_domain(row) for row in project_combinations(code, selected)
            ],
        )

    return run_session_action(read)
