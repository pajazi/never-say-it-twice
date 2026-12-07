from __future__ import annotations

import re
from datetime import datetime
from typing import Iterable, List, Optional, Sequence

from .errors import InputError
from .fields import normalize_glob, split_all, unwrap

FORBID_ERROR = "forbid: start each entry with 'run' or 'edit'"
NO_END_WORDS = frozenset({
    "none", "never", "n/a", "na", "-", "forever", "permanent", "permanently", "indefinitely", "indefinite", "no end",
    "no end date", "always",
})
NOT_A_BRANCH = frozenset(
    "pr mr pull request merge it this that branch the change work everything".split()
)
PATH_KINDS = ("exists", "gone")
TIMED_KINDS = ("session", "date")
OUTSIDE_PROJECT = "until: give a path inside the project, such as gone legacy/"
UNTIL_TEXT = {
    "session": "until the end of this session",
    "date": "until {}",
    "merged": "until branch {} is merged",
    "tag": "until tag {} exists",
    "version": "until version {}",
    "exists": "until {} exists",
    "gone": "until {} is gone",
    "manual": "until {}",
}
UNTIL_FORMS = (
    ("date", r"(?:date\s*:?\s*)?(\d{4}-\d{2}-\d{2})"),
    ("merged", r"merged(?:\s*:\s*|\s+)(?:branch\s+)?(\S+)(?:\s+(?:in)?to\s+\S+)?"),
    ("merged", r"(?:we\s+)?merged?\s+(?:branch\s+)?(?!(?:the|it|this|that)\b)(\S+)\s+(?:in)?to\s+\S+"),
    ("merged", r"(?:the\s+)?(?:branch\s+)?(?!(?:the|branch|is|has|gets|it|this|that)\b)(\S+?)(?:\s+branch)?\s+"
               r"(?:is\s+|has\s+been\s+|gets\s+)?merged(?:\s+(?:in)?to\s+\S+)?"),
    ("tag", r"tag(?:\s*:\s*|\s+)(\S+)(?:\s+exists)?"),
    ("version", r"(?:release|version)(?:\s*:\s*|\s+)(\S+)"),
    ("exists", r"exists(?:\s*:\s*|\s+)(\S+)"),
    ("exists", r"(\S+)\s+exists"),
    ("gone", r"(?:gone|deleted)(?:\s*:\s*|\s+)(\S+)"),
    ("gone", r"(\S+)\s+is\s+(?:gone|deleted)"),
)
NO_END_CUE = (
    "until: nothing in the rule, why or quote says when this ends. Leave the until line out unless the user said when"
    " it ends; if they did, put their words in quote."
)
PAST_DATE = "until: {} is already past; leave the until line out or give a later date"
NO_BAN = (
    "note: forbid was left out; the rule does not ban anything. Use forbid only for a command or an edit the rule says"
    " must not happen."
)
ENFORCE_ALONE = (
    "note: enforce was left out; it needs a forbid line (run <command> or edit <glob>) to know what to stop"
)
_FORBID = re.compile(r"(run|edit)\b\s*:?\s*(.+)", re.IGNORECASE)
_SESSION = re.compile(
    r"(?:(?:for|till|just|only)\s+)*(?:the\s+)?(?:(?:rest|end)\s+of\s+)?(?:(?:this|the(?:\s+current)?|current)\s+)?"
    r"(?:session|conversation|chat|day|today)(?:\s+only)?"
)
_TIME_CUE = (
    r"until|till|for\s+now|for\s+the\s+moment|today|tonight|tomorrow|temporar(?:y|ily)|meanwhile|in\s+the\s+meantime"
    r"|(?:this|the\s+current)\s+(?:session|chat|conversation|week|sprint|month|quarter|release)"
    r"|this\s+(?:morning|afternoon|evening)|(?:rest|end)\s+of\s+(?:the|this)\s+(?:day|week|session|sprint)"
    r"|for\s+the\s+time\s+being|for\s+the\s+next|next\s+(?:week|month|sprint)"
    r"|just\s+this\s+once|deadline|expir\w*|ends"
    r"|\d{4}-\d{2}-\d{2}|january|february|march|april|june|july|august|september|october|november|december"
    r"|jan|feb|apr|jun|jul|aug|sep|oct|nov|dec|monday|tuesday|wednesday|thursday|friday|saturday|sunday"
)
_EVENT_CUE = (
    r"unless|while|as\s+long\s+as|before|after|once|during|freeze|frozen|merge[ds]?|release[ds]?|ship(?:s|ped)?"
    r"|launch\w*"
)
_TIME = re.compile(r"\b(?:{})\b".format(_TIME_CUE), re.IGNORECASE)
_TIME_OR_EVENT = re.compile(r"\b(?:{}|{})\b".format(_TIME_CUE, _EVENT_CUE), re.IGNORECASE)
_BAN = re.compile(
    r"\b(?:never|not|no|nobody|avoid|without|stop|forbidden|banned|prohibited|frozen|freeze|off[\s-]+limits"
    r"|hands[\s-]+off|cannot|(?:do|does|should|must|ca|wo)nt|leave|alone|untouched|stays?\s+out|stay\s+away"
    r"|keep\s+(?:out|away)|hold\s+off|locked|read[\s-]?only|protected|only|until|till)\b|n['\u2019]t\b",
    re.IGNORECASE,
)
_BANS = r"(?:\b(?:never|not|nobody|no\s+one|stop|avoid|cannot)|n['\u2019]t)\s+(?:\w+\s+){0,2}?"
_THE_FILES = (
    r"\s+(?:(?:\w+\s+){0,2}?(?:anything|these|those|them|it|here|files?|folders?|director(?:y|ies)|generated|vendored)"
    r"|(?:(?:in|under|inside|within|to|the|any)\s+){0,2}[\w.-]*/[\w./*-]*)"
)
_NEW_ONES = re.compile(r"\bexisting\b|\b(?:add|creat)\w*\s+a\s+new\b", re.IGNORECASE)
_EDIT_BAN = re.compile(
    _BANS + r"(?:(?:hand[\s-]+)?edit|overwrit)\w*\b"
    r"|" + _BANS + r"(?:touch|chang|modif|alter|delet|remov|writ)\w*" + _THE_FILES
    + r"|\b(?:hands[\s-]+off|off[\s-]+limits|frozen|locked|read[\s-]?only|(?:stays?|keep)\s+(?:out|away))\b"
    r"|\bleave\s+(?:\S+\s+){1,4}?(?:alone|untouched)\b",
    re.IGNORECASE,
)


def parse_until(text: str) -> Optional[dict]:
    """The end condition of an item; its "text" also parses back to the same condition.

    "The PR is merged" names no branch, so the plugin cannot check it: it is an end like any other few words.
    """
    cleaned = re.sub(r"^until\b\s*:?\s*", "", " ".join(text.split()), flags=re.IGNORECASE).rstrip(". ")
    word = cleaned.strip("()[] ").lower()
    if not word or word in NO_END_WORDS:
        return None
    if _SESSION.fullmatch(word):
        return _until("session", "session")
    for kind, pattern in UNTIL_FORMS:
        match = re.fullmatch(pattern, cleaned, flags=re.IGNORECASE)
        if match:
            value = unwrap(match.group(1))
            if kind == "merged" and value.lower() in NOT_A_BRANCH:
                continue
            if kind == "date":
                _check_date(value)
            return _until(kind, value)
    return _until("manual", cleaned)


def inside_project(until: Optional[dict], root: str) -> Optional[dict]:
    """An exists or gone condition with its path made relative to the project; InputError for a path outside it."""
    if until is None or until["type"] not in PATH_KINDS:
        return until
    path, prefix = until["value"], root.rstrip("/") + "/"
    if path.startswith(prefix):
        path = path[len(prefix):]
    while path.startswith("./"):
        path = path[2:]
    if not path or path.startswith(("/", "~")) or ".." in path.split("/"):
        raise InputError([OUTSIDE_PROJECT])
    return _until(until["type"], path)


def says_when_it_ends(texts: Iterable[str], kind: str = "manual") -> bool:
    """Whether any text has a word that speaks of an end, so an until was said and not made up.

    A session or a date is a time limit, so it takes a word about time: before, after, once and while stand in
    many rules that never end, and only count for a condition that waits for an event.
    """
    cue = _TIME if kind in TIMED_KINDS else _TIME_OR_EVENT
    return any(cue.search(text) for text in texts)


def says_it_bans(texts: Iterable[str]) -> bool:
    """Whether any text has a word that bans something, so a forbid stands for what was said and is not made up."""
    return any(_BAN.search(text) for text in texts)


def made_up_ban(enforce: Optional[dict], texts: Iterable[str]) -> bool:
    """Whether a forbid closes files to edits while nothing that was said bans anything.

    A forbid of commands only is taken as given: it stops one command, where an edit ban closes whole folders.
    """
    edits = [entry for entry in (enforce or {}).get("forbid") or [] if entry.get("action") == "edit"]
    return bool(edits) and not says_it_bans(texts)


def edit_ban(rule: str, paths: Sequence[str]) -> Optional[dict]:
    """What enforces a rule that bans changing its paths and came without a forbid line: a warning, never a block.

    Edit and overwrite are about files whatever follows. Touch, change, modify, delete, remove and write also stand
    in rules about what the code does, so they count only when a word for the files follows; a path counts as one
    only right after the verb. A rule about existing files, or one that asks for a new one, wants its folder edited.
    The entry is marked as derived: it is a guess from the wording, and only a forbid line makes it a block.
    """
    if not paths or not _EDIT_BAN.search(rule) or _NEW_ONES.search(rule):
        return None
    return {"mode": "remind", "forbid": [{"action": "edit", "pattern": path} for path in paths], "derived": True}


def parse_forbid(values: Sequence[str]) -> List[dict]:
    result: List[dict] = []
    for entry in split_all(values):
        match = _FORBID.fullmatch(entry)
        if not match:
            raise InputError([FORBID_ERROR])
        action = match.group(1).lower()
        pattern = " ".join(unwrap(match.group(2)).split())
        if action == "edit":
            pattern = normalize_glob(pattern)
        forbid = {"action": action, "pattern": pattern}
        if pattern and forbid not in result:
            result.append(forbid)
    return result


def _until(kind: str, value: str) -> dict:
    return {"type": kind, "value": value, "text": UNTIL_TEXT[kind].format(value)}


def _check_date(value: str) -> None:
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise InputError(["until: {} is not a real date; use YYYY-MM-DD".format(value)]) from None
