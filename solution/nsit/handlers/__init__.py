"""Hook entry point; it runs around every Bash command, before every file edit, on every prompt and at each stop.

To keep that cheap, a tool call that does not mention nsit returns before anything else is imported, typing included,
unless memory.json holds a forbid or a lesson; finding that out is one read of the file. So does a Bash command that
has run, unless it could hide its exit code and its output shows a failure.
"""
from __future__ import annotations

import json
import os
import re
import sys

HANDLERS = {
    "SessionStart": "session_start",
    "PreToolUse": "pre_tool_use",
    "PostToolUse": "hidden_failure",
    "PostToolUseFailure": "tool_failed",
    "UserPromptSubmit": "user_prompt",
    "Stop": "stop",
    "SessionEnd": "session_end",
}
MEMORY_FILE = ".claude/never-say-it-twice/memory.json"
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
SOME_PATHS = '"paths": [\n'
PRINT = "printf '%s\\n' "
OWN_FOLDER = "/nsit/"
NSIT_WORD = re.compile(r"(?<![\w./-])nsit(?![\w./-])")
SCANNED = 20000
HIDES_ITS_EXIT = re.compile(r"(?<!\|)\|(?!\|)|;|\|\|\s*true\s*$")
SAID_BY = r"(?:[\w()/-]+:(?:\d+:)?|[\w()/.-]+:)(?: line \d+:)? "  # "bash: ", "zsh:1: ", "./run.sh: ", "sh: line 2: "
FAILURE = re.compile(
    r"^(?:npm (?:ERR!|error)|Traceback \(most recent call last\)|make(?:\[\d+\])?: \*\*\*|(?:fatal|[Ee]rror|ERROR):"
    r"|FAILED|(?:ModuleNotFoundError|ImportError): |[ \t]*Cannot find module "
    r"|" + SAID_BY + r"(?:\S+: )?command not found|" + SAID_BY + r".*(?:No such file or directory|Permission denied)"
    r")|ELIFECYCLE",
    re.MULTILINE,
)


def main(argv: list) -> int:
    payload = _read_payload()
    if payload is None:
        return 0
    event = argv[0] if argv else str(payload.get("hook_event_name") or "")
    if event not in HANDLERS or (event == "PreToolUse" and not _concerns_the_plugin(payload)):
        return 0
    if event == "PostToolUse" and not hides_a_failure(payload):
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


def hides_a_failure(payload: dict) -> bool:
    """Whether a Bash command that exited with 0 printed what a failed one prints, as `npm test 2>&1 | tail` does.

    Only a command line that can hide an exit code counts: one with a pipe or a ; or that ends in || true. A plain
    cat or grep that exits with 0 only shows such a text. A failure line is read in the shape a shell or a runtime
    prints it, from the start of a line. Never an nsit call, the text the plugin printed for one, or a command on the
    plugin's own files, which hold such texts. The start and the end of each output are read.
    """
    command = _command(payload)
    ours = calls_nsit(command) or OWN_FOLDER in command or command.startswith(PRINT)
    if payload.get("tool_name") != "Bash" or ours or not HIDES_ITS_EXIT.search(command):
        return False
    response = payload.get("tool_response")
    outputs = response.values() if isinstance(response, dict) else [response]
    return any(
        FAILURE.search(part)
        for output in outputs if isinstance(output, str)
        for part in {output[:SCANNED], output[-SCANNED:]}
    )


def calls_nsit(command: str) -> bool:
    """Whether nsit stands in the command as a word of its own: not in transitions, nsit-demo or solution/nsit/x.py."""
    return NSIT_WORD.search(command) is not None


def _concerns_the_plugin(payload: dict) -> bool:
    return "nsit" in _command(payload) or _has_something_to_guard(payload)


def _command(payload: dict) -> str:
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    return command if isinstance(command, str) else ""


def _has_something_to_guard(payload: dict) -> bool:
    """Whether memory.json names a forbid, a lesson or, for an edit, a rule for certain paths.

    The guard then reads which items are active.
    """
    root = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()
    try:
        with open(os.path.join(str(root), MEMORY_FILE), encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except (OSError, ValueError):
        return False
    scoped = payload.get("tool_name") in EDIT_TOOLS and SOME_PATHS in text
    return '"forbid"' in text or '"lesson"' in text or scoped


def _read_payload() -> dict | None:
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    except (ValueError, OSError):
        return None
    return payload if isinstance(payload, dict) else None
