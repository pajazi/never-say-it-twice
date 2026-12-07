from __future__ import annotations

import json
import unittest

from nsit.fsio import atomic_write_text, read_text
from tests.support import HookFlowTestCase

RULES_FILE = ".claude/rules/never-say-it-twice/migrations.md"


class CarriedSecretTest(HookFlowTestCase):
    """A line the kept files carry without a record loses a value that enters .env later, like a line with one."""

    HOST = "pg-" + "blue" + "9k4w" + ".svc" + ".corp"

    def setUp(self):
        super().setUp()
        (self.root / "migrations").mkdir()

    def forget(self, item_id: str) -> None:
        memory = self.memory()
        memory["items"] = [item for item in memory["items"] if item["id"] != item_id]
        atomic_write_text(self.paths.memory_file, json.dumps(memory, indent=2) + "\n")

    def holders(self) -> list:
        found = (path for path in self.root.rglob("*.md") if self.HOST in read_text(path))
        return sorted(path.relative_to(self.root).as_posix() for path in found)

    def test_a_rules_file_that_only_holds_a_line_without_a_record(self):
        rule = "rule: Test every migration against {} first\nwhy: prod broke once\npaths: migrations/"
        self.assertEqual(self.remember(rule.format(self.HOST))[0], 0)
        self.assertEqual(self.remember("rule: Use tabs in Makefiles\nwhy: make needs them")[0], 0)
        self.forget("R1")
        self.context("s2")
        self.assertEqual(self.holders(), [RULES_FILE])
        atomic_write_text(self.root / ".env", "PGHOST=" + self.HOST + "\n")
        self.assertNotIn(self.HOST, self.context("s3"))
        self.assertEqual(self.holders(), [])
        self.assertIn("- Test every migration against [redacted] first.", read_text(self.root / RULES_FILE))
        self.assertTrue(read_text(self.root / RULES_FILE).rstrip().endswith("[R1]"))
        self.assertFalse(self.paths.errors_log.exists())

    def test_a_line_without_a_record_in_the_block_of_claude_md(self):
        rule = "rule: Point the staging jobs at {}\nwhy: the old host is gone"
        self.assertEqual(self.remember(rule.format(self.HOST))[0], 0)
        self.assertEqual(self.remember("rule: Use tabs in Makefiles\nwhy: make needs them")[0], 0)
        self.forget("R1")
        atomic_write_text(self.root / ".env", "PGHOST=" + self.HOST + "\n")
        self.context("s2")
        self.assertEqual(self.holders(), [])
        self.assertIn("- Point the staging jobs at [redacted].", read_text(self.claude_md))


    def test_lines_are_kept_clean_when_memory_json_is_gone(self):
        rule = "rule: Point the staging jobs at {}\nwhy: the old host is gone"
        self.assertEqual(self.remember(rule.format(self.HOST))[0], 0)
        scoped = "rule: Test every migration against {} first\nwhy: prod broke once\npaths: migrations/"
        self.assertEqual(self.remember(scoped.format(self.HOST))[0], 0)
        self.paths.memory_file.unlink()
        self.context("s2")
        self.assertEqual(self.holders(), [RULES_FILE, "CLAUDE.md"])
        atomic_write_text(self.root / ".env", "PGHOST=" + self.HOST + "\n")
        self.assertNotIn(self.HOST, self.context("s3"))
        self.assertEqual(self.holders(), [])
        self.assertIn("- Point the staging jobs at [redacted].", read_text(self.claude_md))
        self.assertFalse(self.paths.memory_file.exists())
        self.assertFalse(self.paths.errors_log.exists())

    def test_a_project_the_plugin_keeps_nothing_in_is_left_untouched(self):
        atomic_write_text(self.claude_md, "# Shop\n\nUse pnpm.\n")
        self.context("s1")
        self.assertFalse(self.paths.data_dir.exists())
        self.assertEqual(read_text(self.claude_md), "# Shop\n\nUse pnpm.\n")

if __name__ == "__main__":
    unittest.main()
