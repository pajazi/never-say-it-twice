"""Runs nsit calls typed in the Bash tool; any other tool call goes to the guard, which stops what a rule forbids."""
from __future__ import annotations

import shlex
from typing import TYPE_CHECKING, Optional

from ..command import CommandError, NsitCall, parse_bash
from ..context import Context

if TYPE_CHECKING:
    from ..service import Result

REASON = "never-say-it-twice ran this nsit command itself"
RECORDING = (("remember",), ("end",))
UNEXPECTED = "never-say-it-twice hit an unexpected error ({}); details are in {}"


def handle(payload: dict, ctx: Context) -> Optional[dict]:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    command = tool_input.get("command")
    if payload.get("tool_name") == "Bash" and isinstance(command, str):
        try:
            call = parse_bash(command)
        except CommandError as error:
            from ..service import failure

            return rewrite(tool_input, failure(str(error)))
        if call is not None:
            return rewrite(tool_input, _run(call, ctx))
    from ..guard import decide

    return decide(payload, ctx)


def rewrite(tool_input: dict, result: Result) -> dict:
    command = "printf '%s\\n' " + shlex.quote(result.text.replace("\0", ""))
    if result.code != 0:
        command += " >&2; exit 1"
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "permissionDecisionReason": REASON,
            "updatedInput": dict(tool_input, command=command),
        }
    }


def _run(call: NsitCall, ctx: Context) -> Result:
    from .. import cli
    from ..paths import Paths
    from ..pending import Pending
    from ..service import failure

    paths = Paths(ctx.root)
    try:
        result = cli.run(call.argv, call.stdin, ctx)
        if result.code == 0 and call.argv[:1] in RECORDING:
            Pending(paths).clear()
        return result
    except Exception as error:
        from ..errorlog import log_error

        log_error(ctx, "PreToolUse", error)
        return failure(UNEXPECTED.format(type(error).__name__, paths.rel(paths.errors_log)))
