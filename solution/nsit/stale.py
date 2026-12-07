"""Paths an instruction file names that the project no longer has: the code moved and the line went stale."""
from __future__ import annotations

import re
from pathlib import Path
from typing import List, Tuple

from .globs import missing_paths

_PATH = re.compile(r"(?<![A-Za-z0-9/:.])[A-Za-z0-9_.@-]+(?:/[A-Za-z0-9_.@-]+)+/?")
_WILDCARDS = ("*", "?", "[", "{")


def stale_paths(text: str, root: Path) -> List[Tuple[int, str]]:
    """(line number, path) of each path-like word whose first segment is in the project while the path is not.

    The first segment has to exist, or "and/or", a date and a host name would read as paths. A URL, an absolute
    path and one that leaves the project are skipped; a glob is checked by the folder before its wildcard.
    """
    found: List[Tuple[int, str]] = []
    for number, line in enumerate(text.split("\n"), start=1):
        for match in _PATH.finditer(line):
            path = _named(match.group(0), line[match.end():])
            segments = path.split("/")
            if ".." in segments or missing_paths(segments[:1], root) or not missing_paths([path], root):
                continue
            if (number, path) not in found:
                found.append((number, path))
    return found


def _named(word: str, rest: str) -> str:
    """The path the word names: without ./ before it and a period after it, and cut to its folder when a glob."""
    path = word[: word.rfind("/") + 1] if rest.startswith(_WILDCARDS) else word.rstrip(".")
    while path.startswith("./"):
        path = path[2:]
    return path
