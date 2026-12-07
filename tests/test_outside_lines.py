from __future__ import annotations

import unittest

from nsit.fsio import atomic_write_text, read_text
from nsit.outside import may_instruct, outside_notes
from tests.support import PNPM, FakeRedactor, ServiceTestCase

NOTE = (
    "note: {} line {} may say the same or the opposite: `{}`. If it does, remove that line with the Edit tool so this"
    " is written once; leave it if it is about something else."
)
HAND_WRITTEN = "# Shop\n\n  - Use npm for installs.\r\n- Write commit messages in English.\n"
JUST_NPM = "rule: Use npm.\nwhy: The CI image only has npm.\nnew: yes"


class OutsideLinesTest(ServiceTestCase):
    def setUp(self):
        super().setUp()
        self.claude_md = self.root / "CLAUDE.md"

    def test_a_hand_written_line_that_says_the_opposite_is_pointed_at(self):
        atomic_write_text(self.claude_md, HAND_WRITTEN)
        result = self.remember(PNPM)
        self.assertEqual(result.code, 0)
        self.assertTrue(result.text.startswith("Saved R1: Use pnpm, not npm.\n"), result.text)
        self.assertEqual(result.text.split("\n")[4:], [NOTE.format("CLAUDE.md", 3, "- Use npm for installs.")])
        self.assertTrue(read_text(self.claude_md).startswith(HAND_WRITTEN))
        self.assertNotIn("for installs", read_text(self.paths.memory_file))

    def test_a_rule_that_replaces_another_gets_the_note_too(self):
        self.remember("rule: Use yarn.\nwhy: It was there first.")
        atomic_write_text(self.claude_md, HAND_WRITTEN + read_text(self.claude_md))
        result = self.remember(PNPM + "replaces: R1")
        self.assertEqual(result.text.split("\n")[-1], NOTE.format("CLAUDE.md", 3, "- Use npm for installs."))

    def test_the_block_headings_comments_fences_and_imports_give_none(self):
        text = "# Use pnpm, not npm\n<!-- use pnpm, not npm -->\n``` use pnpm npm\n@use/pnpm/npm\n\nTabs, not spaces.\n"
        atomic_write_text(self.claude_md, text)
        self.assertNotIn("note:", self.remember(PNPM).text)
        self.assertIn("- Use pnpm, not npm. Why:", read_text(self.claude_md))
        again = self.remember(JUST_NPM)
        self.assertEqual((again.code, again.text.count("note:")), (0, 0), again.text)

    def test_a_line_that_is_only_a_tag_gives_none(self):
        text = "<pnpm-npm>\nUse npm for installs.\n</pnpm-npm>\n<npm>use pnpm for installs</npm>\n<npm:pnpm.v2>\n"
        atomic_write_text(self.claude_md, text)
        self.assertEqual(self.remember(PNPM).text.split("\n")[4:], [
            NOTE.format("CLAUDE.md", 2, "Use npm for installs."),
            NOTE.format("CLAUDE.md", 4, "<npm>use pnpm for installs</npm>"),
        ])

    def test_what_may_instruct(self):
        for line in ("<work-log>", "</work-log>", "<testing-notes>", "<ns:tag.v2>", "# Use pnpm", "<!-- use pnpm -->",
                     "```sh", "~~~", "@AGENTS.md"):
            self.assertFalse(may_instruct(line), line)
        for line in ("<b>Use pnpm</b>", "Use <name> as the prefix.", "<never push to main>", "< 5 retries", "<>",
                     "- Use pnpm", "<work-log> is the tag", "Keep it in </work-log>", "<a><b>"):
            self.assertTrue(may_instruct(line), line)

    def test_every_claude_md_and_agents_md_are_read(self):
        atomic_write_text(self.root / ".claude" / "CLAUDE.md", "\n\nAlways use pnpm for installs in CI.\n")
        atomic_write_text(self.root / "AGENTS.md", "Use npm for installs\n")
        self.assertEqual(self.remember(PNPM).text.split("\n")[4:], [
            NOTE.format(".claude/CLAUDE.md", 3, "Always use pnpm for installs in CI."),
            NOTE.format("AGENTS.md", 1, "Use npm for installs"),
        ])

    def test_a_file_reached_under_two_names_is_read_once(self):
        atomic_write_text(self.root / "AGENTS.md", "Use npm for installs\n")
        self.claude_md.symlink_to("AGENTS.md")
        notes = self.remember(PNPM).text.split("\n")[4:]
        self.assertEqual(notes, [NOTE.format("CLAUDE.md", 1, "Use npm for installs")])

    def test_at_most_three_lines_are_named(self):
        atomic_write_text(self.claude_md, "Use npm for installs.\n" * 5)
        notes = self.remember(PNPM).text.split("\n")[4:]
        self.assertEqual(notes, [NOTE.format("CLAUDE.md", number, "Use npm for installs.") for number in (1, 2, 3)])

    def test_the_quoted_line_is_redacted_cut_and_free_of_backticks(self):
        line = "Use `npm` with the token " + FakeRedactor.MARKER + " for installs " + "x" * 200
        atomic_write_text(self.claude_md, line + "\n")
        result = self.service(redactor=FakeRedactor()).remember(PNPM)
        quoted = ("Use 'npm' with the token [redacted] for installs " + "x" * 200)[:160]
        self.assertEqual(result.text.split("\n")[4:], [NOTE.format("CLAUDE.md", 1, quoted)])
        self.assertNotIn(FakeRedactor.MARKER, result.text)

    def test_a_repeat_and_a_refusal_get_no_note(self):
        atomic_write_text(self.claude_md, HAND_WRITTEN)
        self.remember(PNPM)
        self.assertNotIn("note:", self.remember(PNPM, "s2").text)
        self.assertNotIn("note:", self.remember("rule: Use npm for installs.\nwhy: CI only has npm.", "s2").text)

    def test_missing_files_and_a_folder_in_their_place_give_none(self):
        (self.root / "AGENTS.md").mkdir()
        self.assertEqual(outside_notes(self.paths, "Use pnpm, not npm.", FakeRedactor().redact), [])


if __name__ == "__main__":
    unittest.main()
