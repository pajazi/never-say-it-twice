from __future__ import annotations

import re
from typing import Any, Callable, Dict, Iterable, Iterator, List, Tuple

from .conditions import inside_project, parse_forbid, parse_until
from .context import Context
from .errors import InputError
from .fields import normalize_glob, split_all, split_list, unwrap
from .names import group_slug, topic_for
from .paths import RULES_DIR

KINDS = ("rule", "lesson")
ENFORCE_MODES = ("remind", "block")
DEFAULT_WHO = {"rule": "the user", "lesson": "Claude"}
DEFAULT_HOW = {"rule": "said in chat", "lesson": "learned from a failed command"}
FOUND_HOW = "found in the instruction files"
OWN_HOW = frozenset(DEFAULT_HOW.values()) | {FOUND_HOW}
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
_CLAUSE_END = re.compile(r"[,;:!?()]|\.(?!\w)|\b(?:and|but|instead|rather)\b")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_ID = re.compile(r"\b[RL]\d+\b", re.IGNORECASE)
Slot = Tuple[Any, Any, str]


def build_item(fields: Dict[str, List[str]], ctx: Context, item_id: str) -> dict:
    errors: List[str] = []
    kind = _text(fields, "kind").lower() or "rule"
    rule, why = _text(fields, "rule"), _text(fields, "why")
    mode = _text(fields, "enforce").lower() or "block"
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
    root = ctx.root.as_posix()
    until = _collect(errors, lambda text: inside_project(parse_until(text), root), _text(fields, "until"))
    forbid = _collect(errors, parse_forbid, fields.get("forbid", []))
    paths = _collect(errors, lambda values: _paths(values, root), fields.get("paths", []))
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


def in_rules_file(item: dict) -> bool:
    """Whether an item is kept in the rules file of its paths, which Claude Code loads only for those paths.

    One about a command or a task as well has to be seen before that command runs, so it stays in CLAUDE.md.
    """
    applies = item.get("applies_to") or {}
    return bool(applies.get("paths")) and not (applies.get("commands") or applies.get("tasks"))


def placement(item: dict, claude_md: str = "CLAUDE.md") -> str:
    """Only an item limited to paths leaves CLAUDE.md, for the rules file of its paths."""
    if not in_rules_file(item):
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
    """The same words, or a ban on the same thing in another word order: "never push to main directly"."""
    if normalize_rule(a) == normalize_rule(b):
        return True
    if _negated(a) != _negated(b):
        return False
    return content(a) == content(b) or (
        _negated(a) and sorted(content(a)) == sorted(content(b)) and _banned(a) == _banned(b)
    )


def changed_rule(a: str, b: str) -> bool:
    """The same content words in another order, or negated in one only: "use tabs, not spaces" after the opposite."""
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


def _negated(text: str) -> bool:
    """Never, do not, avoid and no all ban: which of them a rule uses does not make it another rule."""
    return not NEGATIONS.isdisjoint(tokens(text))


def _banned(text: str) -> List[List[str]]:
    """What each negation bans: the words that follow it in its clause, in any order.

    "Use tabs, not spaces" bans spaces and the opposite rule bans tabs, while "never push to main directly" and
    "never push directly to main" ban the same.
    """
    banned = []
    for clause in _CLAUSE_END.split(text.lower()):
        words = tokens(clause)
        first = next((index for index, word in enumerate(words) if word in NEGATIONS), len(words))
        if first < len(words):
            banned.append(sorted(word for word in words[first + 1:] if word not in FILLER and word not in NEGATIONS))
    return sorted(banned)


def _written(item: dict) -> Iterator[Slot]:
    """(holder, key, field) of every text a person wrote: field names match text and is "" for free text.

    The words of a session condition are the plugin's own, like every value that is not listed here.
    """
    yield from _strings(item, ("rule", "why", "topic"))
    yield from _strings(item.get("source"), ("who", "quote") + _typed(item.get("source")))
    yield from _strings(item.get("ended"), ("why", "by"))
    for entry in item.get("history") or []:
        said = entry.get("source") if isinstance(entry, dict) else None
        yield from _strings(said, ("who", "quote", "why") + _typed(said))
        for scope in SCOPES:
            yield from _entries_of(said, scope)
    for scope in SCOPES:
        yield from _entries_of(item.get("applies_to"), scope, scope)
    if (item.get("until") or {}).get("type") != "session":
        yield from _strings(item.get("until"), ("value", "text"), "until")
    for forbid in (item.get("enforce") or {}).get("forbid") or []:
        yield from _strings(forbid, ("pattern",), "forbid")


def _typed(source: Any) -> Tuple[str, ...]:
    """Those of how and when that a person typed: the plugin's own how and a plain day are not."""
    how, when = (str(source.get(key) or "") for key in ("how", "when")) if isinstance(source, dict) else ("", "")
    return (() if how in OWN_HOW else ("how",)) + (() if DAY.fullmatch(when) else ("when",))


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
