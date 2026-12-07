from __future__ import annotations

import unittest

from datetime import date, timedelta

from nsit.conditions import NO_END_CUE
from nsit.fsio import read_text
from nsit.service import Result
from tests.support import PNPM, ServiceTestCase, commit, git, git_repo, make_context, needs_git

MANUAL_END = (
    "note: the plugin cannot check this end by itself; run nsit end R1 <reason> when it has happened. It can check: a"
    " date, session, merged <branch>, tag <name>, exists <path>, gone <path>"
)
OUTSIDE = "nsit: until: give a path inside the project, such as gone legacy/"
NO_BRANCH = "note: git knows no branch {} here yet; the rule ends once a branch of that name has been merged"
PAST = "nsit: until: {} is already past; leave the until line out or give a later date"
E2E = "rule: Skip the e2e tests number {}\nwhy: They are slow.\nquote: {}\nuntil: {}\nnew: yes"


class EndWordingTest(ServiceTestCase):
    def test_an_end_the_plugin_cannot_check_gets_a_note_that_says_what_it_can(self):
        result = self.remember(PNPM + "quote: until the audit is over\nuntil: the audit is over")
        self.assertEqual(result.text.split("\n")[-2:], ["  until: the audit is over", MANUAL_END])
        self.assertEqual(self.memory()["items"][0]["until"]["type"], "manual")
        again = self.remember(PNPM + "quote: until the audit is over\nuntil: the audit is over", "s2")
        self.assertEqual(again.text.split("\n")[-1], MANUAL_END)

    def test_an_end_the_plugin_checks_gets_no_note(self):
        for number, until in enumerate(("for this session", "today only", "2026-12-31", "tag v2.0")):
            result = self.remember(E2E.format(number, "skip them until then, for today", until))
            self.assertEqual((result.code, "note:" in result.text), (0, False), until)
        kinds = [item["until"]["type"] for item in self.memory()["items"]]
        self.assertEqual(kinds, ["session", "session", "date", "tag"])

    def test_a_merged_end_on_a_branch_git_does_not_know_gets_a_note(self):
        for session, until in (("s1", "merged redesign into main"), ("s2", "the redesign branch is merged")):
            result = self.remember(E2E.format(1, "skip them until the redesign is merged", until), session)
            self.assertEqual(result.text.split("\n")[-2:], ["  until: branch redesign is merged", NO_BRANCH.format("redesign")])
        self.assertEqual(self.memory()["items"][0]["until"]["type"], "merged")

    def test_the_pr_is_merged_names_no_branch_and_is_an_end_to_make_by_hand(self):
        for number, until in enumerate(("the PR is merged", "the MR is merged", "merged the pull request", "it is merged")):
            result = self.remember(E2E.format(number, "skip them until the PR is merged", until))
            self.assertEqual(result.text.split("\n")[-2:], ["  until: " + until, MANUAL_END.replace("R1", "R{}".format(number + 1))])
        self.assertEqual({item["until"]["type"] for item in self.memory()["items"]}, {"manual"})

    def test_an_end_date_that_is_already_past_is_refused(self):
        today = date.fromisoformat(make_context(self.root).today)
        yesterday = (today - timedelta(days=1)).isoformat()
        result = self.remember(E2E.format(1, "skip e2e until Friday", yesterday))
        self.assertEqual(result, Result(1, PAST.format(yesterday)))
        self.assertEqual(self.kept_files(), {})
        self.assertEqual(self.remember(E2E.format(1, "skip e2e until Friday", today.isoformat())).code, 0)
        self.assertEqual(self.service().expire(), [])
        again = self.remember(E2E.format(1, "skip e2e until Friday", "2020-01-31"), "s2")
        self.assertEqual(again, Result(1, PAST.format("2020-01-31")))
        self.assertEqual(self.memory()["items"][0]["until"]["value"], today.isoformat())

    def test_a_made_up_session_or_date_end_on_a_before_rule_is_refused(self):
        rules = ("Run the tests before every commit", "Update the changelog after each merge",
                 "Never commit while the build is red", "Ask once before deleting files")
        for rule in rules:
            for until in ("session", "2027-01-01"):
                result = self.remember("rule: {}\nwhy: The user said so.\nuntil: {}".format(rule, until))
                self.assertEqual(result, Result(1, "nsit: " + NO_END_CUE), rule)
        self.assertEqual(self.kept_files(), {})
        waits = self.remember("rule: Run the tests before every commit\nwhy: The user said so.\nuntil: tag v2.0")
        self.assertEqual(waits.code, 0)

    def test_time_limits_in_the_users_words_are_accepted(self):
        said = (
            ("use npm for the rest of the day", "session"), ("use staging for the time being", "session"),
            ("skip e2e in the meantime", "session"), ("skip the e2e tests for the next two weeks", "2026-12-21"),
            ("only in this conversation use npm", "this conversation"), ("just this once", "session"),
        )
        for number, (quote, until) in enumerate(said):
            self.assertEqual(self.remember(E2E.format(number, quote, until)).code, 0, quote)
        self.assertEqual(len(self.memory()["items"]), len(said))


@needs_git
class KnownBranchTest(ServiceTestCase):
    def test_a_merged_end_on_a_branch_git_knows_gets_no_note(self):
        git_repo(self.root)
        git(self.root, "checkout", "-q", "-b", "redesign")
        commit(self.root, "redesign the checkout")
        git(self.root, "checkout", "-q", "main")
        for number, branch in enumerate(("redesign", "main")):
            result = self.remember(E2E.format(number, "skip them until the merge", "merged " + branch))
            self.assertEqual((result.code, "note:" in result.text), (0, False), result.text)
        missing = self.remember(E2E.format(2, "skip them until the merge", "merged checkout-v2"))
        self.assertEqual(missing.text.split("\n")[-1], NO_BRANCH.format("checkout-v2"))


class UntilPathTest(ServiceTestCase):
    LEGACY = "rule: Add no features to legacy.\nwhy: It is being removed.\nquote: until the folder is gone\nuntil: "

    def test_an_absolute_until_path_inside_the_project_is_kept_relative_and_checked(self):
        (self.root / "legacy").mkdir()
        result = self.remember(self.LEGACY + "gone {}/legacy/".format(self.root))
        self.assertEqual(result.text.split("\n")[-1], "  until: legacy/ is gone")
        until = self.memory()["items"][0]["until"]
        self.assertEqual(until, {"type": "gone", "value": "legacy/", "text": "until legacy/ is gone"})
        self.assertNotIn(str(self.root), read_text(self.root / "CLAUDE.md") + read_text(self.paths.memory_file))
        self.assertEqual(self.service().expire(), [])
        (self.root / "legacy").rmdir()
        self.assertEqual([item["ended"]["why"] for item in self.service().expire()], ["legacy/ is gone"])

    def test_a_path_written_from_here_loses_its_dot(self):
        self.remember(self.LEGACY + "{}/docs/MIGRATION.md exists".format(self.root))
        self.remember(self.LEGACY.replace("legacy.", "v1.") + "gone ./v1/\nnew: yes")
        self.assertEqual([item["until"]["value"] for item in self.memory()["items"]], ["docs/MIGRATION.md", "v1/"])

    def test_an_until_path_outside_the_project_is_refused(self):
        for until in ("gone /elsewhere/legacy/", "exists ../outside.txt", "exists ~/notes.md", "gone ./", "gone a/../../b"):
            self.assertEqual(self.remember(self.LEGACY + until), Result(1, OUTSIDE), until)
        self.assertEqual(self.kept_files(), {})


if __name__ == "__main__":
    unittest.main()
