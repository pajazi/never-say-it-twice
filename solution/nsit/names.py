"""Names the plugin builds itself: the slug of a rules file and the topic of an item."""
from __future__ import annotations

import hashlib
import re
from typing import Iterable, List, Sequence

from .redactions import CHECK_PATTERNS

SLUG_LIMIT, TOPIC_LIMIT = 60, 40
STOPWORDS = frozenset(
    "a an the and or but not no never always do dont does to of in on at as for from by with when before after "
    "this that these those it its is are be we you our your all any only must should can use using".split()
)
_PLAIN_WORD = re.compile(r"[a-z]{1,20}|[a-z]{0,16}[0-9]{1,4}")


def group_slug(paths: Sequence[str]) -> str:
    """Readable name for a set of globs; a hash suffix whenever the name alone would not identify the set."""
    unique = sorted(set(paths))
    words = [word for path in unique for word in plain_words(path)]
    digest = hashlib.sha1("\n".join(unique).encode("utf-8")).hexdigest()[:8]
    slug = "-".join(words)
    if not (words and len(unique) == 1 and unique[0] == "/".join(words) + "/**" and len(slug) <= SLUG_LIMIT):
        slug = (_join_words(words, SLUG_LIMIT - len(digest) - 1) or "paths") + "-" + digest
    return "paths-" + digest if _reads_as_a_secret(slug) else slug


def topic_for(given: str, rule: str, paths: Sequence[str], commands: Sequence[str]) -> str:
    if paths:
        derived = plain_words(paths[0])
    elif commands:
        derived = plain_words(" ".join(commands[0].split()[:2]))
    else:
        words = plain_words(rule.replace("'", "").replace("\u2019", ""))
        derived = list(dict.fromkeys(word for word in words if len(word) > 1 and word not in STOPWORDS))[:3]
    words = plain_words(given.lower()) or derived
    for joiner in "-_":
        topic = _join_words(words, TOPIC_LIMIT, joiner)
        if topic and not _reads_as_a_secret(topic):
            return topic
    return "general"


def plain_words(text: str) -> List[str]:
    """Short lower-case words of text exactly as written, so a name never holds an altered piece of a secret."""
    return [word for word in re.split(r"[^A-Za-z0-9]+", text) if _PLAIN_WORD.fullmatch(word)]


def _reads_as_a_secret(name: str) -> bool:
    """Plain words can join into a ./check pattern: "task" before a long hyphenated name reads as an sk- API key."""
    return any(pattern.search(name) for pattern in CHECK_PATTERNS.values())


def _join_words(words: Iterable[str], limit: int, joiner: str = "-") -> str:
    joined = ""
    for word in words:
        longer = joined + joiner + word if joined else word
        if len(longer) > limit:
            break
        joined = longer
    return joined
