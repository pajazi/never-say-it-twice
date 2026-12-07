from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest import mock

from nsit import instructions
from nsit.errors import SecretBlocked, StoreError
from nsit.fsio import read_text
from nsit.instructions import InstructionFiles
from nsit.render import SECTION_END, SECTION_START, claude_section, rules_file
from nsit.secrets import ENV_VALUE, Redactor
from tests.support import FakeRedactor, SyncTestCase, make_item


class ClaudeMdTest(SyncTestCase):
    def test_creates_claude_md(self):
        self.assertEqual(self.files.sync([self.wide]), ["CLAUDE.md"])
        self.assertEqual(read_text(self.claude_md), claude_section([self.wide]) + "\n")
        self.assertEqual(self.wide["lives_in"], "CLAUDE.md")

    def test_appends_after_text_ending_with_a_newline(self):
        original = self.write(self.claude_md, "# Project\n\nUse tabs.\n")
        self.files.sync([self.wide])
        self.assertEqual(read_text(self.claude_md), original + "\n" + claude_section([self.wide]) + "\n")

    def test_appends_after_text_without_a_trailing_newline(self):
        original = self.write(self.claude_md, "# Project\n\nUse tabs.")
        self.files.sync([self.wide])
        self.assertEqual(read_text(self.claude_md), original + "\n\n" + claude_section([self.wide]))
        self.assertEqual(self.files.sync([self.wide]), [])
        self.files.sync([self.wide, self.second])
        self.assertEqual(read_text(self.claude_md), original + "\n\n" + claude_section([self.wide, self.second]))

    def test_replaces_the_section_in_place(self):
        before, after = "# Project\r\n\r\nIntro  \n\n", "\n\n## Team notes\nKeep this.\n\n"
        self.write(self.claude_md, before + claude_section([self.wide]) + after)
        self.assertEqual(self.files.sync([self.wide, self.second]), ["CLAUDE.md"])
        self.assertEqual(read_text(self.claude_md), before + claude_section([self.wide, self.second]) + after)

    def test_removes_the_section_and_the_blank_line(self):
        crlf = "# P\r\n\r\nUse pnpm."
        for original in ("# Project\n", "# Project\n\n", "# Project", crlf, crlf + "\r\n"):
            self.write(self.claude_md, original)
            self.files.sync([self.wide])
            self.files.sync([self.scoped], [self.wide])
            self.assertEqual(read_text(self.claude_md), original)

    def test_removing_a_section_between_user_text(self):
        self.write(self.claude_md, "Top.\n\n" + claude_section([self.wide]) + "\nBottom.\n")
        self.files.sync([], [self.wide])
        self.assertEqual(read_text(self.claude_md), "Top.\nBottom.\n")

    def test_deletes_the_file_only_when_nothing_else_is_left(self):
        self.files.sync([self.wide])
        self.assertEqual(self.files.sync([], [self.wide]), ["CLAUDE.md"])
        self.assertFalse(self.claude_md.exists())
        self.write(self.claude_md, "Mine.\n")
        self.files.sync([self.wide])
        self.files.sync([], [self.wide])
        self.assertEqual(read_text(self.claude_md), "Mine.\n")

    def test_a_file_left_with_only_whitespace_is_not_deleted(self):
        for original in ("   \n\n", "\n", " "):
            self.write(self.claude_md, original)
            self.files.sync([self.wide])
            self.files.sync([], [self.wide])
            self.assertEqual(read_text(self.claude_md), original)

    def test_no_project_items_and_no_file(self):
        self.assertEqual(self.files.sync([self.scoped]), [".claude/rules/never-say-it-twice/src-pages-checkout.md"])
        self.assertFalse(self.claude_md.exists())

    def test_untouched_empty_file_is_kept(self):
        self.write(self.claude_md, "")
        self.assertEqual(self.files.sync([]), [])
        self.assertTrue(self.claude_md.exists())

    def test_prefers_dot_claude_claude_md_when_only_that_exists(self):
        dot_claude_md = self.root / ".claude" / "CLAUDE.md"
        original = self.write(dot_claude_md, "# Team rules\n")
        self.assertEqual(self.files.sync([self.wide]), [".claude/CLAUDE.md"])
        self.assertEqual(read_text(dot_claude_md), original + "\n" + claude_section([self.wide]) + "\n")
        self.assertFalse(self.claude_md.exists())
        self.assertEqual(self.wide["lives_in"], ".claude/CLAUDE.md")

    def test_symlinked_claude_md_is_written_through(self):
        agents = self.root / "AGENTS.md"
        original = self.write(agents, "# Agents\n")
        self.claude_md.symlink_to("AGENTS.md")
        self.files.sync([self.wide])
        self.assertTrue(self.claude_md.is_symlink())
        self.assertEqual(read_text(agents), original + "\n" + claude_section([self.wide]) + "\n")
        self.files.sync([], [self.wide])
        self.assertTrue(self.claude_md.is_symlink())
        self.assertEqual(read_text(agents), original)

    def test_symlink_is_not_deleted_when_it_becomes_empty(self):
        self.write(self.root / "AGENTS.md", "")
        self.claude_md.symlink_to("AGENTS.md")
        self.files.sync([self.wide])
        self.files.sync([], [self.wide])
        self.assertTrue(self.claude_md.is_symlink())
        self.assertEqual(read_text(self.root / "AGENTS.md"), "")

    def test_unpaired_markers_raise_and_change_nothing(self):
        for broken in ("Mine.\n" + SECTION_START + "\n- old line\n", "- old line [R1]\n" + SECTION_END + "\n"):
            self.write(self.claude_md, broken)
            with self.assertRaises(StoreError):
                self.files.sync([self.wide, self.scoped])
            self.assertEqual(read_text(self.claude_md), broken)
            self.assertFalse(self.paths.rules_dir.exists())

    def test_a_second_block_is_dropped(self):
        top, notes = "# Team\n\n", "\n\n## Notes\n\n"
        self.write(self.claude_md, top + claude_section([self.second]) + notes + claude_section([self.wide]) + "\n")
        self.files.sync([self.second], [self.wide])
        self.assertEqual(read_text(self.claude_md), top + claude_section([self.second]) + "\n\n## Notes\n")

    def test_markers_quoted_in_the_persons_text_are_left_alone(self):
        example = "```markdown\n" + SECTION_START + "\n- (rules go here)\n" + SECTION_END + "\n```\n"
        for quoted in ("# Notes\n\n" + example + "\nDo not edit between them.\n",
                       "# Notes\n\nThe block ends with `" + SECTION_END + "`; leave it alone.\n",
                       "# Notes\n\nThe block starts with `" + SECTION_START + "`.\n"):
            self.write(self.claude_md, quoted)
            self.assertEqual(self.files.sync([self.wide]), ["CLAUDE.md"])
            self.assertEqual(read_text(self.claude_md), quoted + "\n" + claude_section([self.wide]) + "\n")
            self.files.sync([], [self.wide])
            self.assertEqual(read_text(self.claude_md), quoted)

    def test_crlf_files_get_no_extra_blank_lines(self):
        original = self.write(self.claude_md, "# Project\r\n\r\nUse tabs.\r\n")
        for _ in range(3):
            self.files.sync([self.wide])
            self.write(self.claude_md, read_text(self.claude_md).replace("\r\n", "\n").replace("\n", "\r\n"))
            self.files.sync([], [self.wide])
        self.assertEqual(read_text(self.claude_md), original)

    def test_a_block_left_in_the_other_claude_md_is_removed(self):
        dot_claude_md = self.root / ".claude" / "CLAUDE.md"
        team = self.write(dot_claude_md, "# Team rules\n")
        self.files.sync([self.wide])
        mine = self.write(self.claude_md, "# Project\n")
        self.assertEqual(self.files.sync([self.second], [self.wide]), [".claude/CLAUDE.md", "CLAUDE.md"])
        self.assertEqual(read_text(dot_claude_md), team)
        self.assertEqual(read_text(self.claude_md), mine + "\n" + claude_section([self.second]) + "\n")

    def test_a_quoted_marker_in_the_other_claude_md_is_not_a_block(self):
        dot_claude_md = self.root / ".claude" / "CLAUDE.md"
        team = self.write(dot_claude_md, "The block ends with `" + SECTION_END + "`.\n")
        self.write(self.claude_md, "# Project\n")
        self.assertEqual(self.files.sync([self.wide]), ["CLAUDE.md"])
        self.assertEqual(read_text(dot_claude_md), team)


class RulesFilesTest(SyncTestCase):
    def rules_files(self):
        return sorted(path.name for path in self.paths.rules_dir.glob("*")) if self.paths.rules_dir.exists() else []

    def test_create_update_delete_without_touching_other_rules(self):
        team_rule = self.write(self.root / ".claude" / "rules" / "team.md", "# Team\n")
        nested = self.write(self.root / ".claude" / "rules" / "frontend" / "style.md", "# Style\n")
        rule_path = self.paths.rules_dir / "src-pages-checkout.md"
        self.assertEqual(self.files.sync([self.scoped]), [self.paths.rel(rule_path)])
        self.assertEqual(read_text(rule_path), rules_file(["src/pages/checkout/**"], [self.scoped]))
        self.assertEqual(self.scoped["lives_in"], ".claude/rules/never-say-it-twice/src-pages-checkout.md")
        same_paths = make_item("R4", root=self.root, rule="Ask Mia first.", paths="./src/pages/checkout/")
        self.files.sync([same_paths, self.scoped])
        self.assertEqual(read_text(rule_path), rules_file(["src/pages/checkout/**"], [self.scoped, same_paths]))
        self.assertEqual(self.files.sync([], [self.scoped, same_paths]), [self.paths.rel(rule_path)])
        self.assertFalse(self.paths.rules_dir.exists())
        self.assertEqual(read_text(self.root / ".claude" / "rules" / "team.md"), team_rule)
        self.assertEqual(read_text(self.root / ".claude" / "rules" / "frontend" / "style.md"), nested)

    def test_one_file_per_path_set(self):
        other = make_item("R4", root=self.root, rule="Use the API client.", paths="src/api/, lib/api/")
        reordered = make_item("R5", root=self.root, rule="Log every call.", paths="lib/api/**, src/api/**")
        self.files.sync([self.scoped, other, reordered])
        names = self.rules_files()
        self.assertEqual(len(names), 2)
        self.assertIn("src-pages-checkout.md", names)
        self.assertEqual(other["lives_in"], reordered["lives_in"])
        self.assertIn(other["lives_in"].rsplit("/", 1)[1], names)

    def test_stale_files_in_our_folder_are_removed_but_other_files_stay(self):
        self.write(self.paths.rules_dir / "old-group.md", rules_file(["old/**"], []))
        self.write(self.paths.rules_dir / "notes.txt", "not ours to delete")
        team = self.write(self.paths.rules_dir / "team-notes.md", "# Written by hand\n")
        self.files.sync([self.scoped])
        self.assertEqual(self.rules_files(), ["notes.txt", "src-pages-checkout.md", "team-notes.md"])
        self.files.sync([], [self.scoped])
        self.assertEqual(self.rules_files(), ["notes.txt", "team-notes.md"])
        self.assertEqual(read_text(self.paths.rules_dir / "team-notes.md"), team)

    def test_a_hand_written_file_with_our_name_is_never_overwritten(self):
        mine = self.write(self.paths.rules_dir / "src-pages-checkout.md", "# Mine\n")
        with self.assertRaises(StoreError) as caught:
            self.files.sync([self.scoped])
        self.assertIn("src-pages-checkout.md was not written by never-say-it-twice", str(caught.exception))
        self.assertEqual(read_text(self.paths.rules_dir / "src-pages-checkout.md"), mine)

    def test_commands_and_tasks_items_go_to_claude_md_with_their_scope(self):
        command = make_item("R4", root=self.root, commands="git push")
        task = make_item("R5", root=self.root, rule="Bump the version.", tasks="releases")
        both = make_item("R6", root=self.root, rule="Tag it.", paths="src/api/", commands="git push")
        self.assertEqual(self.files.sync([command, task, both]), ["CLAUDE.md"])
        self.assertEqual([item["lives_in"] for item in (command, task, both)], ["CLAUDE.md"] * 3)
        self.assertEqual(read_text(self.claude_md), claude_section([command, task, both]) + "\n")
        text = read_text(self.claude_md)
        self.assertIn(" Applies to: before `git push`. ", text)
        self.assertIn(" Applies to: tasks about releases. ", text)
        self.assertIn(" Applies to: src/api/**; before `git push`. ", text)
        self.assertFalse(self.paths.rules_dir.exists())

    def test_an_item_that_gains_a_command_moves_to_claude_md_and_an_empty_rules_file_goes(self):
        name = ".claude/rules/never-say-it-twice/src-pages-checkout.md"
        other = make_item("R4", root=self.root, rule="Keep the checkout fast.", paths="src/pages/checkout/")
        self.files.sync([self.wide, self.scoped, other])
        self.assertEqual(read_text(self.claude_md), claude_section([self.wide]) + "\n")
        self.scoped["applies_to"]["commands"] = ["git push"]
        self.assertEqual(self.files.sync([self.wide, self.scoped, other]), [name, "CLAUDE.md"])
        self.assertEqual((self.scoped["lives_in"], other["lives_in"]), ("CLAUDE.md", name))
        self.assertEqual(read_text(self.claude_md), claude_section([self.wide, self.scoped]) + "\n")
        self.assertEqual(read_text(self.root / name), rules_file(["src/pages/checkout/**"], [other]))
        other["applies_to"]["tasks"] = ["releases"]
        self.assertEqual(self.files.sync([self.wide, self.scoped, other]), [name, "CLAUDE.md"])
        self.assertFalse(self.paths.rules_dir.exists())


class SafetyTest(SyncTestCase):
    def test_writes_only_when_something_changed(self):
        self.files.sync([self.wide, self.scoped])
        with mock.patch.object(instructions, "atomic_write_text") as write, \
                mock.patch.object(instructions, "remove_file") as remove:
            self.assertEqual(self.files.sync([self.scoped, self.wide]), [])
        write.assert_not_called()
        remove.assert_not_called()

    def test_plan_writes_nothing_until_apply(self):
        changes = self.files.plan([self.wide, self.scoped])
        self.assertEqual(self.scoped["lives_in"], ".claude/rules/never-say-it-twice/src-pages-checkout.md")
        self.assertEqual(os.listdir(self.root), [])
        written = self.files.apply(changes)
        self.assertEqual(written, [".claude/rules/never-say-it-twice/src-pages-checkout.md", "CLAUDE.md"])
        self.assertEqual(read_text(self.claude_md), claude_section([self.wide]) + "\n")

    def test_items_are_written_in_id_order(self):
        self.files.sync([self.second, self.wide])
        self.assertEqual(read_text(self.claude_md), claude_section([self.wide, self.second]) + "\n")

    def test_secret_in_generated_text_writes_nothing(self):
        original = self.write(self.claude_md, "Mine.\n")
        for leaky in (make_item("R4", root=self.root, why="key " + FakeRedactor.MARKER),
                      make_item("R4", root=self.root, rule="Keep " + FakeRedactor.MARKER + " out", paths="src/")):
            with self.assertRaises(SecretBlocked) as caught:
                self.files.sync([self.wide, self.scoped, leaky])
            self.assertEqual(caught.exception.what, FakeRedactor.NAME)
            self.assertEqual(read_text(self.claude_md), original)
            self.assertFalse(self.paths.rules_dir.exists())

    def test_env_values_are_looked_for_only_in_what_people_wrote(self):
        files = InstructionFiles(self.paths, Redactor(["active", "created", "s1", "CLAUDE", "Applies"]))
        self.assertEqual(files.sync([self.wide]), ["CLAUDE.md"])
        with self.assertRaises(SecretBlocked) as caught:
            files.sync([self.wide, make_item("R4", root=self.root, why="it is active again")])
        self.assertEqual(caught.exception.what, ENV_VALUE)

    def test_user_text_outside_the_markers_is_not_checked(self):
        original = self.write(self.claude_md, "Example value: " + FakeRedactor.MARKER + "\n")
        self.files.sync([self.wide])
        self.assertTrue(read_text(self.claude_md).startswith(original))

    def test_written_files_are_plain_utf8_with_lf(self):
        self.files.sync([make_item("R1", root=self.root, rule="Prefer the café API.")])
        raw = Path(self.claude_md).read_bytes()
        self.assertIn("café".encode("utf-8"), raw)
        self.assertNotIn(b"\r", raw)
        self.assertEqual(os.listdir(self.root), ["CLAUDE.md"])


if __name__ == "__main__":
    unittest.main()
