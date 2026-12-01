"""Calc traces of analysed elements as stored in the project file (spec 17 step 2b).

Kept outside the project model, as underlay geometry is (founder): the steps of a 15-storey
run are ~25 MB of JSON, so each element's steps are stored once as a zlib-compressed JSON
list of `CalcStepModel` documents, with the input hash of the run that produced them.
"""

import json
import zlib
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import JsonValue

from engine.calc_trace import CalcStep
from engine.calc_trace.schemas import CalcStepModel
from engine.io.errors import ProjectFileError

_COMPRESSION_LEVEL = 6


@dataclass(frozen=True)
class StoredTrace:
    input_hash: str  # of the run that produced the steps
    blob: bytes  # zlib JSON list of CalcStepModel documents


def encode_trace(input_hash: str, steps: Sequence[CalcStep]) -> StoredTrace:
    documents = [CalcStepModel.from_domain(s).model_dump(mode="json") for s in steps]
    text = json.dumps(documents, separators=(",", ":"), ensure_ascii=False)
    return StoredTrace(input_hash, zlib.compress(text.encode("utf-8"), _COMPRESSION_LEVEL))


def decode_trace(trace: StoredTrace) -> list[JsonValue]:
    try:
        documents = json.loads(zlib.decompress(trace.blob).decode("utf-8"))
    except (zlib.error, UnicodeDecodeError, ValueError) as error:
        raise ProjectFileError(f"a stored calc trace is damaged: {error}") from None
    if not isinstance(documents, list):
        raise ProjectFileError("a stored calc trace is damaged: not a list of steps")
    return documents
