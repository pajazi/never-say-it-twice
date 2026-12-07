from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple

from .fsio import atomic_write_text, read_text, remove_file
from .paths import Paths, ensure_gitignore

RULE, FAILED, BROKEN_AGAIN, ASKED = "rule", "failed", "broken again", "asked"
STATED, RECORDED, SAVED = "stated", "recorded", "saved"


class Pending:
    """What one session still has open: sentences of its last prompt that read like a rule, a command that failed.

    The file holds the session id, the words "failed", "broken again" (the prompt complains that a rule did not hold)
    and "asked" (Stop asked for a recording), how many such sentences the prompt had, how many nsit remember or nsit
    end calls succeeded since and, after a complaint, the ids they saved: never the prompt or the command.
    """

    KEY = "flags"

    def __init__(self, paths: Paths) -> None:
        self.paths = paths
        self.file = paths.pending_file

    def mark(self, session_id: str, what: str) -> None:
        marks = self.marks(session_id)
        if what not in marks:
            self._write(session_id, {self.KEY: marks + [what]})

    def stated(self, session_id: str, sentences: int, broken_again: bool = False) -> None:
        """A new prompt had that many sentences that read like a rule, and may complain that a rule was broken again.

        Of what was open before it only a failed command stays; what was recorded before it no longer counts.
        """
        marks = [mark for mark in self.marks(session_id) if mark == FAILED] + [BROKEN_AGAIN] * broken_again
        self._save(session_id, dict({self.KEY: marks} if marks else {}, **{RULE: {STATED: sentences, RECORDED: 0}}))

    def recorded(self, session_id: str, item_id: str = "") -> None:
        """One nsit remember or nsit end succeeded: it stands for one stated sentence and for the failed command.

        The file goes once nothing is open, so the count never passes what was stated; another session's is left.
        After a complaint it stays, with the id that was saved, for Stop to see whether that rule is enforced.
        """
        if not self._data(session_id):
            return
        stated, recorded = self.counts(session_id)
        marks = [mark for mark in self.marks(session_id) if mark != FAILED]
        if recorded + 1 >= stated and BROKEN_AGAIN not in marks:
            self.clear()
            return
        entries = {self.KEY: marks, RULE: {STATED: stated, RECORDED: min(stated, recorded + 1)}}
        if BROKEN_AGAIN in marks and item_id:
            entries[SAVED] = list(dict.fromkeys(self.saved(session_id) + [item_id]))
        self._write(session_id, entries)

    def saved(self, session_id: str) -> List[str]:
        """The ids nsit remember saved or updated since a prompt that complained."""
        ids = self._data(session_id).get(SAVED)
        return [item_id for item_id in ids if isinstance(item_id, str)] if isinstance(ids, list) else []

    def clear(self) -> None:
        remove_file(self.file)

    def is_set(self, session_id: str, what: str) -> bool:
        return what in self.marks(session_id)

    def marks(self, session_id: str) -> List[str]:
        """The marks of that session; none when the file is another session's or cannot be read."""
        marks = self._data(session_id).get(self.KEY)
        return [mark for mark in marks if isinstance(mark, str)] if isinstance(marks, list) else []

    def counts(self, session_id: str) -> Tuple[int, int]:
        """(sentences of the last prompt that read like a rule, recorded since), the second never above the first."""
        rule = self._data(session_id).get(RULE)
        stated, recorded = ((rule if isinstance(rule, dict) else {}).get(key) for key in (STATED, RECORDED))
        stated = stated if type(stated) is int and stated > 0 else 0
        return stated, min(stated, recorded) if type(recorded) is int and recorded > 0 else 0

    def _data(self, session_id: str) -> Dict[str, Any]:
        try:
            data = json.loads(read_text(self.file))
        except (ValueError, OSError):
            return {}
        return data if isinstance(data, dict) and data.get("session") == session_id else {}

    def _write(self, session_id: str, entries: Dict[str, Any]) -> None:
        """Puts the entries next to what the file holds for that session; another session's entries go."""
        self._save(session_id, dict(self._data(session_id), **entries))

    def _save(self, session_id: str, entries: Dict[str, Any]) -> None:
        ensure_gitignore(self.paths)
        atomic_write_text(self.file, json.dumps(dict({"session": session_id}, **entries)) + "\n")


class Reminded(Pending):
    """The ids of the rules a session was already warned about; a rule in remind mode stops a call only once."""

    KEY = "ids"

    def __init__(self, paths: Paths) -> None:
        super().__init__(paths)
        self.file = paths.reminded_file
