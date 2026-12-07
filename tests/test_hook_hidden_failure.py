from __future__ import annotations

import json
import unittest

from nsit.fsio import read_text
from tests.support import HookFlowTestCase
from tests.test_hook_failure import LESSON, LESSON_HINT
from tests.test_hook_reminder import block

FAILED_REASON = (
    "never-say-it-twice: a command failed in this session and no lesson was recorded. If its cause is something a later "
    "session in this project would hit again, record it now with nsit remember and a kind: lesson line (rule, why, "
    "commands or paths, quote). If it was only a bug in code being written, a typo or unfinished work, do nothing."
)

PIPED = "npm test 2>&1 | tail -30"
MISSING_SCRIPT = (
    'npm error Missing script: "test"\nnpm error\nnpm error To see a list of scripts, run:\nnpm error   npm run\n'
    "npm error A complete log of this run can be found in: /home/dev/.npm/_logs/2026-12-05T10_15_00_000Z-debug-0.log\n"
)
HINT = json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": LESSON_HINT}}) + "\n"
MARKERS = (
    "npm ERR! code 1", "bash: line 1: pnpm: command not found", "Traceback (most recent call last):\n  File x",
    "ModuleNotFoundError: No module named 'yaml'", "  from x import y\nImportError: cannot import name 'y'",
    "Error: Cannot find module 'vitest'", "cat: notes.txt: No such file or directory", "./run.sh: Permission denied",
    "make: *** [Makefile:4: test] Error 1", "make[2]: *** [all] Error 2", "fatal: not a repository",
    "error: unknown option", "Error: listen EADDRINUSE", "ERROR: no matching distribution",
    "FAILED tests/test_a.py::test_x - assert 1 == 2", " ELIFECYCLE  Test failed.",
)
CLEAN = (
    "src/a.js:3: // Error: bad", "  error: indented", "12 passed, 0 failed", "tests FAILED to impress nobody", "",
    "the fatal: flag\nno errors found", "remake: *** not make", "npm warn deprecated",
)
TRACEBACK = (
    "Traceback (most recent call last):\n  File \"/work/tests/test_notes.py\", line 3, in <module>\n    import yaml\n"
    "ModuleNotFoundError: No module named 'yaml'\n\nFAILED (errors=1)\n"
)
ONLY_SHOWN = (
    ("grep -rn except src/", "src/app.py:3:except ImportError:\n"),
    ("cat README.md", "# Tool\n\nIf you see `command not found`, add ~/.local/bin to PATH.\n"),
    ("git log --oneline -5", "a1b2c3d Fix Permission denied when the cache folder is read-only\n9f8e7d6 Add docs\n"),
    ("rg -n 'No such file' src", "src/io.py:10:    raise OSError('No such file or directory')\n"),
    ("python -m pytest -q 2>&1 | tail -5", "test_import.py::test_raises_ImportError PASSED\n12 passed\n"),
    ("cat npm-debug.log", MISSING_SCRIPT),
    ("grep -rn Traceback logs/", TRACEBACK),
)


class HiddenFailureTest(HookFlowTestCase):
    def ran(self, command: str = PIPED, stdout=MISSING_SCRIPT, session: str = "s1", **more) -> str:
        response = {"stdout": stdout, "stderr": "", "interrupted": False, "isImage": False}
        tool_input = {"command": command}
        payload = {"session_id": session, "tool_name": "Bash", "tool_input": tool_input, "tool_response": response}
        return self.hook("PostToolUse", dict(payload, **more))

    def stop(self, session: str = "s1") -> str:
        return self.hook("Stop", {"session_id": session, "stop_hook_active": False})

    def test_a_failure_hidden_by_a_pipe_gets_the_hint_and_stop_asks_once(self):
        self.assertEqual(self.ran(), HINT)
        self.assertEqual(json.loads(read_text(self.paths.pending_file)), {"session": "s1", "flags": ["failed"]})
        self.assertEqual(self.ran("pnpm build | tail -5", "error: build failed"), "")
        self.assertEqual(self.stop(), block(FAILED_REASON))
        self.assertEqual(self.stop(), "")

    def test_a_test_run_cut_by_tail_that_prints_a_traceback_gets_the_hint(self):
        self.assertEqual(self.ran("python3 -m unittest 2>&1 | tail -30", TRACEBACK), HINT)
        self.assertEqual(self.stop(), block(FAILED_REASON))

    def test_a_lesson_recorded_with_the_piped_line_comes_up_before_that_command(self):
        self.assertEqual(self.ran(), HINT)
        self.assertEqual(self.remember(LESSON.replace("commands: pnpm test", "commands: " + PIPED))[0], 0)
        self.assertEqual(self.stop(), "")
        for session, command in (("s2", "npm test"), ("s3", PIPED)):
            answer = json.loads(self.pre_tool_use(command, session))["hookSpecificOutput"]
            self.assertEqual(answer["permissionDecision"], "deny", command)
            self.assertIn("before this, check [L1] Run pnpm install before ", answer["permissionDecisionReason"])

    def test_a_command_that_exits_with_0_and_only_shows_an_error_text_gets_nothing(self):
        for command, stdout in ONLY_SHOWN:
            self.assertEqual(self.ran(command, stdout), "", command)
        self.assertFalse(self.paths.data_dir.exists())
        self.assertEqual(self.stop(), "")

    def test_a_semicolon_or_a_closing_or_true_can_hide_a_failure_too(self):
        for number, command in enumerate(("npm test; echo done", "npm test || true", "npm test 2>&1 |& tee test.log")):
            self.assertEqual(self.ran(command, session="s{}".format(number)), HINT, command)

    def test_the_hint_comes_once_per_session_whichever_hook_saw_the_failure(self):
        failed = {"session_id": "s1", "tool_name": "Bash", "tool_input": {"command": "pnpm test"}, "error": "Exit 1"}
        self.assertNotEqual(self.hook("PostToolUseFailure", failed), "")
        self.assertEqual(self.ran(), "")
        self.assertEqual(self.ran(session="s2"), HINT)

    def test_every_marker_is_seen_wherever_the_output_holds_it(self):
        for number, marker in enumerate(MARKERS):
            session = "s{}".format(number)
            self.assertEqual(self.ran(stdout="> shop@1.0.0 test\n" + marker + "\n", session=session), HINT, marker)
        self.assertEqual(self.ran(tool_response={"stdout": "", "stderr": MISSING_SCRIPT}, session="err"), HINT)
        self.assertEqual(self.ran(tool_response=MISSING_SCRIPT, session="plain"), HINT)
        self.assertEqual(self.ran(stdout="ok\n" * 30000 + MISSING_SCRIPT, session="tail"), HINT)
        self.assertEqual(self.ran(stdout=MISSING_SCRIPT + "ok\n" * 30000, session="head"), HINT)

    def test_a_clean_output_gets_nothing_and_writes_nothing(self):
        for stdout in CLEAN:
            self.assertEqual(self.ran(stdout=stdout), "", stdout)
        self.assertEqual(self.ran(stdout="ok\n" * 9000 + MISSING_SCRIPT + "ok\n" * 9000), "")
        for response in (None, 7, ["npm error x"], {"stdout": None, "code": 1, "lines": ["npm error x"]}):
            self.assertEqual(self.ran(tool_response=response), "", response)
        self.assertEqual(self.ran(tool_name="Read"), "")
        self.assertEqual(self.ran(tool_input="npm test"), "")
        for raw in ("not json", "", "[1, 2]", "null"):
            self.assertEqual(self.hook("PostToolUse", raw=raw), "", raw)
        self.assertFalse(self.paths.data_dir.exists())

    def test_an_nsit_call_and_what_the_plugin_printed_for_one_get_nothing(self):
        self.assertEqual(self.ran("nsit list", "error: something"), "")
        self.assertEqual(self.ran("cat solution/nsit/cli.py | head", MISSING_SCRIPT), "")
        code, out, _ = self.remember(LESSON.replace("node_modules was missing", "of Cannot find module vitest"))
        self.assertEqual(code, 0)
        self.assertIn("Cannot find module", out)
        printed = json.loads(self.pre_tool_use("nsit list"))["hookSpecificOutput"]["updatedInput"]["command"]
        self.assertNotIn("nsit", printed)
        self.assertEqual(self.ran(printed, out), "")
        self.assertFalse(self.paths.pending_file.exists())

    def test_the_command_and_its_output_are_never_written(self):
        self.ran("deploy --to staging-eu | tee log", "error: connection refused by staging-eu")
        written = sorted(read_text(path) for path in self.root.rglob("*") if path.is_file())
        self.assertEqual(written, ["state/\n", '{"session": "s1", "flags": ["failed"]}\n'])


if __name__ == "__main__":
    unittest.main()
