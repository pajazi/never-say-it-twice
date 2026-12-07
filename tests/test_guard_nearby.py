from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from nsit import handlers, targets
from tests.support import HookFlowTestCase

VALIDATE = (
    "rule: Validate input with the shared validator in every handler\n"
    "why: Unvalidated input reached the database twice\npaths: src/api/"
)
HANDED = (
    "never-say-it-twice: [R1] applies to this file: Validate input with the shared validator in every handler."
    " Why: Unvalidated input reached the database twice."
)


class RulesForAnEditTest(HookFlowTestCase):
    def setUp(self):
        super().setUp()
        (self.root / "src" / "api").mkdir(parents=True)
        (self.root / "src" / "cart").mkdir()

    def edit(self, path: str, session: str, tool: str = "Write") -> str:
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        return self.hook("PreToolUse", {"session_id": session, "tool_name": tool, "tool_input": {key: path}})

    def test_the_rule_of_a_folder_goes_along_with_the_first_edit_there_in_a_session(self):
        self.assertEqual(self.remember(VALIDATE)[0], 0)
        handed = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": HANDED}}
        self.assertEqual(json.loads(self.edit("src/api/refunds.js", "s2")), handed)
        self.assertEqual(self.edit("src/api/refunds.js", "s2"), "")
        self.assertEqual(self.edit(str(self.root / "src/api/orders.js"), "s2", "Edit"), "")
        self.assertEqual(json.loads(self.edit(str(self.root / "src/api/orders.js"), "s3", "Edit")), handed)

    def test_an_edit_elsewhere_and_a_command_get_nothing(self):
        self.remember(VALIDATE)
        self.assertEqual(self.edit("src/cart/page.js", "s2"), "")
        self.assertEqual(self.edit("src/apiary.js", "s2"), "")
        self.assertEqual(self.pre_tool_use("ls src/api", "s2"), "")
        self.assertEqual(self.pre_tool_use("rm src/api/old.js", "s2"), "")

    def test_a_rule_that_stops_edits_itself_is_not_handed_over_as_well(self):
        self.remember("rule: Do not edit generated files in src/api/\nwhy: Codegen overwrites them\npaths: src/api/")
        self.remember("rule: Never touch the cart\nwhy: Frozen\npaths: src/cart/\nforbid: edit src/cart/**")
        warned = json.loads(self.edit("src/api/client.js", "s2"))["hookSpecificOutput"]
        blocked = json.loads(self.edit("src/cart/page.js", "s2"))["hookSpecificOutput"]
        self.assertEqual((warned["permissionDecision"], blocked["permissionDecision"]), ("deny", "deny"))
        self.assertNotIn("additionalContext", warned)
        self.assertEqual(self.edit("src/api/client.js", "s2"), "")

    def test_an_ended_rule_is_not_handed_over(self):
        self.remember(VALIDATE)
        self.assertEqual(self.bash("nsit end R1 the validator is gone")[0], 0)
        self.assertEqual(self.edit("src/api/refunds.js", "s2"), "")

    def test_the_cheap_check_lets_only_an_edit_through_for_a_rule_about_paths(self):
        self.remember(VALIDATE)
        self.assertEqual(set(handlers.EDIT_TOOLS), set(targets.EDIT_TOOLS))
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.root)}):
            for tool, expected in (("Write", True), ("Edit", True), ("Bash", False), ("Read", False)):
                payload = {"tool_name": tool, "tool_input": {"command": "ls", "file_path": "a"}}
                self.assertEqual(handlers._has_something_to_guard(payload), expected, tool)


if __name__ == "__main__":
    unittest.main()
