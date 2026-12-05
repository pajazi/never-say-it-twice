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
SESSION_WORDS = frozenset({
    "session", "this session", "today", "end of session", "end of this session", "the end of this session",
    "end of the session", "the end of the session", "this session only",
})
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
    ("merged", r"merged(?:\s*:\s*|\s+)(?:branch\s+)?(\S+)"),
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
_FORBID = re.compile(r"(run|edit)\b\s*:?\s*(.+)", re.IGNORECASE)
_END_CUE = re.compile(
    r"\b(?:until|till|unless|for\s+now|for\s+the\s+moment|today|tonight|tomorrow"
    r"|this\s+(?:session|chat|week|sprint|month|quarter|release)|temporar(?:y|ily)|meanwhile|while|as\s+long\s+as"
    r"|before|after|once|during|freeze|frozen|merge[ds]?|release[ds]?|ship(?:s|ped)?|launch\w*|deadline|expir\w*|ends"
    r"|\d{4}-\d{2}-\d{2}|january|february|march|april|june|july|august|september|october|november|december"
    r"|jan|feb|apr|jun|jul|aug|sep|oct|nov|dec|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    re.IGNORECASE,
)


def parse_until(text: str) -> Optional[dict]:
    """The end condition of an item; its "text" also parses back to the same condition."""
    cleaned = re.sub(r"^until\b\s*:?\s*", "", " ".join(text.split()), flags=re.IGNORECASE).rstrip(". ")
    word = cleaned.strip("()[] ").lower()
    if not word or word in NO_END_WORDS:
        return None
    if word in SESSION_WORDS:
        return _until("session", "session")
    for kind, pattern in UNTIL_FORMS:
        match = re.fullmatch(pattern, cleaned, flags=re.IGNORECASE)
        if match:
            value = unwrap(match.group(1))
            if kind == "date":
                _check_date(value)
            return _until(kind, value)
    return _until("manual", cleaned)


def says_when_it_ends(texts: Iterable[str]) -> bool:
    """Whether any text has a word that speaks of an end, so an until was said and not made up."""
    return any(_END_CUE.search(text) for text in texts)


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
