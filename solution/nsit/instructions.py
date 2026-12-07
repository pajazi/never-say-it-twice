from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Sequence, Set, Tuple

from .blocks import marked_text, marker_lines, merge_section
from .errors import SecretBlocked, StoreError
from .fsio import atomic_write_text, read_text, remove_file
from .model import id_order, in_rules_file, placement, written_texts
from .names import group_slug
from .paths import Paths
from .render import RULES_NOTE, claude_section, imports_section, rules_file
from .secrets import Redactor

Changes = Dict[Path, Optional[str]]
AGENTS_IMPORT = "@AGENTS.md"
IMPORT_LINE = re.compile(r"^@AGENTS\.md[ \t]*\r?$", re.M)
ID_LINE = re.compile(r"^.*\[([RL][0-9]+)\][ \t]*\r?$", re.M)
NOT_OURS = "{} was not written by never-say-it-twice; rename it so the plugin can use that name. Nothing was saved."
READ_ONLY = "{} is read-only; make it writable and try again. Nothing was saved."
A_FOLDER = "{} is a folder, not a file; move it away and try again. Nothing was saved."


class InstructionFiles:
    def __init__(self, paths: Paths, redactor: Redactor) -> None:
        self.paths = paths
        self.redactor = redactor

    def sync(self, items: Sequence[dict], archive: Sequence[dict] = ()) -> List[str]:
        return self.apply(self.plan(items, archive))

    def plan(self, items: Sequence[dict], archive: Sequence[dict] = ()) -> Changes:
        """Sets lives_in and works out every file change; raises before anything is written.

        A line that ends in an id found in neither items nor archive is carried over: memory.json was lost or is older.
        """
        ordered = sorted(items, key=lambda item: id_order(item.get("id", "")))
        known = _ids(list(ordered) + list(archive))
        claude_md = self.paths.claude_md()
        for item in ordered:
            item["lives_in"] = placement(item, self.paths.rel(claude_md))
        carried = [line for path in self.paths.claude_mds for line in self._carried(marked_text(_read(path)), known)]
        imports = self._imports(claude_md)
        in_claude_md = [item for item in ordered if not in_rules_file(item)]
        section = claude_section(in_claude_md, imports, list(dict.fromkeys(carried)))
        ours = self._our_rules_files()
        rules = self._rules_texts(ordered, ours, known)
        self._check_secrets(ordered, [section] + list(rules.values()))
        changes = self._claude_md_change(claude_md, section, imports)
        for other in self._other_claude_mds(claude_md):
            changes.update(self._claude_md_change(other, ""))
        changes.update(self._rules_changes(rules, ours, known))
        for path in changes:
            self._check_writable(path)
        return changes

    def written_back(self, items: Sequence[dict], archive: Sequence[dict] = ()) -> List[str]:
        """Writes the files that no longer say what the items hold; returns those that hold kept rules after that."""
        changes = self.plan(items, archive)
        self.apply(changes)
        rules_dir = self.paths.rules_dir
        holding = (path for path, text in changes.items() if text and (path.parent == rules_dir or _id_lines(text)))
        return sorted(self.paths.rel(path) for path in holding)

    def apply(self, changes: Changes) -> List[str]:
        for path, text in changes.items():
            if text is None:
                remove_file(path)
            else:
                atomic_write_text(path, text)
        self._drop_empty_rules_dir()
        return sorted(self.paths.rel(path) for path in changes)

    def shown_ids(self) -> List[str]:
        """Every id the kept files show, whether memory.json has a record of it or not."""
        return [shown for _, text in self._shown_texts() for shown, _ in _id_lines(text)]

    def shown_lines(self) -> Dict[str, str]:
        """The first line the kept files show for each id."""
        lines: Dict[str, str] = {}
        for _, text in self._shown_texts():
            for shown, line in _id_lines(text):
                lines.setdefault(shown, line)
        return lines

    def unknown_ids(self, entries: Iterable[dict]) -> List[Tuple[str, List[str]]]:
        """Per kept file, the ids it shows that none of entries has."""
        known = _ids(entries)
        found = []
        for path, text in self._shown_texts():
            unknown = sorted({shown for shown, _ in _id_lines(text)} - known, key=id_order)
            if unknown:
                found.append((self.paths.rel(path), unknown))
        return found

    def _carried(self, text: str, known: Set[str]) -> List[str]:
        """The lines of text whose id is not known, as they are but for anything that reads as a secret today."""
        return [self._without_secrets(line) for shown, line in _id_lines(text) if shown not in known]

    def _without_secrets(self, line: str) -> str:
        id_at = line.rindex("[")
        return self.redactor.redact(line[:id_at]) + line[id_at:]

    def _left_alone(self, text: str, known: Set[str]) -> Optional[str]:
        """What stays of a rules file no item needs: its text while a line has an id that is not known, else None.

        Such a line is carried where it is, as it is but for anything that reads as a secret today.
        """
        carried = [line for shown, line in _id_lines(text) if shown not in known]
        for line in carried:
            text = text.replace(line, self._without_secrets(line))
        return text if carried else None

    def _shown_texts(self) -> Iterator[Tuple[Path, str]]:
        for path in self.paths.claude_mds:
            yield path, marked_text(_read(path))
        for path, text in self._our_rules_files().items():
            yield path, text

    def _imports(self, claude_md: Path) -> List[str]:
        """Keeps AGENTS.md loading when the plugin creates CLAUDE.md, since Claude Code then stops reading it."""
        kept = IMPORT_LINE.search(marked_text(_read(claude_md))) is not None
        creating = not claude_md.exists() and not claude_md.is_symlink()
        return [AGENTS_IMPORT] if kept or (creating and self.paths.agents_md.exists()) else []

    def _other_claude_mds(self, chosen: Path) -> Iterator[Path]:
        for path in self.paths.claude_mds:
            if path != chosen and marker_lines(_read(path)) and not _same_file(path, chosen):
                yield path

    def _check_secrets(self, items: Sequence[dict], texts: Iterable[str]) -> None:
        what = self.redactor.find_secret_in([written_texts(item) for item in items])
        what = what or next((found for found in map(self.redactor.find_pattern, texts) if found), None)
        if what:
            raise SecretBlocked(what)

    def _claude_md_change(self, path: Path, section: str, imports: Sequence[str] = ()) -> Changes:
        """An emptied block that held the import keeps it while the file has other text; an empty file is deleted.

        A file that differs from the wanted one only in its line endings is left as it is.
        """
        current = _read(path)
        try:
            wanted = merge_section(current, section)
            if imports and not section and wanted:
                wanted = merge_section(current, imports_section(imports))
        except ValueError as problem:
            message = "{} has {}. Fix it by hand; it was left as it is.".format(self.paths.rel(path), problem)
            raise StoreError(message) from None
        if _unix(wanted) == _unix(current):
            return {}
        return {path: None if not wanted and not path.is_symlink() else wanted}

    def _rules_texts(self, items: Sequence[dict], ours: Dict[Path, str], known: Set[str]) -> Dict[Path, str]:
        groups: Dict[Tuple[str, ...], List[dict]] = {}
        for item in items:
            if in_rules_file(item):
                groups.setdefault(tuple(sorted(set(item["applies_to"]["paths"]))), []).append(item)
        texts: Dict[Path, str] = {}
        for key, group in groups.items():
            path = self.paths.rules_dir / (group_slug(key) + ".md")
            texts[path] = rules_file(key, group, self._carried(ours.get(path, ""), known))
        return texts

    def _our_rules_files(self) -> Dict[Path, str]:
        rules_dir = self.paths.rules_dir
        files = sorted(path for path in rules_dir.glob("*.md") if path.is_file()) if rules_dir.is_dir() else []
        found = {path: read_text(path) for path in files}
        return {path: text for path, text in found.items() if RULES_NOTE in text}

    def _rules_changes(self, wanted: Dict[Path, str], ours: Dict[Path, str], known: Set[str]) -> Changes:
        """A file of ours that is no longer wanted goes, unless it shows an id memory.json has no record of.

        Such a file is written only to take out of those lines what reads as a secret today.
        """
        left = {path: self._left_alone(text, known) for path, text in ours.items() if path not in wanted}
        changes: Changes = {path: text for path, text in left.items() if text != ours[path]}
        for path, text in sorted(wanted.items()):
            current = ours[path] if path in ours else _read(path)
            if path not in ours and current.strip():
                raise StoreError(NOT_OURS.format(self.paths.rel(path)))
            if current != text:
                changes[path] = text
        return changes

    def _check_writable(self, path: Path) -> None:
        name = self.paths.rel(path)
        target = path.resolve() if path.is_symlink() else path
        if target.is_dir():
            raise StoreError(A_FOLDER.format(name))
        folder = target.parent
        while not folder.exists():
            folder = folder.parent
        if target.exists() and not os.access(target, os.W_OK):
            raise StoreError(READ_ONLY.format(name))
        if not os.access(folder, os.W_OK):
            raise StoreError(READ_ONLY.format("the folder of " + name))

    def _drop_empty_rules_dir(self) -> None:
        rules_dir = self.paths.rules_dir
        if rules_dir.is_dir() and not any(rules_dir.iterdir()):
            rules_dir.rmdir()


def _read(path: Path) -> str:
    return "" if path.is_dir() else read_text(path)


def _unix(text: str) -> str:
    return text.replace("\r\n", "\n")


def _ids(entries: Iterable[dict]) -> Set[str]:
    return {str(entry.get("id", "")).upper() for entry in entries}


def _id_lines(text: str) -> List[Tuple[str, str]]:
    """(id, line) for each line that ends in an id such as [R2]."""
    return [(line.group(1), line.group(0).rstrip("\r")) for line in ID_LINE.finditer(text)]


def _same_file(path: Path, other: Path) -> bool:
    return path.exists() and other.exists() and os.path.samefile(path, other)
