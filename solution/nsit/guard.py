"""Stops a tool call that an active rule forbids. It reads the words of a command, it is no shell parser."""
from __future__ import annotations

import json
import os
import re
import shlex
from typing import Iterable, List, Optional, Tuple

from .context import Context
from .fsio import read_text
from .globs import covers
from .paths import Paths
from .pending import Reminded

BLOCKED = (
    "never-say-it-twice blocked this: it breaks [{id}] {rule} Why: {why} {source} Do not do the same thing another way."
    " Tell the user this rule stopped it. If they say it no longer holds: nsit end {id} <their reason>. If it should"
    " change: record the new rule with replaces: {id}. If this is not what the rule bans, its forbid is too broad:"
    " record the rule again with replaces: {id} and a narrower forbid."
)
REMIND = (
    "never-say-it-twice: before this, check [{id}] {rule} Why: {why} If this follows the rule, run it again and it"
    " will go through; if it breaks the rule, do not."
)
EDIT_TOOLS = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
SHORT_FLAGS = {"--force": "-f", "--no-verify": "-n"}
PREFIXES = frozenset({"sudo", "env"})
FILE_COMMANDS = frozenset({"rm", "mv", "cp", "tee", "touch", "truncate"})
IN_PLACE_COMMANDS = frozenset({"sed", "perl"})
GIT_FILE_COMMANDS = frozenset({"rm", "mv", "restore", "checkout"})
OPERATOR_CHARS = "();<>|&\n"
_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=.*", re.S)
_IN_PLACE = re.compile(r"-[A-Za-z]*i|--in-place")
_SEPARATOR = re.compile(r"&&|\|\||[;|\n]")


def decide(payload: dict, ctx: Context) -> Optional[dict]:
    """The PreToolUse answer that denies a call an active rule forbids, or None; an error is logged, never raised."""
    try:
        return _decide(payload, ctx)
    except Exception as error:
        from .errorlog import log_error

        log_error(ctx, "PreToolUse", error)
        return None


def _decide(payload: dict, ctx: Context) -> Optional[dict]:
    paths = Paths(ctx.root)
    items = enforced_items(paths)
    broken = broken_rules(payload, items, str(ctx.root)) if items else []
    blocking = [item for item in broken if _mode(item) != "remind"]
    if blocking:
        from .service import MemoryService

        service = MemoryService.for_context(ctx)
        service.blocked(_id(blocking[0]))
        return _deny(service.redactor.redact(_reason(BLOCKED, blocking[0])))
    reminded = Reminded(paths)
    for item in broken:
        if not reminded.is_set(ctx.session_id, _id(item)):
            from .secrets import Redactor

            reminded.mark(ctx.session_id, _id(item))
            return _deny(Redactor.for_project(ctx.root).redact(_reason(REMIND, item)))
    return None


def enforced_items(paths: Paths) -> List[dict]:
    """The active items that forbid something, read straight from memory.json; none when it is missing or broken."""
    try:
        items = json.loads(read_text(paths.memory_file)).get("items")
    except (ValueError, OSError, AttributeError):
        return []
    return [item for item in items if isinstance(item, dict) and _forbids(item)] if isinstance(items, list) else []


def broken_rules(payload: dict, items: Iterable[dict], root: str) -> List[dict]:
    """The items with a forbid entry that this tool call matches."""
    commands, changed = _tool_call(payload, root)
    return [
        item for item in items
        if any(
            any(_runs(words, entry["pattern"]) for words in commands) if entry.get("action") == "run"
            else any(covers(entry["pattern"], path) for path in changed)
            for entry in _forbids(item)
        )
    ]


def segments(command: str) -> List[List[str]]:
    """The commands of a Bash command line, each as its words, without sudo, env and VAR=value in front.

    A redirect stays in its command as a word of its own; a line shlex cannot read is split on blanks.
    """
    lexer = shlex.shlex(command, posix=True, punctuation_chars=OPERATOR_CHARS)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        words = list(lexer)
    except ValueError:
        words = _SEPARATOR.sub(" ; ", command.replace(">", " > ")).split()
    found: List[List[str]] = [[]]
    for word in words:
        if _is_operator(word) and not set(word) & set("<>"):
            found.append([])
        else:
            found[-1].append(word)
    return [segment for segment in map(_command, found) if segment]


def _tool_call(payload: dict, root: str) -> Tuple[List[List[str]], List[str]]:
    """The commands a tool call runs, and the paths it changes as they read from the project folder."""
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return [], []
    cwd = payload.get("cwd")
    base = cwd if isinstance(cwd, str) and cwd else root
    if payload.get("tool_name") == "Bash":
        command = tool_input.get("command")
        commands = segments(command) if isinstance(command, str) else []
        return commands, _inside((word for words in commands for word in _changed(words)), base, root)
    path = tool_input.get(EDIT_TOOLS.get(str(payload.get("tool_name")), ""))
    return [], _inside([path] if isinstance(path, str) else [], base, root)


def _inside(paths: Iterable[str], base: str, root: str) -> List[str]:
    """Each path relative to the project folder; a path outside it is left out."""
    found = []
    for path in paths:
        relative = os.path.relpath(os.path.normpath(os.path.join(base, path)), root)
        if relative != os.pardir and not relative.startswith(os.pardir + os.sep):
            found.append(relative.replace(os.sep, "/"))
    return found


def _command(words: List[str]) -> List[str]:
    start = 0
    while start < len(words) and (words[start] in PREFIXES or _ASSIGNMENT.fullmatch(words[start])):
        start += 1
    return [os.path.basename(words[start])] + words[start + 1:] if start < len(words) else []


def _runs(words: List[str], pattern: str) -> bool:
    """Whether a command is the pattern's command and has the pattern's other words, in that order."""
    wanted = _command(pattern.split())
    if not wanted or wanted[0] != words[0]:
        return False
    rest = iter(words[1:])
    return all(any(_is_word(word, want) for word in rest) for want in wanted[1:])


def _is_word(word: str, wanted: str) -> bool:
    if word == wanted:
        return True
    other_forms = word.startswith((wanted + "-", wanted + "=")) or word == SHORT_FLAGS.get(wanted)
    return wanted.startswith("--") and other_forms


def _changed(words: List[str]) -> List[str]:
    """The words that name a file a command changes: where > sends its output, and what a writing command gets."""
    targets = [after for word, after in zip(words, words[1:]) if _is_operator(word) and ">" in word]
    if _writes(words):
        targets += [word for word in words[1:] if not word.startswith("-")]
    return targets


def _writes(words: List[str]) -> bool:
    name, rest = words[0], words[1:]
    if name in IN_PLACE_COMMANDS:
        return any(_IN_PLACE.match(word) for word in rest)
    if name == "git":
        return any(word in GIT_FILE_COMMANDS for word in rest)
    return name in FILE_COMMANDS


def _is_operator(word: str) -> bool:
    return bool(word) and set(word) <= set(OPERATOR_CHARS)


def _forbids(item: dict) -> List[dict]:
    enforce = item.get("enforce")
    forbid = enforce.get("forbid") if isinstance(enforce, dict) else None
    entries = forbid if isinstance(forbid, list) else []
    return [entry for entry in entries if isinstance(entry, dict) and isinstance(entry.get("pattern"), str)]


def _mode(item: dict) -> str:
    return str(item["enforce"].get("mode"))


def _id(item: dict) -> str:
    return str(item.get("id", ""))


def _reason(template: str, item: dict) -> str:
    from .render import sentence, source_text

    return template.format(
        id=_id(item),
        rule=sentence(item.get("rule")),
        why=sentence(item.get("why")),
        source=sentence("Source: " + source_text(item)),
    )


def _deny(reason: str) -> dict:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }
