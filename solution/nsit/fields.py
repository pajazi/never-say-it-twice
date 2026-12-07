from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Tuple

KNOWN_KEYS = (
    "rule", "why", "who", "when", "how", "quote", "paths", "commands", "tasks", "until", "forbid", "enforce",
    "topic", "replaces", "same", "kind", "new",
)
ALIASES = {
    "reason": "why",
    "because": "why",
    "by": "who",
    "said_by": "who",
    "applies_to": "paths",
    "where": "paths",
    "path": "paths",
    "command": "commands",
    "task": "tasks",
    "source": "how",
    "scope": "paths",
    "files": "paths",
    "folder": "paths",
    "folders": "paths",
    "glob": "paths",
    "globs": "paths",
    "expires": "until",
    "expiry": "until",
    "ends": "until",
    "author": "who",
    "date": "when",
    "rationale": "why",
    "again": "same",
    "repeats": "same",
}
FILL_IN_KEYS = ("until", "paths", "commands", "same", "replaces")
NOT_A_FIELD = "line {}: '{}' is not a field; the fields are " + ", ".join(KNOWN_KEYS)
FILL_IN = "{}: fill in {} or leave the line out"
ONE_RULE = "one rule per nsit remember: run it once for each rule"

_FIELD_LINE = re.compile(r"([A-Za-z][A-Za-z _-]*):(.*)")
_OTHER_WORD = re.compile(r"([A-Za-z_]\w*):(?:\s|$)")
_PLACEHOLDER = re.compile(r"<[^<>]+>")
_BULLET = re.compile(r"-\s+")
_QUOTES = "\"'`"
_PAIRS = {'"': '"', "'": "'", "`": "`", "\u201c": "\u201d", "\u2018": "\u2019"}


def field_key(name: str) -> Optional[str]:
    key = re.sub(r"[\s_-]+", "_", name.strip().lower())
    key = ALIASES.get(key, key)
    return key if key in KNOWN_KEYS else None


def parse_fields(text: str) -> Tuple[Dict[str, List[str]], List[str]]:
    """A bulleted line under a field becomes a new entry of that field; any other line continues the last one.

    A line that reads `word: value` with a word that is no field is an error, not a continuation, and so is a second
    rule line: its fields would run together with those of the first. A value that is still template text counts as
    not given, and one that holds a <placeholder> where it must be exact is an error.
    """
    values: Dict[str, List[str]] = {}
    errors: List[str] = []
    current: Optional[str] = None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        bullet = _BULLET.match(line)
        if bullet:
            line = line[bullet.end():]
        match = _FIELD_LINE.fullmatch(line)
        key = field_key(match.group(1)) if match else None
        other = _OTHER_WORD.match(line)
        if key:
            if key == "rule" and key in values and ONE_RULE not in errors:
                errors.append(ONE_RULE)
            values.setdefault(key, []).append(match.group(2).strip())
            current = key
        elif other:
            errors.append(NOT_A_FIELD.format(number, other.group(1)))
        elif current is None:
            errors.append("line {}: expected 'key: value'".format(number))
        elif bullet:
            values[current].append(line)
        else:
            values[current][-1] = (values[current][-1] + " " + line).strip()
    given = {key: [entry for entry in entries if entry and not _is_template(entry)] for key, entries in values.items()}
    for key in FILL_IN_KEYS:
        for entry in given.get(key, []):
            placeholder = _PLACEHOLDER.search(entry)
            if placeholder:
                errors.append(FILL_IN.format(key, placeholder.group(0)))
    return given, errors


def _is_template(value: str) -> bool:
    return (value.startswith("<") and value.endswith(">")) or value.lower() == "free text"


def split_list(value: str) -> List[str]:
    parts = _split_outside_groups(value)
    if parts is None:
        parts = re.split(r"[,;]", value)
    return [part.strip() for part in parts if part.strip()]


def split_all(values: Iterable[str]) -> List[str]:
    return [entry for value in values for entry in split_list(value)]


def unwrap(text: str) -> str:
    text = text.strip()
    while len(text) >= 2 and _PAIRS.get(text[0]) == text[-1]:
        text = text[1:-1].strip()
    return text


def normalize_glob(text: str, root: str = "") -> str:
    path = unwrap(text)
    prefix = root.rstrip("/") + "/" if root else ""
    if prefix and path.startswith(prefix):
        path = path[len(prefix):]
    while path.startswith("./"):
        path = path[2:]
    return path + "**" if path.endswith("/") else path


def _split_outside_groups(value: str) -> Optional[List[str]]:
    parts: List[str] = []
    start, depth, quote = 0, 0, ""
    for index, char in enumerate(value):
        if quote:
            quote = "" if char == quote else quote
        elif char in _QUOTES and (index == 0 or not value[index - 1].isalnum()):
            quote = char
        elif char in "{[":
            depth += 1
        elif char in "}]" and depth:
            depth -= 1
        elif char in ",;" and not depth:
            parts.append(value[start:index])
            start = index + 1
    if quote or depth:
        return None
    parts.append(value[start:])
    return parts
