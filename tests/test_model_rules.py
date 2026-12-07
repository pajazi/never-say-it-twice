from __future__ import annotations

import unittest

from nsit.model import changed_rule, content, first_id, normalize_rule, same_rule, tokens


class SameRuleTest(unittest.TestCase):
    def test_normalize_rule(self):
        self.assertEqual(normalize_rule("  Use PNPM,  not npm! "), "use pnpm not npm")
        self.assertEqual(normalize_rule("Don't touch src/pages."), "do not touch src pages")

    def test_negative_contractions_are_expanded(self):
        pairs = {
            "Don\u2019t push": "do not push", "dont push": "do not push", "can't push": "can not push",
            "cannot push": "can not push", "won't work": "will not work", "It doesn't run": "it does not run",
            "You shouldn't and mustn't": "you should not and must not", "the user's front end": "the users front end",
        }
        for text, normalized in pairs.items():
            self.assertEqual(normalize_rule(text), normalized)

    def test_tokens_and_content(self):
        self.assertEqual(tokens("Don't deploy on Fridays!"), ["do", "not", "deploy", "on", "fridays"])
        self.assertEqual(content("Please don't deploy to the cluster on Fridays."), ["deploy", "cluster", "on", "fridays"])
        self.assertEqual(content("Do not do it."), [])

    def test_the_same_rule_in_other_filler_words(self):
        pairs = (
            ("Use pnpm, not npm.", "use PNPM not npm"),
            ("Don't push straight to main", "Do not push straight to main"),
            ("Always use pnpm", "You must use pnpm."),
            ("We never deploy on Fridays", "Never deploy on Fridays"),
        )
        for first, second in pairs:
            self.assertTrue(same_rule(first, second), first)
            self.assertFalse(changed_rule(first, second), first)

    def test_another_negation_word_is_the_same_rule(self):
        pairs = (
            ("Never force push", "Do not force push."),
            ("Never force push", "Don't force push"),
            ("Avoid default exports", "No default exports"),
            ("Never edit src/gen", "Do not edit src/gen"),
        )
        for first, second in pairs:
            self.assertTrue(same_rule(first, second), first)
            self.assertFalse(changed_rule(first, second), first)

    def test_a_ban_in_another_word_order_is_the_same_rule(self):
        pairs = (
            ("Never push to main directly", "Never push directly to main"),
            ("Never push to main, open a PR", "Open a PR, never push to main"),
            ("Use the logger, not console.log", "No console.log, use the logger"),
            ("Never edit src/gen by hand, run the generator", "Run the generator, never edit src/gen by hand"),
            ("Never commit directly to main", "Don't commit to main directly"),
            ("Use the logger; never call console.log", "Never call console.log (use the logger)."),
        )
        for first, second in pairs:
            self.assertTrue(same_rule(first, second) and same_rule(second, first), first)
            self.assertFalse(changed_rule(first, second) or changed_rule(second, first), first)

    def test_a_changed_rule_has_the_same_words_in_another_order_or_negation(self):
        pairs = (
            ("Use tabs, not spaces", "Use spaces, not tabs"),
            ("Use npm, not pnpm", "Use pnpm, not npm"),
            ("use tabs not spaces", "use spaces not tabs"),
            ("Never use npm, use pnpm", "Never use pnpm, use npm"),
            ("Don't use npm but pnpm", "Don't use pnpm but npm"),
            ("Never push to main and always open a PR", "Never open a PR and always push to main"),
            ("Never merge without review, rebase", "Never rebase without review, merge"),
            ("Deploy on Fridays, never on Mondays", "Deploy on Mondays, never on Fridays"),
            ("Open a PR to main, push directly", "Push directly to main, open a PR"),
            ("Don't deploy on Fridays", "Deploy on Fridays"),
            ("Run the database migrations before deploying code", "Never run the database migrations before deploying code"),
        )
        for first, second in pairs:
            self.assertFalse(same_rule(first, second), first)
            self.assertTrue(changed_rule(first, second), first)
            self.assertTrue(changed_rule(second, first), first)

    def test_other_words_make_another_rule(self):
        pairs = (
            ("Run the unit test suite and the linter before pushing", "Run the unit test suite and the formatter before pushing"),
            ("Always run the unit tests before pushing", "Always run the unit tests before pushing code"),
            ("Do not do it.", "Do it."),
            ("Use pnpm", "Run tests"),
        )
        for first, second in pairs:
            self.assertFalse(same_rule(first, second), first)
            self.assertFalse(changed_rule(first, second), first)


class IdTest(unittest.TestCase):
    def test_first_id_reads_an_id_however_it_is_written(self):
        for text in ("R1", " r1 ", "[R1]", "R1.", "R1 (Use pnpm, not npm)", "rule R1, then R2", "the [R1] line"):
            self.assertEqual(first_id(text), "R1", text)
        self.assertEqual(first_id("l12:"), "L12")

    def test_first_id_needs_a_whole_id(self):
        for text in ("", None, "PR12", "R", "12", "R1a", "L10n", "x1", "none"):
            self.assertEqual(first_id(text), "", text)


if __name__ == "__main__":
    unittest.main()
