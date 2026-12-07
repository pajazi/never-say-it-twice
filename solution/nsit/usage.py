"""The day each kept rule last came up on this machine: it stopped a call, or was shown before a command or an edit.

Kept in the state folder as ids and days only. Tidy reads it to raise a rule that has not come up for a long time.
"""
from __future__ import annotations

import json
from typing import Dict, Iterable

from .fsio import atomic_write_text, read_text
from .paths import Paths, ensure_gitignore

FILE_NAME = "used.json"


class Used:
    def __init__(self, paths: Paths) -> None:
        self.paths = paths
        self.file = paths.state_dir / FILE_NAME

    def days(self) -> Dict[str, str]:
        """The last day each id came up, as YYYY-MM-DD; nothing when the file is missing or cannot be read."""
        try:
            data = json.loads(read_text(self.file))
        except (ValueError, OSError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {key: day for key, day in data.items() if isinstance(key, str) and isinstance(day, str)}

    def mark(self, ids: Iterable[str], day: str) -> None:
        """Notes that these rules came up today; a failure to write is not worth stopping a hook for."""
        days = self.days()
        new = {item_id: day for item_id in ids if item_id and days.get(item_id) != day}
        if not new:
            return
        try:
            ensure_gitignore(self.paths)
            atomic_write_text(self.file, json.dumps(dict(days, **new), sort_keys=True) + "\n")
        except OSError:
            pass
