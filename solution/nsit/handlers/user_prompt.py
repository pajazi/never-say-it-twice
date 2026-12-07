from __future__ import annotations

from typing import List, Optional

from ..context import Context
from ..cues import broken_again, rule_sentences, stated_rules
from ..paths import Paths
from ..pending import Pending
from .ended import ended_text, expire

SEEMS = "never-say-it-twice: this message seems to state a project rule, decision or convention:"
RECORD = (
    "Before you answer, record each one that is a rule for this project, also a temporary one, with its own nsit"
    " remember (rule, why, who, quote; paths if it is about certain files or folders; until if the user said when it"
    " ends; forbid if it bans a command or editing certain files, so the plugin stops it next time; same: <id> if it"
    " repeats a kept rule, replaces: <id> if it changes one). Skip what is only about the task at hand."
)
BROKEN_AGAIN = (
    "The user says a rule was broken again: give it a forbid line (forbid: run <the command>, or forbid: edit <the"
    " files>) so that the plugin blocks it from now on; use same: <id> if the rule is already kept."
)
ENDED = "never-say-it-twice: these rules just ended and no longer apply:"


def handle(payload: dict, ctx: Context) -> Optional[dict]:
    """Reminds Claude of every sentence with a cue; Stop only waits for those that state a rule firmly."""
    ended = expire(ctx, "UserPromptSubmit")
    pending = Pending(Paths(ctx.root))
    prompt = payload.get("prompt") if isinstance(payload.get("prompt"), str) else ""
    sentences = rule_sentences(prompt)
    stated = stated_rules(prompt)
    again = broken_again(prompt)
    if not stated:
        pending.clear()
    if stated or again:
        pending.stated(ctx.session_id, stated, again)
    lines = ([ENDED + " " + ended_text(ended)] if ended else []) + ([reminder(sentences, again)] if sentences else [])
    if not lines:
        return None
    return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "\n".join(lines)}}


def reminder(sentences: List[str], again: bool = False) -> str:
    quoted = ['- "{}"'.format(sentence) for sentence in sentences]
    return "\n".join([SEEMS] + quoted + [RECORD + (" " + BROKEN_AGAIN if again else "")])
