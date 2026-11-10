"""Function parameters on physical quantities must name their unit (code-standards.md §1).

Spec 02 step 5: a simple regex rule over every function parameter in the engine.
A name starting with a known quantity stem must end in a unit allowed for that quantity
(e.g. `span_mm`, `fcu_MPa`, `load_kN_per_m`), or in a dimensionless suffix (`load_case`).
Missing units (`span`) and wrong or mixed units (`span_kN`, `load_kN_per_mm`) fail.
"""

import ast
import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "engine"

LENGTH = ("mm", "m")
AREA = ("mm2", "m2")
FORCE = ("N", "kN")
MOMENT = ("Nmm", "kNm")
STRESS = ("MPa", "kPa", "N_per_mm2", "kN_per_m2")
LOAD = ("N", "kN", "N_per_mm", "kN_per_m", "N_per_mm2", "kN_per_m2")

UNITS_BY_STEM: dict[str, tuple[str, ...]] = {
    **dict.fromkeys(
        (
            "span",
            "length",
            "width",
            "depth",
            "height",
            "thickness",
            "cover",
            "diameter",
            "spacing",
            "b",
            "d",
            "h",
        ),
        LENGTH,
    ),
    "area": AREA,
    **dict.fromkeys(("force", "shear"), FORCE),
    "moment": MOMENT,
    **dict.fromkeys(("stress", "strength", "pressure", "fcu", "fck", "fy", "fyk"), STRESS),
    "load": LOAD,
}

DIMENSIONLESS = ("type", "id", "case", "name", "ratio", "factor", "count", "index")


def _rule(stem: str, allowed: tuple[str, ...]) -> re.Pattern[str]:
    """`<stem>[_qualifier...]_<unit>` or `<stem>[_qualifier...]_<dimensionless>`."""
    endings = "|".join(re.escape(u) for u in (*allowed, *DIMENSIONLESS))
    return re.compile(rf"^{stem}(?:_[a-z0-9]+)*_(?:{endings})$")


RULES = {stem: _rule(stem, allowed) for stem, allowed in UNITS_BY_STEM.items()}


def unit_problem(name: str) -> str | None:
    """Why `name` breaks the unit rule, or None if it is fine or not a known quantity."""
    stem = name.split("_", 1)[0]
    rule = RULES.get(stem)
    if rule is None or rule.match(name):
        return None
    return f"{name!r}: {stem} needs one of {', '.join(UNITS_BY_STEM[stem])}"


@pytest.mark.parametrize(
    "name",
    [
        "span_mm",
        "span_eff_mm",
        "b_mm",
        "fcu_MPa",
        "fy_N_per_mm2",
        "load_kN_per_m",
        "load_case",
        "moment_kNm",
        "shear_N",
        "area_mm2",
        "value",
        "x",
        "factor",
        "spanish",
    ],
)
def test_rule_accepts(name: str) -> None:
    assert unit_problem(name) is None


@pytest.mark.parametrize(
    "name",
    ["span", "fcu", "b", "span_kN", "load_kN_per_mm", "moment_kN", "fy_MPa_mm", "area_mm"],
)
def test_rule_rejects(name: str) -> None:
    assert unit_problem(name) is not None


def _parameters(tree: ast.AST) -> list[ast.arg]:
    params: list[ast.arg] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            a = node.args
            params += [*a.posonlyargs, *a.args, *a.kwonlyargs]
            params += [p for p in (a.vararg, a.kwarg) if p is not None]
    return params


def test_engine_parameters_name_their_units() -> None:
    problems = [
        f"{path.relative_to(SRC)}:{param.lineno}: {problem}"
        for path in sorted(SRC.rglob("*.py"))
        for param in _parameters(ast.parse(path.read_text(encoding="utf-8")))
        if (problem := unit_problem(param.arg)) is not None
    ]
    assert not problems, "parameters with missing or mixed units:\n" + "\n".join(problems)


def test_units_module_is_scanned() -> None:
    names = {p.arg for p in _parameters(ast.parse((SRC / "units.py").read_text("utf-8")))}
    assert {"value_kN", "value_kNm", "value_N_per_mm2"} <= names
