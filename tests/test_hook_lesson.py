from __future__ import annotations

import json
import unittest

from nsit.fsio import atomic_write_text, read_text
from nsit.secrets import REDACTED
from tests.support import HookFlowTestCase
from tests.test_hook_failure import LESSON

CHECK = (
    "never-say-it-twice: before this, check [L1] Run pnpm install before pnpm test. Why: the tests failed because "
    "node_modules was missing. If this command already follows the lesson, run it again and it will go through."
)
FIXTURE = (
    "kind: lesson\nrule: Reset tests/fixtures/notes.json before running the tests\n"
    "why: a stale fixture made them fail\ncommands: python3 -m unittest\npaths: tests/fixtures/notes.json"
)
NO_COMMAND = "kind: lesson\nrule: Check the port before starting the server\nwhy: it was taken by another project"
LINT_FIRST = "rule: Run the linter before pushing\nwhy: CI is slow\ncommands: git push"
AS_TYPED = "cd app && pnpm test 2>&1 | tail -20"
DATABASE = (
    "kind: lesson\nrule: Start the database with docker compose up before the tests\n"
    "why: the tests could not connect to port 5432\ncommands: CI=1 pnpm test | tail -5"
)
NODE = "kind: lesson\nrule: Switch to Node 20 with nvm use\nwhy: Node 18 has no test runner flags\ncommands: pnpm test"
CHECK_MORE = (
    "never-say-it-twice: before this, check [L2] Start the database with docker compose up before the tests. Why: the "
    "tests could not connect to port 5432. If this command already follows the lesson, run it again and it will go "
    "through.",
    "never-say-it-twice: before this, check [L3] Switch to Node 20 with nvm use. Why: Node 18 has no test runner flags."
    " If this command already follows the lesson, run it again and it will go through.",
)
WARN_ONCE = (
    "rule: Never run pnpm test with --watch\nwhy: it never returns\nforbid: run pnpm test --watch\nenforce: remind\n"
    "new: yes"
)


class LessonGuardTest(HookFlowTestCase):
    def denied(self, output: str) -> str:
        decision = json.loads(output)
        self.assertEqual(set(decision), {"hookSpecificOutput"})
        answer = decision["hookSpecificOutput"]
        self.assertEqual(set(answer), {"hookEventName", "permissionDecision", "permissionDecisionReason"})
        self.assertEqual((answer["hookEventName"], answer["permissionDecision"]), ("PreToolUse", "deny"))
        return answer["permissionDecisionReason"]

    def test_a_lesson_is_brought_up_once_per_session_before_its_command_runs(self):
        self.assertEqual(self.remember(LESSON)[0], 0)
        self.assertEqual(self.denied(self.pre_tool_use("cd app && CI=1 pnpm test --watch=false", "s2")), CHECK)
        self.assertEqual(json.loads(read_text(self.paths.reminded_file)), {"session": "s2", "ids": ["L1"]})
        self.assertEqual(self.pre_tool_use("pnpm test", "s2"), "")
        self.assertEqual(self.denied(self.pre_tool_use("pnpm test", "s3")), CHECK)
        self.assertEqual(self.pre_tool_use("pnpm test", "s3"), "")
        self.assertEqual([entry["event"] for entry in self.memory()["items"][0]["history"]], ["created"])

    def test_a_lesson_recorded_with_the_command_line_as_typed_comes_up_before_the_plain_command(self):
        code, out, _ = self.remember(LESSON.replace("commands: pnpm test", "commands: " + AS_TYPED))
        self.assertEqual((code, out.split("\n")[2]), (0, "  applies to: before `{}`".format(AS_TYPED)))
        for command in ("cd app", "tail -20 app.log", "cd app && pnpm build 2>&1 | tail -20"):
            self.assertEqual(self.pre_tool_use(command, "s2"), "", command)
        self.assertEqual(self.denied(self.pre_tool_use("pnpm test", "s2")), CHECK)
        self.assertEqual(self.pre_tool_use("pnpm test", "s2"), "")
        self.assertEqual(self.denied(self.pre_tool_use(AS_TYPED, "s3")), CHECK)
        self.assertEqual(self.pre_tool_use(AS_TYPED, "s3"), "")

    def test_several_lessons_on_one_command_come_in_one_deny(self):
        for body in (LESSON, DATABASE, NODE):
            self.assertEqual(self.remember(body)[0], 0)
        self.assertEqual([item["id"] for item in self.memory()["items"]], ["L1", "L2", "L3"])
        self.assertEqual(self.denied(self.pre_tool_use("pnpm test", "s2")).split("\n"), [CHECK] + list(CHECK_MORE))
        self.assertEqual(json.loads(read_text(self.paths.reminded_file)), {"session": "s2", "ids": ["L1", "L2", "L3"]})
        self.assertEqual(self.pre_tool_use("pnpm test", "s2"), "")

    def test_a_warning_and_a_lesson_on_one_command_come_in_one_deny(self):
        self.assertEqual(self.remember(LESSON)[0], 0)
        self.assertEqual(self.remember(WARN_ONCE)[0], 0)
        reasons = self.denied(self.pre_tool_use("pnpm test --watch", "s2")).split("\n")
        self.assertEqual(len(reasons), 2)
        self.assertTrue(reasons[0].startswith("never-say-it-twice: before this, check [R1] Never run pnpm test with"))
        self.assertTrue(reasons[0].endswith("run it again and it will go through; if it breaks the rule, do not."))
        self.assertEqual(reasons[1], CHECK)
        self.assertEqual(self.pre_tool_use("pnpm test --watch", "s2"), "")
        self.assertEqual(self.denied(self.pre_tool_use("pnpm test", "s3")), CHECK)
        self.assertIn("check [R1] ", self.denied(self.pre_tool_use("pnpm test --watch", "s3")))

    def test_the_session_that_recorded_a_lesson_is_not_stopped_by_it(self):
        self.assertEqual(self.remember(LESSON)[0], 0)
        self.assertEqual(json.loads(read_text(self.paths.reminded_file)), {"session": "s1", "ids": ["L1"]})
        self.assertEqual(self.pre_tool_use("pnpm test"), "")
        self.assertTrue(self.remember(LESSON, "s2")[1].startswith("Updated L1 (said again, 2 times now): "))
        self.assertEqual(self.pre_tool_use("pnpm test", "s2"), "")
        self.assertEqual(self.denied(self.pre_tool_use("pnpm test", "s3")), CHECK)

    def test_another_command_another_tool_and_an_ended_lesson_are_never_stopped(self):
        self.remember(LESSON)
        for command in ("pnpm install", "pnpm run build", "npm test", "echo pnpm test"):
            self.assertEqual(self.pre_tool_use(command, "s2"), "", command)
        self.assertEqual(self.pre_tool_use("pnpm test", "s2", tool="Read"), "")
        edit = {"session_id": "s2", "tool_name": "Edit", "tool_input": {"file_path": "package.json"}}
        self.assertEqual(self.hook("PreToolUse", edit), "")
        self.assertEqual(self.bash("nsit end L1 the setup script installs first", "s2")[0], 0)
        self.assertEqual(self.pre_tool_use("pnpm test", "s2"), "")
        self.assertEqual(json.loads(read_text(self.paths.reminded_file)), {"session": "s1", "ids": ["L1"]})

    def test_a_lesson_without_a_command_and_a_rule_with_one_are_never_brought_up(self):
        self.assertEqual(self.remember(NO_COMMAND)[0], 0)
        self.assertEqual(self.remember(LINT_FIRST)[0], 0)
        for command in ("git push", "npm start", "pnpm test"):
            self.assertEqual(self.pre_tool_use(command, "s2"), "", command)
        self.assertEqual(json.loads(read_text(self.paths.reminded_file)), {"session": "s1", "ids": ["L1"]})

    def test_a_secret_in_the_env_file_never_reaches_the_text(self):
        self.remember(LESSON)
        value = "Zx" + "Qp7Lm2" + "Vb9!"
        item = dict(self.memory()["items"][0], why="the registry token " + value + " was not set")
        atomic_write_text(self.paths.memory_file, json.dumps({"items": [item]}))
        atomic_write_text(self.root / ".env", "REGISTRY_SIGNING=" + value + "\n")
        reason = self.denied(self.pre_tool_use("pnpm test", "s2"))
        self.assertIn("Why: the registry token {} was not set.".format(REDACTED), reason)
        self.assertNotIn(value, reason)

    def test_a_lesson_about_a_command_and_a_file_stays_in_claude_md(self):
        atomic_write_text(self.root / "tests" / "fixtures" / "notes.json", "{}\n")
        code, out, _ = self.remember(FIXTURE)
        where = "  applies to: tests/fixtures/notes.json; before `python3 -m unittest`\n  kept in: CLAUDE.md\n"
        self.assertEqual((code, out.split("\n", 2)[2]), (0, where))
        self.assertFalse(self.paths.rules_dir.exists())
        line = " Applies to: tests/fixtures/notes.json; before `python3 -m unittest`. Source: Claude, learned from "
        self.assertIn(line, read_text(self.claude_md))
        self.assertIn("keeps 1 rule for this project: 1 in CLAUDE.md. Full records:", self.context("s2"))
        reason = self.denied(self.pre_tool_use("python3 -m unittest discover -s tests", "s2"))
        self.assertTrue(reason.startswith("never-say-it-twice: before this, check [L1] Reset tests/fixtures/"), reason)


if __name__ == "__main__":
    unittest.main()
