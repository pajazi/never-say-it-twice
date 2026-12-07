from __future__ import annotations

import unittest

from nsit.fsio import atomic_write_text, read_text
from tests.support import CHECKOUT, PNPM, HookFlowTestCase, ServiceTestCase
from tests.test_hook_expiry import DEV_SERVER
from tests.test_hook_flow import NO_RULES, PROTOCOL

RULES_FILE = ".claude/rules/never-say-it-twice/src-pages-checkout.md"
WRITTEN_BACK = (
    "never-say-it-twice wrote its rules back to {0}: they were missing or had been changed by hand. Read {0} now; what"
    " they say applies."
)


class SyncTest(ServiceTestCase):
    def setUp(self):
        super().setUp()
        (self.root / "src" / "pages" / "checkout").mkdir(parents=True)
        self.claude_md = self.root / "CLAUDE.md"
        atomic_write_text(self.claude_md, "# Shop\n")
        self.remember(PNPM)
        self.remember(CHECKOUT)
        self.kept = self.kept_files()

    def test_nothing_is_written_when_the_files_match(self):
        self.assertEqual(self.service("s2").sync(), [])
        self.assertEqual(self.kept_files(), self.kept)

    def test_a_deleted_block_is_written_back(self):
        atomic_write_text(self.claude_md, "# Shop\n")
        self.assertEqual(self.service("s2").sync(), ["CLAUDE.md"])
        self.assertEqual(self.kept_files(), self.kept)

    def test_a_kept_line_edited_by_hand_is_written_back(self):
        atomic_write_text(self.claude_md, read_text(self.claude_md).replace("Use pnpm, not npm.", "Use npm."))
        self.assertEqual(self.service("s2").sync(), ["CLAUDE.md"])
        self.assertEqual(self.kept_files(), self.kept)

    def test_a_deleted_rules_file_and_a_deleted_claude_md_are_written_back(self):
        (self.root / RULES_FILE).unlink()
        self.claude_md.unlink()
        self.assertEqual(self.service("s2").sync(), [RULES_FILE, "CLAUDE.md"])
        self.assertEqual(read_text(self.root / RULES_FILE).encode("utf-8"), self.kept[RULES_FILE])
        self.assertIn("- Use pnpm, not npm. Why:", read_text(self.claude_md))

    def test_a_memory_file_or_markers_that_cannot_be_read_write_nothing(self):
        atomic_write_text(self.claude_md, read_text(self.claude_md).replace("<!-- never-say-it-twice:end -->\n", ""))
        self.assertEqual(self.service("s2").sync(), [])
        atomic_write_text(self.paths.memory_file, "{ broken")
        (self.root / RULES_FILE).unlink()
        self.assertEqual(self.service("s2").sync(), [])
        self.assertFalse((self.root / RULES_FILE).exists())


class NoMemoryTest(ServiceTestCase):
    def test_without_memory_json_nothing_happens(self):
        atomic_write_text(self.root / "CLAUDE.md", "# Shop\n")
        self.assertEqual(self.service().sync(), [])
        self.assertEqual(sorted(path.name for path in self.root.rglob("*")), ["CLAUDE.md"])


class SessionStartSyncTest(HookFlowTestCase):
    def test_files_changed_by_hand_are_written_back_and_reported_once(self):
        (self.root / "src" / "pages" / "checkout").mkdir(parents=True)
        self.remember(PNPM)
        self.remember(CHECKOUT)
        kept = self.kept_texts()
        untouched = self.context("s2")
        self.assertNotIn("wrote its rules back", untouched)
        self.assertEqual(self.kept_texts(), kept)
        self.claude_md.unlink()
        atomic_write_text(self.root / RULES_FILE, read_text(self.root / RULES_FILE).replace(" alone.", " as it is."))
        lines = self.context("s3").split("\n")
        self.assertEqual(lines[1], WRITTEN_BACK.format(RULES_FILE + ", CLAUDE.md"))
        self.assertEqual(lines[:1] + lines[2:], untouched.split("\n"))
        self.assertEqual(self.kept_texts(), kept)
        self.assertEqual(self.context("s3"), untouched)

    def test_a_rule_that_just_ended_is_not_reported_as_written_back(self):
        self.remember(DEV_SERVER)
        self.remember(PNPM)
        text = self.context("s2")
        self.assertIn("Ended since the last session", text)
        self.assertNotIn("wrote its rules back", text)
        self.assertNotIn("[R1]", read_text(self.claude_md))

    def test_without_memory_json_nothing_is_written_or_reported(self):
        atomic_write_text(self.claude_md, "# Shop\n")
        self.assertEqual(self.context("s1"), NO_RULES + "\n" + PROTOCOL)
        self.assertFalse(self.paths.data_dir.exists())


if __name__ == "__main__":
    unittest.main()
