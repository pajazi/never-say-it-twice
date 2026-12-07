from __future__ import annotations

from typing import Any, Callable, ContextManager, List, Optional, Sequence

from .adopt import adopted
from .conditions import ENFORCE_ALONE
from .context import Context
from .errorlog import log_error
from .errors import InputError, SecretBlocked, StoreError
from .fsio import locked
from .globs import missing_paths
from .instructions import InstructionFiles
from .intake import read_item
from .memory import Memory
from .model import first_id, redact_written, written_texts
from .named import Fields, kept, leave_out, named_ids, replaced_ids
from .outside import outside_notes
from .paths import Paths, ensure_gitignore
from .pending import Reminded
from .render import list_text, sentence
from .repeat import merge_repeat
from .results import (
    ALSO_SHOWS, DEFAULT_BY, ENDED_NOTE, LOOKS_LIKE, MANUAL_END, NO_BRANCH, NOT_THERE, SECRET_MESSAGE, Result,
    confirmation, failure, not_replaced,
)
from .secrets import Redactor
from .store import Store
from .upkeep import end_what_is_over, note_branch, redact_again, unknown_branch

CLEANING = "cleaning"


class MemoryService:
    def __init__(self, ctx: Context, store: Store, files: InstructionFiles, redactor: Redactor) -> None:
        self.ctx = ctx
        self.store = store
        self.files = files
        self.redactor = redactor
        self.notes: List[str] = []
        self.ended: List[dict] = []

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
        """Ends the active items whose end condition is met or whose match text is a secret today; never raises.

        Returns them. Every kept text that names a secret today is redacted on the way. Without memory.json, or
        with neither an until nor such a text in it, nothing is locked or written.
        """
        self.ended = []
        try:
            if not self.store.paths.memory_file.exists() or not self._needs_upkeep(self.store.load()):
                return []
            with self._locked():
                memory = self._load()
                over, noted = end_what_is_over(memory, self.ctx)
                if over or noted:
                    self._commit(memory)
                return self.ended + over
        except (StoreError, SecretBlocked, OSError):
            return self.ended

    def sync(self) -> List[str]:
        """Writes the kept files that no longer say what memory.json holds; never raises.

        Returns the names of those that hold rules after that, not of a file that was removed or lost its block.
        """
        try:
            if not self.store.paths.memory_file.exists() and not self.files.shown_ids():
                return []
            with self._locked():
                memory = self._load()
                return self.files.written_back(memory.items, memory.archive)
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

    def _needs_upkeep(self, memory: Memory) -> bool:
        """Whether an item can end by itself or a kept text names a secret today; otherwise no lock is taken."""
        written = [written_texts(entry) for entry in memory.items + memory.archive]
        return any(item.get("until") for item in memory.items) or self.redactor.find_secret_in(written) is not None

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
        item, fields, notes = read_item(body, self.ctx, self.redactor)
        self.notes += notes
        with self._locked():
            memory = self._load()
            still_kept = self._named(memory, item, fields)
            existing, said_again = kept(memory, item, fields, self.ctx.session_id)
            if existing is not None:
                self.notes += not_replaced(still_kept, existing["id"])
                return self._repeat(memory, existing, item, fields, said_again)
            replaced = replaced_ids(fields)
            changed = None if replaced else memory.find_changed(item)
            close = None if replaced or changed or fields.get("new") else memory.find_close(item)
            if close is not None:
                raise InputError([LOOKS_LIKE.format(close["id"], sentence(close.get("rule")))])
            archived = self._add(memory, item, replaced or ([changed["id"]] if changed else []))
            self._commit(memory)
            self._brought_up(item)
        self.notes += not_replaced(still_kept, item["id"])
        self.notes += outside_notes(self.store.paths, item["rule"], self.redactor.redact)
        return Result(0, self._confirmation("Saved " + item["id"], item, fields, archived))

    def _named(self, memory: Memory, item: dict, fields: Fields) -> List[dict]:
        """Takes on record the lines the call names by id, and returns the rules a replaces line named that stay.

        A line whose id is then left out as about something else is not adopted: it stays exactly as it is shown.
        """
        lines = [self._adopt(memory, named) for named in named_ids(fields)]
        still_kept, notes = leave_out(memory, item, fields)
        self.notes += notes
        for line in lines:
            if line is not None and line["id"] not in named_ids(fields):
                memory.forget(line)
        return still_kept

    def _adopt(self, memory: Memory, named: object) -> Optional[dict]:
        """Gives memory a record of the line the kept files show under that id, when memory.json has none of it."""
        item_id = first_id(named)
        known = {str(entry.get("id", "")).upper() for entry in memory.items + memory.archive}
        line = self.files.shown_lines().get(item_id) if item_id and item_id not in known else None
        if not line:
            return None
        item = adopted(item_id, line, self.ctx, self.redactor.redact)
        memory.add(item)
        return item

    def _brought_up(self, item: dict) -> None:
        """A lesson recorded in this session is known to it: the guard brings it up from the next session on."""
        if item.get("kind") == "lesson":
            Reminded(self.store.paths).mark(self.ctx.session_id, item["id"])

    def _add(self, memory: Memory, item: dict, replaced: Sequence[str]) -> List[str]:
        item["id"] = memory.allocate_id(item["kind"], self.files.shown_ids())
        why = "replaced by {}: {}".format(item["id"], item["rule"])
        archived = [
            memory.archive_item(old_id, "replaced", why, self.ctx.timestamp, item["source"]["who"])["id"]
            for old_id in replaced
        ]
        memory.add(item)
        note_branch(item, self.ctx)
        return archived

    def _repeat(self, memory: Memory, existing: dict, item: dict, fields: Fields, said_again: bool) -> Result:
        changed = merge_repeat(existing, item, fields, said_again, self.ctx)
        note_branch(existing, self.ctx)
        self._commit(memory)
        self._brought_up(existing)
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
            self._adopt(memory, item_id)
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
        a note says so. What it changed is saved at once and then written to the kept files; when one of those
        cannot be written, memory.json is clean all the same and the error is logged.
        """
        memory = self.store.load()
        ended, changed = redact_again(memory, self.redactor.redact, self.ctx.timestamp)
        if changed:
            self.store.save(memory)
            self.ended += ended
            self.notes += [ENDED_NOTE.format(item["id"], item["ended"]["why"]) for item in ended]
            try:
                self.files.sync(memory.items, memory.archive)
            except StoreError as error:
                log_error(self.ctx, CLEANING, error)
                raise
        return memory

    def _commit(self, memory: Memory) -> List[str]:
        changes = self.files.plan(memory.items, memory.archive)
        self.store.save(memory)
        return self.files.apply(changes)

    def _confirmation(self, headline: str, item: dict, fields: Fields, replaced: Sequence[str] = ()) -> str:
        missing = missing_paths(item["applies_to"]["paths"], self.ctx.root)
        note = [NOT_THERE.format(", ".join(missing), item["id"])] if missing else []
        enforce, until = item.get("enforce") or {}, item.get("until") or {}
        if fields.get("enforce") and (not enforce or enforce.get("derived")):
            note.append(ENFORCE_ALONE)
        if until.get("type") == "manual":
            note.append(MANUAL_END.format(item["id"]))
        branch = unknown_branch(item, self.ctx.root)
        if branch:
            note.append(NO_BRANCH.format(branch))
        return "\n".join([confirmation(headline, item, replaced)] + note)
