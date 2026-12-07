from __future__ import annotations

from typing import Optional

from ..context import Context
from ..paths import Paths
from ..pending import FAILED, RULE, Pending

STOP_REASON = (
    "never-say-it-twice: the user's last message seems to state a project rule, decision or convention, and nothing"
    " was recorded with nsit remember. If it does, record it now (same: <id> if it repeats a kept rule). If it is only"
    " about the task at hand, finish without mentioning this."
)
FAILED_REASON = (
    "never-say-it-twice: a command failed in this session and no lesson was recorded. If its cause is something a later"
    " session in this project would hit again, record it now with nsit remember and a kind: lesson line (rule, why,"
    " commands or paths, quote). If it was only a bug in code being written, a typo or unfinished work, finish without"
    " mentioning this."
)
REASONS = ((RULE, STOP_REASON), (FAILED, FAILED_REASON))


def handle(payload: dict, ctx: Context) -> Optional[dict]:
    pending = Pending(Paths(ctx.root))
    marks = [] if payload.get("stop_hook_active") else pending.marks(ctx.session_id)
    reasons = [reason for what, reason in REASONS if what in marks]
    if not reasons:
        return None
    pending.clear()
    return {"decision": "block", "reason": "\n".join(reasons)}
