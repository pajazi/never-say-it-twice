from __future__ import annotations

import os
import stat
import unittest

from nsit.errors import StoreError
from nsit.fsio import read_text
from nsit.render import SECTION_END, claude_section, imports_section, item_line, rules_file
from tests.support import FakeRedactor, SyncTestCase, make_item

RULES = ".claude/rules/never-say-it-twice/"


class LostRecordTest(SyncTestCase):
    """memory.json lost or older than the files: a line whose id has no record stays as it is."""

    def setUp(self):
        super().setUp()
        self.rules_path = self.paths.rules_dir / "src-pages-checkout.md"
        self.files.sync([self.wide, self.second, self.scoped])
        self.new = make_item("R4", root=self.root, rule="Run make lint before pushing.")

    def test_lines_without_a_record_stay_above_the_new_items(self):
        self.files.sync([self.new])
        lines = [item_line(self.wide), item_line(self.second)]
        self.assertEqual(read_text(self.claude_md), claude_section([self.new], carried=lines) + "\n")
        self.assertEqual(read_text(self.rules_path), rules_file(["src/pages/checkout/**"], [self.scoped]))

    def test_a_line_with_a_record_is_removed_and_the_others_stay(self):
        self.files.sync([self.new], [self.wide])
        self.assertEqual(read_text(self.claude_md), claude_section([self.new], carried=[item_line(self.second)]) + "\n")

    def test_the_block_stays_when_only_such_lines_are_left(self):
        self.assertEqual(self.files.sync([]), [])
        self.assertEqual(read_text(self.claude_md), claude_section([self.wide, self.second]) + "\n")
        self.assertTrue(self.rules_path.exists())

    def test_a_rules_file_keeps_such_a_line_above_its_new_items(self):
        same_folder = make_item("R5", root=self.root, rule="Ask Mia first.", paths="src/pages/checkout/")
        self.files.sync([same_folder], [self.wide, self.second])
        expected = rules_file(["src/pages/checkout/**"], [same_folder], [item_line(self.scoped)])
        self.assertEqual(read_text(self.rules_path), expected)
        self.assertLess(expected.index("[R3]"), expected.index("[R5]"))
        self.assertFalse(self.claude_md.exists())

    def test_lines_are_carried_exactly_also_from_a_crlf_file(self):
        odd = "-   Tabs,\tnot spaces.  Because: Ana said so  [R9]"
        text = read_text(self.claude_md).replace(SECTION_END, odd + "\n" + SECTION_END).replace("\n", "\r\n")
        self.write(self.claude_md, text)
        self.files.sync([self.new], [self.wide, self.second])
        self.assertEqual(read_text(self.claude_md), claude_section([self.new], carried=[odd]) + "\r\n")

    def test_a_carried_line_is_rewritten_without_what_reads_as_a_secret(self):
        leaky = "- Rotate {} weekly. Why: {} leaked. [R9]".format(FakeRedactor.MARKER, FakeRedactor.MARKER)
        self.write(self.claude_md, read_text(self.claude_md).replace(SECTION_END, leaky + "\n" + SECTION_END))
        self.files.sync([self.new], [self.wide, self.second])
        clean = "- Rotate [redacted] weekly. Why: [redacted] leaked. [R9]"
        self.assertEqual(read_text(self.claude_md), claude_section([self.new], carried=[clean]) + "\n")
        self.assertEqual(self.files.sync([self.new], [self.wide, self.second]), [])

    def test_a_rules_file_no_item_needs_keeps_such_a_line_without_what_reads_as_a_secret(self):
        leaky = "- Test against {} first. Why: {} broke once. [R9]".format(FakeRedactor.MARKER, FakeRedactor.MARKER)
        before = read_text(self.rules_path)
        self.write(self.rules_path, before + leaky + "\n" + leaky + "\n")
        kept = [self.wide, self.second]
        self.assertEqual(self.files.sync(kept, [self.scoped]), [RULES + "src-pages-checkout.md"])
        clean = "- Test against [redacted] first. Why: [redacted] broke once. [R9]\n"
        self.assertEqual(read_text(self.rules_path), before + clean + clean)
        self.assertEqual(self.files.written_back(kept, [self.scoped]), [])
        self.assertEqual(self.files.sync(kept, [self.scoped, make_item("R9")]), [RULES + "src-pages-checkout.md"])
        self.assertFalse(self.rules_path.exists())

    def test_without_any_record_both_kinds_of_file_lose_what_reads_as_a_secret(self):
        leaky = "- Rotate {} weekly. Why: it leaked. [R9]".format(FakeRedactor.MARKER)
        self.write(self.claude_md, read_text(self.claude_md).replace(SECTION_END, leaky + "\n" + SECTION_END))
        self.write(self.rules_path, read_text(self.rules_path) + leaky.replace("R9", "R8") + "\n")
        self.assertEqual(self.files.sync([]), [RULES + "src-pages-checkout.md", "CLAUDE.md"])
        clean = "- Rotate [redacted] weekly. Why: it leaked. [R9]"
        carried = [item_line(self.wide), item_line(self.second), clean]
        self.assertEqual(read_text(self.claude_md), claude_section([], carried=carried) + "\n")
        scoped = rules_file(["src/pages/checkout/**"], [self.scoped])
        self.assertEqual(read_text(self.rules_path), scoped + clean.replace("R9", "R8") + "\n")
        self.assertEqual(self.files.sync([]), [])

    def test_a_rules_file_no_item_needs_is_left_as_it_is_while_no_line_reads_as_a_secret(self):
        odd = "-   Tabs,\tnot spaces.  Because: Ana said so  [R9]\r\n"
        text = self.write(self.rules_path, read_text(self.rules_path) + odd)
        self.assertEqual(self.files.sync([self.wide, self.second], [self.scoped]), [])
        self.assertEqual(read_text(self.rules_path), text)

    def test_lines_from_a_block_in_the_other_claude_md_move_along(self):
        dot_claude_md = self.root / ".claude" / "CLAUDE.md"
        self.write(dot_claude_md, "# Team\n\n" + claude_section([make_item("R8", rule="Use tabs.")]) + "\n")
        self.files.sync([self.new], [self.wide, self.second])
        self.assertEqual(read_text(dot_claude_md), "# Team\n")
        self.assertIn("- Use tabs. Why: npm rewrites the lockfile.", read_text(self.claude_md))

    def test_shown_ids_and_those_without_a_record(self):
        self.assertEqual(self.files.shown_ids(), ["R1", "R2", "R3"])
        self.assertEqual(self.files.unknown_ids([self.wide, self.second, self.scoped]), [])
        self.assertEqual(self.files.unknown_ids([self.second]), [("CLAUDE.md", ["R1"]), (RULES + "src-pages-checkout.md", ["R3"])])
        self.assertEqual(self.files.unknown_ids([]), [("CLAUDE.md", ["R1", "R2"]), (RULES + "src-pages-checkout.md", ["R3"])])

    def test_ids_outside_the_block_or_in_other_peoples_files_are_not_ours(self):
        self.write(self.claude_md, "- my own note [R7]\n\n" + read_text(self.claude_md))
        self.write(self.paths.rules_dir / "team.md", "- by hand [R8]\n")
        self.assertEqual(self.files.shown_ids(), ["R1", "R2", "R3"])


class AgentsImportTest(SyncTestCase):
    def setUp(self):
        super().setUp()
        self.write(self.root / "AGENTS.md", "# Agents\n")

    def test_a_rule_that_mentions_the_import_adds_no_import_line(self):
        mine = self.write(self.claude_md, "# Mine\n")
        mention = make_item("R1", root=self.root, rule="Keep @AGENTS.md and CLAUDE.md in sync.")
        self.files.sync([mention])
        self.files.sync([mention, self.second])
        self.assertEqual(read_text(self.claude_md), mine + "\n" + claude_section([mention, self.second]) + "\n")
        self.assertNotIn("\n@AGENTS.md\n", read_text(self.claude_md))

    def test_the_import_stays_while_the_file_has_other_text(self):
        self.files.sync([self.wide])
        created = read_text(self.claude_md)
        self.assertEqual(created, claude_section([self.wide], ["@AGENTS.md"]) + "\n")
        notes = "\n# My own notes\nPrefer small PRs.\n"
        self.write(self.claude_md, created + notes)
        self.files.sync([], [self.wide])
        self.assertEqual(read_text(self.claude_md), imports_section(["@AGENTS.md"]) + "\n" + notes)
        self.files.sync([self.second], [self.wide])
        self.assertEqual(read_text(self.claude_md), claude_section([self.second], ["@AGENTS.md"]) + "\n" + notes)

    def test_the_file_goes_when_nothing_but_the_import_is_left(self):
        self.files.sync([self.wide])
        self.assertEqual(self.files.sync([], [self.wide]), ["CLAUDE.md"])
        self.assertFalse(self.claude_md.exists())


class WritableTest(SyncTestCase):
    def assert_refused(self, items, message):
        with self.assertRaises(StoreError) as caught:
            self.files.plan(items)
        self.assertEqual(str(caught.exception), message)

    @unittest.skipIf(os.geteuid() == 0, "root can write everywhere")
    def test_a_read_only_claude_md_is_not_rewritten(self):
        original = self.write(self.claude_md, "# Mine\n")
        os.chmod(self.claude_md, 0o444)
        self.assert_refused([self.wide], "CLAUDE.md is read-only; make it writable and try again. Nothing was saved.")
        self.assertEqual(read_text(self.claude_md), original)
        self.assertEqual(stat.S_IMODE(self.claude_md.stat().st_mode), 0o444)
        self.assertEqual(self.files.sync([self.scoped]), [RULES + "src-pages-checkout.md"])

    @unittest.skipIf(os.geteuid() == 0, "root can write everywhere")
    def test_a_read_only_folder_is_reported_before_anything_is_written(self):
        self.write(self.claude_md, "# Mine\n")
        os.chmod(self.root, 0o555)
        self.addCleanup(os.chmod, self.root, 0o755)
        message = "the folder of {} is read-only; make it writable and try again. Nothing was saved."
        self.assert_refused([self.wide], message.format("CLAUDE.md"))
        self.assert_refused([self.scoped], message.format(RULES + "src-pages-checkout.md"))

    def test_a_folder_where_the_file_should_be_is_reported(self):
        (self.claude_md / "notes").mkdir(parents=True)
        self.assert_refused([self.wide], "CLAUDE.md is a folder, not a file; move it away and try again. Nothing was saved.")
        self.assertEqual(self.files.shown_ids(), [])
        (self.paths.rules_dir / "src-pages-checkout.md").mkdir(parents=True)
        self.assert_refused(
            [self.scoped], RULES + "src-pages-checkout.md is a folder, not a file; move it away and try again. Nothing was saved."
        )


if __name__ == "__main__":
    unittest.main()
