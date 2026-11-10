"""EC2 (EN 1992-1-1 with EN 1990) design code implementation."""

from engine.codes.ec2.code import EC2
from engine.codes.ec2.settings import (
    DEFAULT_COMBINATION_RULE,
    DEFAULT_NATIONAL_ANNEX,
    CombinationRule,
    EC2NationalAnnex,
)

__all__ = [
    "DEFAULT_COMBINATION_RULE",
    "DEFAULT_NATIONAL_ANNEX",
    "EC2",
    "CombinationRule",
    "EC2NationalAnnex",
]
