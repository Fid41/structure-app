"""The three beams of the spec 18 step 3 verification (docs/verification/beams.md), on L1 of
the 4-storey test building, and their engine values.

- B1: edge beam on grid y = 0 (L-beam, slab on one side), line B1+B2, span 1 (6 m);
- B3: internal beam on grid y = 4500 (T-beam, slabs both sides), line B3+B4, span 1;
- the cantilever: the fixture has none, so a variant adds a 2.0 m cantilever beam
  230 × 450 on L1 continuing grid y = 0 past C3 at x = 12000, carrying 10 kN/m superimposed
  dead and 5 kN/m imposed line loads (line B1+B2+B49, span 3).
"""

from engine.analysis.takedown import takedown
from engine.calc_trace import CalcStep
from engine.codes import get_code
from engine.design.beam_designer import BeamDesign, design_beams
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import FreeEnd, PlanPoint
from engine.model.loads import ProjectLoadType
from engine.model.project import Project, revalidated
from engine.model.settings import ProjectSettings
from engine.units import kn_per_m_to_n_per_mm
from fixtures.building_4storey import build

CANTILEVER_mm = 2000.0
CANTILEVER_SDL_kN_per_m = 10.0
CANTILEVER_QK_kN_per_m = 5.0


def project(code: str, cantilever: bool = False) -> Project:
    p = build()
    data = p.settings.model_dump()
    data["code"] = code
    p = p.model_copy(update={"settings": ProjectSettings.model_validate(data)})
    if not cantilever:
        return p
    before = {e.id for e in p.elements}
    end = FreeEnd(PlanPoint(14000, 0), CANTILEVER_mm)
    p = revalidated(cmd.add_beam(p, "L1", PlanPoint(12000, 0), end, 230, 450).project)
    (beam_id,) = {e.id for e in p.elements} - before
    loads: tuple[tuple[ProjectLoadType, float], ...] = (
        ("superimposed_dead", CANTILEVER_SDL_kN_per_m),
        ("imposed", CANTILEVER_QK_kN_per_m),
    )
    for load_type, value in loads:
        p = revalidated(
            load_cmd.add_line_loads(p, [beam_id], load_type, kn_per_m_to_n_per_mm(value)).project
        )
    return p


def designed(p: Project) -> dict[str, BeamDesign]:
    code = get_code(p.settings.code, p.settings.code_settings())
    return {d.beam_id: d for d in design_beams(p, code, takedown(p, code))}


def steps(d: BeamDesign) -> dict[str, CalcStep]:
    """Steps by "group.location.key" (without the beam id)."""
    return {s.id.split(".", 2)[2]: s for s in d.result.steps}


def value(st: dict[str, CalcStep], key: str) -> float:
    found = st[key].value
    assert isinstance(found, float), (key, found)
    return found
