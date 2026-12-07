from __future__ import annotations

import unittest

from nsit.cues import rule_sentences, states_a_rule

CUES = (
    "from now on", "going forward", "from here on", "in future", "in the future", "next time", "every time", "whenever",
    "always", "never",
    "we use", "we agreed", "we decided", "we prefer", "we only", "we do not", "we don't", "we no longer", "we switched",
    "we stopped", "let's use", "let's stop", "let's not", "let's always", "let's never",
    "nobody", "no one", "not allowed", "forbidden", "off limits", "off-limits", "hands off", "must", "make sure",
    "convention", "rule", "policy", "remember that", "remember to", "keep in mind", "note that", "heads-up", "heads up",
    "instead of", "no longer", "is frozen", "are frozen", "freeze",
    "until", "for now", "for this session", "this session", "for today", "temporarily",
    "i told you", "told you", "as i said", "how many times", "not again", "did it again", "once again", "stop doing",
    "stop using", "you forgot", "you keep",
)
VERBS = (
    "touch", "use", "run", "edit", "change", "modify", "commit", "push", "start", "add", "remove", "delete", "merge",
    "deploy", "install", "write", "call", "import", "rename", "move", "skip", "forget",
)


class StatesARuleTest(unittest.TestCase):
    def test_every_cue_counts_in_any_letter_case(self):
        for cue in CUES:
            self.assertTrue(states_a_rule("ok, {} the lockfile".format(cue)), cue)
            self.assertTrue(states_a_rule(cue.upper()), cue)

    def test_do_not_counts_before_a_verb_that_changes_something(self):
        for verb in VERBS:
            for start in ("do not", "don't", "Do not ever", "DON'T EVER", "don’t", "do\nnot"):
                self.assertTrue(states_a_rule("please {} {} the legacy folder".format(start, verb)), (start, verb))

    def test_real_prompts(self):
        for prompt in (
            "from now on we use pnpm, not npm, in this repo",
            "Commit messages are always written in English here, because the auditors read the history",
            "just for this session, do not start the dev server",
            "From now\n  on: tabs.",
        ):
            self.assertTrue(states_a_rule(prompt), prompt)

    def test_prompts_about_the_task_at_hand(self):
        for prompt in (
            "Fix the failing test in src/lib/money.js", "What does this function do?", "The tests don't pass on CI",
            "I can't log in locally", "do not worry about the warnings", "don't ever think that works",
            "Why do notes fail to save?", "I don't useless-ly retry",
        ):
            self.assertFalse(states_a_rule(prompt), prompt)

    def test_a_cue_inside_another_word_does_not_count(self):
        for prompt in (
            "The ruler widget overflows", "Add mustard yellow to the palette", "Nevertheless the build passes",
            "we used to cache this", "the hallways page is slow", "rename the policyholder table", "it freezes on load",
            "the rules engine times out", "don't used anywhere",
        ):
            self.assertFalse(states_a_rule(prompt), prompt)

    def test_empty_prompts_and_slash_commands_never_count(self):
        for prompt in ("", "   \n", "/compact always keep the rules", "/never-say-it-twice:list"):
            self.assertFalse(states_a_rule(prompt), prompt)

    def test_only_the_first_4000_characters_are_read(self):
        self.assertTrue(states_a_rule("always " + "x " * 5000))
        self.assertTrue(states_a_rule("x" * 3993 + " always"))
        self.assertFalse(states_a_rule("x " * 2000 + "always"))


if __name__ == "__main__":
    unittest.main()


class RuleSentencesTest(unittest.TestCase):
    def test_only_the_sentences_with_a_cue_are_quoted(self):
        prompt = (
            "Commit messages are always written in English here, because the auditors read the history. And just for"
            " this session, do not start the dev server.\nWhat is in package.json?"
        )
        self.assertEqual(rule_sentences(prompt), [
            "Commit messages are always written in English here, because the auditors read the history.",
            "And just for this session, do not start the dev server.",
        ])

    def test_a_path_or_a_file_name_does_not_end_a_sentence(self):
        prompt = "Nobody touches src/pages/checkout/ or src/lib/money.js until the redesign branch is merged."
        self.assertEqual(rule_sentences(prompt), [prompt])

    def test_long_sentences_are_cut_and_only_the_first_five_are_quoted(self):
        self.assertEqual(len(rule_sentences("always " + "x" * 400)[0]), 300)
        self.assertEqual(len(rule_sentences("Never do it. " * 8)), 5)

    def test_a_slash_command_has_none(self):
        self.assertEqual(rule_sentences("/review never merge on Friday"), [])
