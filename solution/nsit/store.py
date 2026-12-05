from __future__ import annotations

import json
from typing import Any, Optional

from .errors import SecretBlocked, StoreError
from .fsio import atomic_write_text, read_text
from .memory import Memory
from .model import written_texts
from .paths import Paths, ensure_gitignore
from .secrets import Redactor

LEFT_ALONE = "Fix or remove it; it was left as it is."
ITEM_MAPS = ("applies_to", "until", "source", "enforce", "ended")
SCOPE_LISTS = ("paths", "commands", "tasks")


class Store:
    def __init__(self, paths: Paths, redactor: Redactor) -> None:
        self.paths = paths
        self.redactor = redactor

    def load(self) -> Memory:
        return Memory(self._parse(read_text(self.paths.memory_file)))

    def save(self, memory: Memory) -> None:
        """Writes memory.json if it changed; never over a corrupt one (StoreError) or with a secret (SecretBlocked)."""
        current = read_text(self.paths.memory_file)
        self._parse(current)
        text = json.dumps(memory.to_dict(), indent=2, ensure_ascii=False) + "\n"
        written = [written_texts(entry) for entry in memory.items + memory.archive]
        what = self.redactor.find_pattern(text) or self.redactor.find_secret_in(written)
        if what:
            raise SecretBlocked(what)
        if text != current:
            atomic_write_text(self.paths.memory_file, text)
        ensure_gitignore(self.paths)

    def _parse(self, text: str) -> dict:
        if not text.strip():
            return {}
        name = self.paths.rel(self.paths.memory_file)
        try:
            data = json.loads(text)
        except ValueError as error:
            raise StoreError("{} is not valid JSON ({}). {}".format(name, error, LEFT_ALONE)) from None
        problem = _shape_problem(data)
        if problem:
            raise StoreError("{} is not a never-say-it-twice memory file ({}). {}".format(name, problem, LEFT_ALONE))
        return data


def _shape_problem(data: Any) -> Optional[str]:
    if not isinstance(data, dict):
        return "it is not a JSON object"
    next_ids = data.get("next_ids") or {}
    if not isinstance(next_ids, dict) or not all(type(number) is int for number in next_ids.values()):
        return "next_ids is not a map of numbers"
    for key in ("items", "archive"):
        entries = data.get(key, [])
        if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
            return "{} is not a list of items".format(key)
        for entry in entries:
            problem = _item_problem(entry)
            if problem:
                return "item {}: {}".format(entry.get("id", "?"), problem)
    return None


def _item_problem(item: dict) -> Optional[str]:
    for key in ITEM_MAPS:
        if not isinstance(item.get(key) or {}, dict):
            return "{} is not a map".format(key)
    applies = item.get("applies_to") or {}
    for key in SCOPE_LISTS:
        values = applies.get(key) or []
        if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
            return "applies_to.{} is not a list of text".format(key)
    if not isinstance(item.get("history") or [], list):
        return "history is not a list"
    return None
