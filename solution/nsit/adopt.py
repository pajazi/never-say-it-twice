"""A record for a line the kept files still show while memory.json has none: the file was lost, or is older."""
from __future__ import annotations

import re
from typing import Callable, Dict, List, Optional, Tuple

from .conditions import UNTIL_TEXT, parse_until
from .context import Context
from .errors import InputError
from .model import DAY, FOUND_HOW, OWN_HOW, placement, redact_written
from .secrets import REDACTED

WHOLE_PROJECT = "whole project"
_BULLET = re.compile(r"^\s*[-*]\s+")
_LABEL = re.compile(r"\s+(Why|Applies to|Until|Enforced|Source):\s+")
_TASKS = re.compile(r"(?:^|; )tasks about (.+)$")
_COMMANDS = re.compile(r"(?:^|; )before ((?:`[^`]+`(?:, )?)+)$")
_CODE = re.compile(r"`([^`]+)`")
Redact = Callable[[str], str]


def adopted(item_id: str, line: str, ctx: Context, redact: Redact) -> dict:
    """The item a kept line stands for: its rule and why, where it applies, when it ends, who said it and when.

    What the plugin stopped for it is not read back. A scope that reads as a secret today would match nothing, so
    it is not taken on, and such an end is one the plugin cannot check; the text people wrote is redacted.
    """
    rule, said = _parts(line)
    paths, commands, tasks = (_not_secret(scope, redact) for scope in _scopes(said.get("Applies to", "")))
    who, when = _source(said.get("Source", ""))
    item = {
        "id": item_id,
        "kind": "lesson" if item_id.startswith("L") else "rule",
        "rule": rule,
        "why": said.get("Why", ""),
        "applies_to": {"paths": paths, "commands": commands, "tasks": tasks},
        "until": _until(said.get("Until", ""), redact),
        "source": {
            "who": who, "when": when or ctx.today, "how": FOUND_HOW, "quote": "", "session": ctx.session_id,
            "recorded": ctx.timestamp,
        },
        "times_said": 1,
        "enforce": None,
        "topic": "",
        "lives_in": "",
        "status": "active",
        "history": [{"when": ctx.timestamp, "event": "adopted", "session": ctx.session_id}],
    }
    item["lives_in"] = placement(item)
    redact_written(item, redact)
    return item


def _parts(line: str) -> Tuple[str, Dict[str, str]]:
    """The rule of a kept line and what follows each of its labels."""
    body = _BULLET.sub("", line[: line.rindex("[")]).strip()
    pieces = _LABEL.split(body)
    return pieces[0], dict(zip(pieces[1::2], pieces[2::2]))


def _scopes(where: str) -> Tuple[List[str], List[str], List[str]]:
    """The paths, commands and tasks of an "Applies to" part, as render.where_text wrote them."""
    where = where.rstrip(". ")
    tasks = _TASKS.search(where)
    where = where[: tasks.start()] if tasks else where
    commands = _COMMANDS.search(where)
    where = where[: commands.start()] if commands else where
    return (
        [path.strip("`") for path in where.split(", ")] if where and where != WHOLE_PROJECT else [],
        _CODE.findall(commands.group(1)) if commands else [],
        tasks.group(1).split(", ") if tasks else [],
    )


def _not_secret(entries: List[str], redact: Redact) -> List[str]:
    return [entry for entry in entries if redact(entry) == entry and REDACTED not in entry.lower()]


def _until(phrase: str, redact: Redact) -> Optional[dict]:
    phrase = phrase.rstrip(". ")
    shown = redact(phrase)
    try:
        if shown == phrase and REDACTED not in phrase.lower():
            return parse_until(phrase)
    except InputError:
        pass
    return {"type": "manual", "value": shown, "text": UNTIL_TEXT["manual"].format(shown)}


def _source(text: str) -> Tuple[str, str]:
    """Who said it and on which day, from "who, how, when"; a how of the plugin's own is not part of who."""
    parts = text.rstrip(". ").split(", ") if text.strip(". ") else []
    when = parts.pop() if parts and DAY.fullmatch(parts[-1]) else ""
    if parts and parts[-1] in OWN_HOW:
        parts.pop()
    return ", ".join(parts), when
