"""fy/γm must come from `code.gamma_m(GammaMPurpose.STEEL)`, never a hard-coded factor.

Founder rule (unit 1.3): no 0.87 fy, 0.95 fy or fy/1.15-style literals in the engine.
A bare 0.95 is allowed (e.g. the lever-arm limit z <= 0.95d).
"""

import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "engine"

HARD_CODED_STEEL_FACTOR = re.compile(
    r"0\.(?:87|95)\s*[*×]?\s*f_?y"  # 0.87 fy, 0.95*fy_MPa, 0.87×fy
    r"|f_?y\w*\s*/\s*1\.(?:15|05)\b",  # fy / 1.15, fy_MPa/1.05
    re.IGNORECASE,
)


@pytest.mark.parametrize(
    "text", ["0.87 * fy", "0.95*fy_MPa", "0.87fy", "0.95 × fy", "fy / 1.15", "fy_MPa/1.05"]
)
def test_pattern_catches_hard_coded_factors(text: str) -> None:
    assert HARD_CODED_STEEL_FACTOR.search(text)


@pytest.mark.parametrize("text", ["z <= 0.95 * d", "fy / gamma_ms", "1.15,  # Table 2.2"])
def test_pattern_allows_legitimate_text(text: str) -> None:
    assert not HARD_CODED_STEEL_FACTOR.search(text)


def test_engine_has_no_hard_coded_steel_factor() -> None:
    offenders = [
        f"{path.relative_to(SRC)}:{number}: {line.strip()}"
        for path in sorted(SRC.rglob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if HARD_CODED_STEEL_FACTOR.search(line)
    ]
    assert not offenders, "use fy / code.gamma_m(GammaMPurpose.STEEL):\n" + "\n".join(offenders)
