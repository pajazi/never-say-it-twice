"""Stops a tool call that an active rule forbids, and brings up a lesson before its command runs.

It reads the words of a command, it is no shell parser.
"""
from __future__ import annotations

import json
import re
from typing import Dict, Iterable, List, Optional, Tuple

from .context import Context
from .fsio import read_text
from .globs import covers
from .paths import Paths
from .pending import Reminded
from .shellwords import named_command, subcommand_at
from .targets import glob_from, project_folders, tool_call
from .usage import Used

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
LESSON = (
    "never-say-it-twice: before this, check [{id}] {rule} Why: {why} If this command already follows the lesson, run it"
    " again and it will go through."
)
SHORT_FLAGS = {"--force": "-f"}
COMMIT_SHORT_FLAGS = dict(SHORT_FLAGS, **{"--no-verify": "-n"})
SUBCOMMAND_TOOLS = frozenset({"git", "docker", "kubectl", "gh", "cargo", "go", "terraform", "helm"})
OTHER_NAMES = {"python3": "python", "pip3": "pip"}
SHORT_WORDS = {"npm": {"i": "install", "t": "test"}}
DRY_RUN = {"make": frozenset({"-n", "--dry-run", "--just-print"})}
_SHORT_FLAGS = re.compile(r"-[A-Za-z]+")


def decide(payload: dict, ctx: Context) -> Optional[dict]:
    """The PreToolUse answer that denies a call an active rule forbids or a lesson is about, or None.

    A call that is let through may carry the rules of the folder it edits. An error is logged, never raised.
    """
    try:
        denied = _decide(payload, ctx)
        if denied is not None:
            return denied
        from .nearby import rules_for_edit

        return rules_for_edit(payload, ctx)
    except Exception as error:
        from .errorlog import log_error

        log_error(ctx, "PreToolUse", error)
        return None


def _decide(payload: dict, ctx: Context) -> Optional[dict]:
    paths = Paths(ctx.root)
    items = guarded_items(paths)
    broken = broken_rules(payload, items, str(ctx.root))
    blocking = [item for item in broken if _mode(item) != "remind"]
    if blocking:
        from .service import MemoryService

        service = MemoryService.for_context(ctx)
        service.blocked(_id(blocking[0]))
        return _deny(service.redactor.redact(_reason(BLOCKED, blocking[0])))
    reminded = Reminded(paths)
    lessons = lessons_before(payload, items, str(ctx.root))
    due = [
        (template, item) for template, found in ((REMIND, broken), (LESSON, lessons)) for item in found
        if not reminded.is_set(ctx.session_id, _id(item))
    ]
    if not due:
        return None
    from .secrets import Redactor

    for _, item in due:
        reminded.mark(ctx.session_id, _id(item))
    Used(paths).mark([_id(item) for _, item in due], ctx.today)
    return _deny(Redactor.for_project(ctx.root).redact("\n".join(_reason(template, item) for template, item in due)))


def guarded_items(paths: Paths) -> List[dict]:
    """The active items that forbid something or are a lesson about a command, read straight from memory.json.

    None when it is missing or broken.
    """
    try:
        items = json.loads(read_text(paths.memory_file)).get("items")
    except (ValueError, OSError, AttributeError):
        return []
    kept = [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []
    return [item for item in kept if _forbids(item) or _lesson_commands(item)]


def broken_rules(payload: dict, items: Iterable[dict], root: str) -> List[dict]:
    """The items with a forbid entry that this tool call matches."""
    commands, paths = tool_call(payload, root)
    folders = project_folders(root)
    return [item for item in items if any(_matches(entry, commands, paths, folders) for entry in _forbids(item))]


def lessons_before(payload: dict, items: Iterable[dict], root: str) -> List[dict]:
    """The lessons about a command this Bash call runs, matched as a run forbid is."""
    commands, _ = tool_call(payload, root)
    return [
        item for item in items
        if any(_runs(words, wanted) for wanted in map(_wanted, _lesson_commands(item)) for words in commands)
    ]


def _matches(entry: dict, commands: List[List[str]], paths: List[str], folders: Tuple[str, str]) -> bool:
    if entry.get("action") == "run":
        wanted = _wanted(entry["pattern"])
        return any(_runs(words, wanted) for words in commands)
    glob = glob_from(entry["pattern"], folders)
    return any(covers(glob, path) for path in paths)


def _wanted(pattern: str) -> List[str]:
    """The command a forbid or a lesson names, read as a typed one is and under its everyday name."""
    return _everyday(named_command(pattern))


def _runs(words: List[str], wanted: List[str]) -> bool:
    """Whether a command is the wanted command and has its other words, in that order.

    For a tool with subcommands the second wanted word, when it is no flag, has to be the subcommand: git push is
    not seen in git stash push. For any other command it may come anywhere before a bare --: make build deploy runs
    make deploy, npm test -- -t install does not run npm install. A dry run runs nothing: make -n deploy.
    """
    words = _everyday(words)
    if not wanted or wanted[0] != words[0] or DRY_RUN.get(words[0], frozenset()) & set(words):
        return False
    if len(wanted) > 1 and not wanted[1].startswith("-") and not _names(words, wanted[1]):
        return False
    commits = words[0] == "git" and subcommand_at(words, ("commit",)) is not None
    short_flags = COMMIT_SHORT_FLAGS if commits else SHORT_FLAGS
    rest = iter(words[1:])
    return all(any(_is_word(word, want, short_flags) for word in rest) for want in wanted[1:])


def _everyday(words: List[str]) -> List[str]:
    """The command under one name for its everyday spellings: python3 is python, npm i is npm install."""
    if not words:
        return []
    name = OTHER_NAMES.get(words[0], words[0])
    short = SHORT_WORDS.get(name, {})
    return [name] + [short.get(word, word) for word in words[1:]]


def _names(words: List[str], word: str) -> bool:
    """Whether the command has that word as its subcommand or, without subcommands, anywhere before a bare --."""
    if words[0] in SUBCOMMAND_TOOLS:
        return subcommand_at(words, (word,)) is not None
    return word in words[1:words.index("--") if "--" in words else len(words)]


def _is_word(word: str, wanted: str, short_flags: Dict[str, str]) -> bool:
    """A flag also stands for its other forms: -f and -fu for --force, as --force-with-lease and --force=x do.

    Which short flag is which long one depends on the command: -n is --no-verify for git commit only.
    """
    wanted = next((long for long, short in short_flags.items() if short == wanted), wanted)
    if word == wanted:
        return True
    if not wanted.startswith("--"):
        return False
    short = short_flags.get(wanted)
    bundled = short is not None and _SHORT_FLAGS.fullmatch(word) is not None and short[1] in word
    return bundled or word.startswith((wanted + "-", wanted + "="))


def _forbids(item: dict) -> List[dict]:
    enforce = item.get("enforce")
    forbid = enforce.get("forbid") if isinstance(enforce, dict) else None
    entries = forbid if isinstance(forbid, list) else []
    return [entry for entry in entries if isinstance(entry, dict) and isinstance(entry.get("pattern"), str)]


def _lesson_commands(item: dict) -> List[str]:
    """The commands of a lesson that forbids nothing: it is brought up once per session before one of them runs."""
    applies = item.get("applies_to")
    commands = applies.get("commands") if isinstance(applies, dict) else None
    if item.get("kind") != "lesson" or _forbids(item) or not isinstance(commands, list):
        return []
    return [command for command in commands if isinstance(command, str)]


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
