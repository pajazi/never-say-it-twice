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


class DamagedBlockTest(HookFlowTestCase):
    DAMAGED = (
        "CLAUDE.md has a never-say-it-twice {}: until that stray marker line is removed, never-say-it-twice writes no"
        " instruction file and nsit saves nothing. Tell the user to remove it."
    )
    ON_RECORD = (
        "never-say-it-twice has 1 rule on record for this project in .claude/never-say-it-twice/memory.json; nsit list"
        " prints every rule."
    )
    START = "<!-- never-say-it-twice:start - kept by the never-say-it-twice plugin; change these with nsit, not by hand -->"
    END = "<!-- never-say-it-twice:end -->"

    def test_a_lone_marker_is_reported_at_session_start(self):
        self.remember(PNPM)
        strays = ((self.START, "start marker without an end marker"), (self.END, "end marker without a start marker"))
        for marker, problem in strays:
            text = "# Shop\n\n" + marker + "\n"
            atomic_write_text(self.claude_md, text)
            lines = self.context("s2").split("\n")
            self.assertEqual(lines[:2], [self.ON_RECORD, self.DAMAGED.format(problem)])
            self.assertTrue(lines[2].startswith("When the user states a rule"), lines[2])
            self.assertEqual(read_text(self.claude_md), text)
        self.assertFalse(self.paths.errors_log.exists())

    def test_whole_markers_or_no_claude_md_get_no_such_line(self):
        self.remember(PNPM)
        self.assertNotIn("stray marker", self.context("s2"))
        self.claude_md.unlink()
        self.assertNotIn("stray marker", self.context("s3"))


class WithoutRecordTest(HookFlowTestCase):
    """The summary never says that nothing is kept while the kept files show lines memory.json has no record of."""

    UNRECORDED = (
        " The instruction files show {} that memory.json has no record of: kept as written, and taken on record once"
        " nsit is given the id (same, replaces or nsit end)."
    )
    NONE = "never-say-it-twice: .claude/never-say-it-twice/memory.json holds no rules for this project."
    ONE = "never-say-it-twice keeps 1 rule for this project: 1 in CLAUDE.md. Full records: .claude/never-say-it-twice/memory.json."

    def test_lines_without_a_record_are_counted_at_session_start(self):
        (self.root / "src" / "pages" / "checkout").mkdir(parents=True)
        for body in (PNPM, CHECKOUT, "rule: Write commit messages in English.\nwhy: The team is international."):
            self.assertEqual(self.remember(body)[0], 0)
        kept = self.kept_texts()[1:]
        self.paths.memory_file.unlink()
        self.assertEqual(self.context("s2").split("\n")[0], self.NONE + self.UNRECORDED.format("3 lines"))
        self.assertEqual((self.paths.memory_file.exists(), self.kept_texts()[1:]), (False, kept))
        self.assertEqual(self.bash("nsit end R1 we moved to bun", "s2")[0], 0)
        self.assertEqual(self.context("s3").split("\n")[0], self.NONE + self.UNRECORDED.format("2 lines"))
        self.assertEqual(self.remember("rule: Write commit messages in English.\nwhy: The team is international.\nsame: R3", "s3")[0], 0)
        self.assertEqual(self.context("s4").split("\n")[0], self.ONE + self.UNRECORDED.format("1 line"))


class LineEndingTest(HookFlowTestCase):
    def test_a_block_with_crlf_line_ends_is_not_written_back(self):
        atomic_write_text(self.claude_md, "# Shop\r\n\r\nUse the shop API.\r\n")
        self.remember(PNPM)
        windows = read_text(self.claude_md).replace("\r\n", "\n").replace("\n", "\r\n")
        atomic_write_text(self.claude_md, windows)
        for session in ("s2", "s3"):
            self.assertNotIn("wrote its rules back", self.context(session))
            self.assertEqual(read_text(self.claude_md), windows)
        atomic_write_text(self.claude_md, windows.replace("Use pnpm, not npm.", "Use npm."))
        self.assertIn("wrote its rules back to CLAUDE.md:", self.context("s4"))

    def test_a_file_the_block_was_taken_out_of_is_not_named_as_written_back(self):
        self.remember(PNPM)
        other = self.root / ".claude" / "CLAUDE.md"
        atomic_write_text(other, "# Dot\n\n" + read_text(self.claude_md))
        self.assertNotIn("wrote its rules back", self.context("s2"))
        self.assertEqual(read_text(other), "# Dot\n")
        self.assertIn("[R1]", read_text(self.claude_md))
        self.claude_md.unlink()
        other.unlink()
        self.assertIn(WRITTEN_BACK.format("CLAUDE.md"), self.context("s3"))


class LaterSecretTest(HookFlowTestCase):
    """A value that enters .env after a rule naming it was saved leaves every kept file at the next SessionStart."""

    HOST = "db-" + "stg" + "7q2x" + ".internal" + ".corp"
    PASSWORD = "Zr" + "9!" + "kkQ" + "#3v" + "Lm"
    RULE = "rule: Run migrations against {} first.\nwhy: Staging comes first, until the cutover.\n"

    def taken_out(self, value: str, env_line: str, more: str = "") -> None:
        self.assertEqual(self.remember(self.RULE.format(value) + more)[0], 0)
        self.assertTrue(any(value in text for text in self.kept_texts()))
        atomic_write_text(self.root / ".env", env_line.format(value) + "\n")
        self.assertNotIn(value, self.context("s2"))
        for text in self.kept_texts():
            self.assertNotIn(value, text)
        self.assertIn("[redacted]", read_text(self.paths.memory_file))
        self.assertFalse(self.paths.errors_log.exists())

    def test_session_start_takes_a_value_added_to_env_later_out_of_every_kept_file(self):
        self.taken_out(self.HOST, "DB_HOST={}")
        self.assertIn("Run migrations against [redacted] first.", read_text(self.claude_md))

    def test_also_from_a_rule_with_an_end_date(self):
        self.taken_out(self.HOST, "DB_HOST={}", "until: 2999-01-01\n")
        self.assertEqual(self.memory()["items"][0]["until"]["value"], "2999-01-01")

    def test_also_from_the_rules_file_of_a_rule_for_some_paths(self):
        (self.root / "migrations").mkdir()
        self.taken_out(self.HOST, "DB_HOST={}", "paths: migrations/\n")
        self.assertIn("[redacted]", read_text(self.root / ".claude/rules/never-say-it-twice/migrations.md"))

    def test_also_a_password_value(self):
        self.taken_out(self.PASSWORD, "DB_PASSWORD={}")


if __name__ == "__main__":
    unittest.main()
