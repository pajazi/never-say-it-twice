"""What needs tidying in the project instructions: lines and rules that went stale, and lines that say a thing twice.

A finding is raised once, when Claude stops, so it never stands between the user and what they asked for.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from itertools import chain
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Sequence, Tuple

from .blocks import fence_after, find_blocks
from .context import Context
from .errors import StoreError
from .fsio import atomic_write_text, read_text
from .gitinfo import GitInfo
from .globs import fixed_part, missing_paths
from .model import normalize_rule
from .outside import may_instruct, outside_lines, quoted
from .paths import Paths, ensure_gitignore
from .secrets import Redactor
from .similar import close
from .stale import gone_paths, stale_paths
from .store import Store
from .usage import Used

STALE = (
    "{} line {} names {}, which is not in the project any more: put the new path if the code moved (git log"
    " --diff-filter=R --name-status shows renames), or remove the line."
)
MISSING = (
    "[{0}] applies to {1}, which is not in the project any more: record it again with the new path and replaces: {0},"
    " or run nsit end {0} <reason>."
)
REPEATS = "{} line {} repeats line {}: remove one of them."
IDLE = (
    "[{0}] has not come up since {1}: ask the user whether it still applies, and run nsit end {0} <their reason> if it"
    " does not."
)
IDLE_DAYS = 30
CLOSE = "{} line {} may say the same as or the opposite of [{}]: `{}`. Remove that line if it does."
MIN_WORDS = 3
KEYS_KEPT = 500
_BULLET = re.compile(r"^[-*+]\s+")
_TABLE_ROW_OR_STEP = re.compile(r"\||.* \| |\d+[.)]\s")
Finding = Tuple[str, str]
Lines = Sequence[Tuple[int, str]]


def new_findings(ctx: Context, paths: Paths, limit: int) -> List[str]:
    """The texts of the first findings never raised before on this machine; from now on they count as raised."""
    try:
        items = Store(paths, Redactor()).load().items
    except (StoreError, OSError):
        items = []
    asked = Asked(paths)
    raised = set(asked.keys())
    found = findings(ctx, paths, items, Redactor.for_project(ctx.root).redact)
    new = [(key, text) for key, text in found if key not in raised][:limit]
    if new:
        asked.add([key for key, _ in new])
    return [text for _, text in new]


def findings(ctx: Context, paths: Paths, items: Sequence[dict], redact: Callable[[str], str]) -> List[Finding]:
    """(key, text) of what to tidy: stale lines, rules whose paths are gone, repeated lines, lines close to a rule,
    and rules that have not come up for a long time.

    Of the chosen CLAUDE.md only the lines outside the plugin's block are read; a file that cannot be read has none.
    While the markers in a CLAUDE.md do not pair up there is no finding at all: the plugin's own lines cannot be told
    from the others, and nsit saves nothing, so what a finding about a rule asks for could not be done.
    """
    texts = {path: _text(path) for path in paths.claude_mds}
    if not all(map(_markers_pair, texts.values())):
        return []
    claude_md = paths.claude_md()
    name, text = paths.rel(claude_md), texts[claude_md]
    lines = list(outside_lines(text))
    git = GitInfo(ctx.root)
    found = chain(
        _stale(name, text, dict(lines), git), _missing(items, git), _repeated(name, lines),
        _close(name, lines, items, redact), _idle(items, Used(paths).days(), ctx.today),
    )
    return [(key, redact(said)) for key, said in found]


class Asked:
    """The keys of the findings raised before, in tidy.json; a key stands for a finding and holds none of its text."""

    def __init__(self, paths: Paths) -> None:
        self.paths = paths

    def keys(self) -> List[str]:
        try:
            data = json.loads(read_text(self.paths.tidy_file))
        except (ValueError, OSError):
            return []
        keys = data.get("asked") if isinstance(data, dict) else None
        return [key for key in keys if isinstance(key, str)] if isinstance(keys, list) else []

    def add(self, keys: Sequence[str]) -> None:
        ensure_gitignore(self.paths)
        kept = (self.keys() + list(keys))[-KEYS_KEPT:]
        atomic_write_text(self.paths.tidy_file, json.dumps({"asked": kept}) + "\n")


def _stale(name: str, text: str, lines: Dict[int, str], git: GitInfo) -> Iterator[Finding]:
    for number, path in stale_paths(text, git):
        if number in lines:
            yield _key("stale", name, lines[number], path), STALE.format(name, number, path)


def _missing(items: Sequence[dict], git: GitInfo) -> Iterator[Finding]:
    """A kept rule on a path the project had once and has no more; git is asked once for all the rules."""
    scoped = [(str(item.get("id", "")), (item.get("applies_to") or {}).get("paths") or []) for item in items]
    missing = [(item_id, missing_paths(globs, git.root)) for item_id, globs in scoped]
    gone = gone_paths([fixed_part(glob) for _, globs in missing for glob in globs], git)
    for item_id, globs in missing:
        named = ", ".join(glob for glob in globs if fixed_part(glob) in gone)
        if named:
            yield _key("missing", "", named, item_id), MISSING.format(item_id, named)


def _repeated(name: str, lines: Lines) -> Iterator[Finding]:
    """A list item or a sentence that says what an earlier one said, the bullet aside.

    Not compared: lines of few words, fenced code, table rows and numbered steps. Two tables share a header row and
    two procedures a step, and neither can do without it.
    """
    first: Dict[str, int] = {}
    fence = ""
    for number, line in lines:
        was_open, fence = fence, fence_after(fence, line)
        said = normalize_rule(_BULLET.sub("", line))
        if was_open or fence or not _compared(line) or len(said.split()) < MIN_WORDS:
            continue
        if said in first:
            yield _key("repeats", name, said, ""), REPEATS.format(name, number, first[said])
        first.setdefault(said, number)


def _close(name: str, lines: Lines, items: Sequence[dict], redact: Callable[[str], str]) -> Iterator[Finding]:
    for number, line in lines:
        near = [item for item in items if may_instruct(line) and close(line, str(item.get("rule") or ""))]
        if near:
            item_id = str(near[0].get("id", ""))
            yield _key("close", name, line, item_id), CLOSE.format(name, number, item_id, quoted(line, redact))


def _compared(line: str) -> bool:
    return may_instruct(line) and not _TABLE_ROW_OR_STEP.match(line)


def _idle(items: Sequence[dict], used: Dict[str, str], today: str) -> Iterator[Finding]:
    """A rule without an end that nobody said, changed or ran into for IDLE_DAYS: one question for the user."""
    for item in items:
        item_id = str(item.get("id", ""))
        last = max(_days(item) + [used.get(item_id, "")])
        if not item.get("until") and last and _days_between(last, today) >= IDLE_DAYS:
            yield _key("idle", "", last, item_id), IDLE.format(item_id, last)


def _days(item: dict) -> List[str]:
    """The days an item was recorded, said again, changed or blocked a call, as its record has them."""
    stamps = [(item.get("source") or {}).get("recorded")]
    stamps += [entry.get("when") for entry in item.get("history") or [] if isinstance(entry, dict)]
    return [str(stamp)[:10] for stamp in stamps if stamp]


def _days_between(first: str, second: str) -> int:
    try:
        return (date.fromisoformat(second) - date.fromisoformat(first)).days
    except ValueError:
        return 0


def _key(kind: str, name: str, line: str, about: str) -> str:
    said = "\0".join((kind, name, normalize_rule(line), about))
    return hashlib.sha256(said.encode("utf-8", "replace")).hexdigest()[:16]


def _markers_pair(text: str) -> bool:
    try:
        find_blocks(text)
    except ValueError:
        return False
    return True


def _text(path: Path) -> str:
    try:
        return read_text(path)
    except OSError:
        return ""
