from __future__ import annotations

from ..context import Context
from ..paths import MEMORY_FILE, RULES_DIR, Paths

PROTOCOL_START = (
    "When the user states a rule, decision, convention or constraint for this project (even in passing, and"
    " including ones that last only until something happens), record it at once with the Bash tool; the plugin"
    " runs it, and nothing may be chained to it:"
)
PROTOCOL_END = (
    "Leave out every line that does not apply, and never write a password, key or token value in any field."
    " Kept rules end in their id, like [R2]: change or end them only with nsit, never by editing their lines."
    " When one stops applying: nsit end <id> <reason>. nsit list shows them all."
)


def handle(payload: dict, ctx: Context) -> dict:
    from ..cli import REMEMBER_TEMPLATE

    text = "\n".join([_summary(ctx), PROTOCOL_START, REMEMBER_TEMPLATE, PROTOCOL_END])
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}


def _summary(ctx: Context) -> str:
    try:
        return summary(Paths(ctx.root))
    except Exception as error:
        from ..errorlog import log_error

        log_error(ctx, "SessionStart", error)
        return "never-say-it-twice could not read {} ({}).".format(MEMORY_FILE, type(error).__name__)


def summary(paths: Paths) -> str:
    from ..errors import StoreError
    from ..model import scope_of
    from ..secrets import Redactor
    from ..store import Store

    try:
        memory = Store(paths, Redactor()).load()
    except StoreError as error:
        return "never-say-it-twice: {}".format(error)
    except OSError as error:
        return "never-say-it-twice could not read {} ({}).".format(MEMORY_FILE, error.strerror or type(error).__name__)
    if not memory.items:
        return "never-say-it-twice: no rules kept yet for this project."
    total = len(memory.items)
    in_rules = sum(scope_of(item) == "paths" for item in memory.items)
    parts = []
    if total > in_rules:
        parts.append("{} in {}".format(total - in_rules, paths.rel(paths.claude_md())))
    if in_rules:
        parts.append("{} in {}/ (Claude Code loads those when you work on their paths)".format(in_rules, RULES_DIR))
    noun = "rule" if total == 1 else "rules"
    return "never-say-it-twice keeps {} {} for this project: {}. Full records: {}.".format(
        total, noun, ", ".join(parts), MEMORY_FILE
    )
