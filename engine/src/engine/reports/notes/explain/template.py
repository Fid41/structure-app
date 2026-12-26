"""One explanation template (spec 24 step 24d)."""

from dataclasses import dataclass, replace

VERIFY = "VERIFY"  # the wording states what the code means and awaits the founder's check
CHECKED = "checked by reviewer, 2026-12-26"  # only on wording the founder has read
CHECKED_BS = f"{CHECKED}; EC2 {VERIFY}"
ENGINE = "engine"  # describes what the engine does, not a code rule


@dataclass(frozen=True)
class Template:
    """`why`: what is worked out or checked and the reason. `result`: what the value means
    here; a check needs none (its outcome is worded from its status and limit). Places in
    braces are the engine's printed texts: {value}, {limit}, or another step of the same
    section by its key ({M}). `covers`: the intermediate steps this paragraph speaks for.
    `source`: where the wording of a code rule comes from. `failed`: the outcome of a failing
    check where the usual sentence does not fit."""

    why: str
    result: str = ""
    covers: tuple[str, ...] = ()
    source: str = VERIFY
    failed: str = ""


Library = dict[str, Template]  # "<group>.<key>" → template


def for_code(library: Library, code: str) -> Library:
    """A library shared by both codes, as `code` uses it: only that code's part of a source
    given for both ("<BS 8110 source>; EC2 <source>")."""
    out = {}
    for name, t in library.items():
        bs, _, ec2 = t.source.partition("; EC2 ")
        out[name] = replace(t, source=(ec2 or bs) if code == "EC2" else bs)
    return out
