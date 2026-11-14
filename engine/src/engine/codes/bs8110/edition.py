"""BS 8110-1 editions. A project setting; the edition is printed in every Part 1 clause."""

from enum import StrEnum
from types import MappingProxyType


class BS8110Edition(StrEnum):
    AMD3_2007 = "1997 + Amd 3 (2007)"
    ORIGINAL_1997 = "1997 original"


DEFAULT_EDITION = BS8110Edition.AMD3_2007

# How each edition is cited in clause text.
PART_1_LABEL = MappingProxyType(
    {
        BS8110Edition.AMD3_2007: "BS 8110-1:1997 + Amd 3 (2007)",
        BS8110Edition.ORIGINAL_1997: "BS 8110-1:1997",
    }
)

# Short name for page headers (every calc sheet page).
SHORT_LABEL = MappingProxyType(
    {
        BS8110Edition.AMD3_2007: "BS 8110 Amd 3",
        BS8110Edition.ORIGINAL_1997: "BS 8110 (1997)",
    }
)
