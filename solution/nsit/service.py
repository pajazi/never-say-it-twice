from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, ContextManager, Dict, List, Optional, Sequence, Tuple

from .conditions import ENFORCE_ALONE, NO_BAN, NO_END_CUE, edit_ban, says_it_bans, says_when_it_ends
from .context import Context
from .errors import InputError, SecretBlocked, StoreError
from .expiry import ended_reason
from .fields import parse_fields, split_all
from .fsio import locked
from .gitinfo import GitInfo
from .globs import folder_globs, missing_paths
from .instructions import InstructionFiles
from .memory import Memory
from .model import FREE_FIELDS, MATCH_FIELDS, build_item, first_id, redact_written
from .paths import Paths, ensure_gitignore
from .render import enforced_text, list_text, sentence, until_phrase, where_text
from .repeat import merge_repeat, sessions
from .secrets import Redactor
from .store import Store

SECRET_MESSAGE = "not saved, it still looks like it contains a secret ({}). Remove it and try again."
SECRET_IN_FIELD = "{}: `{}` holds something that looks like a secret; give it without that part"
NOW_A_SECRET = "its {} now matches a secret; record it again without that part"
NO_SAME = "same: there is no active item {}; nsit list shows the ids"
NOT_THERE = "note: nothing in this project is at {} yet; if that is the wrong place, record it again with replaces: {}"
ALSO_SHOWS = "{} also shows {}: no record in memory.json, kept as they are."
PLUGIN = "never-say-it-twice"
DEFAULT_BY = "the user"
END_CUE_FIELDS = ("rule", "why", "quote")


@dataclass(frozen=True)
class Result:
    code: int
    text: str


def failure(*messages: str) -> Result:
    return Result(1, "\n".join("nsit: " + message for message in messages))


class MemoryService:
    def __init__(self, ctx: Context, store: Store, files: InstructionFiles, redactor: Redactor) -> None:
        self.ctx = ctx
        self.store = store
        self.files = files
        self.redactor = redactor
        self.notes: List[str] = []

    @classmethod
    def for_context(cls, ctx: Context) -> MemoryService:
        paths = Paths(ctx.root)
        redactor = Redactor.for_project(ctx.root)
        return cls(ctx, Store(paths, redactor), InstructionFiles(paths, redactor), redactor)

    def remember(self, body: str) -> Result:
        return self._guarded(self._remember, body)

    def end(self, item_id: str, why: str, by: str = "") -> Result:
        return self._guarded(self._end, item_id, why, by)

    def list(self, show_all: bool = False) -> Result:
        return self._guarded(self._list, show_all)

    def expire(self) -> List[dict]:
        """Ends the active items whose end condition is met and returns them; never raises.

        Without memory.json or an active item that has an until, nothing is locked or written.
        """
        try:
            if not self.store.paths.memory_file.exists() or not _can_end(self.store.load()):
                return []
            with self._locked():
                return self._expire(self._load())
        except (StoreError, SecretBlocked, OSError):
            return []

    def blocked(self, item_id: str) -> None:
        """Adds to the item's history that the guard stopped a call, never what the call was; never raises."""
        try:
            with self._locked():
                memory = self.store.load()
                item = memory.get(item_id)
                if item is not None:
                    entry = {"when": self.ctx.timestamp, "event": "blocked", "session": self.ctx.session_id}
                    item.setdefault("history", []).append(entry)
                    self.store.save(memory)
        except Exception:
            pass

    def _expire(self, memory: Memory) -> List[dict]:
        git = GitInfo(self.ctx.root)
        ended: List[dict] = []
        noted = False
        for item in [item for item in memory.items if item.get("until")]:
            before = dict(item["until"])
            reason = ended_reason(item, self.ctx, git)
            noted = noted or item["until"] != before
            if reason and memory.get(item.get("id")) is item:
                ended.append(memory.archive_item(item["id"], "ended", reason, self.ctx.timestamp, PLUGIN))
        if ended or noted:
            self._commit(memory)
        return ended

    def _guarded(self, action: Callable[..., Result], *args: Any) -> Result:
        self.notes = []
        try:
            result = action(*args)
        except InputError as error:
            result = failure(*map(self.redactor.redact, error.messages))
        except SecretBlocked as error:
            result = failure(SECRET_MESSAGE.format(error.what))
        except StoreError as error:
            result = failure(str(error))
        return Result(result.code, "\n".join([result.text] + self.notes))

    def _remember(self, body: str) -> Result:
        fields, errors = parse_fields(body)
        if errors:
            raise InputError(errors)
        self._clean(fields)
        item = build_item(fields, self.ctx, "")
        applies = item["applies_to"]
        applies["paths"] = folder_globs(applies["paths"], self.ctx.root)
        self._refuse(redact_written(item, self.redactor.redact))
        said = [" ".join(fields.get(key, [])) for key in END_CUE_FIELDS]
        if item["until"] and not says_when_it_ends(said):
            raise InputError([NO_END_CUE])
        if item["enforce"] and not says_it_bans(said):
            item["enforce"] = None
            del fields["forbid"]
            fields.pop("enforce", None)
            self.notes.append(NO_BAN)
        item["enforce"] = item["enforce"] or edit_ban(item["rule"], applies["paths"])
        with self._locked():
            memory = self._load()
            existing, said_again = self._kept(memory, item, fields)
            if existing is not None:
                return self._repeat(memory, existing, item, fields, said_again)
            replaced = _ids(fields.get("replaces", []))
            changed = None if replaced else memory.find_changed(item)
            archived = self._add(memory, item, replaced or ([changed["id"]] if changed else []))
            self._commit(memory)
        return Result(0, self._confirmation("Saved " + item["id"], item, fields, archived))

    def _clean(self, fields: Dict[str, List[str]]) -> None:
        """Redacts the free text typed into fields; match text must not change, or it would match nothing.

        An until line is checked once it is parsed, with the item: only then is it known to be more than a keyword.
        """
        for key in FREE_FIELDS:
            if fields.get(key):
                fields[key] = [self.redactor.redact(" ".join(fields[key]))]
        changed: Dict[str, str] = {}
        for key in MATCH_FIELDS:
            for value in fields.get(key, []):
                redacted = self.redactor.redact(value)
                if redacted != value:
                    changed.setdefault(key, redacted)
        self._refuse(changed)

    def _refuse(self, changed: Dict[str, str]) -> None:
        if changed:
            raise InputError([SECRET_IN_FIELD.format(field, redacted) for field, redacted in changed.items()])

    def _kept(self, memory: Memory, item: dict, fields: Dict[str, List[str]]) -> Tuple[Optional[dict], bool]:
        """The kept item this call says again or corrects, and whether it counts as said again."""
        if fields.get("same"):
            named = " ".join(fields["same"])
            existing = memory.get(named)
            if existing is None:
                raise InputError([NO_SAME.format(named)])
            return existing, True
        existing = None if fields.get("replaces") else memory.find_same(item)
        return existing, existing is not None and self.ctx.session_id not in sessions(existing)

    def _add(self, memory: Memory, item: dict, replaced: Sequence[str]) -> List[str]:
        item["id"] = memory.allocate_id(item["kind"], self.files.shown_ids())
        why = "replaced by {}: {}".format(item["id"], item["rule"])
        archived = [
            memory.archive_item(old_id, "replaced", why, self.ctx.timestamp, item["source"]["who"])["id"]
            for old_id in replaced
        ]
        memory.add(item)
        return archived

    def _repeat(
        self, memory: Memory, existing: dict, item: dict, fields: Dict[str, List[str]], said_again: bool
    ) -> Result:
        changed = merge_repeat(existing, item, fields, said_again, self.ctx)
        self._commit(memory)
        headline = ("Updated " if changed else "Already kept as ") + existing["id"]
        if said_again:
            headline += " (said again, {} times now)".format(existing["times_said"])
        return Result(0, self._confirmation(headline, existing, fields))

    def _end(self, item_id: str, why: str, by: str) -> Result:
        item_id = self.redactor.redact(item_id)
        reason = self.redactor.redact(" ".join(why.split()))
        if not reason:
            raise InputError(["give the reason it stops applying: nsit end {} <reason>".format(item_id or "<id>")])
        with self._locked():
            memory = self._load()
            place = (memory.get(item_id) or {}).get("lives_in", "")
            who = self.redactor.redact(" ".join(by.split())) or DEFAULT_BY
            ended = memory.archive_item(item_id, "ended", reason, self.ctx.timestamp, who)
            self._commit(memory)
        lines = ["Ended {}: {}".format(ended["id"], sentence(ended.get("rule"))), "  why: " + sentence(reason)]
        return Result(0, "\n".join(lines + ["  removed from: " + place]))

    def _list(self, show_all: bool) -> Result:
        memory = self.store.load()
        entries = memory.items + memory.archive
        for entry in entries:
            redact_written(entry, self.redactor.redact)
        also = [ALSO_SHOWS.format(name, ", ".join(ids)) for name, ids in self.files.unknown_ids(entries)]
        return Result(0, "\n".join([list_text(memory, show_all)] + also))

    def _locked(self) -> ContextManager[None]:
        ensure_gitignore(self.store.paths)
        return locked(self.store.paths.lock_file)

    def _load(self) -> Memory:
        """memory.json with the text people wrote redacted again, since a .env value may be newer than an item.

        When that changes the match text of an active item, the item would match nothing any more: it is ended, and
        a note says so.
        """
        memory = self.store.load()
        for entry in memory.archive:
            redact_written(entry, self.redactor.redact)
        for item in list(memory.items):
            changed = redact_written(item, self.redactor.redact)
            if changed:
                why = NOW_A_SECRET.format(", ".join(changed))
                memory.archive_item(item["id"], "ended", why, self.ctx.timestamp, PLUGIN)
                self.notes.append("note: {} was ended: {}".format(item["id"], why))
        if self.notes:
            self._commit(memory)
        return memory

    def _commit(self, memory: Memory) -> List[str]:
        changes = self.files.plan(memory.items, memory.archive)
        self.store.save(memory)
        return self.files.apply(changes)

    def _confirmation(
        self, headline: str, item: dict, fields: Dict[str, List[str]], replaced: Sequence[str] = ()
    ) -> str:
        missing = missing_paths(item["applies_to"]["paths"], self.ctx.root)
        note = [NOT_THERE.format(", ".join(missing), item["id"])] if missing else []
        if fields.get("enforce") and not item.get("enforce"):
            note.append(ENFORCE_ALONE)
        return "\n".join([confirmation(headline, item, replaced)] + note)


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


def _can_end(memory: Memory) -> bool:
    return any(item.get("until") for item in memory.items)


def _ids(values: Sequence[str]) -> List[str]:
    """The id in each entry of a replaces value; the entries as typed when none holds an id, for the error message."""
    entries = split_all(values)
    return list(dict.fromkeys(first_id(entry) for entry in entries if first_id(entry))) or entries
