"""Hook entry point; it runs before every Bash command, on every prompt and each time Claude stops.

To keep that cheap, a command that does not mention nsit returns before anything else is imported, typing included.
"""
from __future__ import annotations

import json
import os
import sys

HANDLERS = {
    "SessionStart": "session_start",
    "PreToolUse": "pre_tool_use",
    "UserPromptSubmit": "user_prompt",
    "Stop": "stop",
    "SessionEnd": "session_end",
}


def main(argv: list) -> int:
    payload = _read_payload()
    if payload is None:
        return 0
    event = argv[0] if argv else str(payload.get("hook_event_name") or "")
    if event not in HANDLERS or (event == "PreToolUse" and not _mentions_nsit(payload)):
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


def _mentions_nsit(payload: dict) -> bool:
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    return isinstance(command, str) and "nsit" in command


def _read_payload() -> dict | None:
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    except (ValueError, OSError):
        return None
    return payload if isinstance(payload, dict) else None
