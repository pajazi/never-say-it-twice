"""Path globs checked against what the project folder really holds, and against a path."""
from __future__ import annotations

import re
from pathlib import Path
from typing import List, Sequence

from .fields import normalize_glob

_WILDCARD = re.compile(r"(?<!\\)[*?\[{]")
_GLOB_PART = re.compile(r"\*\*/|\*\*|\*|\?|\\.|\{[^{}/]*\}|\[[^\]/]+\]|.", re.S)
_GLOB_REGEX = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}


def folder_globs(paths: Sequence[str], root: Path) -> List[str]:
    """A path that exists is meant literally: each [ is escaped, and a folder gets /** so the glob covers its files.

    A leading slash on a path that is in the project means the project root, as it does in a rules file.
    """
    globs: List[str] = []
    for path in paths:
        literal = path[:-3] if path.endswith("/**") else path
        if literal.strip("/") and _exists(root / literal.lstrip("/")):
            literal = literal.lstrip("/")
        target = root / literal
        if literal.startswith(("/", "..")) or not _exists(target):
            globs.append(path)
        else:
            globs.append(literal.replace("[", "\\[") + ("/**" if target.is_dir() else ""))
    return list(dict.fromkeys(globs))


def missing_paths(globs: Sequence[str], root: Path) -> List[str]:
    """The globs whose part before the first wildcard is not in the project."""
    return [glob for glob in globs if not _exists(root / fixed_part(glob))]


def fixed_part(glob: str) -> str:
    """The path before the first wildcard, from the project root: the file itself, or the folder the glob is in."""
    wildcard = _WILDCARD.search(glob)
    fixed = glob if wildcard is None else glob[: glob.rfind("/", 0, wildcard.start()) + 1]
    return fixed.replace("\\[", "[").lstrip("/")


def covers(glob: str, path: str) -> bool:
    """Whether a path inside the project is what the glob names, lies below it, or matches its wildcards.

    As in the paths of a rules file, * stays inside one folder, ** crosses folders, {a,b} is either of the two and
    a leading slash is the project root.
    """
    glob = normalize_glob(glob).lstrip("/")
    folder = (glob[:-3] if glob.endswith("/**") else glob).replace("\\[", "[")
    if path == folder or path.startswith(folder + "/"):
        return True
    try:
        return re.fullmatch("".join(map(_part_regex, _GLOB_PART.findall(glob))), path) is not None
    except re.error:
        return False


def _part_regex(part: str) -> str:
    if part in _GLOB_REGEX:
        return _GLOB_REGEX[part]
    if len(part) > 1 and part[0] == "{":
        return "(?:" + "|".join(map(re.escape, part[1:-1].split(","))) + ")"
    if len(part) > 1 and part[0] == "[":
        return "[" + part[1:].replace("!", "^", 1) if part[1] == "!" else part
    return re.escape(part[-1])


def _exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False
