"""Path globs checked against what the project folder really holds."""
from __future__ import annotations

import re
from pathlib import Path
from typing import List, Sequence

_WILDCARD = re.compile(r"(?<!\\)[*?\[{]")


def folder_globs(paths: Sequence[str], root: Path) -> List[str]:
    """A path that exists is meant literally: each [ is escaped, and a folder gets /** so the glob covers its files."""
    globs: List[str] = []
    for path in paths:
        literal = path[:-3] if path.endswith("/**") else path
        target = root / literal
        if literal.startswith(("/", "..")) or not _exists(target):
            globs.append(path)
        else:
            globs.append(literal.replace("[", "\\[") + ("/**" if target.is_dir() else ""))
    return list(dict.fromkeys(globs))


def missing_paths(globs: Sequence[str], root: Path) -> List[str]:
    """The globs whose part before the first wildcard is not in the project."""
    return [glob for glob in globs if not _exists(root / _fixed_part(glob))]


def _exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False


def _fixed_part(glob: str) -> str:
    wildcard = _WILDCARD.search(glob)
    fixed = glob if wildcard is None else glob[: glob.rfind("/", 0, wildcard.start()) + 1]
    return fixed.replace("\\[", "[")
