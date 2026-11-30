"""EC2 project settings: National Annex (via `CodeSettings.edition`) and combination rule.

The National Annex name is printed in every clause reference.
"""

from enum import StrEnum
from types import MappingProxyType


class EC2NationalAnnex(StrEnum):
    UK_NA = "UK NA"
    CEN = "Recommended (CEN)"


class CombinationRule(StrEnum):
    EXPR_6_10 = "6.10"  # EN 1990:2002 Expr. (6.10)
    EXPR_6_10AB = "6.10a/b"  # EN 1990:2002 Expr. (6.10a) and (6.10b)


DEFAULT_NATIONAL_ANNEX = EC2NationalAnnex.UK_NA
DEFAULT_COMBINATION_RULE = CombinationRule.EXPR_6_10

# How each document is cited under each National Annex.
EN_1990_LABEL = MappingProxyType(
    {
        EC2NationalAnnex.UK_NA: "BS EN 1990:2002 + UK NA",
        EC2NationalAnnex.CEN: "EN 1990:2002 (recommended values)",
    }
)
EN_1992_LABEL = MappingProxyType(
    {
        EC2NationalAnnex.UK_NA: "BS EN 1992-1-1:2004 + UK NA",
        EC2NationalAnnex.CEN: "EN 1992-1-1:2004 (recommended values)",
    }
)
EN_1991_1_1_LABEL = MappingProxyType(
    {
        EC2NationalAnnex.UK_NA: "BS EN 1991-1-1:2002 + UK NA",
        EC2NationalAnnex.CEN: "EN 1991-1-1:2002 (recommended values)",
    }
)
# Short code label on every calc sheet page header (founder, unit 2.9). VERIFY wording.
SHORT_LABEL = MappingProxyType(
    {
        EC2NationalAnnex.UK_NA: "EC2 UK NA",
        EC2NationalAnnex.CEN: "EC2 (CEN)",
    }
)
