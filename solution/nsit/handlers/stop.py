from __future__ import annotations

from typing import List, Optional

from ..context import Context
from ..paths import Paths
from ..pending import ASKED, BROKEN_AGAIN, FAILED, Pending

AS_TEXT = (
    "(without a Bash tool: write it as text at the very end of your reply, starting nsit remember --text <<'EOF')"
)
STOP_REASON = (
    "never-say-it-twice: the user's last message seems to state a project rule, decision or convention, and nothing"
    " was recorded with nsit remember. If it does, record it now " + AS_TEXT + ", with same: <id> if it repeats a kept"
    " rule. If it is only about the task at hand, do nothing."
)
SOME_RECORDED = (
    "never-say-it-twice: the user's last message had {} sentences that read like a rule, decision or convention, and"
    " {} {} recorded. If another one is a rule for this project, also one that only holds for this session or until"
    " something happens, record it now " + AS_TEXT + " with its own nsit remember. If the rest is only about the task"
    " at hand, do nothing."
)
FAILED_REASON = (
    "never-say-it-twice: a command failed in this session and no lesson was recorded. If its cause is something a later"
    " session in this project would hit again, record it now with nsit remember and a kind: lesson line (rule, why,"
    " commands or paths, quote). If it was only a bug in code being written, a typo or unfinished work, do nothing."
)
UNENFORCED = (
    "never-say-it-twice: the user said this rule was broken again, and [{0}] is kept without a block. If it bans a"
    " command or editing some files, add the block now: nsit remember with same: {0}, the rule and why as before, and"
    " forbid: run <the command> or forbid: edit <the files>. If it bans something else, do nothing."
)
TIDY_REASON = (
    "never-say-it-twice: before you finish, tidy the project instructions. The user accepts these edits: make them now"
    " with the Edit tool (use nsit for a line that ends in an id). Leave a line alone if the finding is wrong."
)
NOT_SAVED = "The nsit block in your reply was not saved: "
TOO_MANY = "only {} blocks are read from one reply; write the others again in your next one"
ANSWER_AGAIN = (
    "Then give your complete answer to the user's request again as your final message, since your reply to this note"
    " replaces the earlier one: unchanged if nothing was recorded or changed, otherwise with one added line saying"
    " what was."
)
MAX_FINDINGS = 5
MAX_TEXT_BLOCKS = 5


def handle(payload: dict, ctx: Context) -> Optional[dict]:
    """Blocks once for what the session still has open or for a text block nsit refused; the reply is never blocked.

    The nsit remember --text blocks that end Claude's message are run at every Stop.
    """
    paths = Paths(ctx.root)
    pending = Pending(paths)
    session = ctx.session_id
    asked = pending.is_set(session, ASKED)
    not_saved = run_text_blocks(payload, ctx)
    if payload.get("stop_hook_active"):
        if asked:
            pending.clear()
        return None
    reasons = rule_reason(*pending.counts(session))
    if pending.is_set(session, FAILED):
        reasons.append(FAILED_REASON)
    reasons += unenforced_reason(pending, paths, session)
    if reasons or not asked:
        reasons += [NOT_SAVED + text for text in not_saved]
    if reasons or asked:
        pending.clear()
    if reasons:
        pending.mark(session, ASKED)
    reasons += tidy_reason(ctx, paths)
    return {"decision": "block", "reason": "\n".join(reasons + [ANSWER_AGAIN])} if reasons else None


def rule_reason(stated: int, recorded: int) -> List[str]:
    """What to say when the last prompt had more sentences that read like a rule than were recorded since."""
    if recorded >= stated:
        return []
    return [SOME_RECORDED.format(stated, recorded, "was" if recorded == 1 else "were") if recorded else STOP_REASON]


def unenforced_reason(pending: Pending, paths: Paths, session: str) -> List[str]:
    """What to say when the prompt complained that a rule was broken again and a rule saved since has no block.

    A rule that only warns once per session did not stop what the user complains about, so it counts as well.
    """
    saved = pending.saved(session) if pending.is_set(session, BROKEN_AGAIN) else []
    if not saved:
        return []
    from ..errors import StoreError
    from ..secrets import Redactor
    from ..store import Store

    try:
        items = Store(paths, Redactor()).load().items
    except (StoreError, OSError):
        return []
    rules = (item for item in items if item.get("id") in saved and item.get("kind") == "rule")
    return [UNENFORCED.format(item["id"]) for item in rules if (item.get("enforce") or {}).get("mode") != "block"][:1]


def run_text_blocks(payload: dict, ctx: Context) -> List[str]:
    """Runs the nsit remember --text blocks that end Claude's last message, as if typed in Bash.

    Returns the error text of each block that was not saved, on one line.
    """
    message = payload.get("last_assistant_message")
    if not isinstance(message, str) or "nsit remember --text" not in message:
        return []
    from ..command import CommandError, parse_bash, text_blocks
    from ..service import failure
    from .pre_tool_use import run_call

    blocks = text_blocks(message)
    not_saved: List[str] = []
    for block in blocks[:MAX_TEXT_BLOCKS]:
        try:
            result = run_call(parse_bash(block), ctx, "Stop")
        except CommandError as error:
            result = failure(str(error))
        if result.code != 0:
            not_saved.append(" ".join(result.text.split()))
    return not_saved + ([TOO_MANY.format(MAX_TEXT_BLOCKS)] if len(blocks) > MAX_TEXT_BLOCKS else [])


def tidy_reason(ctx: Context, paths: Paths) -> List[str]:
    """The tidy reason with the findings never raised before; none, and a line in errors.log, when that fails.

    A project with neither a CLAUDE.md nor a memory.json has nothing to tidy, and nothing is read or written for it.
    """
    try:
        if not (paths.claude_md().exists() or paths.memory_file.exists()):
            return []
        from ..tidy import new_findings

        found = new_findings(ctx, paths, MAX_FINDINGS)
    except Exception as error:
        from ..errorlog import log_error

        log_error(ctx, "Stop", error)
        return []
    return ["\n".join([TIDY_REASON] + ["- " + text for text in found])] if found else []
