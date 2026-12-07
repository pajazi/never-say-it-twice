from __future__ import annotations

import re
from typing import Iterable, List, Sequence

from .memory import Memory
from .model import SCOPES
from .paths import MEMORY_FILE

SECTION_START = (
    "<!-- never-say-it-twice:start - kept by the never-say-it-twice plugin; change these with nsit, not by hand -->"
)
SECTION_END = "<!-- never-say-it-twice:end -->"
SECTION_TITLE = "## Agreed rules and lessons"
RULES_NOTE = (
    "<!-- Kept by the never-say-it-twice plugin; full records in " + MEMORY_FILE + ". "
    "Change these with nsit, not by hand. -->"
)
CODE_SPAN = re.compile(r"(`[^`\n]*`)")
AT_PATH = re.compile(r"(?<![^\s\ufeff])@[^\s`\ufeff]+")
AT_IN_CODE = re.compile(r"([\s\ufeff])@")


def sentence(text: object) -> str:
    body = " ".join(str(text or "").split()).rstrip(" .,;:")
    if not body or body[-1] in "!?":
        return body
    return body + "."


def short_rule(item: dict, limit: int = 80) -> str:
    """The rule for a mention inside a sentence: no period at its end, cut to limit characters."""
    return " ".join(str(item.get("rule") or "").split()).rstrip(" .")[:limit].rstrip()


def where_text(item: dict) -> str:
    applies = item.get("applies_to") or {}
    paths, commands, tasks = (applies.get(scope) or [] for scope in SCOPES)
    parts = [
        ", ".join(paths),
        "before " + ", ".join("`{}`".format(command) for command in commands) if commands else "",
        "tasks about " + ", ".join(tasks) if tasks else "",
    ]
    return "; ".join(part for part in parts if part) or "whole project"


def until_phrase(item: dict) -> str:
    """The end condition without "until"; a session is named by its day, so no later session takes it for its own."""
    until = item.get("until") or {}
    day = str((item.get("source") or {}).get("recorded") or "")[:10]
    if until.get("type") == "session" and day:
        return "the end of the session of " + day
    text = " ".join(str(until.get("text") or until.get("value") or "").split())
    return text[len("until "):] if text.lower().startswith("until ") else text


def source_text(item: dict) -> str:
    source = item.get("source") or {}
    return ", ".join(str(source[key]) for key in ("who", "how", "when") if source.get(key))


def enforced_text(item: dict) -> str:
    """What the plugin stops for this item, as "the plugin blocks `git push --force`"; "" when it stops nothing."""
    enforce = item.get("enforce") or {}
    forms = {"run": "`{}`", "edit": "edits to {}"}
    stopped = [
        forms.get(entry.get("action"), "{}").format(str(entry.get("pattern", "")).replace("`", "'"))
        for entry in enforce.get("forbid") or []
    ]
    if not stopped:
        return ""
    does = "warns once per session before" if enforce.get("mode") == "remind" else "blocks"
    return "the plugin {} {}".format(does, ", ".join(stopped))


def item_line(item: dict) -> str:
    where = sentence("Applies to: " + where_text(item))
    parts = [sentence(item.get("rule")), "Why: " + sentence(item.get("why")), where]
    if item.get("until"):
        parts.append(sentence("Until: " + until_phrase(item)))
    if enforced_text(item):
        parts.append(sentence("Enforced: " + enforced_text(item)))
    parts += [sentence("Source: " + source_text(item)), "[{}]".format(item.get("id", ""))]
    line = _no_imports("- " + " ".join(" ".join(parts).split()))
    return line.replace("<!--", "<! --").replace("-->", "-- >")


def claude_section(items: Sequence[dict], imports: Sequence[str] = (), carried: Sequence[str] = ()) -> str:
    """The marked block: carried lines (of ids memory.json has no record of) stay as they are, above the items."""
    lines = list(carried) + [item_line(item) for item in items]
    if not lines:
        return ""
    head = [SECTION_START] + list(imports) + ([""] if imports else []) + [SECTION_TITLE, ""]
    return "\n".join(head + lines + [SECTION_END])


def imports_section(imports: Sequence[str]) -> str:
    return "\n".join([SECTION_START] + list(imports) + [SECTION_END])


def rules_file(paths: Sequence[str], items: Iterable[dict], carried: Sequence[str] = ()) -> str:
    globs = sorted(set(paths))
    head = ["---", "paths:"] + ['  - "{}"'.format(_yaml_escape(glob)) for glob in globs] + ["---"]
    title = [RULES_NOTE, _no_imports("# Rules for " + ", ".join(globs)), ""]
    return "\n".join(head + title + list(carried) + [item_line(item) for item in items]) + "\n"


def list_text(memory: Memory, show_all: bool = False) -> str:
    items, archived = memory.items, memory.archive
    if items:
        lines = ["Active ({}):".format(len(items))] + [_active_line(item) for item in items]
    else:
        lines = ["No active rules or lessons."]
    if archived and show_all:
        lines += ["", "Ended or replaced ({}):".format(len(archived))] + [_archived_line(item) for item in archived]
    elif archived:
        lines.append("{} ended or replaced; nsit list --all shows them.".format(len(archived)))
    return "\n".join(lines)


def _active_line(item: dict) -> str:
    details: List[str] = ["applies to: " + where_text(item)]
    if item.get("until"):
        details.append("until " + until_phrase(item))
    if enforced_text(item):
        details.append("enforced: " + enforced_text(item))
    details.append("kept in: " + str(item.get("lives_in", "")))
    return "{}  {}  ({})".format(item.get("id", ""), sentence(item.get("rule")), "; ".join(details))


def _archived_line(item: dict) -> str:
    ended = item.get("ended") or {}
    status = item.get("status", "ended")
    return "{}  {}  ({} {}: {})".format(
        item.get("id", ""), sentence(item.get("rule")), status, ended.get("when", ""), sentence(ended.get("why"))
    )


def _yaml_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _no_imports(text: str) -> str:
    """Claude Code imports the file behind an @path that follows whitespace, even in a code span; none is left so."""
    parts = CODE_SPAN.split(text)
    for index, part in enumerate(parts):
        if index % 2:
            parts[index] = AT_IN_CODE.sub(r"`\1`@", part)
        else:
            parts[index] = AT_PATH.sub(_code_span, part.replace("`", "'"))
    return "".join(parts)


def _code_span(match: re.Match) -> str:
    word = match.group(0)
    core = word.rstrip(".,;:!?)")
    return "`" + core + "`" + word[len(core):]
