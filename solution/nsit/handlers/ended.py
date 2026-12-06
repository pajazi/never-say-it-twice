"""What SessionStart and UserPromptSubmit share: ending the rules whose condition is met, and naming them."""
from __future__ import annotations

from typing import List

from ..context import Context
from ..paths import Paths


def expire(ctx: Context, event: str) -> List[dict]:
    """The rules that just ended; an error is logged and counts as none, so the hook still says the rest."""
    try:
        if not Paths(ctx.root).memory_file.exists():
            return []
        from ..service import MemoryService

        return MemoryService.for_context(ctx).expire()
    except Exception as error:
        from ..errorlog import log_error

        log_error(ctx, event, error)
        return []


def ended_text(items: List[dict]) -> str:
    from ..render import short_rule

    reasons = ((item, (item.get("ended") or {}).get("why", "")) for item in items)
    return " ".join("{} ({}): {}.".format(item.get("id", ""), short_rule(item), why) for item, why in reasons)
