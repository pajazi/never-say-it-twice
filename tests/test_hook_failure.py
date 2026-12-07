from __future__ import annotations

import json
import unittest

from nsit.fsio import read_text
from nsit.handlers import hides_a_failure
from tests.support import PNPM, HookFlowTestCase
from tests.test_hook_reminder import STATED, STOP_REASON, block

LESSON_HINT = (
    "never-say-it-twice: a command failed. If the cause turns out to be something a later session in this project would "
    "hit again (a step that must run first, a wrong command or flag, a needed version, setting or variable name), record "
    "it once you know the fix: nsit remember with kind: lesson, rule: <what to do, one imperative sentence>, why: <what "
    "failed and what caused it>, commands: <the command that failed> or paths: <the files>, quote: <the one error line "
    "that shows it, without any secret value>. Do not record a bug in code that is being written now, a typo, or a test "
    "that fails because the work is not finished."
)
NSIT_ALONE = (
    "never-say-it-twice: nsit is not a program; the plugin runs it only when the whole Bash command is the nsit call. "
    "Run it again on its own, starting with nsit, with nothing before it or chained to it."
)
FAILED_REASON = (
    "never-say-it-twice: a command failed in this session and no lesson was recorded. If its cause is something a later "
    "session in this project would hit again, record it now with nsit remember and a kind: lesson line (rule, why, "
    "commands or paths, quote). If it was only a bug in code being written, a typo or unfinished work, do nothing."
)
LESSON = (
    "kind: lesson\nrule: Run pnpm install before pnpm test\nwhy: the tests failed because node_modules was missing\n"
    "commands: pnpm test\nquote: Cannot find module vitest"
)


QUOTED_ERRORS = (
    "src/app.py:3:except ImportError:", "If you see `command not found`, add ~/.local/bin to PATH.",
    "a1b2c3d Fix Permission denied when the cache folder is read-only", "    except ModuleNotFoundError:",
    "test_import.py::test_raises_ImportError PASSED", "src/io.py:10:    raise OSError('No such file or directory')",
    "io.py:10:    raise OSError('No such file or directory')", "docs/faq.md:7:bash: foo: command not found",
    "- Cannot find module errors are fixed by pnpm install", "    fix: handle Permission denied on the cache",
)
PRINTED_ERRORS = (
    "bash: foo: command not found", "bash: line 1: foo: command not found", "zsh: command not found: foo",
    "zsh:1: command not found: foo", "(eval):1: command not found: foo", "/bin/sh: foo: command not found",
    "cat: x.txt: No such file or directory", "ls: cannot access 'x': No such file or directory",
    "python3.11: can't open file 'x.py': [Errno 2] No such file or directory",
    "FileNotFoundError: [Errno 2] No such file or directory: 'x'", "PermissionError: [Errno 13] Permission denied: 'x'",
    "bash: ./run.sh: Permission denied", "sh: 1: jest: Permission denied", "Error: Cannot find module 'left-pad'",
    "ModuleNotFoundError: No module named 'yaml'", "ImportError: cannot import name 'x' from 'y'",
    "    Cannot find module './gen/client' from 'src/app.ts'", "npm ERR! code ELIFECYCLE", "npm error code ENOENT",
    "FAILED tests/test_a.py::test_x",
)
HIDES_ITS_EXIT = (
    "npm test 2>&1 | tail -30", "python3 -m unittest 2>&1 | tail -30", "npm test |& tee test.log", "npm test; echo $?",
    "npm test || true", "cd web && npm test || true\n", "npm run lint ||true",
)
SHOWS_ITS_EXIT = (
    "cat build.log", "grep -rn error src/", "git log --oneline -5", "npm test", "cd web && npm test", "npm test 2>&1",
    "test -f x || touch x", "",
)


def context(text: str) -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUseFailure", "additionalContext": text}}) + "\n"


def ran(command: str, stdout: str) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": command}, "tool_response": {"stdout": stdout, "stderr": ""}}


class HidesAFailureTest(unittest.TestCase):
    def test_output_that_only_quotes_an_error_text_is_not_a_failure(self):
        for line in QUOTED_ERRORS:
            self.assertFalse(hides_a_failure(ran(HIDES_ITS_EXIT[0], "ok\n" + line + "\n")), line)
        for line in PRINTED_ERRORS:
            self.assertTrue(hides_a_failure(ran(HIDES_ITS_EXIT[0], "ok\n" + line + "\n")), line)

    def test_only_a_command_line_that_can_hide_its_exit_code_counts(self):
        for command in HIDES_ITS_EXIT:
            self.assertTrue(hides_a_failure(ran(command, PRINTED_ERRORS[0])), command)
        for command in SHOWS_ITS_EXIT:
            self.assertFalse(hides_a_failure(ran(command, "\n".join(PRINTED_ERRORS))), command)


class FailureFlowTest(HookFlowTestCase):
    def failed(self, command="pnpm test", error: str = "Exit code 1\nCannot find module vitest", session: str = "s1", **more) -> str:
        payload = {"session_id": session, "tool_name": "Bash", "tool_input": {"command": command}, "error": error}
        return self.hook("PostToolUseFailure", dict(payload, **more))

    def stop(self, session: str = "s1", active: bool = False) -> str:
        return self.hook("Stop", {"session_id": session, "stop_hook_active": active})

    def test_the_first_failure_gets_the_hint_and_stop_asks_once(self):
        self.assertEqual(self.failed(), context(LESSON_HINT))
        self.assertEqual(json.loads(read_text(self.paths.pending_file)), {"session": "s1", "flags": ["failed"]})
        self.assertEqual(self.failed("pnpm build", is_interrupt=False), "")
        self.assertEqual(self.stop(), block(FAILED_REASON))
        self.assertEqual(self.stop(), "")
        self.assertFalse(self.paths.pending_file.exists())
        self.assertEqual(self.failed(), context(LESSON_HINT))

    def test_what_is_not_a_failed_bash_command_is_ignored(self):
        self.assertEqual(self.failed(is_interrupt=True), "")
        self.assertEqual(self.failed(tool_name="Edit"), "")
        self.assertEqual(self.failed(tool_input="pnpm test"), "")
        self.assertEqual(self.failed(command=["pnpm", "test"]), "")
        self.assertEqual(self.hook("PostToolUseFailure", {"session_id": "s1"}), "")
        for raw in ("not json", "", "[1, 2]", "null"):
            self.assertEqual(self.hook("PostToolUseFailure", raw=raw), "", raw)
        self.assertFalse(self.paths.data_dir.exists())
        self.assertEqual(self.stop(), "")

    def test_a_shell_that_looked_for_nsit_is_told_how_to_call_it(self):
        self.assertEqual(self.failed("x=1\nnsit list", "Exit code 127\nbash: line 2: nsit: command not found"), context(NSIT_ALONE))
        self.assertEqual(self.failed("x=1\nnsit list", "Exit code 127\nsh: 2: nsit: not found"), context(NSIT_ALONE))
        self.assertEqual(self.failed("x=1\nnsit list", None), "")
        self.assertFalse(self.paths.data_dir.exists())

    def test_a_failed_command_with_nsit_inside_another_word_still_asks_for_a_lesson(self):
        commands = (
            "npx jest src/components/transitions", "pytest tests/test_transitions.py", "grep -r sensitive src/",
            "python scripts/density.py", "ls /work/nsit-demo/src", "python3 solution/nsit/cli.py", "cat nsit.txt",
        )
        for number, command in enumerate(commands):
            self.assertEqual(self.failed(command, session="s{}".format(number)), context(LESSON_HINT), command)
        not_found = "Exit code 127\nzsh: command not found: pnpm"
        self.assertEqual(self.failed("pnpm run build:transitions", not_found, session="other"), context(LESSON_HINT))
        self.assertEqual(self.failed("cd app && nsit list", "zsh: command not found: nsit"), context(NSIT_ALONE))
        self.assertEqual(self.failed("ls; nsit list", "Exit code 1"), "")

    def test_a_failure_hidden_in_the_output_of_such_a_command_asks_too(self):
        response = {"stdout": "FAILED tests/test_transitions.py::test_x - assert 1 == 2\n", "stderr": ""}
        for number, command in enumerate(("pytest tests/test_transitions.py | tail -5", "ls /work/nsit-demo | head")):
            payload = {"session_id": str(number), "tool_name": "Bash", "tool_input": {"command": command}}
            output = json.loads(self.hook("PostToolUse", dict(payload, tool_response=response)))["hookSpecificOutput"]
            self.assertEqual(output, {"hookEventName": "PostToolUse", "additionalContext": LESSON_HINT}, command)
        for command in ("nsit list", "true; nsit list", "grep FAILED solution/nsit/handlers/__init__.py"):
            payload = {"session_id": "s9", "tool_name": "Bash", "tool_input": {"command": command}}
            self.assertEqual(self.hook("PostToolUse", dict(payload, tool_response=response)), "", command)

    def test_a_failed_nsit_call_of_its_own_is_no_failure_to_learn_from(self):
        code, _, err = self.bash("nsit end R9 gone")
        self.assertEqual(code, 1)
        self.assertEqual(self.failed("printf '%s\\n' 'nsit: there is no active item R9' >&2; exit 1", "Exit code 1\n" + err), "")
        self.assertEqual(self.failed("nsit end R9 gone", "Exit code 1\n" + err), "")
        self.assertFalse(self.paths.pending_file.exists())
        self.assertEqual(self.stop(), "")

    def test_a_recorded_lesson_means_stop_does_not_ask(self):
        self.failed()
        code, out, _ = self.remember(LESSON)
        self.assertEqual((code, out.split("\n")[0]), (0, "Saved L1: Run pnpm install before pnpm test."))
        self.assertEqual(self.memory()["items"][0]["source"]["how"], "learned from a failed command")
        self.assertEqual(self.stop(), "")

    def test_stop_names_a_stated_rule_and_a_failed_command_together(self):
        self.hook("UserPromptSubmit", {"session_id": "s1", "prompt": STATED})
        self.failed()
        self.assertEqual(json.loads(read_text(self.paths.pending_file)), {"session": "s1", "rule": {"stated": 1, "recorded": 0}, "flags": ["failed"]})
        self.assertEqual(self.stop(active=True), "")
        self.assertEqual(self.stop("s2"), "")
        self.assertEqual(self.stop(), block(STOP_REASON, FAILED_REASON))
        self.assertEqual(self.stop(), "")

    def test_stop_with_only_a_stated_rule_names_only_that(self):
        self.hook("UserPromptSubmit", {"session_id": "s1", "prompt": STATED})
        self.assertEqual(self.stop(), block(STOP_REASON))

    def test_a_failure_in_another_session_starts_over(self):
        self.failed(session="s1")
        self.assertEqual(self.failed(session="s2"), context(LESSON_HINT))
        self.assertEqual(self.stop("s1"), "")
        self.assertEqual(self.stop("s2"), block(FAILED_REASON))

    def test_a_refused_remember_still_lets_stop_ask(self):
        self.failed()
        self.assertEqual(self.remember(PNPM.split("\n")[0])[0], 1)
        self.assertEqual(self.stop(), block(FAILED_REASON))

    def test_the_command_and_its_error_are_never_written(self):
        self.failed("deploy --to staging-eu", "Exit code 1\nconnection refused by staging-eu")
        written = sorted(read_text(path) for path in self.root.rglob("*") if path.is_file())
        self.assertEqual(written, ["state/\n", '{"session": "s1", "flags": ["failed"]}\n'])


if __name__ == "__main__":
    unittest.main()
