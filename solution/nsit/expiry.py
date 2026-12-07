"""Whether the end condition of a kept item is met by now."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .context import Context
from .gitinfo import GitInfo

REMOTE = "origin/"
TRUNKS = ("main", "master", REMOTE + "main", REMOTE + "master")
SEEN_LENGTH = 12
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_HASH = re.compile(r"[0-9a-f]{7,40}")


def ended_reason(item: dict, ctx: Context, git: GitInfo) -> Optional[str]:
    """Why the item's end condition is met, or None. A merged condition notes in until what it saw of the branch.

    When the session is over only a session condition is looked at: the hook has little time then, and what git or
    the project folder would say is asked at the next prompt or session start.
    """
    until = item.get("until") or {}
    kind, value = until.get("type"), until.get("value")
    check = _CHECKS.get(kind) if isinstance(kind, str) else None
    if check is None or not isinstance(value, str) or not value:
        return None
    if ctx.session_over and check is not _session:
        return None
    return check(value, item, ctx, git)


def _date(value: str, item: dict, ctx: Context, git: GitInfo) -> Optional[str]:
    return "its end date {} has passed".format(value) if _DATE.fullmatch(value) and ctx.today > value else None


def _session(value: str, item: dict, ctx: Context, git: GitInfo) -> Optional[str]:
    recorded_in = (item.get("source") or {}).get("session")
    over = ctx.session_over or (ctx.session_id and ctx.session_id != recorded_in)
    return "the session it was for is over" if over else None


def _merged(branch: str, item: dict, ctx: Context, git: GitInfo) -> Optional[str]:
    """Met once the branch's commit is in the trunk; a branch that had no commit of its own yet is not merged."""
    until = item["until"]
    target = _target(branch, git)
    if target is None or _local(branch) == _local(target):
        return None
    seen = until.get("seen")
    known = seen if isinstance(seen, str) and _HASH.fullmatch(seen) else ""
    commit = git.resolve(branch) or git.resolve(REMOTE + branch) or git.resolve(known)
    contained = git.is_ancestor(commit, target) if commit else None
    if contained is None:
        return None
    if contained and (until.get("unmerged") or _after_recorded(git.commit_time(commit), item)):
        return "branch {} is merged".format(branch)
    until["seen"] = commit[:SEEN_LENGTH]
    if not contained:
        until["unmerged"] = True
    return None


def _target(branch: str, git: GitInfo) -> Optional[str]:
    """What branches are merged into: the first trunk there is, else what is checked out unless that is the branch."""
    for trunk in TRUNKS:
        if git.resolve(trunk):
            return trunk
    return None if git.current_branch() == branch else "HEAD"


def _local(name: str) -> str:
    return name[len(REMOTE):] if name.startswith(REMOTE) else name


def _after_recorded(moment: Optional[datetime], item: dict) -> bool:
    recorded = str((item.get("source") or {}).get("recorded") or "")
    try:
        start = datetime.strptime(recorded, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return moment is not None and moment > start


def _tag(value: str, item: dict, ctx: Context, git: GitInfo) -> Optional[str]:
    return "tag {} exists".format(value) if git.tag_exists(value) else None


def _version(value: str, item: dict, ctx: Context, git: GitInfo) -> Optional[str]:
    return _tag(value, item, ctx, git) or _tag("v" + value, item, ctx, git)


def _exists(value: str, item: dict, ctx: Context, git: GitInfo) -> Optional[str]:
    return "{} exists".format(value) if _in_project(ctx.root, value) is True else None


def _gone(value: str, item: dict, ctx: Context, git: GitInfo) -> Optional[str]:
    return "{} is gone".format(value) if _in_project(ctx.root, value) is False else None


def _in_project(root: Path, value: str) -> Optional[bool]:
    """Whether the path exists; None for a path that leaves the project or cannot be looked at."""
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        return None
    try:
        return (root / path).exists()
    except OSError:
        return None


_CHECKS = {
    "date": _date,
    "session": _session,
    "merged": _merged,
    "tag": _tag,
    "version": _version,
    "exists": _exists,
    "gone": _gone,
}
