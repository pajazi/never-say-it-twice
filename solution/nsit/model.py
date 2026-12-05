from __future__ import annotations

import re
from typing import Any, Callable, Dict, Iterable, Iterator, List, Tuple

from .conditions import parse_forbid, parse_until
from .context import Context
from .errors import InputError
from .fields import normalize_glob, split_all, split_list, unwrap
from .names import group_slug, topic_for
from .paths import RULES_DIR

KINDS = ("rule", "lesson")
ENFORCE_MODES = ("remind", "block")
DEFAULT_WHO = {"rule": "the user", "lesson": "Claude"}
DEFAULT_HOW = {"rule": "said in chat", "lesson": "learned from a failed command"}
RULE_LIMIT, WHY_LIMIT, QUOTE_LIMIT = 300, 400, 500
SCOPES = ("paths", "commands", "tasks")
FREE_FIELDS = ("rule", "why", "who", "when", "how", "quote", "topic")
MATCH_FIELDS = SCOPES + ("forbid", "same", "replaces")
NO_PATH_WORDS = frozenset({
    "everywhere", "everything", "anywhere", "global", "whole project", "the whole project", "entire project",
    "the entire project", "project", "repo", "the repo", "whole repo", "the whole repo", "entire repo", "codebase",
    "the codebase", "whole codebase", "the whole codebase", "entire codebase", "all", "all files", "all paths", "none",
    "project-wide", "repo-wide", "n/a", "na", "-", "", "*", "**", "**/*", "/**",
})
NOT_A_PATH = "paths: '{}' is not a path; give globs such as src/** or leave paths out for the whole project"
NEGATIONS = frozenset("not no never avoid without stop".split())
FILLER = frozenset(
    "a an the please always we you our your i must should shall will do does is are be to that this it its".split()
)
_CONTRACTIONS = (
    (re.compile(r"\b(?:can['\u2019]?t|cannot)\b"), "can not"),
    (re.compile(r"\bwon['\u2019]?t\b"), "will not"),
    (re.compile(r"\b(do|does|should|must)nt\b"), r"\1 not"),
    (re.compile(r"n['\u2019]t\b"), " not"),
)
_ID = re.compile(r"\b[RL]\d+\b", re.IGNORECASE)
Slot = Tuple[Any, Any, str]


def build_item(fields: Dict[str, List[str]], ctx: Context, item_id: str) -> dict:
    errors: List[str] = []
    kind = _text(fields, "kind").lower() or "rule"
    rule, why = _text(fields, "rule"), _text(fields, "why")
    mode = _text(fields, "enforce").lower() or "remind"
    if kind not in KINDS:
        errors.append("kind: use rule or lesson")
    if not rule:
        errors.append("rule: missing; give one imperative sentence")
    elif len(rule) > RULE_LIMIT:
        errors.append("rule: {} characters is too long; keep it to one sentence".format(len(rule)))
    if not why:
        errors.append("why: missing; give the reason the user gave or clearly implied, or ask them for it")
    elif len(why) > WHY_LIMIT:
        errors.append("why: {} characters is too long; keep it under {}".format(len(why), WHY_LIMIT))
    if mode not in ENFORCE_MODES:
        errors.append("enforce: use remind or block")
    until = _collect(errors, parse_until, _text(fields, "until"))
    forbid = _collect(errors, parse_forbid, fields.get("forbid", []))
    paths = _collect(errors, lambda values: _paths(values, ctx.root.as_posix()), fields.get("paths", []))
    if errors:
        raise InputError(errors)
    commands = _unique(" ".join(unwrap(entry).split()) for entry in split_all(fields.get("commands", [])))
    tasks = _unique(" ".join(unwrap(entry).lower().split()) for entry in split_all(fields.get("tasks", [])))
    item = {
        "id": item_id,
        "kind": kind,
        "rule": rule,
        "why": why,
        "applies_to": {"paths": paths, "commands": commands, "tasks": tasks},
        "until": until,
        "source": {
            "who": _text(fields, "who") or DEFAULT_WHO[kind],
            "when": _text(fields, "when") or ctx.today,
            "how": _text(fields, "how") or DEFAULT_HOW[kind],
            "quote": _quote(_text(fields, "quote")),
            "session": ctx.session_id,
            "recorded": ctx.timestamp,
        },
        "times_said": 1,
        "enforce": {"mode": mode, "forbid": forbid} if forbid else None,
        "topic": topic_for(_text(fields, "topic"), rule, paths, commands),
        "lives_in": "",
        "status": "active",
        "history": [{"when": ctx.timestamp, "event": "created", "session": ctx.session_id}],
    }
    item["lives_in"] = placement(item)
    return item


def scope_of(item: dict) -> str:
    applies = item.get("applies_to") or {}
    for scope in SCOPES:
        if applies.get(scope):
            return scope
    return "project"


def placement(item: dict, claude_md: str = "CLAUDE.md") -> str:
    """Only an item with paths leaves CLAUDE.md, for the rules file of its paths."""
    if scope_of(item) != "paths":
        return claude_md
    return "{}/{}.md".format(RULES_DIR, group_slug(item["applies_to"]["paths"]))


def redact_written(item: dict, redact: Callable[[str], str]) -> Dict[str, str]:
    """Redacts in place every text a person wrote in item; returns the match fields this changed, with the new text."""
    changed: Dict[str, str] = {}
    for holder, key, field in list(_written(item)):
        text = redact(holder[key])
        if text != holder[key]:
            holder[key] = text
            if field:
                changed.setdefault(field, text)
    return changed


def written_texts(item: dict) -> List[str]:
    return [holder[key] for holder, key, _ in _written(item)]


def normalize_rule(text: str) -> str:
    lowered = text.lower()
    for contraction, words in _CONTRACTIONS:
        lowered = contraction.sub(words, lowered)
    lowered = lowered.replace("'", "").replace("\u2019", "")
    return " ".join(re.sub(r"[^\w\s]", " ", lowered).split())


def tokens(text: str) -> List[str]:
    return normalize_rule(text).split()


def content(text: str) -> List[str]:
    return [token for token in tokens(text) if token not in FILLER and token not in NEGATIONS]


def same_rule(a: str, b: str) -> bool:
    if normalize_rule(a) == normalize_rule(b):
        return True
    return content(a) == content(b) and NEGATIONS.intersection(tokens(a)) == NEGATIONS.intersection(tokens(b))


def changed_rule(a: str, b: str) -> bool:
    """The same content words in another order or with another negation: "use tabs, not spaces" after the opposite."""
    words = sorted(content(a))
    return bool(words) and words == sorted(content(b)) and not same_rule(a, b)


def first_id(text: object) -> str:
    """The first R<n> or L<n> in text, so [R1], "r1." and "R1 (Use pnpm)" all mean R1; "" when there is none."""
    found = _ID.search(str(text or ""))
    return found.group(0).upper() if found else ""


def id_order(item_id: str) -> Tuple[int, int, str]:
    match = re.fullmatch(r"([A-Za-z]+)(\d+)", str(item_id or ""))
    if not match:
        return 2, 0, str(item_id or "")
    prefix = match.group(1).upper()
    return {"R": 0, "L": 1}.get(prefix, 2), int(match.group(2)), prefix


def _written(item: dict) -> Iterator[Slot]:
    """(holder, key, field) of every text a person wrote: field names match text and is "" for free text.

    The words of a session condition are the plugin's own, like every value that is not listed here.
    """
    yield from _strings(item, ("rule", "why", "topic"))
    yield from _strings(item.get("source"), ("who", "quote"))
    yield from _strings(item.get("ended"), ("why", "by"))
    for entry in item.get("history") or []:
        said = entry.get("source") if isinstance(entry, dict) else None
        yield from _strings(said, ("who", "quote", "why"))
        for scope in SCOPES:
            yield from _entries_of(said, scope)
    for scope in SCOPES:
        yield from _entries_of(item.get("applies_to"), scope, scope)
    if (item.get("until") or {}).get("type") != "session":
        yield from _strings(item.get("until"), ("value", "text"), "until")
    for forbid in (item.get("enforce") or {}).get("forbid") or []:
        yield from _strings(forbid, ("pattern",), "forbid")


def _strings(holder: Any, keys: Iterable[Any], field: str = "") -> Iterator[Slot]:
    for key in keys:
        try:
            value = holder[key]
        except (KeyError, IndexError, TypeError):
            continue
        if isinstance(value, str):
            yield holder, key, field


def _entries_of(holder: Any, scope: str, field: str = "") -> Iterator[Slot]:
    values = holder.get(scope) if isinstance(holder, dict) else None
    return _strings(values, range(len(values)) if isinstance(values, list) else (), field)


def _collect(errors: List[str], parse: Callable, value: object):
    try:
        return parse(value)
    except InputError as error:
        errors.extend(error.messages)
        return None


def _text(fields: Dict[str, List[str]], key: str) -> str:
    return " ".join(" ".join(fields.get(key, [])).split())


def _paths(values: Iterable[str], root: str) -> List[str]:
    paths = (normalize_glob(entry, root) for entry in _entries(values))
    kept = [path for path in paths if _bare(path) not in NO_PATH_WORDS]
    for path in kept:
        if " " in path and not set(_bare(path)) & set("/*."):
            raise InputError([NOT_A_PATH.format(path)])
    return _unique(kept)


def _bare(path: str) -> str:
    return path.strip("() ").rstrip(".").lower()


def _entries(values: Iterable[str]) -> Iterator[str]:
    """split_all, also unpacking a list written as ["src/a/", "src/b/"]."""
    for entry in split_all(values):
        inner = entry[1:-1] if entry.startswith("[") and entry.endswith("]") else ""
        if any(char in inner for char in ",\"'"):
            yield from split_list(inner)
        else:
            yield entry


def _unique(values: Iterable[str]) -> List[str]:
    result: List[str] = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return result


def _quote(text: str) -> str:
    quote = unwrap(text)
    if len(quote) <= QUOTE_LIMIT:
        return quote
    cut = quote[: QUOTE_LIMIT - 3]
    return (cut.rsplit(" ", 1)[0] if " " in cut else cut).rstrip() + "..."
