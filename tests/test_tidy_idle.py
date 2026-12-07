from __future__ import annotations

import json
import re
import unittest

from nsit.fsio import read_text
from nsit.paths import Paths
from nsit.tidy import IDLE, findings
from nsit.usage import Used
from tests.support import HookFlowTestCase, make_context, make_item, temp_root

LONG_AGO = "2026-11-01T09:00:00Z"
LATELY = "2026-11-10T09:00:00Z"
VALIDATE = (
    "rule: Validate input with the shared validator in every handler\n"
    "why: Unvalidated input reached the database twice\npaths: src/api/"
)


def aged(recorded: str = LONG_AGO, **fields: str) -> dict:
    item = make_item("R1", **fields)
    item["source"]["recorded"] = recorded
    item["history"][0]["when"] = recorded
    return item


class IdleRuleTest(unittest.TestCase):
    """The test clock stands at 5 December 2026; a rule is raised after 30 days in which it did not come up."""

    def setUp(self):
        self.root = temp_root(self)
        self.paths = Paths(self.root)

    def raised(self, item: dict) -> list:
        found = findings(make_context(self.root), self.paths, [item], str)
        return [text for _, text in found if "has not come up" in text]

    def test_a_rule_nobody_said_changed_or_ran_into_for_a_month_is_raised(self):
        self.assertEqual(self.raised(aged()), [IDLE.format("R1", "2026-11-01")])
        self.assertEqual(IDLE.format("R1", "2026-11-01"), (
            "[R1] has not come up since 2026-11-01: ask the user whether it still applies, and run nsit end R1 <their"
            " reason> if it does not."
        ))

    def test_a_younger_rule_and_a_rule_that_ends_by_itself_are_not(self):
        self.assertEqual(self.raised(aged(LATELY)), [])
        self.assertEqual(self.raised(aged(until="2027-03-01")), [])
        self.assertEqual(self.raised(aged(until="the audit is over")), [])

    def test_said_again_or_blocked_lately_counts_as_coming_up(self):
        for event in ("said again", "updated", "blocked"):
            item = aged()
            item["history"].append({"when": "2026-12-01T08:00:00Z", "event": event, "session": "s9"})
            self.assertEqual(self.raised(item), [], event)

    def test_shown_before_an_edit_or_a_command_lately_counts_as_coming_up(self):
        Used(self.paths).mark(["R1"], "2026-11-03")
        self.assertEqual(self.raised(aged()), [IDLE.format("R1", "2026-11-03")])
        Used(self.paths).mark(["R1"], "2026-12-02")
        self.assertEqual(self.raised(aged()), [])

    def test_a_record_without_readable_days_is_left_alone(self):
        item = aged()
        item["source"]["recorded"] = "soon"
        item["history"] = [{"when": None}, "odd"]
        self.assertEqual(self.raised(item), [])


class UsedTest(HookFlowTestCase):
    def used(self) -> dict:
        return json.loads(read_text(self.paths.state_dir / "used.json"))

    def test_a_rule_handed_over_with_an_edit_is_noted_by_id_and_day_only(self):
        (self.root / "src" / "api").mkdir(parents=True)
        self.remember(VALIDATE)
        payload = {"session_id": "s2", "tool_name": "Write", "tool_input": {"file_path": "src/api/refunds.js"}}
        self.assertIn("applies to this file", self.hook("PreToolUse", payload))
        self.assertEqual(list(self.used()), ["R1"])
        self.assertTrue(re.fullmatch(r"\d{4}-\d{2}-\d{2}", self.used()["R1"]))
        self.assertNotIn("refunds", read_text(self.paths.state_dir / "used.json"))

    def test_a_lesson_shown_before_its_command_is_noted(self):
        self.remember("kind: lesson\nrule: Run make gen before the tests\nwhy: they read gen/\ncommands: npm test")
        self.assertIn("before this, check [L1]", self.pre_tool_use("npm test", "s2"))
        self.assertEqual(list(self.used()), ["L1"])

    def test_an_unreadable_file_counts_as_nothing_noted(self):
        self.paths.state_dir.mkdir(parents=True)
        (self.paths.state_dir / "used.json").write_text("[1, 2")
        self.assertEqual(Used(self.paths).days(), {})
        Used(self.paths).mark(["R1", ""], "2026-12-05")
        self.assertEqual(self.used(), {"R1": "2026-12-05"})


if __name__ == "__main__":
    unittest.main()
