from __future__ import annotations

import unittest

from nsit.fsio import read_text
from nsit.secrets import Redactor
from nsit.service import Result
from tests.support import CHECKOUT, PNPM, ServiceTestCase
from tests.test_service import COMMITS

RULES_FILE = ".claude/rules/never-say-it-twice/src-pages-checkout.md"
PUBLISH = (
    "rule: Never publish by hand.\nwhy: The release bot signs the packages.\nwho: Ana\nwhen: 2026-11-02\n"
    "commands: npm publish, pnpm publish\ntasks: releases\nuntil: the release bot is live\nforbid: run npm publish\n"
)
PUBLISH_LINE = (
    "- Never publish by hand. Why: The release bot signs the packages. Applies to: before `npm publish`, `pnpm publish`;"
    " tasks about releases. Until: the release bot is live. {}Source: Ana, {}, 2026-11-02. [R1]"
)
PRICES = "rule: Show prices with two decimals.\nwhy: The shop sells in the EU.\n"


class AdoptTest(ServiceTestCase):
    """memory.json is gone while the kept files still show its rules: naming an id takes that line on record."""

    def setUp(self):
        super().setUp()
        (self.root / "src" / "pages" / "checkout").mkdir(parents=True)
        for body in (PNPM, CHECKOUT, COMMITS):
            self.remember(body)
        self.paths.memory_file.unlink()

    def shown(self) -> list:
        text = read_text(self.root / "CLAUDE.md") + read_text(self.root / RULES_FILE)
        return [text.count("[R{}]".format(number)) for number in (1, 2, 3, 4)]

    def test_a_line_without_a_record_can_be_ended_by_its_id(self):
        result = self.service("s2").end("R1", "we moved to bun")
        ended = "Ended R1: Use pnpm, not npm.\n  why: we moved to bun.\n  removed from: CLAUDE.md"
        self.assertEqual(result, Result(0, ended))
        self.assertEqual(self.shown(), [0, 1, 1, 0])
        archived, = self.memory()["archive"]
        self.assertEqual((archived["id"], archived["rule"], archived["why"]), ("R1", "Use pnpm, not npm.", "npm rewrites the lockfile."))
        self.assertEqual((archived["status"], archived["source"]["how"]), ("ended", "found in the instruction files"))
        self.assertEqual(self.service("s2").end("R1", "again").code, 1)

    def test_a_line_without_a_record_can_be_replaced_by_its_id(self):
        result = self.remember("rule: Use bun, not pnpm.\nwhy: The team moved.\nreplaces: R1", "s2")
        self.assertTrue(result.text.startswith("Saved R4: Use bun, not pnpm.\n"), result.text)
        self.assertTrue(result.text.endswith("\n  replaces: R1 (moved to the archive)"), result.text)
        self.assertEqual(self.shown(), [0, 1, 1, 1])
        self.assertEqual([item["id"] for item in self.memory()["archive"]], ["R1"])

    def test_a_line_without_a_record_can_be_said_again_and_keeps_its_paths(self):
        result = self.remember(CHECKOUT + "same: R2", "s2")
        self.assertTrue(result.text.startswith("Updated R2 (said again, 2 times now): Leave src/pages/checkout/ alone.\n"))
        self.assertIn("\n  kept in: " + RULES_FILE + "\n", result.text)
        item, = self.memory()["items"]
        self.assertEqual((item["id"], item["times_said"], item["applies_to"]["paths"]), ("R2", 2, ["src/pages/checkout/**"]))
        self.assertEqual((item["why"], item["until"]["type"]), ("The redesign rewrites the page.", "merged"))
        self.assertEqual(self.shown(), [1, 1, 1, 0])

    def test_a_line_about_something_else_is_not_replaced(self):
        result = self.remember("rule: Show prices with two decimals.\nwhy: The shop sells in the EU.\nreplaces: R3", "s2")
        self.assertIn("note: replaces: R3 was left out; R3 is about something else", result.text)
        self.assertEqual(self.shown(), [1, 1, 1, 1])
        self.assertEqual(self.memory()["archive"], [])

    def test_a_line_named_by_an_id_that_is_left_out_stays_exactly_as_it_was(self):
        before = self.kept_files()
        same = self.remember(PRICES + "same: R2", "s2")
        self.assertIn("note: same: R2 was left out; R2 is about something else", same.text)
        replaces = self.remember(PRICES.replace("Show", "Print") + "new: yes\nreplaces: R3, R2", "s2")
        self.assertEqual(replaces.text.count("was left out"), 2)
        self.assertEqual([item["id"] for item in self.memory()["items"]], ["R4", "R5"])
        after = self.kept_files()
        self.assertEqual(after[RULES_FILE], before[RULES_FILE])
        lines = after["CLAUDE.md"].decode("utf-8").split("\n")
        self.assertEqual([line for line in lines if not line.endswith(("[R4]", "[R5]"))], before["CLAUDE.md"].decode("utf-8").split("\n"))
        self.assertTrue(self.service("s3").list().text.endswith(
            "CLAUDE.md also shows R1, R3: no record in memory.json, kept as they are.\n"
            + RULES_FILE + " also shows R2: no record in memory.json, kept as they are."
        ))


class ReadBackTest(ServiceTestCase):
    """An adopted line is written again from its record, so the record takes all the line said that can be read back."""

    def test_a_line_said_again_keeps_where_it_applies_its_end_and_who_said_it(self):
        self.remember(PUBLISH)
        shown = PUBLISH_LINE.format("Enforced: the plugin blocks `npm publish`. ", "said in chat")
        self.assertIn(shown + "\n", read_text(self.root / "CLAUDE.md"))
        self.paths.memory_file.unlink()
        result = self.remember(PUBLISH.replace("forbid: run npm publish\n", "same: R1"), "s2")
        self.assertTrue(result.text.startswith("Updated R1 (said again, 2 times now): Never publish by hand.\n"), result.text)
        self.assertIn("\n  applies to: before `npm publish`, `pnpm publish`; tasks about releases\n", result.text)
        self.assertIn(PUBLISH_LINE.format("", "found in the instruction files") + "\n", read_text(self.root / "CLAUDE.md"))
        item, = self.memory()["items"]
        self.assertEqual(item["applies_to"], {"paths": [], "commands": ["npm publish", "pnpm publish"], "tasks": ["releases"]})
        self.assertEqual(item["until"], {"type": "manual", "value": "the release bot is live", "text": "until the release bot is live"})
        self.assertEqual((item["source"]["who"], item["source"]["when"], item["enforce"]), ("Ana", "2026-11-02", None))

    def test_paths_a_date_and_a_branch_are_read_back_and_a_lesson_stays_a_lesson(self):
        (self.root / "src" / "api").mkdir(parents=True)
        self.remember("rule: Leave src/api/ and docs/ as they are.\nwhy: Frozen until the audit ends.\npaths: src/api/, docs/**\nuntil: 2027-03-01")
        self.remember(CHECKOUT.replace("paths: src/pages/checkout/\n", ""))
        self.remember("kind: lesson\nrule: Run pnpm install first.\nwhy: node_modules was missing.\ncommands: pnpm test")
        self.paths.memory_file.unlink()
        for item_id in ("R1", "R2", "L1"):
            self.assertEqual(self.service("s2").end(item_id, "no longer needed").code, 0, item_id)
        dated, merged, lesson = self.memory()["archive"]
        self.assertEqual(dated["applies_to"]["paths"], ["src/api/**", "docs/**"])
        self.assertEqual(dated["until"], {"type": "date", "value": "2027-03-01", "text": "until 2027-03-01"})
        self.assertEqual((merged["until"]["type"], merged["until"]["value"]), ("merged", "redesign"))
        self.assertEqual((lesson["kind"], lesson["applies_to"]["commands"], lesson["source"]["who"]), ("lesson", ["pnpm test"], "Claude"))

    def test_a_scope_or_an_end_that_is_a_secret_today_is_not_taken_on_as_one(self):
        tenant = "acme-" + "zq7" + "x9k"
        (self.root / "config" / tenant).mkdir(parents=True)
        body = "rule: Keep the tenant config as it is.\nwhy: Frozen until the move is merged.\npaths: config/{0}/, docs/\nuntil: merged {0}-move\n"
        self.assertEqual(self.remember(body.format(tenant)).code, 0)
        self.paths.memory_file.unlink()
        again = body.format("x").replace("paths: config/x/, docs/\nuntil: merged x-move\n", "same: R1")
        result = self.service("s2", redactor=Redactor([tenant])).remember(again)
        self.assertEqual(result.code, 0, result.text)
        item, = self.memory()["items"]
        self.assertEqual(item["applies_to"]["paths"], ["docs/**"])
        self.assertEqual(item["until"], {"type": "manual", "value": "branch [redacted]-move is merged", "text": "until branch [redacted]-move is merged"})
        kept = self.kept_files()
        self.assertEqual(sorted(kept), [".claude/never-say-it-twice/.gitignore", ".claude/never-say-it-twice/memory.json", ".claude/rules/never-say-it-twice/docs.md"])
        self.assertNotIn(tenant, "".join(text.decode("utf-8") for text in kept.values()))


if __name__ == "__main__":
    unittest.main()
