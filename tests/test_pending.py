from __future__ import annotations

import unittest

from nsit.fsio import atomic_write_text, read_text
from nsit.paths import Paths
from nsit.pending import ASKED, BROKEN_AGAIN, FAILED, Pending, Reminded
from tests.support import temp_root


class PendingTest(unittest.TestCase):
    def setUp(self):
        self.paths = Paths(temp_root(self))
        self.pending = Pending(self.paths)

    def test_nothing_is_set_and_nothing_is_written_before_a_mark(self):
        self.assertFalse(self.pending.is_set("s1", FAILED))
        self.assertEqual((self.pending.marks("s1"), self.pending.counts("s1")), ([], (0, 0)))
        self.pending.clear()
        self.pending.recorded("s1")
        self.assertFalse(self.paths.data_dir.exists())

    def test_mark_sets_it_for_that_session_only(self):
        self.pending.mark("s1", FAILED)
        self.assertTrue(self.pending.is_set("s1", FAILED))
        self.assertFalse(self.pending.is_set("s2", FAILED))
        self.assertFalse(self.pending.is_set("", FAILED))
        self.assertEqual(self.paths.rel(self.paths.pending_file), ".claude/never-say-it-twice/state/pending.json")
        self.assertEqual(read_text(self.paths.pending_file), '{"session": "s1", "flags": ["failed"]}\n')
        self.assertEqual(read_text(self.paths.gitignore), "state/\n")

    def test_a_session_holds_the_flag_next_to_the_count_and_a_repeated_mark_changes_nothing(self):
        self.pending.mark("s1", FAILED)
        self.pending.stated("s1", 2)
        self.pending.mark("s1", FAILED)
        self.assertEqual((self.pending.marks("s1"), self.pending.counts("s1")), ([FAILED], (2, 0)))
        written = '{"session": "s1", "flags": ["failed"], "rule": {"stated": 2, "recorded": 0}}\n'
        self.assertEqual(read_text(self.paths.pending_file), written)

    def test_each_recording_counts_one_and_takes_the_failed_flag(self):
        self.pending.stated("s1", 3)
        self.pending.mark("s1", FAILED)
        self.pending.recorded("s1")
        self.assertEqual((self.pending.marks("s1"), self.pending.counts("s1")), ([], (3, 1)))
        self.pending.recorded("s1")
        written = '{"session": "s1", "rule": {"stated": 3, "recorded": 2}, "flags": []}\n'
        self.assertEqual(read_text(self.paths.pending_file), written)

    def test_the_count_never_passes_what_was_stated(self):
        self.pending.stated("s1", 2)
        for _ in range(4):
            self.pending.recorded("s1")
        self.assertEqual(self.pending.counts("s1"), (0, 0))
        self.assertFalse(self.paths.pending_file.exists())
        self.pending.mark("s1", FAILED)
        self.pending.recorded("s1")
        self.assertFalse(self.paths.pending_file.exists())

    def test_a_new_prompt_starts_the_count_again(self):
        self.pending.stated("s1", 3)
        self.pending.recorded("s1")
        self.pending.stated("s1", 1)
        self.assertEqual(self.pending.counts("s1"), (1, 0))

    def test_a_new_prompt_keeps_only_the_failed_flag(self):
        for mark in (FAILED, ASKED, BROKEN_AGAIN):
            self.pending.mark("s1", mark)
        self.pending.stated("s1", 1)
        self.assertEqual((self.pending.marks("s1"), self.pending.counts("s1")), ([FAILED], (1, 0)))
        self.pending.stated("s2", 2)
        self.assertEqual(read_text(self.paths.pending_file), '{"session": "s2", "rule": {"stated": 2, "recorded": 0}}\n')

    def test_after_a_complaint_the_file_stays_and_holds_the_ids_that_were_saved(self):
        self.pending.stated("s1", 1, broken_again=True)
        self.assertEqual((self.pending.marks("s1"), self.pending.saved("s1")), ([BROKEN_AGAIN], []))
        for item_id in ("R5", "", "R5", "L2"):
            self.pending.recorded("s1", item_id)
        self.assertEqual((self.pending.counts("s1"), self.pending.saved("s1")), ((1, 1), ["R5", "L2"]))
        written = '{"session": "s1", "flags": ["broken again"], "rule": {"stated": 1, "recorded": 1}, "saved": ["R5", "L2"]}\n'
        self.assertEqual(read_text(self.paths.pending_file), written)
        self.assertEqual(self.pending.saved("s2"), [])
        self.pending.stated("s1", 1)
        self.pending.recorded("s1", "R6")
        self.assertFalse(self.paths.pending_file.exists())

    def test_the_asked_mark_goes_with_the_next_recording(self):
        self.pending.mark("s1", ASKED)
        self.assertEqual(read_text(self.paths.pending_file), '{"session": "s1", "flags": ["asked"]}\n')
        self.pending.recorded("s1", "R1")
        self.assertFalse(self.paths.pending_file.exists())

    def test_another_sessions_file_is_ignored_until_this_one_writes(self):
        self.pending.stated("s1", 2)
        self.pending.recorded("s2")
        self.assertEqual((self.pending.counts("s1"), self.pending.counts("s2")), ((2, 0), (0, 0)))
        self.pending.mark("s2", FAILED)
        self.assertEqual((self.pending.counts("s1"), self.pending.marks("s1")), ((0, 0), []))
        self.assertEqual(self.pending.marks("s2"), [FAILED])
        self.assertEqual(read_text(self.paths.pending_file), '{"session": "s2", "flags": ["failed"]}\n')

    def test_clear_removes_everything(self):
        self.pending.stated("s1", 1)
        self.pending.mark("s1", FAILED)
        self.pending.clear()
        self.assertEqual((self.pending.marks("s1"), self.pending.counts("s1")), ([], (0, 0)))
        self.assertFalse(self.paths.pending_file.exists())
        self.pending.clear()

    def test_a_file_that_cannot_be_read_means_nothing_is_open(self):
        for text in ("", "{ broken", "[]", "null", '"s1"', '{"session": 1}', '{"other": "s1"}', "\udcff",
                     '{"session": "s1"}', '{"session": "s1", "flags": "failed"}',
                     '{"session": "s1", "flags": [1, null], "rule": [2, 1]}',
                     '{"session": "s1", "rule": {"stated": -2}}', '{"session": "s1", "rule": {"stated": "2", "recorded": 1}}',
                     '{"session": "s1", "rule": {"stated": true, "recorded": true}}'):
            atomic_write_text(self.paths.pending_file, text)
            self.assertEqual((self.pending.marks("s1"), self.pending.counts("s1")), ([], (0, 0)), text)
        for rule, counts in (('{"stated": 2, "recorded": 5}', (2, 2)), ('{"stated": 2, "recorded": -1}', (2, 0)),
                             ('{"stated": 2, "recorded": null}', (2, 0)), ('{"stated": 2}', (2, 0))):
            atomic_write_text(self.paths.pending_file, '{"session": "s1", "rule": ' + rule + "}")
            self.assertEqual(self.pending.counts("s1"), counts, rule)
        self.paths.pending_file.unlink()
        self.paths.pending_file.mkdir()
        self.assertFalse(self.pending.is_set("s1", FAILED))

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
