from __future__ import annotations

import unittest

from nsit.fsio import atomic_write_text, read_text
from nsit.paths import Paths
from nsit.pending import Pending
from tests.support import temp_root


class PendingTest(unittest.TestCase):
    def setUp(self):
        self.paths = Paths(temp_root(self))
        self.pending = Pending(self.paths)

    def test_nothing_is_set_and_nothing_is_written_before_a_mark(self):
        self.assertFalse(self.pending.is_set("s1"))
        self.pending.clear()
        self.assertFalse(self.paths.data_dir.exists())

    def test_mark_sets_it_for_that_session_only(self):
        self.pending.mark("s1")
        self.assertTrue(self.pending.is_set("s1"))
        self.assertFalse(self.pending.is_set("s2"))
        self.assertFalse(self.pending.is_set(""))
        self.assertEqual(self.paths.rel(self.paths.pending_file), ".claude/never-say-it-twice/state/pending.json")
        self.assertEqual(read_text(self.paths.pending_file), '{"session": "s1"}\n')
        self.assertEqual(read_text(self.paths.gitignore), "state/\n")

    def test_a_later_mark_moves_it_to_the_other_session(self):
        self.pending.mark("s1")
        self.pending.mark("s2")
        self.assertEqual((self.pending.is_set("s1"), self.pending.is_set("s2")), (False, True))

    def test_clear_removes_the_file(self):
        self.pending.mark("s1")
        self.pending.clear()
        self.assertFalse(self.pending.is_set("s1"))
        self.assertFalse(self.paths.pending_file.exists())
        self.pending.clear()

    def test_a_file_that_cannot_be_read_means_not_set(self):
        for text in ("", "{ broken", "[]", "null", '"s1"', '{"session": 1}', '{"other": "s1"}', "\udcff"):
            atomic_write_text(self.paths.pending_file, text)
            self.assertFalse(self.pending.is_set("s1"), text)
        self.paths.pending_file.unlink()
        self.paths.pending_file.mkdir()
        self.assertFalse(self.pending.is_set("s1"))


if __name__ == "__main__":
    unittest.main()
