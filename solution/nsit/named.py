"""Which kept rule a remember call is about: the one its same or replaces line names, or the one it says again."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .errors import InputError
from .fields import split_all
from .memory import Memory
from .model import first_id
from .render import sentence
from .repeat import sessions
from .results import NO_SAME, NOT_SAME

Fields = Dict[str, List[str]]


def replaced_ids(fields: Fields) -> List[str]:
    """The id in each entry of replaces; the entries as typed when none holds an id, for the error message."""
    entries = split_all(fields.get("replaces", []))
    return list(dict.fromkeys(first_id(entry) for entry in entries if first_id(entry))) or entries


def named_ids(fields: Fields) -> List[str]:
    """The id of every kept rule the call names: the one of its same line and those of replaces."""
    named = [" ".join(fields.get("same", []))] + replaced_ids(fields)
    return [first_id(entry) for entry in named if first_id(entry)]


def leave_out(memory: Memory, item: dict, fields: Fields) -> Tuple[List[dict], List[str]]:
    """Takes out of same and replaces the ids of kept rules about something else.

    Returns the rules a replaces line named that stay kept, and a note for an id taken out of same. A model can
    take an id for something else, and a wrong id must never cost a rule. A same line that holds is all that
    counts, as before; a line left without an id is treated as if it had not been given.
    """
    notes: List[str] = []
    for other in memory.find_unrelated(item, [" ".join(fields.get("same", []))]):
        del fields["same"]
        notes.append(NOT_SAME.format(other["id"], sentence(other.get("rule"))))
    if fields.get("same"):
        return [], notes
    named = replaced_ids(fields)
    still_kept = memory.find_unrelated(item, named)
    if still_kept:
        fields["replaces"] = [entry for entry in named if memory.get(entry) not in still_kept]
    return still_kept, notes


def kept(memory: Memory, item: dict, fields: Fields, session_id: str) -> Tuple[Optional[dict], bool]:
    """The kept item this call says again or corrects, and whether it counts as said again."""
    if fields.get("same"):
        named = " ".join(fields["same"])
        existing = memory.get(named)
        if existing is None:
            raise InputError([NO_SAME.format(named)])
        return existing, not _said_again_in(existing, session_id)
    existing = None if fields.get("replaces") else memory.find_same(item)
    return existing, existing is not None and session_id not in sessions(existing)


def _said_again_in(item: dict, session_id: str) -> bool:
    """Whether the item was already counted as said again in that session; a same: call then only adds to it."""
    history = (entry for entry in item.get("history") or [] if isinstance(entry, dict))
    return any(entry.get("event") == "said again" and entry.get("session") == session_id for entry in history)
