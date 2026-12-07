"""Hook entry point; it runs before every Bash command and file edit, on every prompt and each time Claude stops.

To keep that cheap, a tool call that does not mention nsit returns before anything else is imported, typing included,
unless memory.json holds a forbid; finding that out is one read of the file.
"""
from __future__ import annotations

import json
import os
import sys

HANDLERS = {
    "SessionStart": "session_start",
    "PreToolUse": "pre_tool_use",
    "PostToolUseFailure": "tool_failed",
    "UserPromptSubmit": "user_prompt",
    "Stop": "stop",
    "SessionEnd": "session_end",
}
MEMORY_FILE = ".claude/never-say-it-twice/memory.json"


def main(argv: list) -> int:
    payload = _read_payload()
    if payload is None:
        return 0
    event = argv[0] if argv else str(payload.get("hook_event_name") or "")
    if event not in HANDLERS or (event == "PreToolUse" and not _concerns_the_plugin(payload)):
        return 0
    text = dispatch(event, payload)
    if text is not None:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
    return 0


def dispatch(event: str, payload: dict) -> str | None:
    """The JSON the hook answers with, or None; an error in the handler is logged, never raised."""
    from importlib import import_module

    from ..context import Context

    ctx = Context.from_hook(payload, os.environ)
    try:
        output = import_module("." + HANDLERS[event], __package__).handle(payload, ctx)
        return None if output is None else json.dumps(output)
    except Exception as error:
        try:
            from ..errorlog import log_error

            log_error(ctx, event, error)
        except Exception:
            pass
        return None


def _concerns_the_plugin(payload: dict) -> bool:
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    return (isinstance(command, str) and "nsit" in command) or _has_a_forbid(payload)


def _has_a_forbid(payload: dict) -> bool:
    """Whether memory.json names a forbid at all; the guard then reads which items are active and what they stop."""
    root = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()
    try:
        with open(os.path.join(str(root), MEMORY_FILE), encoding="utf-8", errors="replace") as handle:
            return '"forbid"' in handle.read()
    except (OSError, ValueError):
        return False


def _read_payload() -> dict | None:
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    except (ValueError, OSError):
        return None
    return payload if isinstance(payload, dict) else None
