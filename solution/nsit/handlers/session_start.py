from __future__ import annotations

from typing import List, Sequence

from ..context import Context
from ..paths import MEMORY_FILE, RULES_DIR, Paths
from .ended import MAX_NAMED, ended_text, expire, named, written_back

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
    " Without a Bash tool, write the block as plain text at the very end of your reply, with --text after remember"
    " (nsit remember --text <<'EOF' ... EOF); the plugin reads it from there."
)
ENDED = "Ended since the last session; they no longer apply, even if an instruction file still shows them:"
MANUAL = "The plugin cannot check when these end; once it has happened, run nsit end <id> <reason>:"
WRITTEN_BACK = (
    "never-say-it-twice wrote its rules back to {0}: they were missing or had been changed by hand. Read {0} now;"
    " what they say applies."
)
DAMAGED = (
    "{} has {}: until that stray marker line is removed, never-say-it-twice writes no instruction file and nsit saves"
    " nothing. Tell the user to remove it."
)
NO_RULES = "never-say-it-twice: no rules kept yet for this project."
NONE_ON_RECORD = "never-say-it-twice: {} holds no rules for this project."
KEEPS = "never-say-it-twice keeps {} {} for this project: {}. Full records: {}."
ON_RECORD = "never-say-it-twice has {} {} on record for this project in {}; nsit list prints every rule."
UNRECORDED = (
    " The instruction files show {} {} that memory.json has no record of: kept as written, and taken on record once"
    " nsit is given the id (same, replaces or nsit end)."
)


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
    """The summary line; under it what just ended, what was written back, and what only the user can end."""
    from ..errors import StoreError
    from ..secrets import Redactor
    from ..store import Store

    paths = Paths(ctx.root)
    ended = expire(ctx, "SessionStart")
    written = written_back(ctx, "SessionStart")
    try:
        memory = Store(paths, Redactor()).load()
    except StoreError as error:
        return ["never-say-it-twice: {}".format(error)]
    except OSError as error:
        reason = error.strerror or type(error).__name__
        return ["never-say-it-twice could not read {} ({}).".format(MEMORY_FILE, reason)]
    damaged = damaged_notes(paths)
    lines = [summary(paths, memory.items, bool(damaged), unrecorded(paths, memory.items + memory.archive))]
    lines += [ENDED + " " + ended_text(ended)] if ended else []
    lines += [WRITTEN_BACK.format(_names(written))] if written else []
    return lines + damaged + manual_note(ctx, memory.items)


def summary(paths: Paths, items: Sequence[dict], damaged: bool = False, unrecorded: int = 0) -> str:
    """How many rules are kept and where, then how many lines the kept files show without a record.

    With a damaged block it only says that the rules are on record: the files may not show them.
    """
    from ..model import in_rules_file

    total = len(items)
    noun = "rule" if total == 1 else "rules"
    more = UNRECORDED.format(unrecorded, "line" if unrecorded == 1 else "lines") if unrecorded else ""
    if not items:
        return (NONE_ON_RECORD.format(MEMORY_FILE) if unrecorded else NO_RULES) + more
    if damaged:
        return ON_RECORD.format(total, noun, MEMORY_FILE) + more
    in_rules = sum(in_rules_file(item) for item in items)
    parts = []
    if total > in_rules:
        parts.append("{} in {}".format(total - in_rules, paths.rel(paths.claude_md())))
    if in_rules:
        parts.append("{} in {}/ (Claude Code loads those when you work on their paths)".format(in_rules, RULES_DIR))
    return KEEPS.format(total, noun, ", ".join(parts), MEMORY_FILE) + more


def unrecorded(paths: Paths, entries: Sequence[dict]) -> int:
    """How many lines the kept files show under an id that memory.json has no record of."""
    from ..instructions import InstructionFiles
    from ..secrets import Redactor

    return sum(len(ids) for _, ids in InstructionFiles(paths, Redactor()).unknown_ids(entries))


def damaged_notes(paths: Paths) -> List[str]:
    """One line for each CLAUDE.md whose markers do not pair up: nothing is written there until that is repaired."""
    from ..blocks import find_blocks
    from ..fsio import read_text

    notes = []
    for path in paths.claude_mds:
        try:
            find_blocks(read_text(path))
        except ValueError as problem:
            notes.append(DAMAGED.format(paths.rel(path), problem))
        except OSError:
            continue
    return notes


def manual_note(ctx: Context, items: Sequence[dict]) -> List[str]:
    """The rules whose end only the user can see: the plugin cannot end them by itself."""
    manual = [item for item in items if (item.get("until") or {}).get("type") == "manual"]
    if not manual:
        return []
    from ..render import until_phrase
    from ..secrets import Redactor

    redact = Redactor.for_project(ctx.root).redact
    ends = ["{} ({}).".format(item.get("id", ""), redact(until_phrase(item))) for item in manual]
    return [MANUAL + " " + named(ends)]


def _names(files: Sequence[str]) -> str:
    more = len(files) - MAX_NAMED
    return ", ".join(files[:MAX_NAMED]) + (" and {} more".format(more) if more > 0 else "")
