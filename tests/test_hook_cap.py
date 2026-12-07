from __future__ import annotations

import json
import unittest

from nsit.handlers.session_start import MANUAL, PROTOCOL_START
from nsit.handlers.user_prompt import RECORD
from nsit.service import MemoryService
from tests.support import HookFlowTestCase, make_context
from tests.test_hook_reminder import STATED

CAP = 10000
MORE = "and 90 more (nsit list shows them)."
AUDITED = (
    "rule: Keep module{0} as it is.\nwhy: Audit number {0} is still running.\nquote: until audit {0} is over\n"
    "until: the long and careful audit number {0} of every part of module{0} is finally over\nnew: yes"
)
SESSION = "rule: Skip suite{0} for now.\nwhy: Suite{0} is slow.\nquote: only for this session\nuntil: session\nnew: yes"


class OutputCapTest(HookFlowTestCase):
    """Claude Code cuts a hook text off at 10,000 characters, so no list in it grows with the number of rules."""

    def keep(self, body: str, count: int = 100) -> None:
        service = MemoryService.for_context(make_context(self.root, "s1"))
        for number in range(1, count + 1):
            self.assertEqual(service.remember(body.format(number)).code, 0)

    def test_a_hundred_rules_to_end_by_hand_stay_under_the_output_cap(self):
        self.keep(AUDITED)
        context = self.context("s2")
        self.assertLess(len(context), CAP)
        self.assertIn(PROTOCOL_START, context)
        manual = next(line for line in context.split("\n") if line.startswith(MANUAL))
        self.assertTrue(manual.endswith(" R10 (the long and careful audit number 10 of every part of module10 is finally over). " + MORE))
        self.assertEqual(manual.count("("), 11)

    def test_a_hundred_rules_ending_at_once_stay_under_the_cap_at_session_start(self):
        self.keep(SESSION)
        context = self.context("s2")
        self.assertLess(len(context), CAP)
        self.assertIn(" R10 (Skip suite10 for now): the session it was for is over. " + MORE + "\n" + PROTOCOL_START, context)
        self.assertEqual(self.memory()["items"], [])

    def test_a_hundred_rules_ending_at_once_leave_the_reminder(self):
        self.keep(SESSION)
        output = json.loads(self.hook("UserPromptSubmit", {"session_id": "s2", "prompt": STATED}))
        context = output["hookSpecificOutput"]["additionalContext"]
        self.assertLess(len(context), CAP)
        self.assertIn(MORE + "\n", context)
        self.assertTrue(context.endswith(RECORD))

    def test_ten_are_all_named(self):
        self.keep(SESSION, 10)
        context = self.context("s2")
        self.assertIn(" R10 (Skip suite10 for now): the session it was for is over.\n", context)
        self.assertNotIn("more (nsit list", context)


if __name__ == "__main__":
    unittest.main()
