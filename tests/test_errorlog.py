from __future__ import annotations

import unittest

from nsit.errorlog import LINE_LIMIT, LOG_LIMIT, log_error
from nsit.fsio import atomic_write_text, read_text
from nsit.paths import Paths
from nsit.secrets import REDACTED
from tests.support import make_context, temp_root


def raised(error: Exception) -> Exception:
    try:
        raise error
    except Exception as caught:
        return caught


class ErrorLogTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        self.paths = Paths(self.root)
        self.ctx = make_context(self.root)

    def test_appends_one_redacted_line_with_the_place(self):
        key = "sk-" + "ant-" + "a1B2" * 8
        log_error(self.ctx, "PreToolUse", raised(ValueError("bad value " + key + "\nsecond line")))
        log_error(self.ctx, "SessionStart", raised(KeyError("items")))
        lines = read_text(self.paths.errors_log).splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("2026-12-05T10:15:00Z PreToolUse ValueError: bad value " + REDACTED))
        self.assertTrue(lines[0].endswith(" second line (at test_errorlog.py:14)"))
        self.assertTrue(lines[1].startswith("2026-12-05T10:15:00Z SessionStart KeyError: 'items'"))
        self.assertEqual(read_text(self.paths.gitignore), "state/\n")

    def test_long_messages_are_cut(self):
        log_error(self.ctx, "PreToolUse", raised(ValueError("x" * (LINE_LIMIT * 2))))
        self.assertEqual(len(read_text(self.paths.errors_log)), LINE_LIMIT + 1)

    def test_keeps_the_newest_half_past_the_limit(self):
        old = "".join("old line {:06d}\n".format(number) for number in range(LOG_LIMIT // 16 + 1))
        atomic_write_text(self.paths.errors_log, old)
        log_error(self.ctx, "PreToolUse", raised(ValueError("newest")))
        text = read_text(self.paths.errors_log)
        self.assertLessEqual(len(text), LOG_LIMIT // 2)
        self.assertTrue(text.startswith("old line "))
        self.assertTrue(text.endswith("PreToolUse ValueError: newest (at test_errorlog.py:14)\n"))
        self.assertIn(old.splitlines()[-1] + "\n", text)

    def test_never_raises(self):
        atomic_write_text(self.root / ".claude", "a file where the folder should be")
        log_error(self.ctx, "PreToolUse", raised(ValueError("lost")))
        self.assertEqual(read_text(self.root / ".claude"), "a file where the folder should be")
