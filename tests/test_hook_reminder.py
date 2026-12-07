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
    "was recorded with nsit remember. If it does, record it now (same: <id> if it repeats a kept rule). If it is only "
    "about the task at hand, finish without mentioning this."
)
BLOCK = json.dumps({"decision": "block", "reason": STOP_REASON}) + "\n"
MATCHERS = {"PreToolUse": "Bash|Edit|Write|MultiEdit|NotebookEdit", "PostToolUseFailure": "Bash"}


class ReminderFlowTest(HookFlowTestCase):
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
        self.assertEqual(json.loads(read_text(self.paths.pending_file)), {"session": "s1", "flags": ["rule"]})
        self.stop()
        written = [read_text(path) for path in self.root.rglob("*") if path.is_file()]
        self.assertEqual(written, ["state/\n"])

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
