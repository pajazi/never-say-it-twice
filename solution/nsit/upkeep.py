"""What the plugin does to memory by itself: it ends what is over and takes out what became a secret."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional, Tuple

from .context import Context
from .expiry import REMOTE, ended_reason
from .gitinfo import GitInfo
from .memory import Memory
from .model import redact_written, written_texts
from .results import NOW_A_SECRET, PLUGIN


def redact_again(memory: Memory, redact: Callable[[str], str], when: str) -> Tuple[List[dict], bool]:
    """Redacts the text people wrote once more, since a .env value may be newer than an item.

    An active item whose match text that changes would match nothing any more: it is ended. Returns the items
    ended for that, and whether anything changed at all.
    """
    entries = memory.items + memory.archive
    before = [written_texts(entry) for entry in entries]
    for entry in memory.archive:
        redact_written(entry, redact)
    ended: List[dict] = []
    for item in list(memory.items):
        changed = redact_written(item, redact)
        if changed:
            why = NOW_A_SECRET.format(", ".join(changed))
            ended.append(memory.archive_item(item["id"], "ended", why, when, PLUGIN))
    return ended, before != [written_texts(entry) for entry in entries]


def end_what_is_over(memory: Memory, ctx: Context) -> Tuple[List[dict], bool]:
    """Ends the active items whose end condition is met; also says whether a condition noted something new."""
    git = GitInfo(ctx.root)
    ended: List[dict] = []
    noted = False
    for item in [item for item in memory.items if item.get("until")]:
        before = dict(item["until"])
        reason = ended_reason(item, ctx, git)
        noted = noted or item["until"] != before
        if reason and memory.get(item.get("id")) is item:
            ended.append(memory.archive_item(item["id"], "ended", reason, ctx.timestamp, PLUGIN))
    return ended, noted


def note_branch(item: dict, ctx: Context) -> None:
    """Notes for an until-merged item what the branch is now, so a merge before the next hook is still seen."""
    until = item.get("until") or {}
    if until.get("type") == "merged" and "seen" not in until:
        ended_reason(item, ctx, GitInfo(ctx.root))


def unknown_branch(item: dict, root: Path) -> Optional[str]:
    """The branch an until-merged item waits for, when git has none of that name here, of its own or from origin."""
    until = item.get("until") or {}
    name = until.get("value")
    if until.get("type") != "merged" or not isinstance(name, str):
        return None
    git = GitInfo(root)
    return None if git.resolve(name) or git.resolve(REMOTE + name) else name
