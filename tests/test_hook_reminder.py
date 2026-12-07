from __future__ import annotations

import json
import unittest

from nsit.fsio import read_text
from nsit.handlers import HANDLERS
from tests.support import PNPM, RUN, HookFlowTestCase

STATED = "from now on we use pnpm, not npm, in this repo"
REMINDER = (
    "never-say-it-twice: this message seems to state a project rule, decision or convention:\n"
    '- "from now on we use pnpm, not npm, in this repo"\n'
    "Before you answer, record each one that is a rule for this project, also a temporary one, with its own nsit "
    "remember (rule, why, who, quote; paths if it is about certain files or folders; until if the user said when it "
    "ends; forbid if it bans a command or editing certain files, so the plugin stops it next time; same: <id> if it "
    "repeats a kept rule, replaces: <id> if it changes one). Skip what is only about the task at hand."
)
STOP_REASON = (
    "never-say-it-twice: the user's last message seems to state a project rule, decision or convention, and nothing "
    "was recorded with nsit remember. If it does, record it now (without a Bash tool: write it as text at the very end "
    "of your reply, starting nsit remember --text <<'EOF'), with same: <id> if it repeats a kept rule. If it is only "
    "about the task at hand, do nothing."
)
SOME_RECORDED = (
    "never-say-it-twice: the user's last message had {} sentences that read like a rule, decision or convention, and "
    "{} recorded. If another one is a rule for this project, also one that only holds for this session or until "
    "something happens, record it now (without a Bash tool: write it as text at the very end of your reply, starting "
    "nsit remember --text <<'EOF') with its own nsit remember. If the rest is only about the task at hand, do nothing."
)
ANSWER_AGAIN = (
    "Then give your complete answer to the user's request again as your final message, since your reply to this note "
    "replaces the earlier one: unchanged if nothing was recorded or changed, otherwise with one added line saying what "
    "was."
)
TWO_STATED = (
    "Leave app/store.py alone until 2026-12-21, the audit is running. Also, just for this session please do not run "
    "the tests, they hit the live API."
)
FROZEN = "rule: Make no changes to app/store.py\nwhy: the audit is still running"
MATCHERS = {"PreToolUse": "Bash|Edit|Write|MultiEdit|NotebookEdit", "PostToolUse": "Bash", "PostToolUseFailure": "Bash"}


def block(*reasons: str) -> str:
    """What Stop answers when it blocks: every reason, then once how to answer after it."""
    return json.dumps({"decision": "block", "reason": "\n".join(reasons + (ANSWER_AGAIN,))}) + "\n"


def some_recorded(stated: int, recorded: str) -> str:
    return block(SOME_RECORDED.format(stated, recorded))


BLOCK = block(STOP_REASON)


class ReminderFlowTest(HookFlowTestCase):
    def open(self) -> dict:
        return json.loads(read_text(self.paths.pending_file))

    def prompt(self, text, session: str = "s1") -> str:
        return self.hook("UserPromptSubmit", {"session_id": session, "prompt": text})

    def stop(self, session: str = "s1", active: bool = False) -> str:
        return self.hook("Stop", {"session_id": session, "stop_hook_active": active})

    def test_a_stated_rule_gets_the_reminder_and_stop_blocks_once(self):
        output = json.loads(self.prompt(STATED))
        self.assertEqual(output, {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": REMINDER}})
        self.assertEqual(read_text(self.paths.gitignore), "state/\n")
        self.assertEqual(self.stop(), BLOCK)
        self.assertEqual(self.stop(active=True), "")
        self.assertEqual(self.stop(), "")
        self.assertFalse(self.paths.pending_file.exists())

    def test_a_rule_recorded_in_between_means_stop_does_not_block(self):
        self.prompt(STATED)
        self.assertEqual(self.remember(PNPM)[0], 0)
        self.assertEqual(self.stop(), "")
        self.prompt("we no longer use pnpm")
        self.assertEqual(self.bash("nsit end R1 the team moved to bun")[0], 0)
        self.assertEqual(self.stop(), "")

    def test_a_refused_remember_or_a_list_still_lets_stop_block(self):
        self.prompt(STATED)
        self.assertEqual(self.remember("rule: Use pnpm, not npm")[0], 1)
        self.assertEqual(self.bash("nsit list")[0], 0)
        self.assertEqual(self.bash("nsit end R1 done")[0], 1)
        self.assertEqual(self.stop(), BLOCK)

    def test_a_prompt_without_a_cue_gets_no_output_and_clears_an_older_flag(self):
        for prompt in ("Fix the failing test in src/lib/money.js", "/compact always keep the rules", "", None):
            self.assertEqual(self.prompt(prompt), "", prompt)
        self.assertEqual(self.hook("UserPromptSubmit", {"session_id": "s1"}), "")
        self.assertFalse(self.paths.data_dir.exists())
        self.prompt(STATED)
        self.assertEqual(self.prompt("What does this function do?"), "")
        self.assertFalse(self.paths.pending_file.exists())
        self.assertEqual(self.stop(), "")

    def test_stop_with_stop_hook_active_never_blocks(self):
        self.prompt(STATED)
        self.assertEqual(self.stop(active=True), "")
        self.assertEqual(self.stop(active=True), "")
        self.assertEqual(self.stop(), BLOCK)

    def test_only_the_session_that_stated_it_is_blocked(self):
        self.prompt(STATED, "s1")
        self.assertEqual(self.stop("s2"), "")
        self.assertEqual(self.stop("s1"), BLOCK)

    def test_the_prompt_is_never_written(self):
        self.prompt(STATED + ", the pnpm-only decision")
        self.assertEqual(self.open(), {"session": "s1", "rule": {"stated": 1, "recorded": 0}})
        self.stop()
        written = sorted(read_text(path) for path in self.root.rglob("*") if path.is_file())
        self.assertEqual(written, ["state/\n", '{"session": "s1", "flags": ["asked"]}\n'])
        self.stop(active=True)
        self.assertEqual([read_text(path) for path in self.root.rglob("*") if path.is_file()], ["state/\n"])

    def test_two_stated_and_one_recorded_asks_once_about_the_other(self):
        self.prompt(TWO_STATED)
        self.assertEqual(self.open(), {"session": "s1", "rule": {"stated": 2, "recorded": 0}})
        self.assertEqual(self.remember(FROZEN)[0], 0)
        self.assertEqual(self.remember("rule: Do not run the tests")[0], 1)
        self.assertEqual(self.bash("nsit list")[0], 0)
        self.assertEqual(self.stop(active=True), "")
        self.assertEqual(self.stop(), some_recorded(2, "1 was"))
        self.assertEqual(self.stop(), "")
        self.assertFalse(self.paths.pending_file.exists())

    def test_two_stated_and_two_recorded_does_not_block(self):
        self.prompt(TWO_STATED)
        self.assertEqual(self.remember(FROZEN)[0], 0)
        self.assertEqual(self.bash("nsit end R1 the audit is over")[0], 0)
        self.assertEqual(self.stop(), "")
        self.assertFalse(self.paths.pending_file.exists())

    def test_three_stated_and_two_recorded_says_were(self):
        self.prompt(TWO_STATED + " And from now on we use pnpm.")
        self.remember(FROZEN)
        self.remember(PNPM)
        self.assertEqual(self.stop(), some_recorded(3, "2 were"))

    def test_more_recorded_than_stated_never_counts_below_zero(self):
        self.prompt(STATED)
        for body in (PNPM, FROZEN, "rule: Tag every release\nwhy: the changelog needs it"):
            self.assertEqual(self.remember(body)[0], 0)
        self.assertEqual(self.stop(), "")
        self.prompt(TWO_STATED)
        self.assertEqual(self.remember(PNPM, "s1")[0], 0)
        self.assertEqual(self.stop(), some_recorded(2, "1 was"))

    def test_what_another_session_records_does_not_count(self):
        self.prompt(TWO_STATED, "s1")
        self.assertEqual(self.remember(FROZEN, "s2")[0], 0)
        self.assertEqual(self.open(), {"session": "s1", "rule": {"stated": 2, "recorded": 0}})
        self.assertEqual(self.stop("s2"), "")
        self.assertEqual(self.stop("s1"), BLOCK)

    def test_a_new_prompt_starts_the_count_again(self):
        self.prompt(TWO_STATED)
        self.remember(FROZEN)
        self.prompt(STATED)
        self.assertEqual(self.stop(), BLOCK)

    def test_invalid_stdin_exits_quietly(self):
        for event in ("UserPromptSubmit", "Stop"):
            for raw in ("not json", "", "[1, 2]", "null", "\xff"):
                self.assertEqual(self.hook(event, raw=raw), "", raw)
        self.assertFalse(self.paths.data_dir.exists())


class HooksFileTest(unittest.TestCase):
    def test_every_handled_event_is_registered_the_same_way(self):
        hooks = json.loads(read_text(RUN.with_name("hooks.json")))["hooks"]
        self.assertEqual(set(hooks), set(HANDLERS))
        for event, (entry,) in hooks.items():
            self.assertEqual(entry.get("matcher"), MATCHERS.get(event))
            self.assertEqual(entry["hooks"], [{
                "type": "command", "command": "python3", "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/run.py", event], "timeout": 15,
            }])


if __name__ == "__main__":
    unittest.main()
