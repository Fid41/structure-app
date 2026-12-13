"""The analysis job's child process (spec 17 step 2b-2): it analyses and, for a design job,
designs the beams from the same takedown (spec 18), the slabs (spec 19) and the columns
(spec 20).

Receives the project as JSON, runs the takedown (progress per storey), builds the stored
results and encodes the calc traces, and sends back one message. Imports no session, file
store or API module, so a spawned child starts quickly and touches no shared state.

Messages (tuples): ("progress", done, total, text), ("done", results_json, traces),
("failed", message).
"""

from multiprocessing.connection import Connection

from engine.analysis.dependencies import input_hashes
from engine.analysis.errors import AnalysisInputError
from engine.analysis.run_results import output_of, with_designs
from engine.analysis.takedown import takedown
from engine.codes import get_code
from engine.design.beam_designer import design_beams
from engine.design.column_designer import design_columns
from engine.design.errors import DesignInputError
from engine.design.foundation_designer import design_foundations
from engine.design.slab_designer import design_slabs
from engine.io.traces import encode_trace
from engine.model.project import Project


def child_main(project_json: str, out: Connection, design: bool = False) -> None:
    try:
        project = Project.model_validate_json(project_json)
        code = get_code(project.settings.code, project.settings.code_settings())
        total = len(project.storeys) + 1

        def progress(done: int, _storeys: int, name: str) -> None:
            out.send(("progress", done, total, f"Analysing {name} ({done + 1}/{total - 1})"))

        result = takedown(project, code, progress)
        out.send(("progress", total - 1, total, "Storing results"))
        output = output_of(project, result, input_hashes(project))
        if (
            design
        ):  # spec 18 beams (this takedown's envelopes), 19 slabs, 20 columns, 22 foundations
            beams = design_beams(project, code, result)
            slabs = design_slabs(project, code)
            out.send(("progress", total - 1, total, "Designing columns"))
            columns = design_columns(project, code, result)
            out.send(("progress", total - 1, total, "Designing foundations"))
            pads = design_foundations(project, code, columns, result)
            output = with_designs(output, (*beams, *slabs, *columns, *pads))
        traces = {k: encode_trace(output.hashes[k], v) for k, v in output.steps.items()}
        out.send(("done", [r.model_dump_json() for r in output.results], traces))
    except (AnalysisInputError, DesignInputError) as error:
        out.send(("failed", str(error)))
    except MemoryError:
        out.send(("failed", "the analysis ran out of memory"))
    except Exception as error:  # reported, never a hang
        out.send(("failed", f"the analysis stopped ({type(error).__name__}: {error})"))
    finally:
        out.close()
