"""Suggested grid line labels (spec 09 step 2, founder rules; drafting practice, not code).

The next label continues from the last line on the axis: letters A → B … Z → AA … AZ → BA
… ZZ → AAA (skipping I and O when `skip_io` is set, the project default), numbers
1 → 2 … 9 → 10, and any other label increments its trailing number ("A1" → "A2",
"X09" → "X10"). A label with no trailing number gives no suggestion. Labels already used
in the grid are skipped. An empty axis starts at "A" (x lines) or "1" (y lines).
"""

import re
import string
from collections.abc import Collection

from engine.model.geometry import GridAxis

FIRST_LABEL: dict[GridAxis, str] = {"x": "A", "y": "1"}
SKIPPED_LETTERS = frozenset("IO")  # confused with 1 and 0 on drawings
_TRAILING_NUMBER = re.compile(r"^(.*?)(\d+)$")
# Enough to step past any run of taken or skipped labels a 100-bay entry can meet.
_MAX_STEPS = 10_000


def _next_letters(label: str) -> str:
    """Bijective base-26 increment: Z → AA, AZ → BA, ZZ → AAA (keeps the label's case)."""
    alphabet = string.ascii_uppercase if label.isupper() else string.ascii_lowercase
    digits = [alphabet.index(c) for c in label]
    i = len(digits) - 1
    while i >= 0 and digits[i] == 25:
        digits[i] = 0
        i -= 1
    if i < 0:
        digits.insert(0, 0)
    else:
        digits[i] += 1
    return "".join(alphabet[d] for d in digits)


def _is_letters(label: str) -> bool:
    return label.isascii() and label.isalpha() and (label.isupper() or label.islower())


def _step(label: str) -> str | None:
    """The label after `label`, ignoring skips and taken labels; None if there is none."""
    if _is_letters(label):
        return _next_letters(label)
    match = _TRAILING_NUMBER.match(label)
    if match is None:
        return None
    prefix, number = match.groups()
    return f"{prefix}{int(number) + 1:0{len(number)}d}"


def _skipped(label: str, skip_io: bool) -> bool:
    return skip_io and _is_letters(label) and bool(SKIPPED_LETTERS & set(label.upper()))


def next_label(
    last: str | None, axis: GridAxis, taken: Collection[str], *, skip_io: bool = True
) -> str | None:
    """The suggested label after `last` (None: the axis has no lines yet)."""
    candidate: str | None = FIRST_LABEL[axis] if last is None else _step(last)
    for _ in range(_MAX_STEPS):
        if candidate is None:
            return None
        if candidate not in taken and not _skipped(candidate, skip_io):
            return candidate
        candidate = _step(candidate)
    return None
