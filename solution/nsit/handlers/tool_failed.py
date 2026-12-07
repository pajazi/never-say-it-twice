"""After a Bash command failed: asks once for a lesson, and says how to call nsit when the shell looked for it."""
from __future__ import annotations

from typing import Optional

from ..context import Context
from ..paths import Paths
from ..pending import FAILED, Pending
from . import calls_nsit

NSIT_ALONE = (
    "never-say-it-twice: nsit is not a program; the plugin runs it only when the whole Bash command is the nsit call."
    " Run it again on its own, starting with nsit, with nothing before it or chained to it."
)
LESSON_HINT = (
    "never-say-it-twice: a command failed. If the cause turns out to be something a later session in this project"
    " would hit again (a step that must run first, a wrong command or flag, a needed version, setting or variable"
    " name), record it once you know the fix: nsit remember with kind: lesson, rule: <what to do, one imperative"
    " sentence>, why: <what failed and what caused it>, commands: <the command that failed> or paths: <the files>,"
    " quote: <the one error line that shows it, without any secret value>. Do not record a bug in code that is being"
    " written now, a typo, or a test that fails because the work is not finished."
)
NOT_FOUND = ("command not found", "nsit: not found")
EVENT = "PostToolUseFailure"


def handle(payload: dict, ctx: Context) -> Optional[dict]:
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if payload.get("tool_name") != "Bash" or not isinstance(command, str) or payload.get("is_interrupt"):
        return None
    if calls_nsit(command):
        error = payload.get("error")
        looked_for = isinstance(error, str) and any(text in error for text in NOT_FOUND)
        return _context(NSIT_ALONE, EVENT) if looked_for else None
    return lesson_hint(ctx, EVENT)


def lesson_hint(ctx: Context, event: str) -> Optional[dict]:
    """The hint for the first failure of a session, which Stop then asks about; None for every later one."""
    pending = Pending(Paths(ctx.root))
    if pending.is_set(ctx.session_id, FAILED):
        return None
    pending.mark(ctx.session_id, FAILED)
    return _context(LESSON_HINT, event)


def _context(text: str, event: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
