from __future__ import annotations

import unittest

from nsit.fsio import read_text
from nsit.service import Result
from tests.support import NOW, PNPM, ServiceTestCase

STAMP = NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
FORCE_PUSH = "rule: Never force-push to main.\nwhy: It rewrites shared history.\n"
GENERATED = "rule: Do not edit generated files by hand.\nwhy: {}\npaths: {}\n"
ANA = "rule: use pnpm not npm\nwhy: pnpm is three times faster in CI.\nwho: Ana\nquote: pnpm please, it is faster\n"


class RepeatTest(ServiceTestCase):
    def test_said_again_in_another_session(self):
        self.remember(PNPM)
        result = self.remember("rule: use pnpm not npm\nwhy: npm rewrites the lockfile", "s2")
        self.assertTrue(result.text.startswith("Updated R1 (said again, 2 times now): Use pnpm, not npm."))
        item = self.memory()["items"][0]
        self.assertEqual((item["times_said"], item["rule"], item["source"]["who"]), (2, "Use pnpm, not npm.", "Mia"))
        self.assertEqual([entry["event"] for entry in item["history"]], ["created", "said again"])
        self.assertEqual(len(self.memory()["items"]), 1)

    def test_counts_each_session_once(self):
        self.remember(PNPM)
        self.remember(PNPM, "s2")
        result = self.remember(PNPM, "s2")
        self.assertTrue(result.text.startswith("Already kept as R1: Use pnpm, not npm."))
        self.assertEqual(self.memory()["items"][0]["times_said"], 2)
        self.assertEqual(len(self.memory()["items"][0]["history"]), 2)

    def test_a_correction_in_the_same_session_overwrites(self):
        self.remember(PNPM)
        result = self.remember("rule: Use pnpm, not npm\nwhy: npm breaks CI.\ncommands: npm install\nwho: Ana")
        self.assertTrue(result.text.startswith("Updated R1: Use pnpm, not npm."))
        item = self.memory()["items"][0]
        self.assertEqual((item["why"], item["source"]["who"]), ("npm breaks CI.", "Ana"))
        self.assertEqual(item["applies_to"]["commands"], ["npm install"])
        self.assertEqual(item["lives_in"], "CLAUDE.md")
        self.assertEqual(item["history"][-1], {"when": STAMP, "event": "updated", "session": "s1"})
        self.assertIn(" Applies to: before `npm install`. ", read_text(self.root / "CLAUDE.md"))

    def test_already_kept_puts_a_lost_block_back(self):
        self.remember(PNPM)
        (self.root / "CLAUDE.md").write_text("# Project\n", encoding="utf-8")
        result = self.remember(PNPM)
        self.assertTrue(result.text.startswith("Already kept as R1"))
        self.assertIn("[R1]", (self.root / "CLAUDE.md").read_text(encoding="utf-8"))

    def test_another_persons_repeat_keeps_the_first_source(self):
        self.remember(PNPM + "quote: please stop using npm")
        self.remember("rule: Use pnpm, not npm.\nwhy: npm rewrites the lockfile.\nwho: Ana\nquote: pnpm please", "s2")
        item = self.memory()["items"][0]
        self.assertEqual((item["source"]["who"], item["source"]["quote"]), ("Mia", "please stop using npm"))
        self.assertEqual(item["history"][-1]["source"], {"who": "Ana", "quote": "pnpm please"})

    def test_said_again_never_rewrites_what_was_agreed_first(self):
        self.remember(PNPM)
        result = self.remember(ANA + "paths: apps/web/\ncommands: npm install\n", "s2")
        self.assertEqual(result, Result(0, (
            "Updated R1 (said again, 2 times now): Use pnpm, not npm.\n  why: npm rewrites the lockfile.\n"
            "  applies to: whole project\n  kept in: CLAUDE.md"
        )))
        item = self.memory()["items"][0]
        self.assertEqual((item["rule"], item["why"], item["source"]["who"]), ("Use pnpm, not npm.", "npm rewrites the lockfile.", "Mia"))
        self.assertEqual(item["applies_to"], {"paths": [], "commands": [], "tasks": []})
        self.assertEqual(item["history"][-1], {"when": STAMP, "event": "said again", "session": "s2", "source": {
            "who": "Ana", "quote": "pnpm please, it is faster", "why": "pnpm is three times faster in CI.",
            "paths": ["apps/web/**"], "commands": ["npm install"],
        }})
        line = read_text(self.root / "CLAUDE.md").split("\n")[3]
        self.assertEqual(line, "- Use pnpm, not npm. Why: npm rewrites the lockfile. Applies to: whole project. "
                               "Source: Mia, said in chat, 2026-12-05. [R1]")
        self.assertFalse(self.paths.rules_dir.exists())

    def test_a_scoped_rule_said_again_still_gains_the_new_scope(self):
        self.remember(GENERATED.format("The codegen overwrites them.", "src/gen/"))
        self.remember(GENERATED.format("The protobuf build overwrites them.", "api/gen/") + "commands: make proto", "s2")
        item = self.memory()["items"][0]
        self.assertEqual(item["applies_to"], {"paths": ["src/gen/**", "api/gen/**"], "commands": ["make proto"], "tasks": []})
        self.assertEqual(item["why"], "The codegen overwrites them.")
        self.assertEqual(item["history"][-1]["source"], {"why": "The protobuf build overwrites them."})


    def test_a_scoped_rule_that_gains_a_command_moves_to_claude_md(self):
        generated = GENERATED.format("The codegen overwrites them.", "src/gen/")
        first = self.remember(generated)
        self.assertIn("\n  kept in: .claude/rules/never-say-it-twice/src-gen.md", first.text)
        again = self.remember(generated + "commands: make proto", "s2")
        self.assertIn("\n  applies to: src/gen/**; before `make proto`\n  kept in: CLAUDE.md", again.text)
        self.assertEqual(self.memory()["items"][0]["lives_in"], "CLAUDE.md")
        self.assertIn(" Applies to: src/gen/**; before `make proto`. ", read_text(self.root / "CLAUDE.md"))
        self.assertFalse(self.paths.rules_dir.exists())


class SameFieldTest(ServiceTestCase):
    def test_same_says_a_kept_rule_again_in_other_words(self):
        self.remember(PNPM)
        result = self.remember("rule: Only pnpm in this repo, never npm.\nwhy: npm messes up the lockfile.\nsame: [R1]", "s2")
        self.assertTrue(result.text.startswith("Updated R1 (said again, 2 times now): Use pnpm, not npm.\n"), result.text)
        items = self.memory()["items"]
        self.assertEqual([(item["id"], item["times_said"], item["rule"]) for item in items], [("R1", 2, "Use pnpm, not npm.")])
        self.assertEqual(items[0]["history"][-1]["source"], {"why": "npm messes up the lockfile."})
        self.assertEqual(read_text(self.root / "CLAUDE.md").count("\n- "), 1)

    def test_same_counts_as_said_again_whatever_the_session_but_once_per_session(self):
        self.remember(PNPM)
        for times, session in ((2, "s1"), (3, "s2")):
            result = self.remember(PNPM + "same: R1 (Use pnpm, not npm)", session)
            self.assertTrue(result.text.startswith("Updated R1 (said again, {} times now): ".format(times)), result.text)
        added = self.remember(PNPM + "same: R1\nforbid: run npm install", "s2")
        self.assertTrue(added.text.startswith("Updated R1: Use pnpm, not npm.\n"), added.text)
        self.assertTrue(added.text.endswith("\n  enforced: the plugin blocks `npm install`"), added.text)
        self.assertTrue(self.remember(PNPM + "same: R1", "s2").text.startswith("Already kept as R1: "))
        item = self.memory()["items"][0]
        self.assertEqual((item["times_said"], item["enforce"]["mode"]), (3, "block"))
        self.assertEqual([entry["event"] for entry in item["history"]], ["created", "said again", "said again", "updated"])

    def test_same_wins_over_replaces_and_over_another_matching_rule(self):
        in_ci = "rule: Use pnpm for installs in CI.\nwhy: The CI image has no npm.\n"
        self.remember(PNPM)
        self.remember(in_ci + "new: yes")
        result = self.remember(in_ci + "same: R1\nreplaces: R2", "s2")
        self.assertTrue(result.text.startswith("Updated R1 (said again, 2 times now): Use pnpm, not npm."))
        self.assertEqual([item["id"] for item in self.memory()["items"]], ["R1", "R2"])

    def test_an_unknown_id_is_refused(self):
        self.remember(PNPM)
        before = self.kept_files()
        for named in ("R9", "the pnpm rule"):
            result = self.remember(PNPM + "same: " + named, "s2")
            self.assertEqual(result, Result(1, "nsit: same: there is no active item {}; nsit list shows the ids".format(named)))
        self.assertEqual(self.kept_files(), before)

    def test_the_aliases_again_and_repeats(self):
        self.remember(PNPM)
        self.remember(PNPM + "again: R1", "s2")
        self.remember(PNPM + "repeats: R1", "s3")
        self.assertEqual(self.memory()["items"][0]["times_said"], 3)


class WhichRuleTest(ServiceTestCase):
    def test_the_same_rule_with_or_without_a_contraction_is_one_item(self):
        self.remember("rule: Don't push straight to main.\nwhy: Reviews catch bugs.")
        result = self.remember("rule: Do not push straight to main\nwhy: Reviews catch bugs.", "s2")
        self.assertTrue(result.text.startswith("Updated R1 (said again, 2 times now): Don't push straight to main."))
        self.assertEqual(len(self.memory()["items"]), 1)

    def test_a_changed_rule_replaces_the_old_one(self):
        pairs = (("Use tabs, not spaces.", "Use spaces, not tabs.", "R1", "R2"),
                 ("Don't deploy on Fridays.", "Deploy on Fridays.", "R3", "R4"))
        for first, second, old, new in pairs:
            self.remember("rule: {}\nwhy: the team agreed.".format(first))
            result = self.remember("rule: {}\nwhy: the team changed its mind.\nwho: Ana".format(second), "s2")
            self.assertTrue(result.text.startswith("Saved {}: {}\n".format(new, second)), result.text)
            self.assertTrue(result.text.endswith("\n  replaces: {} (moved to the archive)".format(old)), result.text)
        memory = self.memory()
        self.assertEqual([item["rule"] for item in memory["items"]], [pairs[0][1], pairs[1][1]])
        archived = memory["archive"][0]
        self.assertEqual((archived["id"], archived["status"]), ("R1", "replaced"))
        self.assertEqual(archived["ended"], {"when": STAMP, "why": "replaced by R2: Use spaces, not tabs.", "by": "Ana"})
        text = read_text(self.root / "CLAUDE.md")
        self.assertEqual([text.count("[R{}]".format(number)) for number in (1, 2, 3, 4)], [0, 1, 0, 1])

    def test_a_changed_rule_for_another_scope_is_a_new_item(self):
        self.remember("rule: Use tabs, not spaces.\nwhy: the team agreed.\npaths: src/")
        result = self.remember("rule: Use spaces, not tabs.\nwhy: YAML needs them.\npaths: config/\nnew: yes", "s2")
        self.assertNotIn("moved to the archive", result.text)
        self.assertEqual([item["id"] for item in self.memory()["items"]], ["R1", "R2"])

    def test_one_other_word_makes_a_new_rule_and_keeps_the_old(self):
        self.remember("rule: Run the unit test suite and the linter before pushing.\nwhy: CI is slow.\nwho: Mia")
        formatter = "rule: Run the unit test suite and the formatter before pushing.\nwhy: Diffs stay small.\nnew: yes"
        result = self.remember(formatter, "s2")
        self.assertTrue(result.text.startswith("Saved R2: "))
        self.assertEqual([(item["id"], item["times_said"]) for item in self.memory()["items"]], [("R1", 1), ("R2", 1)])
        self.assertEqual(self.memory()["archive"], [])

    def test_the_same_rule_for_another_folder_keeps_both_folders(self):
        self.remember(GENERATED.format("The codegen overwrites them.", "src/gen/"))
        self.remember(GENERATED.format("The protobuf build overwrites them.", "api/gen/"))
        item = self.memory()["items"][0]
        self.assertEqual(item["applies_to"]["paths"], ["src/gen/**", "api/gen/**"])
        rules_files = sorted(self.paths.rules_dir.glob("*.md"))
        self.assertEqual(len(rules_files), 1)
        self.assertIn('  - "src/gen/**"', rules_files[0].read_text(encoding="utf-8"))

    def test_enforce_is_merged_not_replaced(self):
        self.remember(FORCE_PUSH + "forbid: run git push --force\nenforce: block")
        self.remember(FORCE_PUSH + "forbid: run git push -f", "s2")
        forbid = [{"action": "run", "pattern": "git push --force"}, {"action": "run", "pattern": "git push -f"}]
        self.assertEqual(self.memory()["items"][0]["enforce"], {"mode": "block", "forbid": forbid})
        self.remember(FORCE_PUSH + "enforce: remind", "s3")
        self.assertEqual(self.memory()["items"][0]["enforce"], {"mode": "remind", "forbid": forbid})
        self.remember(FORCE_PUSH + "forbid: run git push --force-with-lease", "s1")
        self.assertEqual(self.memory()["items"][0]["enforce"]["mode"], "remind")

    def test_a_rule_that_had_to_be_said_again_is_blocked_and_no_longer_only_warned_about(self):
        body = GENERATED.format("Codegen overwrites them.", "src/gen/") + "forbid: edit src/gen/**\n"
        self.remember(body + "enforce: remind")
        self.remember(body)
        warned = {"mode": "remind", "forbid": [{"action": "edit", "pattern": "src/gen/**"}]}
        self.assertEqual(self.memory()["items"][0]["enforce"], warned)
        result = self.remember(body, "s2")
        self.assertIn("\n  enforced: the plugin blocks edits to src/gen/**\n", result.text)
        self.assertEqual(self.memory()["items"][0]["enforce"], dict(warned, mode="block"))
        self.remember(body + "enforce: remind", "s3")
        self.assertEqual(self.memory()["items"][0]["enforce"]["mode"], "remind")

    def test_a_ban_said_again_with_another_negation_word_keeps_its_forbid(self):
        self.remember("rule: Never force push.\nwhy: It rewrites shared history.\nwho: Ana\nforbid: run git push --force")
        result = self.remember("rule: Do not force push.\nwhy: History must stay.", "s2")
        self.assertTrue(result.text.startswith("Updated R1 (said again, 2 times now): Never force push.\n"), result.text)
        self.assertTrue(result.text.endswith("\n  enforced: the plugin blocks `git push --force`"), result.text)
        item, = self.memory()["items"]
        self.assertEqual((item["times_said"], item["source"]["who"], item["enforce"]["mode"]), (2, "Ana", "block"))
        self.assertEqual(self.memory()["archive"], [])

    def test_a_ban_said_again_in_another_word_order_keeps_its_forbid(self):
        pairs = (("Never push to main directly.", "Never push directly to main."),
                 ("Never push to main, open a PR.", "Open a PR, never push to main."))
        for number, (first, again) in enumerate(pairs, start=1):
            self.remember("rule: {}\nwhy: main is protected.\nwho: Ana\nforbid: run git push origin main\nnew: yes".format(first))
            result = self.remember("rule: {}\nwhy: Reviews come first.".format(again), "s2")
            self.assertTrue(result.text.startswith("Updated R{} (said again, 2 times now): {}\n".format(number, first)), result.text)
            self.assertTrue(result.text.endswith("\n  enforced: the plugin blocks `git push origin main`"), result.text)
        self.assertEqual([(item["times_said"], item["source"]["who"]) for item in self.memory()["items"]], [(2, "Ana")] * 2)
        self.assertEqual(self.memory()["archive"], [])

    def test_a_code_rule_said_again_does_not_block_edits_to_its_paths(self):
        body = "rule: Never delete a migration; add a new one that reverts it.\nwhy: Deploys replay them.\npaths: db/migrations/\n"
        self.assertNotIn("enforced", self.remember(body).text)
        result = self.remember(body, "s2")
        self.assertTrue(result.text.startswith("Updated R1 (said again, 2 times now): "), result.text)
        self.assertNotIn("enforced", result.text)
        self.assertIsNone(self.memory()["items"][0]["enforce"])

    def test_a_forbid_added_later_blocks_by_default(self):
        self.remember(FORCE_PUSH)
        result = self.remember(FORCE_PUSH + "forbid: run git push --force", "s2")
        self.assertTrue(result.text.endswith("\n  enforced: the plugin blocks `git push --force`"), result.text)
        forbid = [{"action": "run", "pattern": "git push --force"}]
        self.assertEqual(self.memory()["items"][0]["enforce"], {"mode": "block", "forbid": forbid})

    def test_a_blocked_call_does_not_count_as_the_session_that_said_it(self):
        self.remember(FORCE_PUSH + "forbid: run git push --force")
        self.service("s2").blocked("R1")
        item = self.memory()["items"][0]
        self.assertEqual(item["history"][-1], {"when": STAMP, "event": "blocked", "session": "s2"})
        self.assertEqual(item["times_said"], 1)
        result = self.remember(FORCE_PUSH, "s2")
        self.assertTrue(result.text.startswith("Updated R1 (said again, 2 times now): "), result.text)
        self.service("s2").blocked("R9")
        self.assertEqual(len(self.memory()["items"][0]["history"]), 3)


if __name__ == "__main__":
    unittest.main()
