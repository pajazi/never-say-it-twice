"""Hands Claude the rules of a folder with the first edit it makes there in a session.

Claude Code loads a path-scoped rules file once a matching file was read. A file written without reading its
neighbours would never see the rule. This stops nothing: the rule goes along with the edit, once per session.
"""
from __future__ import annotations

import json
from typing import List, Optional

from .context import Context
from .fsio import read_text
from .globs import covers
from .paths import Paths
from .pending import Reminded
from .targets import EDIT_TOOLS, glob_from, project_folders, tool_call
from .usage import Used

APPLIES = "never-say-it-twice: [{}] applies to this file: {} Why: {}"
SHOWN = "edit:{}"


def rules_for_edit(payload: dict, ctx: Context) -> Optional[dict]:
    """The PreToolUse answer that adds the rules for the edited file to Claude's context, or None."""
    if payload.get("tool_name") not in EDIT_TOOLS:
        return None
    paths = Paths(ctx.root)
    root = str(ctx.root)
    _, edited = tool_call(payload, root)
    folders = project_folders(root)
    shown = Reminded(paths)
    due = [
        item for item in scoped_rules(paths)
        if not shown.is_set(ctx.session_id, SHOWN.format(item["id"]))
        and any(covers(glob_from(glob, folders), path) for glob in item["applies_to"]["paths"] for path in edited)
    ]
    if not due:
        return None
    from .render import sentence
    from .secrets import Redactor

    for item in due:
        shown.mark(ctx.session_id, SHOWN.format(item["id"]))
    Used(paths).mark([item["id"] for item in due], ctx.today)
    lines = [APPLIES.format(item["id"], sentence(item.get("rule")), sentence(item.get("why"))) for item in due]
    text = Redactor.for_project(ctx.root).redact("\n".join(lines))
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text}}


def scoped_rules(paths: Paths) -> List[dict]:
    """The active items that apply to certain paths and stop nothing themselves, read straight from memory.json."""
    try:
        items = json.loads(read_text(paths.memory_file)).get("items")
    except (ValueError, OSError, AttributeError):
        return []
    return [item for item in items if _is_scoped(item)] if isinstance(items, list) else []


def _is_scoped(item: object) -> bool:
    if not isinstance(item, dict) or not isinstance(item.get("id"), str) or item.get("enforce"):
        return False
    applies = item.get("applies_to")
    globs = applies.get("paths") if isinstance(applies, dict) else None
    return isinstance(globs, list) and bool(globs) and all(isinstance(glob, str) for glob in globs)
