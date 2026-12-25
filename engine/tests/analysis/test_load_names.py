"""Calc-step titles name applied loads by their type and value, never their id (founder,
2026-12-25: "L1" reads like a storey name). Text only: values and clauses are unchanged."""

import re

from detailing.test_column_runs import founded
from engine.analysis.takedown import takedown
from engine.codes import get_code
from engine.design.slab_designer import design_slabs
from engine.model.loads import load_name


def test_step_titles_name_loads_by_type_and_value() -> None:
    p = founded()
    code = get_code(p.settings.code, p.settings.code_settings())
    result = takedown(p, code)
    steps = [s for line in result.lines for s in line.steps]
    steps += [s for section in result.sections for s in section.steps]
    steps += [s for d in result.slabs for s in d.steps]
    steps += [s for d in design_slabs(p, code) for s in d.result.steps]
    titles = [s.title for s in steps]
    ids = [x.id for x in p.loads.applied]
    for load_id in ids:  # a load id never stands for the load (storey names L1-L4 may appear)
        used = re.compile(rf"(^|[ :]){re.escape(load_id)}( \(| on |:)")
        assert not [t for t in titles if used.search(t)], load_id
    assert "Span 1: S1 superimposed dead 1.50 kN/m² (Gk)" in titles
    assert "Span 1: S1 imposed 2.50 kN/m² (Qk)" in titles
    types = {c.id: c.load_type for c in p.loads.cases}
    first = p.loads.applied[0]
    assert load_name(first, types[first.case_id]) == "superimposed dead 1.50 kN/m²"
