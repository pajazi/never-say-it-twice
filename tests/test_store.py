from __future__ import annotations

import json
import os
import stat
import unittest
from pathlib import Path

from nsit.errors import SecretBlocked, StoreError
from nsit.fsio import atomic_write_text, locked, read_text, remove_file
from nsit.memory import Memory
from nsit.paths import Paths
from nsit.secrets import ENV_VALUE, Redactor
from nsit.store import Store
from tests.support import FakeRedactor, make_item, temp_root


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        self.paths = Paths(self.root)
        self.store = Store(self.paths, FakeRedactor())

    def memory_with_item(self, **fields):
        memory = Memory.empty()
        memory.add(make_item(memory.allocate_id("rule"), **fields))
        return memory

    def test_round_trip(self):
        memory = self.memory_with_item(rule="Prefer the café's API client.", paths="src/api/")
        self.store.save(memory)
        self.assertEqual(self.store.load().to_dict(), memory.to_dict())

    def test_file_format(self):
        memory = self.memory_with_item(rule="Prefer the café's API client.")
        self.store.save(memory)
        text = self.paths.memory_file.read_text(encoding="utf-8")
        self.assertEqual(text, json.dumps(memory.to_dict(), indent=2, ensure_ascii=False) + "\n")
        self.assertIn("café", text)
        self.assertTrue(text.startswith('{\n  "about": "Kept by the never-say-it-twice'))

    def test_missing_file_loads_empty_and_creates_nothing(self):
        self.assertEqual(self.store.load().to_dict(), Memory.empty().to_dict())
        self.assertFalse(self.paths.data_dir.exists())

    def test_blank_file_loads_empty(self):
        atomic_write_text(self.paths.memory_file, "\n")
        self.assertEqual(self.store.load().items, [])

    def test_corrupt_json_raises_and_is_never_overwritten(self):
        atomic_write_text(self.paths.memory_file, '{"items": [')
        with self.assertRaises(StoreError) as caught:
            self.store.load()
        self.assertIn(".claude/never-say-it-twice/memory.json is not valid JSON", str(caught.exception))
        with self.assertRaises(StoreError):
            self.store.save(self.memory_with_item())
        self.assertEqual(read_text(self.paths.memory_file), '{"items": [')

    def test_wrong_shape_raises(self):
        for text in ("[]", '{"items": {}}', '{"items": ["R1"]}', '{"archive": 3}'):
            atomic_write_text(self.paths.memory_file, text)
            with self.assertRaises(StoreError, msg=text):
                self.store.load()
            self.assertEqual(read_text(self.paths.memory_file), text)

    def test_a_malformed_field_names_the_problem(self):
        cases = {
            '{"next_ids": "R5", "items": []}': "next_ids is not a map of numbers",
            '{"next_ids": {"R": "two"}}': "next_ids is not a map of numbers",
            '{"items": [{"id": "R1", "applies_to": ["src/**"]}]}': "item R1: applies_to is not a map",
            '{"items": [{"id": "R1", "applies_to": {"paths": "src/"}}]}': "item R1: applies_to.paths is not a list of text",
            '{"archive": [{"id": "R2", "until": "merged x"}]}': "item R2: until is not a map",
            '{"items": [{"id": "R3", "source": "chat"}]}': "item R3: source is not a map",
        }
        for text, problem in cases.items():
            atomic_write_text(self.paths.memory_file, text)
            with self.assertRaises(StoreError) as caught:
                self.store.load()
            self.assertIn("is not a never-say-it-twice memory file ({})".format(problem), str(caught.exception))

    def test_an_unchanged_file_is_not_written_again(self):
        memory = self.memory_with_item()
        self.store.save(memory)
        os.utime(self.paths.memory_file, (0, 0))
        self.store.save(self.store.load())
        self.assertEqual(self.paths.memory_file.stat().st_mtime, 0)

    def test_secret_blocks_the_save(self):
        memory = self.memory_with_item(why="the key is " + FakeRedactor.MARKER)
        with self.assertRaises(SecretBlocked) as caught:
            self.store.save(memory)
        self.assertEqual(caught.exception.what, FakeRedactor.NAME)
        self.assertNotIn(FakeRedactor.MARKER, str(caught.exception))
        self.assertFalse(self.paths.data_dir.exists())

    def test_secret_leaves_the_existing_file_alone(self):
        self.store.save(self.memory_with_item())
        before = read_text(self.paths.memory_file)
        with self.assertRaises(SecretBlocked):
            self.store.save(self.memory_with_item(rule="Use " + FakeRedactor.MARKER))
        self.assertEqual(read_text(self.paths.memory_file), before)

    def test_env_values_are_looked_for_only_in_what_people_wrote(self):
        store = Store(self.paths, Redactor(["active", "created", "s1", "applies_to", "about"]))
        store.save(self.memory_with_item())
        self.assertEqual(store.load().items[0]["status"], "active")
        with self.assertRaises(SecretBlocked) as caught:
            store.save(self.memory_with_item(why="it is active again"))
        self.assertEqual(caught.exception.what, ENV_VALUE)

    def test_gitignore_is_created_once(self):
        self.store.save(Memory.empty())
        self.assertEqual(read_text(self.paths.gitignore), "state/\n")
        atomic_write_text(self.paths.gitignore, "state/\nmine\n")
        self.store.save(Memory.empty())
        self.assertEqual(read_text(self.paths.gitignore), "state/\nmine\n")


class PathsTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        self.paths = Paths(self.root)

    def test_layout(self):
        data = self.root / ".claude" / "never-say-it-twice"
        self.assertEqual(self.paths.data_dir, data)
        self.assertEqual(self.paths.memory_file, data / "memory.json")
        self.assertEqual(self.paths.state_dir, data / "state")
        self.assertEqual(self.paths.errors_log, data / "state" / "errors.log")
        self.assertEqual(self.paths.lock_file, data / "state" / "lock")
        self.assertEqual(self.paths.gitignore, data / ".gitignore")
        self.assertEqual(self.paths.rules_dir, self.root / ".claude" / "rules" / "never-say-it-twice")
        self.assertEqual(self.paths.rel(self.paths.memory_file), ".claude/never-say-it-twice/memory.json")

    def test_claude_md_choice(self):
        self.assertEqual(self.paths.claude_mds, (self.root / "CLAUDE.md", self.root / ".claude" / "CLAUDE.md"))
        self.assertEqual(self.paths.claude_md(), self.root / "CLAUDE.md")
        atomic_write_text(self.root / ".claude" / "CLAUDE.md", "x")
        self.assertEqual(self.paths.claude_md(), self.root / ".claude" / "CLAUDE.md")
        atomic_write_text(self.root / "CLAUDE.md", "x")
        self.assertEqual(self.paths.claude_md(), self.root / "CLAUDE.md")


class FsioTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)

    def test_atomic_write_creates_parents_and_leaves_no_temp_file(self):
        target = self.root / "a" / "b" / "file.txt"
        atomic_write_text(target, "one\ntwo\n")
        atomic_write_text(target, "three\n")
        self.assertEqual(target.read_bytes(), b"three\n")
        self.assertEqual(os.listdir(target.parent), ["file.txt"])

    def test_atomic_write_keeps_the_file_mode(self):
        target = self.root / "script.sh"
        atomic_write_text(target, "a")
        os.chmod(target, 0o751)
        atomic_write_text(target, "b")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o751)

    def test_atomic_write_goes_through_a_symlink(self):
        real = self.root / "docs" / "AGENTS.md"
        atomic_write_text(real, "old")
        link = self.root / "CLAUDE.md"
        link.symlink_to(Path("docs") / "AGENTS.md")
        atomic_write_text(link, "new")
        self.assertTrue(link.is_symlink())
        self.assertEqual(real.read_text(), "new")

    def test_read_text_keeps_bytes(self):
        target = self.root / "crlf.md"
        target.write_bytes(b"a\r\nb\xff\r\n")
        text = read_text(target)
        self.assertEqual(text[:3], "a\r\n")
        atomic_write_text(target, text)
        self.assertEqual(target.read_bytes(), b"a\r\nb\xff\r\n")
        self.assertEqual(read_text(self.root / "missing.md"), "")

    def test_remove_file(self):
        target = self.root / "x.txt"
        atomic_write_text(target, "x")
        remove_file(target)
        remove_file(target)
        self.assertFalse(target.exists())

    def test_locked(self):
        lock = self.root / "state" / "lock"
        with locked(lock):
            self.assertTrue(lock.exists())
        with locked(lock):
            pass


if __name__ == "__main__":
    unittest.main()
