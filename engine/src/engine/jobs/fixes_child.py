"""The column-fixes child process (spec 20 step 2c): builds the takedown of one model revision
once, then works out the re-checked fixes of the columns asked for, until it is stopped.

A 15-storey takedown takes ~9 s, which in the engine process would starve autosave and
requests of the GIL (founder, after the DXF parse), so large models get it here. Imports no
session, file store or API module.

Orders in (tuples): ("fixes", column_id), ("stop",).
Messages out: ("ready",), ("fixes", column_id, fixes), ("failed", column_id | None, message);
`fixes` is a list of plain dicts (message, field, proposed_value, check_ids, action).
"""

from multiprocessing.connection import Connection

from pydantic import JsonValue

from engine.analysis.takedown import takedown
from engine.codes import get_code
from engine.design.column_designer import column_fixes
from engine.design.column_suggestions import Fix
from engine.model.project import Project


def fixes_json(fixes: tuple[Fix, ...]) -> list[JsonValue]:
    return [
        {
            "message": s.message,
            "field": s.field,
            "proposed_value": s.proposed_value,
            "check_ids": list(s.check_ids),
            "action": action,
        }
        for s, action in fixes
    ]


def child_main(project_json: str, out: Connection, orders: Connection) -> None:
    try:
        project = Project.model_validate_json(project_json)
        code = get_code(project.settings.code, project.settings.code_settings())
        result = takedown(project, code)
    except Exception as error:  # reported, never a hang
        out.send(("failed", None, f"the takedown stopped ({type(error).__name__}: {error})"))
        out.close()
        return
    out.send(("ready",))
    try:
        while True:
            order = orders.recv()
            if order[0] != "fixes":
                break
            column_id = order[1]
            try:
                found = column_fixes(project, code, result, column_id)
                out.send(("fixes", column_id, fixes_json(found)))
            except Exception as error:
                out.send(("failed", column_id, f"{type(error).__name__}: {error}"))
    except (EOFError, OSError):
        pass  # the engine went away
    finally:
        out.close()
