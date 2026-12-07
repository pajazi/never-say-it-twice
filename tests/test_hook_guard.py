from __future__ import annotations

import json
import os
import time
import unittest

from nsit import fsio, handlers, paths
from nsit.fsio import atomic_write_text, read_text
from nsit.secrets import REDACTED
from tests.support import HookFlowTestCase

FORCE_PUSH = (
    "rule: Never force-push to main\nwhy: it rewrites shared history\nwho: Mia\nquote: never force-push to main\n"
    "forbid: run git push --force"
)
GENERATED = "rule: Do not edit the generated files by hand\nwhy: the codegen overwrites them\nforbid: edit src/gen/"
BLOCKED = (
    "never-say-it-twice blocked this: it breaks [R1] Never force-push to main. Why: it rewrites shared history. Source: "
    "Mia, said in chat, {}. Do not do the same thing another way. Tell the user this rule stopped it. If they say it no "
    "longer holds: nsit end R1 <their reason>. If it should change: record the new rule with replaces: R1. If this is not "
    "what the rule bans, its forbid is too broad: record the rule again with replaces: R1 and a narrower forbid."
)
REMIND = (
    "never-say-it-twice: before this, check [R1] Never force-push to main. Why: it rewrites shared history. If this "
    "follows the rule, run it again and it will go through; if it breaks the rule, do not."
)


class GuardFlowTest(HookFlowTestCase):
    def denied(self, output: str) -> str:
        decision = json.loads(output)
        self.assertEqual(set(decision), {"hookSpecificOutput"})
        self.assertEqual(set(decision["hookSpecificOutput"]), {"hookEventName", "permissionDecision", "permissionDecisionReason"})
        self.assertEqual(decision["hookSpecificOutput"]["hookEventName"], "PreToolUse")
        self.assertEqual(decision["hookSpecificOutput"]["permissionDecision"], "deny")
        return decision["hookSpecificOutput"]["permissionDecisionReason"]

    def edit(self, path: str, tool: str = "Edit", session: str = "s1") -> str:
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        return self.hook("PreToolUse", {"session_id": session, "tool_name": tool, "tool_input": {key: path}})

    def test_a_forbidden_command_is_denied_every_time_and_the_reason_names_the_rule(self):
        code, out, _ = self.remember(FORCE_PUSH)
        self.assertEqual((code, out.split("\n")[-2]), (0, "  enforced: the plugin blocks `git push --force`"))
        when = self.memory()["items"][0]["source"]["when"]
        for session in ("s1", "s1", "s2"):
            self.assertEqual(self.denied(self.pre_tool_use("cd app && git push -f origin main", session)), BLOCKED.format(when))
        self.assertEqual(self.pre_tool_use("git push origin main"), "")
        self.assertEqual(self.pre_tool_use("git push --force", tool="Read"), "")
        self.assertIn(" Enforced: the plugin blocks `git push --force`. Source: Mia, ", read_text(self.claude_md))

    def test_a_forbid_on_sudo_blocks_what_the_answer_says_it_blocks(self):
        code, out, _ = self.remember("rule: Never use sudo\nwhy: it broke the file owners\nforbid: run sudo")
        self.assertEqual((code, out.split("\n")[-2]), (0, "  enforced: the plugin blocks `sudo`"))
        for command in ("sudo rm -rf /var/cache/x", "sudo -u postgres psql", "cd /srv && sudo apt-get install jq"):
            self.assertIn("it breaks [R1] Never use sudo. Why: it broke the ", self.denied(self.pre_tool_use(command)))
        self.assertEqual(self.pre_tool_use("rm -rf /var/cache/x"), "")

    def test_a_block_is_noted_in_the_history_without_the_command(self):
        self.remember(FORCE_PUSH)
        before = self.kept_texts()[1:]
        self.pre_tool_use("git push --force origin release-candidate", "s2")
        item = self.memory()["items"][0]
        self.assertEqual([entry["event"] for entry in item["history"]], ["created", "blocked"])
        self.assertEqual(set(item["history"][1]), {"when", "event", "session"})
        self.assertEqual((item["history"][1]["session"], item["times_said"]), ("s2", 1))
        self.assertEqual(self.kept_texts()[1:], before)
        written = "".join(read_text(path) for path in self.root.rglob("*") if path.is_file())
        self.assertNotIn("release-candidate", written)
        code, out, _ = self.remember(FORCE_PUSH, "s2")
        self.assertTrue(out.startswith("Updated R1 (said again, 2 times now): "), out)

    def test_edits_inside_a_forbidden_folder_are_denied(self):
        self.remember(GENERATED)
        inside = str(self.root / "src" / "gen" / "api.ts")
        for output in (
            self.edit(inside), self.edit("src/gen/api.ts", "Write"), self.edit(inside, "MultiEdit"),
            self.edit(str(self.root / "src" / "gen" / "nb.ipynb"), "NotebookEdit"), self.pre_tool_use("rm -rf src/gen"),
            self.pre_tool_use("echo x > src/gen/api.ts"),
        ):
            self.assertIn("it breaks [R1] Do not edit the generated files by hand. Why: the codegen overwrites", self.denied(output))
        for output in (
            self.edit(str(self.root / "src" / "api.ts")), self.edit("/elsewhere/src/gen/api.ts"), self.edit(inside, "Read"),
            self.pre_tool_use("cat src/gen/api.ts"),
        ):
            self.assertEqual(output, "")
        self.assertIn(" Enforced: the plugin blocks edits to src/gen/**. Source: ", read_text(self.claude_md))

    def test_an_edit_through_a_link_into_a_forbidden_folder_is_denied(self):
        self.remember(GENERATED)
        (self.root / "src" / "gen").mkdir(parents=True)
        os.symlink("src/gen", self.root / "generated")
        for output in (
            self.edit(str(self.root / "generated" / "api.ts")), self.edit("generated/api.ts", "Write"),
            self.pre_tool_use("rm generated/api.ts"),
        ):
            self.assertIn("it breaks [R1] Do not edit the generated files by hand.", self.denied(output))
        self.assertEqual(self.pre_tool_use("cp generated/api.ts /tmp/api.ts"), "")

    @unittest.skipUnless(fsio.fcntl, "this system has no flock")
    def test_a_forbidden_command_is_still_denied_while_the_lock_is_held(self):
        self.remember(FORCE_PUSH)
        with open(self.paths.lock_file, "a") as held:
            fsio.fcntl.flock(held.fileno(), fsio.fcntl.LOCK_EX)
            started = time.monotonic()
            reason = self.denied(self.pre_tool_use("git push --force"))
            waited = time.monotonic() - started
            code, _, err = self.bash("nsit end R1 the team allows it now")
        self.assertIn("it breaks [R1] Never force-push to main.", reason)
        self.assertLess(waited, 10)
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("nsit: never-say-it-twice hit an unexpected error (TimeoutError)"), err)
        self.assertEqual([entry["event"] for entry in self.memory()["items"][0]["history"]], ["created"])
        self.assertIn("it breaks [R1] ", self.denied(self.pre_tool_use("git push --force")))
        self.assertEqual([entry["event"] for entry in self.memory()["items"][0]["history"]], ["created", "blocked"])

    def test_remind_stops_the_first_try_of_a_session_only(self):
        self.remember(FORCE_PUSH + "\nenforce: remind")
        self.assertIn(" Enforced: the plugin warns once per session before `git push --force`. ", read_text(self.claude_md))
        self.assertEqual(self.denied(self.pre_tool_use("git push --force")), REMIND)
        self.assertEqual(json.loads(read_text(self.paths.reminded_file)), {"session": "s1", "ids": ["R1"]})
        self.assertEqual(self.pre_tool_use("git push --force"), "")
        self.assertEqual(self.denied(self.pre_tool_use("git push --force", "s2")), REMIND)
        self.assertEqual(self.pre_tool_use("git push --force", "s2"), "")
        self.assertEqual([entry["event"] for entry in self.memory()["items"][0]["history"]], ["created"])

    def test_an_ended_rule_stops_nothing(self):
        self.remember(FORCE_PUSH)
        self.bash("nsit end R1 the team allows it now")
        self.assertEqual(self.pre_tool_use("git push --force"), "")

    def test_nsit_calls_are_never_guarded(self):
        self.remember("rule: Never list the rules\nwhy: a test\nforbid: run nsit, edit CLAUDE.md, run printf")
        self.assertEqual(self.bash("nsit list")[0], 0)
        self.assertEqual(self.bash("cd src && nsit list")[0], 1)
        self.assertEqual(self.remember("rule: Use pnpm, not npm\nwhy: npm rewrites the lockfile")[0], 0)
        self.assertEqual(self.bash("nsit end R2 not needed")[0], 0)
        self.assertIn("it breaks [R1] ", self.denied(self.pre_tool_use("echo nsit | printf")))

    def test_a_secret_in_the_env_file_never_reaches_the_reason(self):
        self.remember(FORCE_PUSH)
        value = "Zx" + "Qp7Lm2" + "Vb9!"
        item = dict(self.memory()["items"][0], why="the deploy key " + value + " would leak")
        atomic_write_text(self.paths.memory_file, json.dumps({"items": [item]}))
        atomic_write_text(self.root / ".env", "DEPLOY_SIGNING=" + value + "\n")
        reason = self.denied(self.pre_tool_use("git push --force"))
        self.assertIn("Why: the deploy key {} would leak.".format(REDACTED), reason)
        self.assertNotIn(value, reason)

    def test_without_a_forbid_nothing_is_read_twice_or_written(self):
        self.assertEqual(handlers.MEMORY_FILE, paths.MEMORY_FILE)
        self.assertEqual(self.pre_tool_use("git push --force"), "")
        self.assertEqual(self.edit("src/gen/api.ts"), "")
        self.assertFalse(self.paths.data_dir.exists())
        self.remember("rule: Use pnpm, not npm\nwhy: npm rewrites the lockfile")
        self.assertEqual(self.pre_tool_use("git push --force"), "")
        self.assertEqual(self.pre_tool_use("cat nsit.txt && git push --force"), "")
        self.assertFalse(self.paths.reminded_file.exists())
        for text in ("{ broken", '{"items": [{"enforce": {"forbid": "run git"}}]}'):
            atomic_write_text(self.paths.memory_file, text)
            self.assertEqual(self.pre_tool_use("git push --force"), "")
            self.assertEqual(self.edit("src/gen/api.ts"), "")
        self.assertFalse(self.paths.errors_log.exists())


if __name__ == "__main__":
    unittest.main()
