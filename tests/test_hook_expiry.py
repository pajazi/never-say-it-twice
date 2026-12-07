from __future__ import annotations

import json
import shutil
import unittest

from nsit.fsio import atomic_write_text, read_text
from tests.support import HookFlowTestCase
from tests.test_hook_flow import CHECKOUT, PNPM, PROTOCOL
from tests.test_hook_reminder import BLOCK, REMINDER, STATED

DEV_SERVER = "rule: Do not start the dev server this session.\nwhy: the port is taken\nuntil: session"
AUDIT = "rule: Write commit messages in English\nwhy: the auditors read them until the audit is over\nuntil: the audit is over"
BUILD = (
    "rule: Do not touch dist/ by hand\nwhy: the first build is still running\nuntil: exists dist/app.js\n"
    "quote: until the build is there"
)
KEEPS = (
    "never-say-it-twice keeps {} for this project: {} in CLAUDE.md, 1 in .claude/rules/never-say-it-twice/ (Claude Code"
    " loads those when you work on their paths). Full records: .claude/never-say-it-twice/memory.json."
)
ENDED = (
    "Ended since the last session; they no longer apply, even if an instruction file still shows them: R1 (Do not start"
    " the dev server this session): the session it was for is over. R5 (Do not touch dist/ by hand): dist/app.js exists."
)
MANUAL = "The plugin cannot check when these end; once it has happened, run nsit end <id> <reason>: R3 (the audit is over)."
JUST_ENDED = (
    "never-say-it-twice: these rules just ended and no longer apply: R1 (Do not start the dev server this session): the"
    " session it was for is over."
)
QUESTION = "What does this function do?"


class SessionStartExpiryTest(HookFlowTestCase):
    def test_the_next_session_hears_what_ended_and_what_it_has_to_end_itself(self):
        (self.root / "src" / "pages" / "checkout").mkdir(parents=True)
        for body in (DEV_SERVER, PNPM, AUDIT, CHECKOUT, BUILD):
            self.assertEqual(self.remember(body)[0], 0, body)
        self.assertEqual(self.context("s1"), "\n".join([KEEPS.format("5 rules", 4), MANUAL, PROTOCOL]))
        shutil.rmtree(self.root / "src")
        atomic_write_text(self.root / "dist" / "app.js", "")
        after = [KEEPS.format("3 rules", 2), ENDED, MANUAL, PROTOCOL]
        self.assertEqual(self.context("s2"), "\n".join(after))
        self.assertEqual(self.context("s2"), "\n".join(after[:1] + after[2:]))
        self.assertEqual([read_text(self.claude_md).count("[R{}]".format(number)) for number in range(1, 6)], [0, 1, 1, 0, 0])
        self.assertEqual([(item["id"], item["status"], item["ended"]["by"]) for item in self.memory()["archive"]], [
            ("R1", "ended", "never-say-it-twice"), ("R5", "ended", "never-say-it-twice"),
        ])

    def test_two_are_named_one_after_the_other_and_paths_that_are_gone_are_left_to_stop(self):
        self.remember(AUDIT)
        self.remember("rule: Keep the old API\nwhy: the client app still calls it, until it ships\nuntil: the client app ships")
        self.remember("rule: Keep lib/ and docs/ in step\nwhy: the docs are generated\npaths: lib/, docs/api/")
        lines = self.context("s2").split("\n")
        self.assertEqual(lines[1], MANUAL.replace("R3", "R1") + " R2 (the client app ships).")
        self.assertEqual(lines[2:], PROTOCOL.split("\n"))

    def test_a_rule_for_this_session_in_other_words_ends_with_the_session(self):
        said = ("for this session", "today only", "end of the current session", "just this session")
        for number, until in enumerate(said, start=1):
            body = "rule: Skip suite number {}\nwhy: it is slow\nquote: skip it {}\nuntil: {}\nnew: yes"
            code, out, _ = self.remember(body.format(number, until, until))
            self.assertEqual((code, "note:" in out), (0, False), until)
        self.assertEqual(read_text(self.claude_md).count("Until: the end of the session of "), 4)
        self.hook("SessionEnd", {"session_id": "s1", "reason": "other"})
        self.assertEqual((self.memory()["items"], len(self.memory()["archive"])), ([], 4))
        self.assertFalse(self.claude_md.exists())

    def test_a_memory_file_that_cannot_be_read_is_still_reported(self):
        atomic_write_text(self.paths.memory_file, "{ broken")
        self.assertTrue(self.context("s2").startswith("never-say-it-twice: .claude/never-say-it-twice/memory.json is not valid"))
        self.assertFalse(self.paths.errors_log.exists())


class PromptExpiryTest(HookFlowTestCase):
    def prompt(self, text: str, session: str = "s1") -> str:
        return self.hook("UserPromptSubmit", {"session_id": session, "prompt": text})

    def said(self, text: str, session: str = "s1") -> str:
        output = json.loads(self.prompt(text, session))["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "UserPromptSubmit")
        return output["additionalContext"]

    def test_the_first_prompt_of_the_next_session_hears_what_just_ended(self):
        self.remember(DEV_SERVER)
        self.remember(PNPM)
        self.assertEqual(self.prompt(QUESTION), "")
        self.assertEqual(self.said(QUESTION, "s2"), JUST_ENDED)
        self.assertFalse(self.paths.pending_file.exists())
        self.assertEqual(self.prompt(QUESTION, "s2"), "")
        text = read_text(self.claude_md)
        self.assertEqual((text.count("[R1]"), text.count("[R2]")), (0, 1))
        self.assertEqual(self.memory()["archive"][0]["ended"]["why"], "the session it was for is over")

    def test_the_reminder_follows_what_just_ended(self):
        self.remember(DEV_SERVER)
        self.assertEqual(self.said(STATED, "s2"), JUST_ENDED + "\n" + REMINDER)
        self.assertEqual(self.hook("Stop", {"session_id": "s2"}), BLOCK)

    def test_a_condition_met_in_the_middle_of_a_session(self):
        self.remember(BUILD)
        self.assertEqual(self.prompt(QUESTION), "")
        atomic_write_text(self.root / "dist" / "app.js", "")
        self.assertEqual(self.said(QUESTION), (
            "never-say-it-twice: these rules just ended and no longer apply: R1 (Do not touch dist/ by hand): dist/app.js"
            " exists."
        ))
        self.assertFalse(self.claude_md.exists())

    def test_the_prompt_is_never_written(self):
        self.remember(DEV_SERVER)
        self.said(STATED + ", the pnpm-only decision", "s2")
        written = "".join(read_text(path) for path in self.root.rglob("*") if path.is_file())
        self.assertNotIn("pnpm", written)
        self.assertIn("the session it was for is over", written)

    def test_a_memory_file_that_cannot_be_read_leaves_the_reminder_as_it_is(self):
        atomic_write_text(self.paths.memory_file, "{ broken")
        self.assertEqual(self.prompt(QUESTION, "s2"), "")
        self.assertEqual(self.said(STATED, "s2"), REMINDER)
        self.assertEqual(read_text(self.paths.memory_file), "{ broken")


if __name__ == "__main__":
    unittest.main()


class SessionEndTest(HookFlowTestCase):
    def test_the_end_of_a_session_ends_the_rules_that_were_only_for_it(self):
        before = "# shop\n"
        atomic_write_text(self.claude_md, before)
        self.remember(DEV_SERVER)
        self.remember(PNPM)
        self.assertEqual(self.hook("SessionEnd", {"session_id": "s1", "reason": "other"}), "")
        memory = self.memory()
        self.assertEqual([item["id"] for item in memory["items"]], ["R2"])
        self.assertEqual(memory["archive"][0]["ended"]["why"], "the session it was for is over")
        self.assertNotIn("dev server", read_text(self.claude_md))
        self.assertIn("[R2]", read_text(self.claude_md))

    def test_the_end_of_a_session_writes_nothing_when_no_rule_was_for_it(self):
        self.assertEqual(self.hook("SessionEnd", {"session_id": "s1", "reason": "other"}), "")
        self.assertFalse(self.paths.data_dir.exists())

