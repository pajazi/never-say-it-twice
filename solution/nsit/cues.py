"""Wording that suggests a prompt states a rule; a cheap first guess, Claude decides what is worth recording."""
from __future__ import annotations

import re
from typing import List

LOOKED_AT = 4000
SENTENCE_LENGTH = 300
MOST_SENTENCES = 5
PHRASES = (
    "from now on", "going forward", "from here on", "in future", "in the future", "next time", "every time", "whenever",
    "always", "never",
    "we use", "we agreed", "we decided", "we prefer", "we only", "we do not", "we don't", "we no longer", "we switched",
    "we stopped", "let's use", "let's stop", "let's not", "let's always", "let's never",
    "nobody", "no one", "not allowed", "forbidden", "off limits", "off-limits", "hands off", "must", "make sure",
    "convention", "rule", "policy", "remember that", "remember to", "keep in mind", "note that", "heads-up", "heads up",
    "instead of", "no longer", "is frozen", "are frozen", "freeze",
    "until", "for now", "for this session", "this session", "for today", "temporarily",
    "i told you", "told you", "as i said", "how many times", "not again", "did it again", "once again", "stop doing",
    "stop using", "you forgot", "you keep",
)
DO_NOT_VERBS = (
    "touch", "use", "run", "edit", "change", "modify", "commit", "push", "start", "add", "remove", "delete", "merge",
    "deploy", "install", "write", "call", "import", "rename", "move", "skip", "forget",
)
_CUE = re.compile(
    r"\b(?:{}|(?:do\s+not|don't)\s+(?:ever\s+)?(?:{}))\b".format(
        "|".join(re.escape(phrase).replace(r"\ ", r"\s+") for phrase in PHRASES), "|".join(DO_NOT_VERBS)
    ),
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n\s*\n")


def rule_sentences(prompt: str) -> List[str]:
    """The sentences of a prompt that hold a cue, to quote back to Claude; none for a slash command."""
    text = prompt[:LOOKED_AT].replace("’", "'")
    if text.startswith("/"):
        return []
    sentences = (" ".join(sentence.split()) for sentence in _SENTENCE_END.split(text))
    return [sentence[:SENTENCE_LENGTH] for sentence in sentences if _CUE.search(sentence)][:MOST_SENTENCES]


def states_a_rule(prompt: str) -> bool:
    return bool(rule_sentences(prompt))
