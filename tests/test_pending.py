from __future__ import annotations

import unittest

from nsit.fsio import atomic_write_text, read_text
from nsit.paths import Paths
from nsit.pending import FAILED, RULE, Pending, Reminded
from tests.support import temp_root


class PendingTest(unittest.TestCase):
    def setUp(self):
        self.paths = Paths(temp_root(self))
        self.pending = Pending(self.paths)

    def test_nothing_is_set_and_nothing_is_written_before_a_mark(self):
        self.assertFalse(self.pending.is_set("s1", RULE))
        self.assertEqual(self.pending.marks("s1"), [])
        self.pending.clear()
        self.assertFalse(self.paths.data_dir.exists())

    def test_mark_sets_it_for_that_session_only(self):
        self.pending.mark("s1", RULE)
        self.assertTrue(self.pending.is_set("s1", RULE))
        self.assertFalse(self.pending.is_set("s1", FAILED))
        self.assertFalse(self.pending.is_set("s2", RULE))
        self.assertFalse(self.pending.is_set("", RULE))
        self.assertEqual(self.paths.rel(self.paths.pending_file), ".claude/never-say-it-twice/state/pending.json")
        self.assertEqual(read_text(self.paths.pending_file), '{"session": "s1", "flags": ["rule"]}\n')
        self.assertEqual(read_text(self.paths.gitignore), "state/\n")

    def test_a_session_can_hold_both_flags_and_a_repeated_mark_changes_nothing(self):
        self.pending.mark("s1", FAILED)
        self.pending.mark("s1", RULE)
        self.pending.mark("s1", FAILED)
        self.assertEqual(self.pending.marks("s1"), [FAILED, RULE])
        self.assertEqual(read_text(self.paths.pending_file), '{"session": "s1", "flags": ["failed", "rule"]}\n')

    def test_a_later_mark_moves_it_to_the_other_session(self):
        self.pending.mark("s1", RULE)
        self.pending.mark("s2", FAILED)
        self.assertEqual((self.pending.marks("s1"), self.pending.marks("s2")), ([], [FAILED]))

    def test_clear_removes_every_flag(self):
        self.pending.mark("s1", RULE)
        self.pending.mark("s1", FAILED)
        self.pending.clear()
        self.assertEqual(self.pending.marks("s1"), [])
        self.assertFalse(self.paths.pending_file.exists())
        self.pending.clear()

    def test_a_file_that_cannot_be_read_means_not_set(self):
        for text in ("", "{ broken", "[]", "null", '"s1"', '{"session": 1}', '{"other": "s1"}', "\udcff", '{"session": "s1"}',
                     '{"session": "s1", "flags": "rule"}', '{"session": "s1", "flags": [1, null]}'):
            atomic_write_text(self.paths.pending_file, text)
            self.assertFalse(self.pending.is_set("s1", RULE), text)
        self.paths.pending_file.unlink()
        self.paths.pending_file.mkdir()
        self.assertFalse(self.pending.is_set("s1", RULE))

    def test_reminded_keeps_the_ids_of_one_session_in_its_own_file(self):
        reminded = Reminded(self.paths)
        reminded.mark("s1", "R1")
        reminded.mark("s1", "R3")
        self.assertEqual((reminded.is_set("s1", "R1"), reminded.is_set("s1", "R2"), reminded.is_set("s2", "R1")), (True, False, False))
        self.assertEqual(self.paths.rel(self.paths.reminded_file), ".claude/never-say-it-twice/state/reminded.json")
        self.assertEqual(read_text(self.paths.reminded_file), '{"session": "s1", "ids": ["R1", "R3"]}\n')
        self.assertFalse(self.paths.pending_file.exists())
        reminded.mark("s2", "R2")
        self.assertEqual(read_text(self.paths.reminded_file), '{"session": "s2", "ids": ["R2"]}\n')


if __name__ == "__main__":
    unittest.main()
