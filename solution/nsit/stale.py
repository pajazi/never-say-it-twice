"""Paths an instruction file names that the project no longer has: the code moved and the line went stale."""
from __future__ import annotations

import re
from typing import List, Sequence, Set, Tuple

from .gitinfo import GitInfo
from .globs import missing_paths

_PATH = re.compile(r"(?<![A-Za-z0-9/:.])[A-Za-z0-9_.@-]+(?:/[A-Za-z0-9_.@-]+)+/?")
_WILDCARDS = ("*", "?", "[", "{")
MAX_ASKED = 50


def stale_paths(text: str, git: GitInfo) -> List[Tuple[int, str]]:
    """(line number, path) of each path-like word that names what a commit once held and the project has no more.

    The first segment has to exist, or "and/or", a date and a host name would read as paths. A URL, an absolute
    path and one that leaves the project are skipped; a glob is checked by the folder before its wildcard.
    """
    found: List[Tuple[int, str]] = []
    seen = set()
    for number, line in enumerate(text.split("\n"), start=1):
        for match in _PATH.finditer(line):
            path = _named(match.group(0), line[match.end():])
            segments = path.split("/")
            if ".." in segments or missing_paths(segments[:1], git.root) or not missing_paths([path], git.root):
                continue
            if (number, path) not in seen:
                seen.add((number, path))
                found.append((number, path))
    gone = gone_paths([path for _, path in found], git)
    return [(number, path) for number, path in found if path in gone]


def gone_paths(missing: Sequence[str], git: GitInfo) -> Set[str]:
    """Those of the first MAX_ASKED missing paths that a commit once held and that git does not ignore.

    That a path is not there says little: "public/private" is a phrase, an example was never a file, a folder may
    still be created, a build folder comes and goes. Only what git once had is gone, so without git, or before the
    first commit, nothing is.
    """
    had = git.once_committed(list(dict.fromkeys(missing))[:MAX_ASKED])
    return had - git.ignored(sorted(had))


def _named(word: str, rest: str) -> str:
    """The path the word names: without ./ before it and a period after it, and cut to its folder when a glob."""
    path = word[: word.rfind("/") + 1] if rest.startswith(_WILDCARDS) else word.rstrip(".")
    while path.startswith("./"):
        path = path[2:]
    return path
