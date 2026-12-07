from __future__ import annotations

import json
from typing import List

from .fsio import atomic_write_text, read_text, remove_file
from .paths import Paths, ensure_gitignore

RULE, FAILED = "rule", "failed"


class Pending:
    """What one session still has open: a prompt that seemed to state a rule, a command that failed.

    The file holds the session id and those two words, never the prompt or the command.
    """

    KEY = "flags"

    def __init__(self, paths: Paths) -> None:
        self.paths = paths
        self.file = paths.pending_file

    def mark(self, session_id: str, what: str) -> None:
        marks = self.marks(session_id)
        if what in marks:
            return
        ensure_gitignore(self.paths)
        atomic_write_text(self.file, json.dumps({"session": session_id, self.KEY: marks + [what]}) + "\n")

    def clear(self) -> None:
        remove_file(self.file)

    def is_set(self, session_id: str, what: str) -> bool:
        return what in self.marks(session_id)

    def marks(self, session_id: str) -> List[str]:
        """The marks of that session; none when the file is another session's or cannot be read."""
        try:
            data = json.loads(read_text(self.file))
        except (ValueError, OSError):
            return []
        marks = data.get(self.KEY) if isinstance(data, dict) and data.get("session") == session_id else None
        return [mark for mark in marks if isinstance(mark, str)] if isinstance(marks, list) else []


class Reminded(Pending):
    """The ids of the rules a session was already warned about; a rule in remind mode stops a call only once."""

    KEY = "ids"

    def __init__(self, paths: Paths) -> None:
        super().__init__(paths)
        self.file = paths.reminded_file
