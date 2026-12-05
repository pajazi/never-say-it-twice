from __future__ import annotations

from typing import Optional

from ..context import Context
from ..paths import Paths
from ..pending import Pending

STOP_REASON = (
    "never-say-it-twice: the user's last message seems to state a project rule, decision or convention, and nothing"
    " was recorded with nsit remember. If it does, record it now (same: <id> if it repeats a kept rule). If it is only"
    " about the task at hand, finish without mentioning this."
)


def handle(payload: dict, ctx: Context) -> Optional[dict]:
    pending = Pending(Paths(ctx.root))
    if payload.get("stop_hook_active") or not pending.is_set(ctx.session_id):
        return None
    pending.clear()
    return {"decision": "block", "reason": STOP_REASON}
