from __future__ import annotations

import unittest

from nsit.cues import broken_again, rule_sentences, stated_rules, states_a_rule

CUES = (
    "from now on", "going forward", "from here on", "in future", "in the future", "next time", "every time",
    "always", "never",
    "we use", "we agreed", "we decided", "we prefer", "we only", "we do not", "we don't", "we no longer", "we switched",
    "we stopped", "let's use", "let's stop", "let's not", "let's always", "let's never",
    "nobody", "no one", "not allowed", "forbidden", "off limits", "off-limits", "hands off", "must",
    "convention", "rule", "policy", "remember that", "remember to", "keep in mind", "note that", "heads-up", "heads up",
    "no longer", "is frozen", "are frozen", "freeze",
    "until", "for now", "for this session", "this session", "for today", "temporarily",
    "i told you", "told you", "as i said", "how many times", "not again", "did it again", "once again", "stop doing",
    "stop using", "you forgot", "you keep",
    "till", "today only", "avoid", "stick to", "prefer", "we dropped", "we write", "in this project", "in this repo",
    "in this codebase", "on this repo", "already said", "leave", "stay out of", "stay away", "hold off", "ask before",
    "ask first", "no more",
)
BROKEN_AGAIN = (
    "i told you", "told you", "as i said", "already said", "how many times", "not again", "did it again", "once again",
    "you keep",
)
VERBS = (
    "touch", "use", "run", "edit", "change", "modify", "commit", "push", "start", "add", "remove", "delete", "merge",
    "deploy", "install", "write", "call", "import", "rename", "move", "skip",
)
FIRM = (
    "from now on", "going forward", "from here on", "in future", "in the future", "next time", "never", "we use",
    "we agreed", "we decided", "we prefer", "we only", "we do not", "we don't", "we no longer", "we switched",
    "we stopped", "we dropped", "we write", "let's use", "let's stop", "let's not", "let's always", "let's never",
    "nobody", "no one", "not allowed", "forbidden", "off limits", "off-limits", "hands off", "stay out of", "stay away",
    "hold off", "ask before", "ask first", "is frozen", "are frozen", "remember that", "remember to", "keep in mind",
    "note that", "heads-up", "heads up", "for this session", "this session", "for today", "today only", "temporarily",
)
WEAK = tuple(cue for cue in CUES if cue not in FIRM + BROKEN_AGAIN) + (", not", "only Ana may", "do not mock")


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

    def test_plain_bans_and_preferences_count(self):
        for prompt in (
            "Use pnpm, not npm.", "Please use pnpm in this repo, npm breaks the lockfile.", "Avoid default exports.",
            "Don't log user emails, it's a GDPR problem.", "Do not mock the database in tests.", "Prefer named exports here.",
            "No force pushes on this repo.", "Tests go next to the source file, not in a tests folder.",
            "Only Ana may change the migrations.", "I'd rather you ask before deleting anything.",
            "Stick to Vitest, we dropped Jest.", "Leave the vendor folder alone.", "Stay out of src/billing till Friday.",
            "Today only: no deploys.", "I already said no semicolons!", "Again: it's pnpm, not npm.",
            "In this project we write SQL by hand, no ORM.", "Hold off on refactoring auth for now.",
            "only Mia is allowed to merge", "Never commit .env files.",
        ):
            self.assertTrue(states_a_rule(prompt), prompt)

    def test_prompts_about_the_task_at_hand(self):
        for prompt in (
            "Fix the failing test in src/lib/money.js", "What does this function do?", "The tests don't pass on CI",
            "I can't log in locally", "do not worry about the warnings", "don't ever think that works",
            "Why do notes fail to save?", "I don't useless-ly retry", "Never mind, revert that",
            "Make sure the tests pass", "Use a map instead of nested loops in parseRows", "I don't see the error",
            "What does this do whenever the cache is empty?", "Run the test suite", "they don't work on Safari",
        ):
            self.assertFalse(states_a_rule(prompt), prompt)

    def test_a_cue_inside_another_word_does_not_count(self):
        for prompt in (
            "The ruler widget overflows", "Add mustard yellow to the palette", "Nevertheless the build passes",
            "we used to cache this", "the hallways page is slow", "rename the policyholder table", "it freezes on load",
            "the rules engine times out", "don't used anywhere", "the tiller is stuck", "the preferences page is slow",
            "the avoidance logic", "cleave the list in two",
        ):
            self.assertFalse(states_a_rule(prompt), prompt)

    def test_empty_prompts_and_slash_commands_never_count(self):
        for prompt in ("", "   \n", "/compact always keep the rules", "/never-say-it-twice:list"):
            self.assertFalse(states_a_rule(prompt), prompt)

    def test_only_the_first_4000_characters_are_read(self):
        self.assertTrue(states_a_rule("always " + "x " * 5000))
        self.assertTrue(states_a_rule("x" * 3993 + " always"))
        self.assertFalse(states_a_rule("x " * 2000 + "always"))


class StatedRulesTest(unittest.TestCase):
    """What the Stop hook waits for: a firm cue, or two different weak ones in a sentence that is no question."""

    def test_a_firm_cue_counts_also_in_a_question(self):
        for cue in FIRM:
            for prompt in ("ok, {} the lockfile".format(cue), cue.upper(), "Is it true that {} the lockfile?".format(cue)):
                self.assertEqual(stated_rules(prompt), 1, prompt)
        for verb in VERBS:
            for start in ("do not", "Don't ever", "don’t"):
                self.assertEqual(stated_rules("please {} {} the legacy folder".format(start, verb)), 1, (start, verb))

    def test_one_weak_cue_brings_the_reminder_but_is_not_waited_for(self):
        self.assertEqual(len(WEAK), 26)
        for cue in WEAK:
            prompt = "ok{} the lockfile".format(cue if cue.startswith(",") else " " + cue)
            self.assertEqual((states_a_rule(prompt), stated_rules(prompt)), (True, 0), prompt)
            self.assertEqual(stated_rules(prompt + " and" + prompt[2:].upper()), 0, prompt)

    def test_two_different_weak_cues_count_unless_the_sentence_is_a_question(self):
        counted = (
            "leave src/checkout/ alone until the redesign branch is merged: Mia is rewriting it.",
            "Avoid default exports, always.", "The rule: components must be pure.", "For now stick to Vitest.",
            "Don't mock the database, not even in tests.", "Only Ana may change the migrations until the audit is over.",
        )
        for prompt in counted:
            self.assertEqual(stated_rules(prompt), 1, prompt)
            self.assertEqual(stated_rules(prompt.rstrip(".") + "?"), 0, prompt)
            self.assertEqual(stated_rules(prompt.rstrip(".") + '?"'), 0, prompt)

    def test_task_prompts_with_a_cue_word_are_not_waited_for(self):
        prompts = (
            "Loop until the queue is empty, then return.", "Make the button blue, not red.",
            "The page must load in under two seconds, profile it.", "Refactor parseRows so it always returns a list.",
            "Add a validation rule for the email field.", "Can you check why the cron job no longer runs?",
            "The retry policy in http.py is wrong, fix the backoff.", "What is the convention for naming migrations here?",
            "Is the freeze flag read anywhere?", "How do I tell you a rule so that you always remember it?",
            "Is the checkout freeze still on? We always forget to lift those.", "Don't worry about the warnings for now.",
            "How does nsit work? Show me what recording a rule would look like, as an example only.",
        )
        for prompt in prompts:
            self.assertEqual((states_a_rule(prompt), stated_rules(prompt)), (True, 0), prompt)

    def test_a_complaint_phrase_alone_states_no_rule(self):
        self.assertEqual(stated_rules("You did it again! I told you never to force push."), 1)
        self.assertEqual(len(rule_sentences("You did it again! I told you never to force push.")), 2)
        for cue in BROKEN_AGAIN:
            prompt = "ok, {} the lockfile".format(cue)
            self.assertEqual((states_a_rule(prompt), stated_rules(prompt)), (True, 0), prompt)
        self.assertEqual(stated_rules("As I said, always use tabs."), 0)
        self.assertEqual(stated_rules("As I said, always use tabs, not spaces."), 1)

    def test_each_sentence_is_counted_once_and_never_more_than_are_quoted(self):
        said = "Just for this session please do not run the tests, they hit the live API."
        self.assertEqual(stated_rules(said + " What is in package.json? From now on we use pnpm, never npm."), 2)
        self.assertEqual(stated_rules("Never do it. " * 8), 5)
        for prompt in ("", "Fix the failing test", "/compact from now on keep the rules", "Never mind, revert that"):
            self.assertEqual(stated_rules(prompt), 0, prompt)


class BrokenAgainTest(unittest.TestCase):
    def test_a_complaint_that_it_was_done_again(self):
        pushed = "You pushed straight to main again. I told you: never push to main directly, main is protected."
        for prompt in (pushed, "you did it AGAIN", "How many times do I have to say it", "not again!", "As I said: tabs.",
                       "You keep adding semicolons", "I already said no semicolons!", "Once again, tabs.",
                       "How many times do I have to tell you?"):
            self.assertTrue(broken_again(prompt), prompt)
        for cue in BROKEN_AGAIN:
            self.assertTrue(broken_again("ok, {} the lockfile".format(cue.upper())), cue)

    def test_you_with_a_verb_in_the_past_and_a_later_again_is_a_complaint(self):
        verbs = ("ran", "pushed", "did", "broke", "forgot", "used", "touched", "edited", "deleted", "committed", "removed",
                 "changed", "started", "skipped", "overwrote the file and reformatted")
        for verb in verbs[:-1]:
            for prompt in ("You {} it again!", "Look, YOU {} the thing AGAIN.", "you've {} it again", "You just {} it again."):
                self.assertTrue(broken_again(prompt.format(verb)), prompt.format(verb))
        self.assertTrue(broken_again("Ugh. You have still edited src/gen by hand again, after all that."))
        self.assertFalse(broken_again("You {} it again.".format(verbs[-1])))

    def test_a_request_to_do_something_again_is_not_a_complaint(self):
        for prompt in (
            "Can you run it again?", "Can you try again?", "Could you run the migration again once you are done?",
            "Please check again if you can reproduce it", "Thank you, run the tests again please.",
            "Can you explain that again? I did not get what you meant.", "Try again and tell me what you see.",
            "Run it again.", "You need to run the tests again.", "Thank you, the build failed again.",
            "Have you pushed it again?", "You pushed it again, right?", "If you are done, deploy again.",
            "You can run it again now that I fixed the config.", "you changed it", "Again, you pushed it.",
        ):
            self.assertFalse(broken_again(prompt), prompt)

    def test_again_alone_or_inside_a_word_is_no_complaint(self):
        for prompt in ("Run the tests again", "Again: it's pnpm, not npm.", "Use pnpm, not npm.", "", "/retry you again",
                       "your build is against main", "Fix the failing test", "/review you pushed it again"):
            self.assertFalse(broken_again(prompt), prompt)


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


if __name__ == "__main__":
    unittest.main()
