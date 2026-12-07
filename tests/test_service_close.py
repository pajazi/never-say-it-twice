from __future__ import annotations

import unittest

from nsit.memory import Memory
from nsit.service import Result
from tests.support import PNPM, ServiceTestCase, make_item

NPM = "rule: Use npm for installs.\nwhy: The CI image only has npm.\n"
LOOKS_LIKE = (
    "nsit: this looks like R1: Use pnpm, not npm. Nothing was saved. If it says that rule again, run this again with"
    " the line same: R1; if it changes that rule, with replaces: R1; if it is another rule, with new: yes"
)


class FindCloseTest(unittest.TestCase):
    def test_the_first_active_item_of_any_scope_and_kind(self):
        lesson = make_item("L1", rule="Run the linter on the docs folder.", paths="docs/", kind="lesson")
        memory = Memory({"items": [make_item("R1", rule="Write commit messages in English."), lesson, make_item("R2")]})
        self.assertIs(memory.find_close(make_item("", rule="Run the linter on docs.")), lesson)
        self.assertIs(memory.find_close(make_item("", rule="Use pnpm.")), memory.get("R2"))
        self.assertIsNone(memory.find_close(make_item("", rule="Tag every release.")))

    def test_never_the_item_itself_or_an_archived_one(self):
        kept = make_item("R1")
        memory = Memory({"items": [kept], "archive": [make_item("R2", rule="Use npm for installs.")]})
        self.assertIsNone(memory.find_close(kept))
        memory.archive_item("R1", "ended", "we moved to bun", "2026-12-05T10:15:00Z", "Mia")
        self.assertIsNone(memory.find_close(make_item("", rule="Use npm for installs.")))


class CloseRuleTest(ServiceTestCase):
    def setUp(self):
        super().setUp()
        self.remember(PNPM)

    def test_a_rule_close_to_a_kept_one_is_refused_and_nothing_changes(self):
        before = self.kept_files()
        self.assertEqual(self.remember(NPM, "s2"), Result(1, LOOKS_LIKE))
        self.assertEqual(self.remember(NPM + "paths: docs/\nkind: lesson\nnew:\n", "s2"), Result(1, LOOKS_LIKE))
        self.assertEqual(self.kept_files(), before)

    def test_same_counts_it_as_said_again(self):
        result = self.remember(NPM + "same: R1", "s2")
        self.assertTrue(result.text.startswith("Updated R1 (said again, 2 times now): Use pnpm, not npm."), result.text)
        self.assertEqual([(item["id"], item["times_said"]) for item in self.memory()["items"]], [("R1", 2)])

    def test_replaces_archives_the_kept_one(self):
        result = self.remember(NPM + "replaces: R1", "s2")
        self.assertTrue(result.text.startswith("Saved R2: Use npm for installs."), result.text)
        self.assertTrue(result.text.endswith("\n  replaces: R1 (moved to the archive)"), result.text)
        memory = self.memory()
        self.assertEqual([item["id"] for item in memory["items"]], ["R2"])
        self.assertEqual([(item["id"], item["status"]) for item in memory["archive"]], [("R1", "replaced")])

    def test_new_keeps_both(self):
        result = self.remember(NPM + "new: yes", "s2")
        self.assertTrue(result.text.startswith("Saved R2: Use npm for installs."), result.text)
        memory = self.memory()
        self.assertEqual([item["id"] for item in memory["items"]], ["R1", "R2"])
        self.assertEqual(memory["archive"], [])
        self.assertNotIn("new", memory["items"][1])

    def test_an_exact_repeat_is_still_said_again(self):
        result = self.remember("rule: use pnpm not npm\nwhy: npm rewrites the lockfile", "s2")
        self.assertTrue(result.text.startswith("Updated R1 (said again, 2 times now): Use pnpm, not npm."), result.text)

    def test_the_same_words_turned_round_still_replace(self):
        result = self.remember("rule: Use npm, not pnpm.\nwhy: The CI image only has npm.", "s2")
        self.assertTrue(result.text.startswith("Saved R2: Use npm, not pnpm."), result.text)
        self.assertTrue(result.text.endswith("\n  replaces: R1 (moved to the archive)"), result.text)

    def test_an_ended_rule_never_triggers_it(self):
        self.service().end("R1", "we moved to npm")
        result = self.remember(NPM, "s2")
        self.assertTrue(result.text.startswith("Saved R2: Use npm for installs."), result.text)

    def test_another_rule_is_saved_as_before(self):
        result = self.remember("rule: Write commit messages in English.\nwhy: The team is international.", "s2")
        self.assertTrue(result.text.startswith("Saved R2: "), result.text)


if __name__ == "__main__":
    unittest.main()
