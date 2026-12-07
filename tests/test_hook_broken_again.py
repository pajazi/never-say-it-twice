from __future__ import annotations

import json
import unittest

from nsit.fsio import read_text
from tests.support import PNPM, HookFlowTestCase
from tests.test_hook_reminder import REMINDER, STATED, block

COMPLAINT = (
    "You pushed straight to main again. I told you: never push to main directly, open a pull request instead, main is"
    " protected."
)
BROKEN_AGAIN = (
    " The user says a rule was broken again: give it a forbid line (forbid: run <the command>, or forbid: edit <the"
    " files>) so that the plugin blocks it from now on; use same: <id> if the rule is already kept."
)
UNENFORCED = (
    "never-say-it-twice: the user said this rule was broken again, and [R1] is kept without a block. If it bans a"
    " command or editing some files, add the block now: nsit remember with same: R1, the rule and why as before, and"
    " forbid: run <the command> or forbid: edit <the files>. If it bans something else, do nothing."
)
NO_PUSH = "rule: Never push to main directly.\nwhy: main is protected.\n"
FORBID = "forbid: run git push origin main\n"


class BrokenAgainTest(HookFlowTestCase):
    def prompt(self, text: str, session: str = "s1") -> str:
        return self.hook("UserPromptSubmit", {"session_id": session, "prompt": text})

    def stop(self, session: str = "s1", active: bool = False) -> str:
        return self.hook("Stop", {"session_id": session, "stop_hook_active": active})

    def open(self) -> dict:
        return json.loads(read_text(self.paths.pending_file))

    def test_a_complaint_sets_the_flag_and_asks_for_a_forbid_line(self):
        context = json.loads(self.prompt(COMPLAINT))["hookSpecificOutput"]["additionalContext"]
        quoted = '- "I told you: never push to main directly, open a pull request instead, main is protected."'
        self.assertEqual(context, REMINDER.replace('- "' + STATED + '"', quoted) + BROKEN_AGAIN)
        self.assertEqual(self.open(), {"session": "s1", "flags": ["broken again"], "rule": {"stated": 1, "recorded": 0}})
        self.assertEqual(json.loads(self.prompt(STATED))["hookSpecificOutput"]["additionalContext"], REMINDER)
        self.assertEqual(self.open(), {"session": "s1", "rule": {"stated": 1, "recorded": 0}})

    def test_stop_asks_once_for_the_block_when_the_recorded_rule_has_none(self):
        self.prompt(COMPLAINT)
        self.assertEqual(self.remember(NO_PUSH)[0], 0)
        self.assertEqual(self.open()["saved"], ["R1"])
        self.assertEqual(self.stop(active=True), "")
        self.assertEqual(self.stop(), block(UNENFORCED))
        self.assertEqual((self.stop(active=True), self.stop()), ("", ""))
        self.assertFalse(self.paths.pending_file.exists())

    def test_stop_does_not_ask_when_the_recorded_rule_is_enforced(self):
        self.prompt(COMPLAINT)
        self.assertEqual(self.remember(NO_PUSH + FORBID)[0], 0)
        self.assertEqual(self.stop(), "")
        self.assertEqual(self.prompt("You pushed to main again!"), "")
        self.assertEqual(self.open(), {"session": "s1", "flags": ["broken again"], "rule": {"stated": 0, "recorded": 0}})
        self.assertEqual(self.stop(), "")

    def test_adding_the_block_with_same_does_not_count_the_rule_as_said_a_third_time(self):
        self.assertEqual(self.remember(NO_PUSH, "s0")[0], 0)
        self.prompt(COMPLAINT)
        code, out, _ = self.remember(NO_PUSH)
        self.assertTrue(out.startswith("Updated R1 (said again, 2 times now): "), out)
        self.assertEqual(self.stop(), block(UNENFORCED))
        code, out, _ = self.remember(NO_PUSH + "same: R1\n" + FORBID)
        self.assertTrue(out.startswith("Updated R1: Never push to main directly.\n"), out)
        self.assertTrue(out.endswith("\n  enforced: the plugin blocks `git push origin main`\n"), out)
        item, = self.memory()["items"]
        self.assertEqual((item["times_said"], item["enforce"]["mode"]), (2, "block"))
        self.assertEqual((self.stop(active=True), self.stop()), ("", ""))

    def test_one_complaint_about_one_rule_is_met_by_one_recording(self):
        self.assertEqual(self.remember(NO_PUSH + FORBID, "s0")[0], 0)
        context = json.loads(self.prompt("You did it again! I told you never to push to main directly."))
        quoted = '- "You did it again!"\n- "I told you never to push to main directly."'
        said = REMINDER.replace('- "' + STATED + '"', quoted) + BROKEN_AGAIN
        self.assertEqual(context["hookSpecificOutput"]["additionalContext"], said)
        self.assertEqual(self.open(), {"session": "s1", "flags": ["broken again"], "rule": {"stated": 1, "recorded": 0}})
        code, out, _ = self.remember(NO_PUSH + "same: R1")
        self.assertTrue(out.startswith("Updated R1 (said again, 2 times now): "), out)
        self.assertEqual(self.stop(), "")

    def test_a_complaint_alone_brings_the_reminder_and_stop_waits_for_nothing(self):
        context = json.loads(self.prompt("You did it again!"))["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(context, REMINDER.replace(STATED, "You did it again!") + BROKEN_AGAIN)
        self.assertEqual(self.open(), {"session": "s1", "flags": ["broken again"], "rule": {"stated": 0, "recorded": 0}})
        self.assertEqual(self.stop(), "")

    def test_a_new_rule_next_to_run_it_again_is_not_reported_as_broken(self):
        context = json.loads(self.prompt("Can you run the tests again? From now on use pnpm, not npm."))
        said = REMINDER.replace(STATED, "From now on use pnpm, not npm.")
        self.assertEqual(context["hookSpecificOutput"]["additionalContext"], said)
        self.assertEqual(self.open(), {"session": "s1", "rule": {"stated": 1, "recorded": 0}})
        self.assertEqual(self.remember(PNPM)[0], 0)
        self.assertEqual(self.stop(), "")
        self.assertEqual(self.prompt("Can you try again?"), "")
        self.assertFalse(self.paths.pending_file.exists())

    def test_without_a_complaint_or_for_a_lesson_stop_never_asks_for_a_block(self):
        self.prompt(STATED)
        self.assertEqual(self.remember(PNPM)[0], 0)
        self.assertEqual(self.stop(), "")
        self.prompt(COMPLAINT)
        self.assertEqual(self.remember("kind: lesson\nrule: Open a pull request for main\nwhy: a push was rejected")[0], 0)
        self.assertEqual(self.open()["saved"], ["L1"])
        self.assertEqual(self.stop(), "")
        self.prompt(COMPLAINT)
        self.assertEqual(self.bash("nsit end R1 the team moved to bun")[0], 0)
        self.assertEqual(self.stop(), "")


if __name__ == "__main__":
    unittest.main()
