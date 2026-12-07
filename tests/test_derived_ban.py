from __future__ import annotations

import json
import unittest

from nsit.conditions import ENFORCE_ALONE
from tests.support import HookFlowTestCase, ServiceTestCase
from tests.test_conditions import CODE_RULES
from tests.test_hook_broken_again import UNENFORCED
from tests.test_hook_reminder import block

GENERATED = "rule: Do not edit generated files by hand.\nwhy: Codegen overwrites them.\npaths: src/gen/\n"
CHECKOUT = "rule: Leave src/checkout/ alone.\nwhy: Mia is rewriting it.\npaths: src/checkout/\n"
FORBID = [{"action": "edit", "pattern": "src/gen/**"}]
DERIVED = {"mode": "remind", "forbid": FORBID, "derived": True}
WARNS = "\n  enforced: the plugin warns once per session before edits to src/gen/**"
BLOCKS = "\n  enforced: the plugin blocks edits to src/gen/**"
FOLDERS = ("db/migrations/", "src/", "src/db/", "src/billing/", "src/store/", "config/")
COMPLAINT = "You did it again! I told you never to edit src/gen by hand."


class DerivedBanTest(ServiceTestCase):
    """The edit ban taken from the wording of a path rule is a guess: it warns, and only a forbid line makes it block."""

    def setUp(self):
        super().setUp()
        (self.root / "src" / "gen").mkdir(parents=True)

    def enforce(self):
        return self.memory()["items"][0]["enforce"]

    def test_it_only_warns_however_often_the_rule_is_said(self):
        for session, same in (("s1", ""), ("s2", ""), ("s3", "same: R1\n"), ("s3", "same: R1\n")):
            self.assertTrue(self.remember(GENERATED + same, session).text.endswith(WARNS), session)
            self.assertEqual(self.enforce(), DERIVED)
        self.assertEqual(self.memory()["items"][0]["times_said"], 3)

    def test_an_enforce_line_alone_does_not_make_it_a_block(self):
        for session, same in (("s1", ""), ("s1", ""), ("s2", "same: R1\n")):
            result = self.remember(GENERATED + same + "enforce: block\n", session)
            self.assertEqual(result.text.split("\n")[-2:], [WARNS[1:], ENFORCE_ALONE], session)
            self.assertEqual(self.enforce(), DERIVED)

    def test_a_forbid_line_in_an_identical_repeat_replaces_it_and_blocks_in_the_recording_session(self):
        self.remember(GENERATED)
        result = self.remember(GENERATED + "forbid: edit src/gen/**\n")
        self.assertTrue(result.text.startswith("Updated R1: Do not edit generated files by hand.\n"), result.text)
        self.assertTrue(result.text.endswith(BLOCKS), result.text)
        self.assertEqual(self.enforce(), {"mode": "block", "forbid": FORBID})

    def test_a_forbid_line_with_same_replaces_it_with_what_the_line_names(self):
        self.remember(GENERATED)
        result = self.remember(GENERATED + "same: R1\nforbid: edit src/gen/*.ts, run make clean-gen\n", "s2")
        self.assertTrue(result.text.startswith("Updated R1 (said again, 2 times now): "), result.text)
        named = [{"action": "edit", "pattern": "src/gen/*.ts"}, {"action": "run", "pattern": "make clean-gen"}]
        self.assertEqual(self.enforce(), {"mode": "block", "forbid": named})

    def test_a_forbid_line_with_enforce_remind_makes_it_a_given_warning_that_blocks_when_said_again(self):
        self.remember(GENERATED)
        self.remember(GENERATED + "forbid: edit src/gen/**\nenforce: remind\n")
        self.assertEqual(self.enforce(), {"mode": "remind", "forbid": FORBID})
        self.assertTrue(self.remember(GENERATED, "s2").text.endswith(BLOCKS))
        self.assertEqual(self.enforce(), {"mode": "block", "forbid": FORBID})


class DerivedBanFlowTest(HookFlowTestCase):
    def setUp(self):
        super().setUp()
        for folder in FOLDERS + ("src/gen/", "src/checkout/"):
            (self.root / folder).mkdir(parents=True, exist_ok=True)

    def write(self, path: str, session: str) -> str:
        """What the hook decides for a Write; an answer that only adds context lets the edit through."""
        tool_input = {"file_path": str(self.root / path), "content": "x"}
        answer = self.hook("PreToolUse", {"session_id": session, "tool_name": "Write", "tool_input": tool_input})
        return json.loads(answer)["hookSpecificOutput"].get("permissionDecision", "allow") if answer else "allow"

    def test_a_code_rule_that_names_its_folder_stays_editable_after_it_is_said_twice(self):
        for number, (rule, folder) in enumerate(zip(CODE_RULES, FOLDERS), start=1):
            body = "rule: {}\nwhy: the user said so\npaths: {}\nnew: yes".format(rule, folder)
            self.assertNotIn("enforced", self.remember(body, "s1")[1], rule)
            again = self.remember(body, "s2")[1]
            self.assertTrue(again.startswith("Updated R{} (said again, 2 times now): ".format(number)), again)
            self.assertNotIn("enforced", again, rule)
            self.assertEqual([self.write(folder + "new_file.ts", "s3") for _ in range(2)], ["allow", "allow"], rule)
        self.assertEqual([item["enforce"] for item in self.memory()["items"]], [None] * len(CODE_RULES))

    def test_leave_alone_said_twice_still_only_warns_and_a_forbid_line_with_same_blocks_at_once(self):
        self.remember(CHECKOUT, "s1")
        again = self.remember(CHECKOUT, "s2")[1]
        self.assertTrue(again.startswith("Updated R1 (said again, 2 times now): "), again)
        self.assertTrue(again.endswith("\n  enforced: the plugin warns once per session before edits to src/checkout/**\n"), again)
        self.assertEqual([self.write("src/checkout/cart.ts", "s3") for _ in range(3)], ["deny", "allow", "allow"])
        blocked = self.remember(CHECKOUT + "same: R1\nforbid: edit src/checkout/**", "s3")[1]
        self.assertTrue(blocked.endswith("\n  enforced: the plugin blocks edits to src/checkout/**\n"), blocked)
        self.assertEqual([self.write("src/checkout/cart.ts", "s3") for _ in range(2)], ["deny", "deny"])
        self.assertEqual(self.write("src/app.ts", "s3"), "allow")

    def test_a_complaint_in_the_recording_session_ends_in_a_block(self):
        body = "rule: Never edit src/gen by hand\nwhy: it is generated\npaths: src/gen/"
        self.assertTrue(self.remember(body)[1].endswith(WARNS + "\n"))
        self.assertEqual([self.write("src/gen/x.ts", "s1") for _ in range(2)], ["deny", "allow"])
        self.hook("UserPromptSubmit", {"session_id": "s1", "prompt": COMPLAINT})
        self.assertTrue(self.remember(body)[1].startswith("Already kept as R1: "))
        self.assertEqual(self.hook("Stop", {"session_id": "s1", "stop_hook_active": False}), block(UNENFORCED))
        added = self.remember(body + "\nsame: R1\nforbid: edit src/gen/**")[1]
        self.assertTrue(added.endswith(BLOCKS + "\n"), added)
        self.assertEqual(self.memory()["items"][0]["enforce"], {"mode": "block", "forbid": FORBID})
        self.assertEqual([self.write("src/gen/x.ts", session) for session in ("s1", "s1", "s2")], ["deny"] * 3)
        self.assertEqual(self.hook("Stop", {"session_id": "s1", "stop_hook_active": True}), "")
        self.assertFalse(self.paths.pending_file.exists())


if __name__ == "__main__":
    unittest.main()
