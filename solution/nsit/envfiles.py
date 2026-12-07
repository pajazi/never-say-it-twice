from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Iterator, List, Sequence, Tuple
from urllib.parse import unquote

from .redactions import looks_random
from .values import SECRET_NAME, TRIVIAL, VARIABLE, is_default, is_setting

SKIP_DIRS = frozenset(
    {".git", "node_modules", "vendor", "dist", "build", ".venv", "venv", "__pycache__", ".claude", ".next", "target"}
)
MAX_DEPTH, MAX_ENV_FILES, MAX_ENV_BYTES = 3, 50, 256 * 1024
ENV_FILE = re.compile(r"\.env(?:\..+)?|.+\.env")
ENV_LINE = re.compile(r"[ \t]*(?:#[ \t]*)?(?:export[ \t]+)?([A-Za-z_][\w.-]*)[ \t]*=[ \t]*(.*)")
QUOTED_ENV_VALUE = re.compile(r"\"((?:[^\"\\]|\\.)*)\"|'([^']*)'|`([^`]*)`")
INLINE_COMMENT = re.compile(r"[ \t]+#.*")
ESCAPED = re.compile(r'\\(["\\$`])')
ENV_SECRET_NAME = r"(?:^|_)(?:pw|pin)(?:_|$)|(?<!by)pass(?:code)?(?:_|$)|(?:^|_)key$"
SECRET_KEY = re.compile(SECRET_NAME + "|" + ENV_SECRET_NAME, re.I)
LOCAL_ADDRESS = re.compile(r"(?:[a-z][a-z0-9+.-]*://)?(?:localhost|127\.0\.0\.1|0\.0\.0\.0)(?::\d+)?(?:/\S*)?", re.I)
URL_PASSWORD = re.compile(r"://(?P<user>[^/\s:@]*):(?P<password>[^/\s]+)@")
PAIR_NAME = r"(?:[\w.-]*[_.-])?(?:pass(?:word|wd)?|pwd|secret|token|(?:api|access|private)[_-]?key|sig(?:nature)?)"
PAIR_SECRET = re.compile(r"(?:^|[;?&\s])" + PAIR_NAME + r"\s*=\s*(\"[^\"]*\"|'[^']*'|[^;&\s]+)", re.I)
JSON_SECRET = re.compile(r"\"" + PAIR_NAME + r"\"\s*:\s*\"((?:[^\"\\]|\\.)*)\"", re.I)
HOST_PATH_OR_REFERENCE = re.compile(r"(://(?:[^/\s@]*@)?)[^\s?#,;\"'`\\]*|\$\{[^}]*\}|\$\([^)]*\)")
PIECE = re.compile(r"(?:\\[nrt])?([^\s,;&?=@:/#\"'`{}\[\]()<>|\\]{10,})")


def load_env_values(root: Path) -> List[str]:
    values = set()
    for path in _env_files(Path(root)):
        text = _read_head(path)
        for key, value in _assignments(text):
            inner = [(key + "_PASSWORD", password) for password in _inner_passwords(value)]
            values.update(found for name, found in [(key, value)] + inner if _is_secret_value(name, found))
        values.update(_generated_pieces(text))
    return sorted(values, key=lambda value: (-len(value), value))


def _env_files(root: Path) -> List[Path]:
    """Env files up to MAX_DEPTH folders below root, then those directly in each folder above it in its repository."""
    found: List[Path] = []
    for directory, dirnames, filenames in os.walk(root):
        depth = len(Path(directory).relative_to(root).parts)
        dirnames[:] = sorted(name for name in dirnames if name not in SKIP_DIRS) if depth < MAX_DEPTH else []
        found += _named_env(Path(directory), filenames)
    for parent in _repository_parents(root):
        try:
            found += _named_env(parent, os.listdir(parent))
        except OSError:
            continue
    return found[:MAX_ENV_FILES]


def _named_env(directory: Path, names: Sequence[str]) -> List[Path]:
    return [directory / name for name in sorted(names) if ENV_FILE.fullmatch(name) and os.path.isfile(directory / name)]


def _repository_parents(root: Path) -> List[Path]:
    """The folders above root up to the nearest one that holds .git; none when root holds it or nothing above does."""
    here = Path(os.path.realpath(root))
    parents: List[Path] = []
    for folder in [here, *here.parents]:
        if os.path.exists(folder / ".git"):
            return parents
        parents.append(folder.parent)
    return []


def _read_head(path: Path) -> str:
    try:
        with path.open("rb") as handle:
            return handle.read(MAX_ENV_BYTES).decode("utf-8-sig", "replace")
    except OSError:
        return ""


def _assignments(text: str) -> Iterator[Tuple[str, str]]:
    for line in text.splitlines():
        match = ENV_LINE.match(line)
        if match:
            raw = match.group(2).strip()
            yield match.group(1), _unquote(raw)
            if raw.startswith('"') and "\\" in raw:
                yield match.group(1), ESCAPED.sub(r"\1", _unquote(raw))


def _unquote(raw: str) -> str:
    quoted = QUOTED_ENV_VALUE.match(raw)
    if quoted:
        return next(group for group in quoted.groups() if group is not None)
    if raw[:1] in ("'", '"', "`"):
        return raw[1:].strip()
    return INLINE_COMMENT.sub("", raw).strip()


def _inner_passwords(value: str) -> Iterator[str]:
    """What a secret name stands before inside a value.

    The password of a URL (between "user:" and "@"), and what a connection string, a query or JSON names so:
    Password=...; ?token=...& and "pass": "...".
    """
    for match in URL_PASSWORD.finditer(value):
        if match.group("password") != match.group("user"):
            yield match.group("password")
            yield unquote(match.group("password"))
    for match in PAIR_SECRET.finditer(value):
        yield match.group(1).strip("\"'")
    yield from JSON_SECRET.findall(value)


def _generated_pieces(text: str) -> List[str]:
    """What looks generated among the parts of an env file's text, each a value of its own.

    A part is what stands between separators, so an entry of a list, a value in JSON or in a query, the user of a
    URL and a line of a quoted value are each one. An ordinary host name, path or word is never taken: the host
    and path of a URL and a ${reference} are not looked at, and elsewhere a part counts only when it is a value
    and reads as random.
    """
    pieces = PIECE.findall(HOST_PATH_OR_REFERENCE.sub(r"\1", text))
    return [piece for piece in pieces if looks_random(piece) and _is_secret_value("", piece)]


def _is_reference(value: str) -> bool:
    """${VAR}, $(command) or $VAR; a lower-case $name stays a value, as it may be a password such as $ecret1."""
    return VARIABLE.fullmatch(value) is not None and not value[1:2].islower()


def _is_secret_value(key: str, value: str) -> bool:
    if not value or value.lower() in TRIVIAL or LOCAL_ADDRESS.fullmatch(value) or is_default(value, key):
        return False
    if _is_reference(value):
        return False
    if SECRET_KEY.search(key) and not is_setting(key):
        return len(value) >= 3
    return len(value) >= 6 and not value.isdigit() and not (value.isalpha() and len(value) <= 12)
