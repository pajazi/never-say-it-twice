"""What the hooks ask of the memory service: ending the rules whose condition is met, and writing its files back."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Sequence

from ..context import Context
from ..paths import Paths

MARKER = "never-say-it-twice:start"
MAX_NAMED = 10
ENTRY_LENGTH = 200
MORE = "and {} more (nsit list shows them)."


def expire(ctx: Context, event: str) -> List[dict]:
    """The rules that just ended; an error is logged and counts as none, so the hook still says the rest."""
    return _asked(ctx, event, lambda service: service.expire())


def written_back(ctx: Context, event: str) -> List[str]:
    """The kept files that were written again; an error is logged and counts as none.

    Also asked when memory.json is gone and a kept file is still there: its lines are kept, and kept clean.
    """
    return _asked(ctx, event, lambda service: service.sync(), _keeps_something)


def _has_a_record(paths: Paths) -> bool:
    return paths.memory_file.exists()


def _keeps_something(paths: Paths) -> bool:
    """Whether the plugin has a record or a kept file in this project: memory.json, its rules folder or its block."""
    if paths.memory_file.exists() or paths.rules_dir.is_dir():
        return True
    return any(MARKER in _text(path) for path in paths.claude_mds)


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    except OSError:
        return ""


def _asked(ctx: Context, event: str, ask: Callable, wanted: Callable[[Paths], bool] = _has_a_record) -> list:
    try:
        if not wanted(Paths(ctx.root)):
            return []
        from ..service import MemoryService

        return ask(MemoryService.for_context(ctx))
    except Exception as error:
        from ..errorlog import log_error

        log_error(ctx, event, error)
        return []


def named(entries: Sequence[str]) -> str:
    """The first entries, each cut to a length, then how many more there are.

    Claude Code replaces a hook text of more than 10,000 characters by its first 2,000, so no list may grow with
    the number of rules.
    """
    more = len(entries) - MAX_NAMED
    return " ".join([entry[:ENTRY_LENGTH] for entry in entries[:MAX_NAMED]] + ([MORE.format(more)] if more > 0 else []))


def ended_text(items: List[dict]) -> str:
    from ..render import short_rule

    reasons = ((item, (item.get("ended") or {}).get("why", "")) for item in items)
    return named(["{} ({}): {}.".format(item.get("id", ""), short_rule(item), why) for item, why in reasons])
