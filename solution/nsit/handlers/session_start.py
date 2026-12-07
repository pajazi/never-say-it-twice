from __future__ import annotations

from typing import List, Sequence

from ..context import Context
from ..paths import MEMORY_FILE, RULES_DIR, Paths
from .ended import ended_text, expire, written_back

PROTOCOL_START = (
    "When the user states a rule, decision, convention or constraint for this project (even in passing, and"
    " including ones that last only until something happens), record it at once with the Bash tool; the plugin"
    " runs it, and nothing may be chained to it:"
)
PROTOCOL_END = (
    "Leave out every line that does not apply, and never write a password, key or token value in any field."
    " Kept rules end in their id, like [R2]: change or end them only with nsit, never by editing their lines."
    " When one stops applying: nsit end <id> <reason>. nsit list shows them all."
    " A rule with a forbid line is enforced: the plugin stops that command or edit before it runs."
    " When a command fails for a reason a later session would hit again, record the fix the same way with a"
    " kind: lesson line."
)
ENDED = "Ended since the last session; they no longer apply, even if an instruction file still shows them:"
MANUAL = "The plugin cannot check when these end; once it has happened, run nsit end <id> <reason>:"
MISSING = "The paths of these no longer exist; end them, or record them again with the new path and replaces: <id>:"
WRITTEN_BACK = (
    "never-say-it-twice wrote its rules back to {0}: they were missing or had been changed by hand. Read {0} now;"
    " what they say applies."
)
STALE = (
    "These lines of {} name a path that is not in the project any more; tell the user and propose the fix (the new"
    " path, or removing the line; a line that ends in an id such as [R2] is changed with nsit: record it again with"
    " replaces: <id>, or nsit end <id> <reason>):"
)
MAX_STALE = 5


def handle(payload: dict, ctx: Context) -> dict:
    from ..cli import REMEMBER_TEMPLATE

    text = "\n".join(_report(ctx) + [PROTOCOL_START, REMEMBER_TEMPLATE, PROTOCOL_END])
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}


def _report(ctx: Context) -> List[str]:
    try:
        return report(ctx)
    except Exception as error:
        from ..errorlog import log_error

        log_error(ctx, "SessionStart", error)
        return ["never-say-it-twice could not read {} ({}).".format(MEMORY_FILE, type(error).__name__)]


def report(ctx: Context) -> List[str]:
    """The summary line; under it what just ended, what was written back, and what the user has to end or fix."""
    from ..errors import StoreError
    from ..secrets import Redactor
    from ..store import Store

    paths = Paths(ctx.root)
    ended = expire(ctx, "SessionStart")
    written = written_back(ctx, "SessionStart")
    try:
        items = Store(paths, Redactor()).load().items
    except StoreError as error:
        return ["never-say-it-twice: {}".format(error)]
    except OSError as error:
        return ["never-say-it-twice could not read {} ({}).".format(MEMORY_FILE, error.strerror or type(error).__name__)]
    lines = [summary(paths, items)] + ([ENDED + " " + ended_text(ended)] if ended else [])
    lines += [WRITTEN_BACK.format(", ".join(written))] if written else []
    return lines + notes(ctx, items) + stale_note(ctx, paths)


def summary(paths: Paths, items: Sequence[dict]) -> str:
    from ..model import scope_of

    if not items:
        return "never-say-it-twice: no rules kept yet for this project."
    total = len(items)
    in_rules = sum(scope_of(item) == "paths" for item in items)
    parts = []
    if total > in_rules:
        parts.append("{} in {}".format(total - in_rules, paths.rel(paths.claude_md())))
    if in_rules:
        parts.append("{} in {}/ (Claude Code loads those when you work on their paths)".format(in_rules, RULES_DIR))
    noun = "rule" if total == 1 else "rules"
    return "never-say-it-twice keeps {} {} for this project: {}. Full records: {}.".format(
        total, noun, ", ".join(parts), MEMORY_FILE
    )


def notes(ctx: Context, items: Sequence[dict]) -> List[str]:
    """What the plugin cannot end by itself: rules whose end only the user can see, and rules whose paths are gone."""
    from ..globs import missing_paths
    from ..render import until_phrase

    manual = [(item, until_phrase(item)) for item in items if (item.get("until") or {}).get("type") == "manual"]
    paths = [(item, (item.get("applies_to") or {}).get("paths") or []) for item in items]
    missing = [(item, ", ".join(missing_paths(globs, ctx.root))) for item, globs in paths]
    groups = [(MANUAL, manual), (MISSING, [entry for entry in missing if entry[1]])]
    if not any(entries for _, entries in groups):
        return []
    from ..secrets import Redactor

    redact = Redactor.for_project(ctx.root).redact
    return [
        " ".join([lead] + ["{} ({}).".format(item.get("id", ""), redact(text)) for item, text in entries])
        for lead, entries in groups if entries
    ]


def stale_note(ctx: Context, paths: Paths) -> List[str]:
    """The lines of the chosen CLAUDE.md that name a path the project no longer has, the plugin's block included."""
    from ..fsio import read_text
    from ..stale import stale_paths

    claude_md = paths.claude_md()
    try:
        found = stale_paths(read_text(claude_md), ctx.root)[:MAX_STALE]
    except OSError:
        return []
    if not found:
        return []
    from ..secrets import Redactor

    redact = Redactor.for_project(ctx.root).redact
    named = ["line {} ({}).".format(number, redact(path)) for number, path in found]
    return [" ".join([STALE.format(paths.rel(claude_md))] + named)]
