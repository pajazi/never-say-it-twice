"""Wording that suggests a prompt states a rule; a cheap first guess, Claude decides what is worth recording.

Any cue brings the reminder at the prompt, which costs nothing. The Stop hook holds the reply only for a sentence
that says it firmly, since every hold costs a second answer.
"""
from __future__ import annotations

import re
from typing import List, Pattern, Sequence

LOOKED_AT = 4000
SENTENCE_LENGTH = 300
MOST_SENTENCES = 5
WEAK_NEEDED = 2
FIRM = (
    "from now on", "going forward", "from here on", "in future", "in the future", "next time",
    "we use", "we agreed", "we decided", "we prefer", "we only", "we do not", "we don't", "we no longer", "we switched",
    "we stopped", "we dropped", "we write", "let's use", "let's stop", "let's not", "let's always", "let's never",
    "nobody", "no one", "not allowed", "forbidden", "off limits", "off-limits", "hands off", "stay out of",
    "stay away", "hold off", "ask before", "ask first", "is frozen", "are frozen", "remember that", "remember to",
    "keep in mind", "note that", "heads-up", "heads up", "for this session", "this session", "for today", "today only",
    "temporarily",
)
WEAK = (
    "every time", "always", "must", "avoid", "prefer", "stick to", "leave", "no more", "convention", "rule", "policy",
    "no longer", "freeze", "in this project", "in this repo", "in this codebase", "on this repo", "until", "till",
    "for now", "stop doing", "stop using", "you forgot",
)
BROKEN_AGAIN = (
    "i told you", "told you", "as i said", "already said", "how many times", "not again", "did it again", "once again",
    "you keep",
)
BANNED_VERBS = (
    "touch", "use", "run", "edit", "change", "modify", "commit", "push", "start", "add", "remove", "delete", "merge",
    "deploy", "install", "write", "call", "import", "rename", "move", "skip",
)
NOT_A_BAN = ("ever", "worry", "think", "know", "care", "mind", "pass", "work", "used")
DO_NOT = r"(?<!\bi\s)(?:do\s+not|don't)\s+(?:ever\s+)?"
FIRM_WORDINGS = (r"never(?!\s+mind\b)", DO_NOT + r"(?:{})".format("|".join(BANNED_VERBS)))
WEAK_WORDINGS = (
    r",\s+not",
    r"only\s+\w+\s+(?:may|can|is\s+allowed)",
    DO_NOT + r"(?!(?:{})\b)\w+".format("|".join(NOT_A_BAN)),
)
DID = r"(?:ran|did|broke|forgot|\w{2,}(?<!e)ed)"


def _any_of(phrases: Sequence[str], wordings: Sequence[str] = ()) -> Pattern[str]:
    spaced = [re.escape(phrase).replace(r"\ ", r"\s+") for phrase in phrases]
    return re.compile(r"\b(?:{})\b".format("|".join(spaced + list(wordings))), re.IGNORECASE)


_FIRM = _any_of(FIRM, FIRM_WORDINGS)
_WEAK = _any_of(WEAK, WEAK_WORDINGS)
_BROKEN_AGAIN = _any_of(BROKEN_AGAIN)
_YOU_DID_AGAIN = re.compile(
    r"\byou(?:'ve|\s+have)?\s+(?:(?:just|still|even|also|then)\s+)?" + DID + r"\b.*\bagain\b", re.IGNORECASE
)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n\s*\n")


def rule_sentences(prompt: str) -> List[str]:
    """The sentences of a prompt that hold any cue, to quote back to Claude; none for a slash command."""
    return [sentence[:SENTENCE_LENGTH] for sentence in _sentences(prompt) if _has_a_cue(sentence)][:MOST_SENTENCES]


def stated_rules(prompt: str) -> int:
    """How many sentences of a prompt the Stop hook waits for a recording of, never more than are quoted.

    A sentence counts with a firm cue, or with two different weak ones unless it is a question. One whose only cue
    is a complaint that a rule was broken states no rule of its own.
    """
    return min(MOST_SENTENCES, sum(_states_it_firmly(sentence) for sentence in _sentences(prompt)))


def broken_again(prompt: str) -> bool:
    """Whether a prompt complains that something was done again: a rule the user gave before did not hold.

    Next to the phrases people complain with, "you" with a verb in the past and a later "again" counts, but not
    in a question: "can you run it again?" asks for something.
    """
    return any(
        _BROKEN_AGAIN.search(sentence) or (_YOU_DID_AGAIN.search(sentence) and not _is_question(sentence))
        for sentence in _sentences(prompt)
    )


def states_a_rule(prompt: str) -> bool:
    return bool(rule_sentences(prompt))


def _has_a_cue(sentence: str) -> bool:
    return bool(_FIRM.search(sentence) or _WEAK.search(sentence) or _BROKEN_AGAIN.search(sentence))


def _states_it_firmly(sentence: str) -> bool:
    if _FIRM.search(sentence):
        return True
    weak = {" ".join(found.group(0).lower().split()) for found in _WEAK.finditer(sentence)}
    return len(weak) >= WEAK_NEEDED and not _is_question(sentence)


def _is_question(sentence: str) -> bool:
    return sentence.rstrip(" \"')").endswith("?")


def _sentences(prompt: str) -> List[str]:
    text = prompt[:LOOKED_AT].replace("’", "'")
    if text.startswith("/"):
        return []
    return [" ".join(sentence.split()) for sentence in _SENTENCE_END.split(text)]
