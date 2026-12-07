"""Merging a rule that was said again, or corrected, into the item already kept."""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Sequence, Set, Tuple

from .context import Context
from .model import SCOPES, normalize_rule, scope_of

SOURCE_FIELDS = ("who", "when", "how", "quote")
AGREED_FIRST = ("rule", "why") + SOURCE_FIELDS
MERGED_FIELDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("rule", ("rule",)),
    ("why", ("why",)),
    ("paths", ("applies_to", "paths")),
    ("commands", ("applies_to", "commands")),
    ("tasks", ("applies_to", "tasks")),
    ("until", ("until",)),
    ("who", ("source", "who")),
    ("when", ("source", "when")),
    ("how", ("source", "how")),
    ("quote", ("source", "quote")),
    ("topic", ("topic",)),
)


def merge_repeat(existing: dict, item: dict, fields: Dict[str, List[str]], said_again: bool, ctx: Context) -> bool:
    """Merges the fields given into existing and adds a history entry; False when nothing changed.

    Said again (another session, or same:) never rewrites what was agreed first: the rule text, why and source
    stay, and a project-wide rule stays project-wide. What was given this time goes into the history entry.
    A correction in the same session overwrites. Scopes of a scoped rule and forbid entries add up.
    A rule that had to be said again is no longer only warned about: remind becomes block, unless the ban was only
    derived from the wording of the rule, which a forbid line alone turns into a block.
    """
    before = copy.deepcopy(existing)
    project_wide = scope_of(existing) == "project"
    for key, place in MERGED_FIELDS:
        if not fields.get(key) or (said_again and (key in AGREED_FIRST or (key in SCOPES and project_wide))):
            continue
        new = _get(item, place)
        if key in SCOPES:
            kept = list(_get(existing, place) or [])
            new = kept + [entry for entry in new if entry not in kept]
        if not _same(new, _get(existing, place)):
            _put(existing, place, copy.deepcopy(new))
    _merge_enforce(existing, item, fields)
    enforce = existing.get("enforce") or {}
    if said_again and not fields.get("enforce") and enforce.get("mode") == "remind" and not enforce.get("derived"):
        enforce["mode"] = "block"
    if existing == before and not said_again:
        return False
    entry: Dict[str, Any] = {"when": ctx.timestamp, "event": "updated", "session": ctx.session_id}
    if said_again:
        entry["event"] = "said again"
        existing["times_said"] = int(existing.get("times_said") or 1) + 1
        given = _given(existing, item, fields, project_wide)
        if given:
            entry["source"] = given
    existing.setdefault("history", []).append(entry)
    return True


def sessions(item: dict) -> Set[str]:
    said = (entry for entry in item.get("history") or [] if isinstance(entry, dict) and entry.get("event") != "blocked")
    said_in = {str(entry.get("session", "")) for entry in said}
    return said_in | {str((item.get("source") or {}).get("session", ""))}


def _given(existing: dict, item: dict, fields: Dict[str, List[str]], project_wide: bool) -> Dict[str, Any]:
    """What was said this time and not applied: its source, another why, and a scope for a project-wide rule."""
    given: Dict[str, Any] = {key: item["source"][key] for key in SOURCE_FIELDS if fields.get(key)}
    if not _same(item["why"], existing.get("why")):
        given["why"] = item["why"]
    if project_wide:
        given.update({scope: list(entries) for scope, entries in item["applies_to"].items() if entries})
    return given


def _merge_enforce(existing: dict, item: dict, fields: Dict[str, List[str]]) -> None:
    """A forbid line adds to the forbid entries that were given and replaces a derived ban, which then blocks.

    An enforce line alone changes the mode of a ban that was given; a derived ban only changes with a forbid line.
    """
    old = existing.get("enforce") or {}
    derived = bool(old.get("derived"))
    given = (item.get("enforce") or {}).get("forbid") or [] if fields.get("forbid") else []
    if not given and (derived or not fields.get("enforce")):
        return
    forbid = [] if derived else list(old.get("forbid") or [])
    forbid += [entry for entry in given if entry not in forbid]
    kept_mode = "block" if derived else old.get("mode", "block")
    mode = " ".join(fields["enforce"]).strip().lower() if fields.get("enforce") else kept_mode
    existing["enforce"] = {"mode": mode, "forbid": forbid} if forbid else None


def _same(new: Any, old: Any) -> bool:
    if isinstance(new, str) and isinstance(old, str):
        return normalize_rule(new) == normalize_rule(old)
    return new == old


def _get(data: dict, place: Sequence[str]) -> Any:
    for key in place[:-1]:
        data = data.get(key) or {}
    return data.get(place[-1])


def _put(data: dict, place: Sequence[str], value: Any) -> None:
    for key in place[:-1]:
        data = data.setdefault(key, {})
    data[place[-1]] = value
