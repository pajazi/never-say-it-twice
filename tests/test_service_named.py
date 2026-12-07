from __future__ import annotations

import unittest

from nsit.service import Result
from tests.support import PNPM, ServiceTestCase
from tests.test_service import COMMITS
from tests.test_service_close import LOOKS_LIKE, NPM

FOLDER = "rule: Leave src/pages/checkout/ alone.\nwhy: The redesign rewrites the page.\n"
PRICES = "rule: Show prices with two decimals and the euro sign.\nwhy: The shop sells in the EU.\n"
LINTER = "rule: Run the linter before every push.\nwhy: CI is slow.\n"
NOT_REPLACED = (
    "note: replaces: {0} was left out; {0} is about something else ({1}) and is still kept. If this rule does change"
    " it, run: nsit end {0} replaced by {2}"
)
NOT_SAME = "note: same: {0} was left out; {0} is about something else ({1})"
COMMITS_KEPT = NOT_REPLACED.format("R2", "Write commit messages in English.", "{}")


class WrongIdTest(ServiceTestCase):
    """A small model takes the ids for something else; a wrong one in same or replaces never costs a rule."""

    def ids(self) -> tuple:
        memory = self.memory()
        return [item["id"] for item in memory["items"]], [item["id"] for item in memory["archive"]]

    def test_replaces_naming_a_rule_about_something_else_archives_nothing(self):
        self.remember(FOLDER)
        result = self.remember(PRICES + "replaces: R1", "s2")
        self.assertEqual(result, Result(0, "\n".join([
            "Saved R2: Show prices with two decimals and the euro sign.", "  why: The shop sells in the EU.",
            "  applies to: whole project", "  kept in: CLAUDE.md",
            NOT_REPLACED.format("R1", "Leave src/pages/checkout/ alone.", "R2"),
        ])))
        self.assertEqual(self.ids(), (["R1", "R2"], []))

    def test_replaces_naming_a_rule_about_the_same_tool_replaces_it(self):
        self.remember(PNPM)
        result = self.remember("rule: We switched to bun, not pnpm.\nwhy: Installs are faster.\nreplaces: R1", "s2")
        self.assertTrue(result.text.endswith("\n  replaces: R1 (moved to the archive)"), result.text)
        self.assertEqual(self.ids(), (["R2"], ["R1"]))

    def test_an_id_with_a_made_up_description_archives_nothing_either(self):
        self.remember(PNPM)
        self.remember(COMMITS)
        result = self.remember(LINTER + 'replaces: R2 (the "Keep replies short" guidance from CLAUDE.md)', "s2")
        lines = result.text.split("\n")
        self.assertEqual((result.code, lines[0]), (0, "Saved R3: Run the linter before every push."))
        self.assertEqual(lines[4:], [COMMITS_KEPT.format("R3")])
        self.assertEqual(self.ids(), (["R1", "R2", "R3"], []))

    def test_replaces_naming_a_related_rule_still_archives_it(self):
        self.remember(FOLDER)
        result = self.remember("rule: Only Dana edits the checkout.\nwhy: She owns the redesign.\nreplaces: R1", "s2")
        self.assertTrue(result.text.endswith("\n  replaces: R1 (moved to the archive)"), result.text)
        self.assertEqual(self.ids(), (["R2"], ["R1"]))

    def test_of_two_ids_only_the_related_one_is_archived(self):
        self.remember(PNPM)
        self.remember(COMMITS)
        result = self.remember("rule: Use bun, not pnpm.\nwhy: bun is faster.\nreplaces: R2, R1", "s2")
        self.assertEqual(result.text.split("\n")[4:], [
            "  replaces: R1 (moved to the archive)", COMMITS_KEPT.format("R3"),
        ])
        self.assertEqual(self.ids(), (["R2", "R3"], ["R1"]))

    def test_without_a_related_id_it_goes_on_as_if_no_replaces_was_given(self):
        self.remember(PNPM)
        self.remember(COMMITS)
        before = self.kept_files()
        self.assertEqual(self.remember(NPM + "replaces: R2", "s2"), Result(1, LOOKS_LIKE))
        self.assertEqual(self.kept_files(), before)
        again = self.remember(PNPM + "replaces: R2", "s2")
        self.assertEqual(again.text.split("\n")[0], "Updated R1 (said again, 2 times now): Use pnpm, not npm.")
        self.assertEqual(again.text.split("\n")[4:], [COMMITS_KEPT.format("R1")])
        turned = self.remember("rule: Use npm, not pnpm.\nwhy: The CI image only has npm.\nreplaces: R2", "s2")
        self.assertEqual(turned.text.split("\n")[4:], [
            "  replaces: R1 (moved to the archive)", COMMITS_KEPT.format("R3"),
        ])
        self.assertEqual(self.ids(), (["R2", "R3"], ["R1"]))

    def test_an_id_that_names_no_active_item_is_still_an_error(self):
        self.remember(PNPM)
        before = self.kept_files()
        result = self.remember(LINTER + "replaces: R1, R9", "s2")
        self.assertEqual(result, Result(1, "nsit: there is no active item R9; nsit list shows the ids"))
        self.assertEqual(self.kept_files(), before)

    def test_same_naming_a_rule_about_something_else_is_left_out(self):
        self.remember(PNPM)
        result = self.remember(LINTER + "same: R1", "s2")
        lines = result.text.split("\n")
        self.assertEqual((result.code, lines[0]), (0, "Saved R2: Run the linter before every push."))
        self.assertEqual(lines[4:], [NOT_SAME.format("R1", "Use pnpm, not npm.")])
        self.assertEqual([(item["id"], item["times_said"]) for item in self.memory()["items"]], [("R1", 1), ("R2", 1)])

    def test_after_a_wrong_same_the_rule_it_really_repeats_is_found(self):
        self.remember(PNPM)
        self.remember(LINTER)
        result = self.remember(LINTER + "same: R1", "s2")
        lines = result.text.split("\n")
        self.assertEqual(lines[0], "Updated R2 (said again, 2 times now): Run the linter before every push.")
        self.assertEqual(lines[4:], [NOT_SAME.format("R1", "Use pnpm, not npm.")])
        refused = self.remember(NPM + "same: R2", "s3")
        note = NOT_SAME.format("R2", "Run the linter before every push.")
        self.assertEqual(refused, Result(1, LOOKS_LIKE + "\n" + note))

    def test_same_naming_a_related_rule_still_counts_as_said_again(self):
        self.remember(PNPM)
        result = self.remember(NPM + "same: R1", "s2")
        self.assertEqual(result.text.split("\n")[0], "Updated R1 (said again, 2 times now): Use pnpm, not npm.")
        self.assertNotIn("note:", result.text)


if __name__ == "__main__":
    unittest.main()
