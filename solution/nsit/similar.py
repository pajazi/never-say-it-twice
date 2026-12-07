"""Whether two texts are about the same thing, so one of them may repeat or contradict the other."""
from __future__ import annotations

from .model import changed_rule, content, same_rule

MIN_SHARED = 2
MIN_SHARE = 0.6
MIN_LETTERS = 3
GENERIC = frozenset(
    "always never files every project should please before after until using their there which where these those"
    " other rules use run add set get put new old all any one two with from into when then than this that them they"
    " have more less over need team repo code file work time used uses make keep only ever also each here both such"
    " like just must for and but not".split()
)


def close(a: str, b: str) -> bool:
    """At least MIN_SHARED content words in common, and MIN_SHARE of the content words of the shorter text."""
    first, second = set(content(a)), set(content(b))
    shared = len(first & second)
    return shared >= MIN_SHARED and shared / min(len(first), len(second)) >= MIN_SHARE


def related(a: str, b: str) -> bool:
    """Whether one rule can repeat or change the other: the same, changed or close, or one telling word in common.

    A telling word is a content word of MIN_LETTERS letters or more that is not in GENERIC.
    """
    if same_rule(a, b) or changed_rule(a, b) or close(a, b):
        return True
    shared = set(content(a)) & set(content(b))
    return any(len(word) >= MIN_LETTERS and word not in GENERIC for word in shared)
