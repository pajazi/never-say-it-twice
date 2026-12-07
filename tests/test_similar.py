from __future__ import annotations

import unittest

from nsit.similar import close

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


if __name__ == "__main__":
    unittest.main()
