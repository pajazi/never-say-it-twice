from __future__ import annotations

import unittest

from nsit.conditions import ENFORCE_ALONE, NO_BAN
from nsit.fsio import read_text
from nsit.service import Result
from tests.support import ServiceTestCase


class ForbidGuardTest(ServiceTestCase):
    """A forbid that nothing in the rule stands for is left out: a small model adds one to a rule that bans nothing."""

    FORCE_PUSH = "rule: Never force-push to main.\nwhy: It rewrites shared history.\n"
    FORBID = [{"action": "run", "pattern": "git push --force"}]

    def test_an_edit_forbid_on_a_rule_that_bans_nothing_is_left_out_and_the_rule_is_saved(self):
        body = "rule: Use the legacy money helper in checkout.\nwhy: Totals have to match.\n"
        result = self.remember(body + "forbid: edit src/pages/checkout/**\nenforce: block\n")
        saved = "Saved R1: Use the legacy money helper in checkout.\n  why: Totals have to match.\n"
        self.assertEqual(result, Result(0, saved + "  applies to: whole project\n  kept in: CLAUDE.md\n" + NO_BAN))
        self.assertEqual(NO_BAN, (
            "note: forbid was left out; the rule does not ban anything. Use forbid only for a command or an edit the rule"
            " says must not happen."
        ))
        self.assertIsNone(self.memory()["items"][0]["enforce"])
        self.assertNotIn("Enforced", read_text(self.root / "CLAUDE.md"))

    def test_a_forbid_of_commands_only_is_taken_as_given(self):
        result = self.remember("rule: Use pnpm.\nwhy: It is faster.\nforbid: run npm install\n")
        self.assertTrue(result.text.endswith("\n  enforced: the plugin blocks `npm install`"), result.text)
        forbid = [{"action": "run", "pattern": "npm install"}]
        self.assertEqual(self.memory()["items"][0]["enforce"], {"mode": "block", "forbid": forbid})

    def test_leave_alone_until_keeps_its_edit_forbid_and_blocks(self):
        (self.root / "src" / "checkout").mkdir(parents=True)
        body = "rule: Leave src/checkout/ alone until the redesign branch is merged\nwhy: The redesign rewrites it.\n"
        result = self.remember(body + "paths: src/checkout/\nforbid: edit src/checkout/**\n")
        self.assertNotIn("note:", result.text)
        self.assertTrue(result.text.endswith("\n  enforced: the plugin blocks edits to src/checkout/**"), result.text)
        forbid = [{"action": "edit", "pattern": "src/checkout/**"}]
        self.assertEqual(self.memory()["items"][0]["enforce"], {"mode": "block", "forbid": forbid})

    def test_the_words_people_ban_edits_with_keep_an_edit_forbid(self):
        rules = ("Stay out of src/legacy/", "Keep away from the vendored code", "src/gen stays untouched",
                 "The migrations folder is locked", "src/gen is read-only", "Only Mia edits checkout",
                 "Hold off on src/legacy till Friday", "The main branch config is protected")
        for number, rule in enumerate(rules, start=1):
            result = self.remember("rule: {}\nwhy: Agreed.\nforbid: edit src/gen/**\nnew: yes\n".format(rule))
            self.assertEqual((result.code, "note:" in result.text), (0, False), rule)
        self.assertEqual([item["enforce"]["mode"] for item in self.memory()["items"]], ["block"] * len(rules))

    def test_a_ban_in_the_rule_the_why_or_only_the_quote_keeps_the_forbid_and_blocks_by_default(self):
        bodies = (
            self.FORCE_PUSH + "forbid: run git push --force\n",
            "rule: Use pnpm.\nwhy: npm must not touch the lockfile.\nforbid: run npm install\n",
            "rule: Keep the generated files as they are.\nwhy: Codegen.\nquote: hands off src/gen\nforbid: edit src/gen/\n",
        )
        for body in bodies:
            result = self.remember(body)
            self.assertEqual((result.code, "note:" in result.text), (0, False), body)
        self.assertEqual(self.memory()["items"][0]["enforce"], {"mode": "block", "forbid": self.FORBID})
        self.assertEqual([item["enforce"]["mode"] for item in self.memory()["items"]], ["block"] * 3)
        self.assertTrue(self.remember(bodies[2], "s2").text.endswith("\n  enforced: the plugin blocks edits to src/gen/**"))

    def test_enforce_without_a_forbid_is_left_out_with_a_note(self):
        result = self.remember(self.FORCE_PUSH + "enforce: block\n")
        self.assertEqual(result.text.split("\n")[-1], ENFORCE_ALONE)
        self.assertEqual(ENFORCE_ALONE, (
            "note: enforce was left out; it needs a forbid line (run <command> or edit <glob>) to know what to stop"
        ))
        self.assertIsNone(self.memory()["items"][0]["enforce"])
        self.assertNotIn("note:", self.remember(self.FORCE_PUSH + "forbid: run git push --force\n", "s2").text)
        changed = self.remember(self.FORCE_PUSH + "enforce: remind\n", "s3")
        self.assertNotIn("note:", changed.text)
        self.assertEqual(self.memory()["items"][0]["enforce"], {"mode": "remind", "forbid": self.FORBID})

    def test_a_made_up_forbid_does_not_change_a_kept_rule(self):
        self.remember(self.FORCE_PUSH + "forbid: run git push --force\n")
        again = "rule: Force-push to main.\nwhy: Speed.\nsame: R1\nforbid: edit src/**\nenforce: remind\n"
        result = self.remember(again, "s2")
        self.assertEqual(result.text.split("\n")[-1], NO_BAN)
        self.assertEqual(self.memory()["items"][0]["enforce"], {"mode": "block", "forbid": self.FORBID})

    def test_a_rule_that_bans_changing_its_paths_is_warned_about_without_a_forbid_line(self):
        body = "rule: Do not edit anything under src/gen/ by hand.\nwhy: Codegen overwrites it.\npaths: src/gen/\n"
        result = self.remember(body)
        warns = "the plugin warns once per session before edits to src/gen/**"
        self.assertIn("\n  enforced: " + warns + "\n", result.text)
        warned = {"mode": "remind", "forbid": [{"action": "edit", "pattern": "src/gen/**"}], "derived": True}
        self.assertEqual(self.memory()["items"][0]["enforce"], warned)
        self.assertIn("Enforced: " + warns + ".", read_text(self.paths.rules_dir / "src-gen.md"))

    def test_only_a_ban_on_changing_its_paths_is_enforced_without_a_forbid_line(self):
        bodies = (
            "rule: Use the legacy money helper in checkout.\nwhy: Totals must match.\npaths: src/pages/checkout/\n",
            "rule: Never use default exports in components.\nwhy: Renames break.\npaths: src/components/\n",
            "rule: Do not touch the checkout page.\nwhy: Mia is rewriting it.\n",
        )
        for body in bodies:
            self.assertEqual(self.remember(body).code, 0, body)
        self.assertEqual([item["enforce"] for item in self.memory()["items"]], [None] * 3)


if __name__ == "__main__":
    unittest.main()
