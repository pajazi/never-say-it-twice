"""What nsit answers: the result of a call and the texts of its confirmations, notes and refusals."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence

from .render import enforced_text, sentence, until_phrase, where_text

SECRET_MESSAGE = "not saved, it still looks like it contains a secret ({}). Remove it and try again."
NOW_A_SECRET = "its {} now matches a secret; record it again without that part"
NO_SAME = "same: there is no active item {}; nsit list shows the ids"
LOOKS_LIKE = (
    "this looks like {0}: {1} Nothing was saved. If it says that rule again, run this again with the line same: {0};"
    " if it changes that rule, with replaces: {0}; if it is another rule, with new: yes"
)
NOT_SAME = "note: same: {0} was left out; {0} is about something else ({1})"
NOT_REPLACED = (
    "note: replaces: {0} was left out; {0} is about something else ({1}) and is still kept. If this rule does change"
    " it, run: nsit end {0} replaced by {2}"
)
NOT_THERE = "note: nothing in this project is at {} yet; if that is the wrong place, record it again with replaces: {}"
MANUAL_END = (
    "note: the plugin cannot check this end by itself; run nsit end {} <reason> when it has happened. It can check:"
    " a date, session, merged <branch>, tag <name>, exists <path>, gone <path>"
)
NO_BRANCH = "note: git knows no branch {} here yet; the rule ends once a branch of that name has been merged"
ENDED_NOTE = "note: {} was ended: {}"
ALSO_SHOWS = "{} also shows {}: no record in memory.json, kept as they are."
PLUGIN = "never-say-it-twice"
DEFAULT_BY = "the user"


@dataclass(frozen=True)
class Result:
    code: int
    text: str


def failure(*messages: str) -> Result:
    return Result(1, "\n".join("nsit: " + message for message in messages))


def confirmation(headline: str, item: dict, replaced: Sequence[str] = ()) -> str:
    lines = [
        "{}: {}".format(headline, sentence(item.get("rule"))),
        "  why: " + sentence(item.get("why")),
        "  applies to: " + where_text(item),
        "  kept in: " + str(item.get("lives_in", "")),
    ]
    if item.get("until"):
        lines.append("  until: " + until_phrase(item))
    if enforced_text(item):
        lines.append("  enforced: " + enforced_text(item))
    if replaced:
        lines.append("  replaces: {} (moved to the archive)".format(", ".join(replaced)))
    return "\n".join(lines)


def not_replaced(still_kept: Sequence[dict], new_id: str) -> List[str]:
    return [NOT_REPLACED.format(other["id"], sentence(other.get("rule")), new_id) for other in still_kept]
