from __future__ import annotations

from typing import List, Optional

from ..context import Context
from ..cues import rule_sentences
from ..paths import Paths
from ..pending import RULE, Pending
from .ended import ended_text, expire

SEEMS = "never-say-it-twice: this message seems to state a project rule, decision or convention:"
RECORD = (
    "Before you answer, record each one that is a rule for this project, also a temporary one, with its own nsit"
    " remember (rule, why, who, quote; paths if it is about certain files or folders; until if the user said when it"
    " ends; forbid if it bans a command or editing certain files, so the plugin stops it next time; same: <id> if it"
    " repeats a kept rule, replaces: <id> if it changes one). Skip what is only about the task at hand."
)
ENDED = "never-say-it-twice: these rules just ended and no longer apply:"


def handle(payload: dict, ctx: Context) -> Optional[dict]:
    ended = expire(ctx, "UserPromptSubmit")
    pending = Pending(Paths(ctx.root))
    prompt = payload.get("prompt")
    sentences = rule_sentences(prompt) if isinstance(prompt, str) else []
    if sentences:
        pending.mark(ctx.session_id, RULE)
    else:
        pending.clear()
    lines = ([ENDED + " " + ended_text(ended)] if ended else []) + ([reminder(sentences)] if sentences else [])
    if not lines:
        return None
    return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "\n".join(lines)}}


def reminder(sentences: List[str]) -> str:
    return "\n".join([SEEMS] + ['- "{}"'.format(sentence) for sentence in sentences] + [RECORD])
