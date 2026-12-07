from __future__ import annotations

import unittest

from nsit.similar import close, related

PNPM = "Use pnpm, not npm"


class CloseTest(unittest.TestCase):
    def test_texts_about_the_same_thing_are_close_either_way_round(self):
        for other in ("Use npm for installs", "Always use pnpm for installs in CI", "- Use npm for installs.", PNPM):
            self.assertTrue(close(PNPM, other), other)
            self.assertTrue(close(other, PNPM), other)

    def test_a_shared_frame_or_one_shared_word_is_not_enough(self):
        pairs = (
            ("Commit messages in English", "Code comments in English"),
            ("Never force-push", "Never push to main without a review"),
            ("Use pnpm, not npm", "Write commit messages in English"),
        )
        for first, second in pairs:
            self.assertFalse(close(first, second), first)
            self.assertFalse(close(second, first), first)

    def test_empty_and_one_word_texts_are_never_close(self):
        for first, second in (("", ""), ("", PNPM), ("pnpm", "pnpm"), ("pnpm", PNPM), ("Do not", "Please do not.")):
            self.assertFalse(close(first, second), (first, second))
            self.assertFalse(close(second, first), (first, second))

    def test_a_word_said_twice_counts_once(self):
        self.assertFalse(close("npm npm npm", "npm is slow"))


class RelatedTest(unittest.TestCase):
    def test_the_same_a_changed_and_a_close_rule_are_related(self):
        for other in ("use pnpm not npm", "Use npm, not pnpm", "Use npm for installs", "Use bun, not pnpm"):
            self.assertTrue(related(PNPM, other), other)
            self.assertTrue(related(other, PNPM), other)

    def test_one_telling_word_in_common_is_enough(self):
        pairs = (
            ("Leave src/pages/checkout/ alone", "Only Dana edits the checkout"),
            ("Write commit messages in English", "Keep every commit small"),
        )
        for first, second in pairs:
            self.assertTrue(related(first, second), first)
            self.assertTrue(related(second, first), first)

    def test_a_tool_name_in_common_is_enough(self):
        pairs = (
            ("We switched to bun, not pnpm", PNPM),
            ("Run tsc before every push", "Never skip tsc"),
            ("Pin the npm version", "Use pnpm, not npm"),
        )
        for first, second in pairs:
            self.assertTrue(related(first, second), first)
            self.assertTrue(related(second, first), first)

    def test_a_common_short_word_in_common_is_not(self):
        pairs = (
            ("Use the new API", "Use tabs"), ("Add one test for each fix", "Add the team to every review"),
            ("Keep replies short", "Show prices with two decimals and the euro sign"),
            ("Run it from the repo root", "Run all the code with make"), ("Only use the old code", "Make it work, then keep it"),
        )
        for first, second in pairs:
            self.assertFalse(related(first, second), first)
            self.assertFalse(related(second, first), first)

    def test_a_short_or_a_generic_word_in_common_is_not(self):
        pairs = (
            ("Leave src/pages/checkout/ alone", "Show prices with two decimals and the euro sign"),
            ("Keep replies short", "Run the linter before every push"),
            ("Use pnpm, not npm", "Use bun"),
            ("Check every file before a release", "Rename every file after the project rules"),
            ("Never touch those files", "Never deploy on Fridays"),
            ("", "Use pnpm"),
        )
        for first, second in pairs:
            self.assertFalse(related(first, second), first)
            self.assertFalse(related(second, first), first)


if __name__ == "__main__":
    unittest.main()
