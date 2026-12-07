from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

from nsit.fsio import atomic_write_text, read_text
from nsit.secrets import CHECK_PATTERNS, REDACTED
from tests.support import RUN, HookFlowTestCase

PNPM = "rule: Use pnpm, not npm\nwhy: npm rewrites the lockfile\nwho: Mia (tech lead)"
CHECKOUT = "rule: Leave src/pages/checkout/ alone\nwhy: the redesign rewrites the page\npaths: src/pages/checkout/"
COMMITS = "rule: Write commit messages in English\nwhy: the team is international"
LOADED = (
    "import io, json, sys; sys.path.insert(0, sys.argv[1]); before = set(sys.modules);"
    " sys.stdin = io.TextIOWrapper(io.BytesIO(sys.argv[2].encode())); from nsit.handlers import main;"
    " main([sys.argv[3]]); print(json.dumps(sorted(set(sys.modules) - before)))"
)


class SafetyFlowTest(HookFlowTestCase):
    def test_secrets_never_reach_what_the_plugin_keeps(self):
        env_value = "Zx" + "Qp7Lm2" + "Vb9!"
        atomic_write_text(self.root / ".env", "export WEBHOOK_SIGNING=" + env_value + "\n")
        api_key, github = "sk-" + "ant-" + "a1B2" * 8, "gh" + "p_" + "A1b2C3d4" * 5
        aws, password = "AKIA" + "Z7Y6X5W4V3U2T1S0", "Hunter2" + "x9q"
        db_url, bearer = "postgres" + "://app:" + password + "@db.internal/app", "q1W2e3R4t5Y6u7I8o9P0" * 2
        careless = [
            "rule: Rotate {} before every demo".format(env_value),
            "why: {} leaked once".format(api_key),
            "quote: the token {} and {} were in the chat, with {}".format(github, db_url, aws),
            "paths: config/",
        ]
        command = "commands: curl -H 'Authorization: Bear" + "er {}' https://api.example.com".format(bearer)
        code, _, err = self.remember("\n".join(careless + [command]))
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("nsit: commands: `curl -H 'Authorization: Bear" + "er {}' ".format(REDACTED)), err)
        self.assertTrue(err.endswith("` holds something that looks like a secret; give it without that part\n"), err)
        self.assertFalse(self.paths.memory_file.exists())
        code, out, _ = self.remember("\n".join(careless))
        wide = "rule: Never print {} in CI\nwhy: {} is live\nquote: {}".format(api_key, db_url, env_value)
        code_wide, out_wide, _ = self.remember(wide)
        self.assertEqual((code, code_wide), (0, 0))
        self.assertTrue(all(self.kept_texts()))
        kept = "\n".join(self.kept_texts() + [out, out_wide, err])
        for secret in (env_value, api_key, github, aws, password, bearer):
            self.assertNotIn(secret, kept)
        self.assertEqual([name for name, pattern in CHECK_PATTERNS.items() if pattern.search(kept)], [])
        self.assertIn(REDACTED, read_text(self.paths.memory_file))
        self.assertNotIn(env_value, self.pre_tool_use("nsit list"))

    def test_a_kept_rule_whose_folder_turns_up_in_env_is_ended_with_a_note(self):
        folder = "bill" + "ing-portal"
        (self.root / "src" / folder).mkdir(parents=True)
        self.remember("rule: Leave the portal alone\nwhy: it is being rewritten\npaths: src/{}/".format(folder))
        self.assertTrue(self.paths.rules_dir.is_dir())
        atomic_write_text(self.root / ".env", "PORTAL_SIGNING_SECRET=" + folder + "\n")
        code, out, _ = self.remember(PNPM)
        self.assertEqual(code, 0)
        note = "note: R1 was ended: its paths, forbid now matches a secret; record it again without that part\n"
        self.assertTrue(out.startswith("Saved R2: Use pnpm, not npm.\n") and out.endswith("\n" + note), out)
        archived = self.memory()["archive"][0]
        self.assertEqual(archived["applies_to"]["paths"], ["src/{}/**".format(REDACTED)])
        self.assertEqual((archived["status"], archived["ended"]["by"]), ("ended", "never-say-it-twice"))
        self.assertFalse(self.paths.rules_dir.exists())
        self.assertNotIn(folder, "".join(self.kept_texts()))
        code, _, err = self.remember("rule: Leave the portal alone\nwhy: rewrite\npaths: src/{}/".format(folder))
        self.assertEqual((code, err), (1, (
            "nsit: paths: `src/{}/` holds something that looks like a secret; give it without that part\n".format(REDACTED)
        )))

    def test_a_lost_memory_file_keeps_the_lines_and_the_ids(self):
        (self.root / "src" / "pages" / "checkout").mkdir(parents=True)
        for body in (PNPM, CHECKOUT, COMMITS):
            self.assertEqual(self.remember(body)[0], 0)
        shown = read_text(self.claude_md).split("\n")[3:5]
        rules = read_text(self.paths.rules_dir / "src-pages-checkout.md")
        self.paths.memory_file.unlink()
        self.assertEqual(self.bash("nsit list", "s2"), (0, (
            "No active rules or lessons.\n"
            "CLAUDE.md also shows R1, R3: no record in memory.json, kept as they are.\n"
            ".claude/rules/never-say-it-twice/src-pages-checkout.md also shows R2: no record in memory.json, kept as they are.\n"
        ), ""))
        code, out, _ = self.remember("rule: Run make lint before pushing\nwhy: CI is slow", "s2")
        self.assertEqual((code, out.split("\n")[0]), (0, "Saved R4: Run make lint before pushing."))
        lines = read_text(self.claude_md).split("\n")
        self.assertEqual(lines[3:5], shown)
        self.assertTrue(lines[5].endswith(" [R4]"))
        self.assertEqual(read_text(self.paths.rules_dir / "src-pages-checkout.md"), rules)
        self.assertEqual(self.memory()["next_ids"], {"R": 5, "L": 1})
        self.assertIn("keeps 1 rule for this project: 1 in CLAUDE.md.", self.context("s3"))

    @unittest.skipIf(os.geteuid() == 0, "root can write everywhere")
    def test_a_read_only_claude_md_stops_the_save_before_anything_is_written(self):
        atomic_write_text(self.claude_md, "# Mine\n")
        os.chmod(self.claude_md, 0o444)
        code, _, err = self.remember(PNPM)
        self.assertEqual((code, err), (1, "nsit: CLAUDE.md is read-only; make it writable and try again. Nothing was saved.\n"))
        self.assertEqual(read_text(self.claude_md), "# Mine\n")
        self.assertFalse(self.paths.memory_file.exists())
        self.assertEqual(self.context("s2").split("\n")[0], "never-say-it-twice: no rules kept yet for this project.")

    def test_invalid_stdin_exits_quietly(self):
        for raw in ("not json", "", "[1, 2]", "null", "\xff"):
            self.assertEqual(self.hook("PreToolUse", raw=raw), "", raw)
            self.assertEqual(self.hook("SessionStart", raw=raw), "", raw)
        for tool_input in ("nsit list", None, {"command": ["nsit", "list"]}):
            raw = json.dumps({"tool_name": "Bash", "tool_input": tool_input})
            self.assertEqual(self.hook("PreToolUse", raw=raw), "", raw)
        self.assertFalse(self.paths.data_dir.exists())

    def test_a_broken_memory_file_is_reported_not_fatal(self):
        atomic_write_text(self.paths.memory_file, "{ broken")
        self.assertTrue(self.context("s1").startswith(
            "never-say-it-twice: .claude/never-say-it-twice/memory.json is not valid JSON ("
        ))
        code, _, err = self.remember(PNPM)
        self.assertEqual(code, 1)
        self.assertIn("is not valid JSON", err)
        self.assertEqual(read_text(self.paths.memory_file), "{ broken")

    def test_a_malformed_memory_file_still_sends_the_protocol(self):
        atomic_write_text(self.paths.memory_file, '{"items": [{"id": "R1", "rule": "Use pnpm", "applies_to": "src/"}]}')
        context = self.context("s1")
        self.assertTrue(context.startswith("never-say-it-twice: .claude/never-say-it-twice/memory.json is not a"))
        self.assertIn("\nreplaces: <only if it changes a kept rule: that rule's id; never for a line without an id>\nEOF\n", context)
        self.assertTrue(context.endswith(" (nsit remember --text <<'EOF' ... EOF); the plugin reads it from there."))

    def loaded_by(self, command: str, event: str = "PreToolUse", **more) -> set:
        payload = json.dumps(dict({"tool_name": "Bash", "tool_input": {"command": command}}, **more))
        script = [sys.executable, "-B", "-c", LOADED, str(RUN.parents[1]), payload, event]
        done = subprocess.run(script, capture_output=True, env=self.env, timeout=60)
        self.assertEqual(done.stderr.decode("utf-8"), "")
        return set(json.loads(done.stdout.decode("utf-8").splitlines()[-1]))

    def test_a_command_without_nsit_loads_next_to_nothing(self):
        loaded = self.loaded_by("ls -la")
        self.assertEqual({name for name in loaded if name.startswith("nsit")}, {"nsit", "nsit.handlers"})
        self.assertEqual(loaded & {"dataclasses", "datetime", "typing", "shlex", "pathlib"}, set())

    def test_a_kept_lesson_sends_a_command_to_the_guard_and_a_kept_rule_does_not(self):
        self.remember(PNPM)
        self.assertNotIn("nsit.guard", self.loaded_by("ls -la"))
        self.remember("kind: lesson\nrule: Run pnpm install first\nwhy: node_modules was missing\ncommands: pnpm test")
        self.assertIn("nsit.guard", self.loaded_by("ls -la"))

    def test_a_command_that_ran_without_a_failure_in_its_output_loads_next_to_nothing(self):
        response = {"stdout": "12 passed\nsrc/a.js:3: // Error: bad\n", "stderr": ""}
        loaded = self.loaded_by("npm test 2>&1 | tail -30", "PostToolUse", tool_response=response)
        self.assertEqual({name for name in loaded if name.startswith("nsit")}, {"nsit", "nsit.handlers"})
        self.assertEqual(loaded & {"dataclasses", "datetime", "typing", "shlex", "pathlib"}, set())

    def test_a_command_that_only_mentions_nsit_loads_no_more_than_the_parser(self):
        loaded = self.loaded_by("cat solution/nsit/cli.py")
        self.assertTrue({"nsit.command", "nsit.context", "nsit.handlers.pre_tool_use"} <= loaded)
        self.assertEqual(loaded & {"nsit.service", "nsit.secrets", "nsit.store", "nsit.cli", "nsit.model"}, set())

    def test_unexpected_errors_are_logged_and_reported(self):
        self.paths.memory_file.mkdir(parents=True)
        self.assertIn("could not read .claude/never-say-it-twice/memory.json", self.context("s1"))
        code, _, err = self.bash("nsit list")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("nsit: never-say-it-twice hit an unexpected error (IsADirectoryError)"))
        log = read_text(self.paths.errors_log)
        self.assertEqual(len(log.splitlines()), 1)
        self.assertIn(" PreToolUse IsADirectoryError: ", log)
        self.assertEqual(read_text(self.paths.gitignore), "state/\n")


if __name__ == "__main__":
    unittest.main()
