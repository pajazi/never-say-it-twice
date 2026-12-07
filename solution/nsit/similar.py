"""Whether two texts are about the same thing, so one of them may repeat or contradict the other."""
from __future__ import annotations

from .model import content

MIN_SHARED = 2
MIN_SHARE = 0.6


def close(a: str, b: str) -> bool:
    """At least MIN_SHARED content words in common, and MIN_SHARE of the content words of the shorter text."""
    first, second = set(content(a)), set(content(b))
    shared = len(first & second)
    return shared >= MIN_SHARED and shared / min(len(first), len(second)) >= MIN_SHARE
