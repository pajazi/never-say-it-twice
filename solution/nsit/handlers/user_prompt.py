from __future__ import annotations

from typing import List, Optional

from ..context import Context
from ..cues import rule_sentences
from ..paths import Paths
from ..pending import Pending

SEEMS = "never-say-it-twice: this message seems to state a project rule, decision or convention:"
RECORD = (
    "Before you answer, record each one that is a rule for this project, also a temporary one, with its own nsit"
    " remember (rule, why, who, quote; paths if it is about certain files or folders; until if the user said when it"
    " ends; same: <id> if it repeats a kept rule, replaces: <id> if it changes one). Skip what is only about the task"
    " at hand."
)


def handle(payload: dict, ctx: Context) -> Optional[dict]:
    pending = Pending(Paths(ctx.root))
    prompt = payload.get("prompt")
    sentences = rule_sentences(prompt) if isinstance(prompt, str) else []
    if not sentences:
        pending.clear()
        return None
    pending.mark(ctx.session_id)
    return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": reminder(sentences)}}


def reminder(sentences: List[str]) -> str:
    return "\n".join([SEEMS] + ['- "{}"'.format(sentence) for sentence in sentences] + [RECORD])
