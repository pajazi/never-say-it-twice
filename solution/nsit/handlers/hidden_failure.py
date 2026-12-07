"""After a Bash command that exited with 0 while its output shows a failure: asks once for a lesson, as tool_failed."""
from __future__ import annotations

from typing import Optional

from ..context import Context
from . import hides_a_failure
from .tool_failed import lesson_hint


def handle(payload: dict, ctx: Context) -> Optional[dict]:
    return lesson_hint(ctx, "PostToolUse") if hides_a_failure(payload) else None
