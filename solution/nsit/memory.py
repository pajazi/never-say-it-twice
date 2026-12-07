from __future__ import annotations

import re
from typing import Iterable, Iterator, List, Optional, Tuple

from .errors import InputError
from .model import SCOPES, changed_rule, first_id, id_order, same_rule
from .similar import close, related

ABOUT = (
    "Kept by the never-say-it-twice Claude Code plugin. Each item says what was agreed (rule), why, "
    "where it came from (source) and where it applies (applies_to)."
)
SCHEMA = 1
END_STATUSES = ("ended", "replaced")
ARCHIVE_PLACE = "archive (no longer loaded)"


class Memory:
    def __init__(self, data: dict) -> None:
        next_ids = {"R": 1, "L": 1}
        next_ids.update(data.get("next_ids") or {})
        self.data = {
            "about": ABOUT,
            "schema": data.get("schema", SCHEMA),
            "next_ids": next_ids,
            "items": sorted(data.get("items") or [], key=_order),
            "archive": list(data.get("archive") or []),
        }
        for key, value in data.items():
            self.data.setdefault(key, value)

    @classmethod
    def empty(cls) -> Memory:
        return cls({})

    def to_dict(self) -> dict:
        return self.data

    @property
    def items(self) -> List[dict]:
        return self.data["items"]

    @property
    def archive(self) -> List[dict]:
        return self.data["archive"]

    def allocate_id(self, kind: str, shown: Iterable[str] = ()) -> str:
        """The next id of that kind, above every id on record and every id in shown (ids the kept files show)."""
        prefix = "L" if kind == "lesson" else "R"
        used_ids = [item.get("id") for item in self.items + self.archive] + list(shown)
        taken = [_number(item_id, prefix) for item_id in used_ids]
        number = max([int(self.data["next_ids"].get(prefix, 1))] + [used + 1 for used in taken if used is not None])
        self.data["next_ids"][prefix] = number + 1
        return "{}{}".format(prefix, number)

    def get(self, text: object) -> Optional[dict]:
        """The active item whose id is the first id in text."""
        wanted = first_id(text)
        return next((item for item in self.items if wanted and str(item.get("id", "")).upper() == wanted), None)

    def find_same(self, item: dict) -> Optional[dict]:
        """An active item that is the same rule, whatever its scope."""
        rule = item.get("rule", "")
        return next((other for other in self._others(item) if same_rule(other.get("rule", ""), rule)), None)

    def find_changed(self, item: dict) -> Optional[dict]:
        """An active item with the same scope whose rule this one changes: another order or another negation."""
        rule, scope = item.get("rule", ""), _scope(item)
        changed = (
            other for other in self._others(item)
            if _scope(other) == scope and changed_rule(other.get("rule", ""), rule)
        )
        return next(changed, None)

    def find_close(self, item: dict) -> Optional[dict]:
        """The first active item, of any scope and kind, whose rule is close to this one."""
        rule = item.get("rule", "")
        return next((other for other in self._others(item) if close(other.get("rule", ""), rule)), None)

    def find_unrelated(self, item: dict, ids: Iterable[str]) -> List[dict]:
        """The active items those ids name whose rule is about something else than this one."""
        rule = item.get("rule", "")
        named = (self.get(item_id) for item_id in ids)
        return [other for other in named if other is not None and not related(other.get("rule", ""), rule)]

    def _others(self, item: dict) -> Iterator[dict]:
        return (other for other in self.items if not item.get("id") or other.get("id") != item.get("id"))

    def add(self, item: dict) -> None:
        self.items.append(item)
        self.items.sort(key=_order)

    def forget(self, item: dict) -> None:
        """Takes an active item out again and leaves no trace of it."""
        self.items[:] = [other for other in self.items if other is not item]

    def archive_item(self, item_id: str, status: str, why: str, when: str, by: str) -> dict:
        if status not in END_STATUSES:
            raise ValueError("status must be one of {}".format(", ".join(END_STATUSES)))
        item = self.get(item_id)
        if item is None:
            raise InputError(["there is no active item {}; nsit list shows the ids".format(item_id)])
        self.forget(item)
        item["status"] = status
        item["ended"] = {"when": when, "why": why, "by": by}
        item["lives_in"] = ARCHIVE_PLACE
        self.archive.append(item)
        return item


def _order(item: dict) -> Tuple[int, int, str]:
    return id_order(item.get("id", ""))


def _number(item_id: object, prefix: str) -> Optional[int]:
    match = re.fullmatch(prefix + r"(\d+)", str(item_id or ""), flags=re.IGNORECASE)
    return int(match.group(1)) if match else None


def _scope(item: dict) -> Tuple[Tuple[str, ...], ...]:
    applies = item.get("applies_to") or {}
    return tuple(tuple(sorted(set(applies.get(key) or []))) for key in SCOPES)
