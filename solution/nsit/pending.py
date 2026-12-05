from __future__ import annotations

import json

from .fsio import atomic_write_text, read_text, remove_file
from .paths import Paths, ensure_gitignore


class Pending:
    """Marks that the last prompt of a session seemed to state a rule; it holds the session id, never the prompt."""

    def __init__(self, paths: Paths) -> None:
        self.paths = paths

    def mark(self, session_id: str) -> None:
        ensure_gitignore(self.paths)
        atomic_write_text(self.paths.pending_file, json.dumps({"session": session_id}) + "\n")

    def clear(self) -> None:
        remove_file(self.paths.pending_file)

    def is_set(self, session_id: str) -> bool:
        try:
            data = json.loads(read_text(self.paths.pending_file))
        except (ValueError, OSError):
            return False
        return isinstance(data, dict) and data.get("session") == session_id
