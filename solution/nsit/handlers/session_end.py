"""Ends the rules that were only for the session, so the next one does not load them from CLAUDE.md."""
from __future__ import annotations

from dataclasses import replace

from ..context import Context
from .ended import expire


def handle(payload: dict, ctx: Context) -> None:
    expire(replace(ctx, session_over=True), "SessionEnd")
