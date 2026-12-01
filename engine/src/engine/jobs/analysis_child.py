"""The analysis job's child process (spec 17 step 2b-2): it only analyses.

Receives the project as JSON, runs the takedown (progress per storey), builds the stored
results and encodes the calc traces, and sends back one message. Imports no session, file
store or API module, so a spawned child starts quickly and touches no shared state.

Messages (tuples): ("progress", done, total, text), ("done", results_json, traces),
("failed", message).
"""

from multiprocessing.connection import Connection

from engine.analysis.dependencies import input_hashes
from engine.analysis.errors import AnalysisInputError
from engine.analysis.run_results import output_of
from engine.analysis.takedown import takedown
from engine.codes import get_code
from engine.io.traces import encode_trace
from engine.model.project import Project


def child_main(project_json: str, out: Connection) -> None:
    try:
        project = Project.model_validate_json(project_json)
        code = get_code(project.settings.code, project.settings.code_settings())
        total = len(project.storeys) + 1

        def progress(done: int, _storeys: int, name: str) -> None:
            out.send(("progress", done, total, f"Analysing {name} ({done + 1}/{total - 1})"))

        result = takedown(project, code, progress)
        out.send(("progress", total - 1, total, "Storing results"))
        output = output_of(project, result, input_hashes(project))
        traces = {k: encode_trace(output.hashes[k], v) for k, v in output.steps.items()}
        out.send(("done", [r.model_dump_json() for r in output.results], traces))
    except AnalysisInputError as error:
        out.send(("failed", str(error)))
    except MemoryError:
        out.send(("failed", "the analysis ran out of memory"))
    except Exception as error:  # reported, never a hang
        out.send(("failed", f"the analysis stopped ({type(error).__name__}: {error})"))
    finally:
        out.close()
