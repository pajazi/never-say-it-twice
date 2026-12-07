from __future__ import annotations

import json
import os
import unittest

from nsit.fsio import atomic_write_text, read_text
from tests.support import HookFlowTestCase

HOST = "db-" + "stg" + "7q2x" + ".internal" + ".corp"
FOLDER = "tenant-" + "zq7" + "x9k" + "m2v"
RULE = "rule: Run migrations against {} first.\nwhy: Staging comes first, until the cutover.\n"
TENANT = "rule: Never edit the tenant files by hand\nwhy: they are generated\nforbid: edit {}/**".format(FOLDER)
ENDED_FOR_IT = (
    "R1 (Never edit the tenant files by hand): its forbid now matches a secret; record it again without that part."
)
END_MARKER = "<!-- never-say-it-twice:end -->"


class LaterSecretCase(HookFlowTestCase):
    def dotenv(self, line: str) -> None:
        atomic_write_text(self.root / ".env", line + "\n")

    def holding(self, value: str) -> list:
        return [index for index, text in enumerate(self.kept_texts()) if value in text]

    def prompt(self, text: str, session: str = "s1") -> str:
        return self.hook("UserPromptSubmit", {"session_id": session, "prompt": text})


class LaterSecretTest(LaterSecretCase):
    """A value that enters .env after a rule naming it was saved leaves the kept files at the next hook that looks."""

    def test_the_next_prompt_takes_it_out_of_every_kept_file(self):
        self.assertEqual(self.remember(RULE.format(HOST))[0], 0)
        self.assertEqual(self.holding(HOST), [0, 1])
        self.dotenv("PGHOST=" + HOST)
        self.assertEqual(self.prompt("ok go on"), "")
        self.assertEqual(self.holding(HOST), [])
        self.assertIn("Run migrations against [redacted] first.", read_text(self.claude_md))
        self.assertEqual(len(self.memory()["items"]), 1)
        self.assertFalse(self.paths.errors_log.exists())

    def test_the_end_of_the_session_takes_it_out_as_well(self):
        self.assertEqual(self.remember(RULE.format(HOST))[0], 0)
        self.dotenv("PGHOST=" + HOST)
        self.assertEqual(self.hook("SessionEnd", {"session_id": "s1", "reason": "other"}), "")
        self.assertEqual(self.holding(HOST), [])
        self.assertFalse(self.paths.errors_log.exists())

    def test_session_start_names_a_rule_that_ended_because_its_forbid_is_now_a_secret(self):
        (self.root / FOLDER).mkdir()
        self.assertEqual(self.remember(TENANT)[0], 0)
        edit = {"session_id": "s1", "tool_name": "Edit", "tool_input": {"file_path": FOLDER + "/a.json"}}
        self.assertIn('"deny"', self.hook("PreToolUse", edit))
        self.dotenv("TENANT_SECRET=" + FOLDER)
        lines = self.context("s2").split("\n")
        self.assertEqual(lines[0], "never-say-it-twice: no rules kept yet for this project.")
        said = "Ended since the last session; they no longer apply, even if an instruction file still shows them: "
        self.assertEqual(lines[1], said + ENDED_FOR_IT)
        self.assertNotIn("Ended since", self.context("s3"))
        self.assertEqual((self.memory()["items"], self.claude_md.exists(), self.holding(FOLDER)), ([], False, []))

    def test_the_prompt_names_a_rule_that_just_ended_for_it(self):
        self.assertEqual(self.remember(TENANT)[0], 0)
        self.dotenv("TENANT_SECRET=" + FOLDER)
        context = json.loads(self.prompt("ok go on"))["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(context, "never-say-it-twice: these rules just ended and no longer apply: " + ENDED_FOR_IT)
        self.assertEqual(self.prompt("and now?"), "")
        self.assertEqual(self.memory()["archive"][0]["ended"]["by"], "never-say-it-twice")

    def test_a_typed_how_and_when_are_cleaned_too_also_those_of_a_repeat(self):
        typed = "how: agreed in the call about {0}\nwhen: the day {0} went down\n".format(HOST)
        self.assertEqual(self.remember(RULE.format("staging") + typed)[0], 0)
        self.assertEqual(self.remember(RULE.format("staging") + typed + "same: R1", "s2")[0], 0)
        self.assertEqual(self.holding(HOST), [0, 1])
        self.dotenv("PGHOST=" + HOST)
        self.assertNotIn(HOST, self.context("s3"))
        self.assertEqual(self.holding(HOST), [])
        item = self.memory()["items"][0]
        cleaned = {"how": "agreed in the call about [redacted]", "when": "the day [redacted] went down"}
        self.assertEqual({key: item["source"][key] for key in cleaned}, cleaned)
        self.assertEqual(item["history"][1]["source"], cleaned)
        self.assertIn("Source: the user, agreed in the call about [redacted], the day [redacted] went down. [R1]", read_text(self.claude_md))


class UnwritableTest(LaterSecretCase):
    """While CLAUDE.md cannot be written, memory.json is cleaned all the same and the failure is logged once."""

    def cleaned_but_for_claude_md(self, problem: str) -> None:
        self.dotenv("PGHOST=" + HOST)
        for session in ("s2", "s3"):
            self.assertNotIn(HOST, self.context(session))
            self.assertEqual(self.prompt("ok go on", session), "")
        self.assertEqual(self.holding(HOST), [1])
        self.assertEqual(self.memory()["items"][0]["rule"], "Run migrations against [redacted] first.")
        logged = read_text(self.paths.errors_log).splitlines()
        self.assertEqual(len(logged), 1, logged)
        self.assertIn(" cleaning StoreError: CLAUDE.md " + problem, logged[0])
        self.assertNotIn(HOST, logged[0])

    def test_a_stray_marker_does_not_keep_the_value_in_memory_json(self):
        self.assertEqual(self.remember(RULE.format(HOST))[0], 0)
        atomic_write_text(self.claude_md, read_text(self.claude_md) + "\n" + END_MARKER + "\n")
        self.cleaned_but_for_claude_md("has a never-say-it-twice end marker without a start marker.")

    @unittest.skipIf(os.geteuid() == 0, "root can write everywhere")
    def test_a_read_only_claude_md_does_not_keep_the_value_in_memory_json(self):
        self.assertEqual(self.remember(RULE.format(HOST))[0], 0)
        os.chmod(self.claude_md, 0o444)
        self.cleaned_but_for_claude_md("is read-only;")
        os.chmod(self.claude_md, 0o644)
        self.assertNotIn(HOST, self.context("s4"))
        self.assertEqual(self.holding(HOST), [])


if __name__ == "__main__":
    unittest.main()
