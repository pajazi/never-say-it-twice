from __future__ import annotations

import unittest

from nsit.conditions import (
    FORBID_ERROR, edit_ban, parse_forbid, parse_until, says_it_bans, says_when_it_ends,
)
from nsit.errors import InputError

CODE_RULES = (
    "Never edit an existing migration; always add a new one.", "Don't write tests in src/; put them under tests/.",
    "Never write SQL in src/db; use the query builder.", "Do not change code in src/billing without adding a test.",
    "Never modify state in src/store reducers; return a new object.", "Never write secrets into config/.",
)


class ParseUntilTest(unittest.TestCase):
    def check(self, text, kind, value, phrase):
        self.assertEqual(parse_until(text), {"type": kind, "value": value, "text": phrase}, text)

    def test_empty(self):
        self.assertIsNone(parse_until(""))
        self.assertIsNone(parse_until("   "))
        self.assertIsNone(parse_until("until"))

    def test_words_for_no_end_mean_no_condition(self):
        for text in ("never", "None", "n/a", "-", "forever", "permanent", "indefinitely", "no end", "until: never",
                     "(none)", "[n/a]", "no end date", "Indefinite.", "until (never)"):
            self.assertIsNone(parse_until(text), text)

    def test_session(self):
        for text in ("session", "this session", "today", "end of session", "End of this session.", "until today",
                     "(session)"):
            self.check(text, "session", "session", "until the end of this session")

    def test_date(self):
        for text in ("2026-12-31", "date 2026-12-31", "date: 2026-12-31", "until 2026-12-31"):
            self.check(text, "date", "2026-12-31", "until 2026-12-31")

    def test_impossible_date(self):
        with self.assertRaises(InputError) as caught:
            parse_until("2026-02-30")
        self.assertIn("not a real date", caught.exception.messages[0])

    def test_merged(self):
        for text in ("merged redesign", "merged:redesign", "Merged: redesign", "until merged redesign"):
            self.check(text, "merged", "redesign", "until branch redesign is merged")
        self.check("merged feature/new-cart", "merged", "feature/new-cart", "until branch feature/new-cart is merged")

    def test_session_in_the_words_people_use(self):
        for text in ("for this session", "just this session", "today only", "for today", "until the end of the day",
                     "end of the current session", "this conversation", "for the rest of this session", "this chat",
                     "the current session", "end of today", "This session only."):
            self.check(text, "session", "session", "until the end of this session")

    def test_merged_into_a_trunk(self):
        for text in ("merged feature/x into main", "we merge feature/x into main", "we merged feature/x to master",
                     "merge branch feature/x into main"):
            self.check(text, "merged", "feature/x", "until branch feature/x is merged")

    def test_merged_in_the_words_people_use(self):
        for text in ("the redesign branch is merged", "until the redesign branch is merged", "redesign branch is merged",
                     "redesign merged", "redesign is merged into main", "branch redesign is merged",
                     "redesign has been merged to main", "redesign gets merged"):
            self.check(text, "merged", "redesign", "until branch redesign is merged")

    def test_a_merge_without_a_branch_name_stays_manual(self):
        for text in ("the branch is merged", "it is merged", "the redesign PR is merged", "merged into main",
                     "we merge it into main", "for now", "the session store is gone"):
            self.check(text, "manual", text, "until " + text)

    def test_tag(self):
        self.check("tag v2.0", "tag", "v2.0", "until tag v2.0 exists")

    def test_version(self):
        self.check("release 2.0", "version", "2.0", "until version 2.0")
        self.check("version 3.1.4", "version", "3.1.4", "until version 3.1.4")

    def test_exists_and_gone(self):
        self.check("exists src/new-api.ts", "exists", "src/new-api.ts", "until src/new-api.ts exists")
        self.check("gone src/legacy/", "gone", "src/legacy/", "until src/legacy/ is gone")
        self.check("deleted old.js", "gone", "old.js", "until old.js is gone")
        self.check("Makefile exists", "exists", "Makefile", "until Makefile exists")
        self.check("LICENSE is gone", "gone", "LICENSE", "until LICENSE is gone")

    def test_manual(self):
        self.check("the API is stable", "manual", "the API is stable", "until the API is stable")
        self.check("(the API is stable)", "manual", "(the API is stable)", "until (the API is stable)")

    def test_until_is_not_doubled(self):
        self.check("until the API is stable.", "manual", "the API is stable", "until the API is stable")
        self.check("Until: Q3 ends", "manual", "Q3 ends", "until Q3 ends")

    def test_every_text_reads_back_as_the_same_condition(self):
        for text in ("today", "2026-12-31", "merged feature/x", "tag v2.0", "release 2.0", "exists src/a.ts",
                     "gone lib/old/", "the API is stable", "exists Makefile", "gone LICENSE", "deleted legacy",
                     "the redesign branch is merged", "redesign is merged into main", "exists src/[id]/page.tsx"):
            parsed = parse_until(text)
            self.assertEqual(parse_until(parsed["text"]), parsed, text)


class SaysItBansTest(unittest.TestCase):
    def test_a_ban_word_in_any_text_counts(self):
        for text in (
            "Never force-push to main", "Do not edit generated files", "Don't touch the checkout", "don’t run npm",
            "No direct pushes", "Nobody edits src/gen", "no one pushes on Friday", "Avoid npm install", "Deploy without --force",
            "Stop using npm", "Force-pushing is forbidden", "npm is banned here", "Edits are prohibited", "The API is frozen",
            "Freeze the schema", "src/gen is off limits", "the folder is off-limits", "Hands off the checkout",
            "You must not deploy", "We cannot push there", "we cant push", "dont push", "NEVER push",
        ):
            self.assertTrue(says_it_bans(["Use pnpm", text]), text)

    def test_a_rule_that_only_says_what_to_do_bans_nothing(self):
        for text in (
            "Use pnpm", "Always run the tests before pushing", "Write commit messages in English", "Note the client's want",
            "Nothing else matters", "Notify the team", "Use the knot component", "", "The stopwatch is important",
        ):
            self.assertFalse(says_it_bans([text]), text)
        self.assertFalse(says_it_bans([]))


class EditBanTest(unittest.TestCase):
    PATHS = ["src/a/**", "docs/**"]
    WARNED = {"mode": "remind", "forbid": [{"action": "edit", "pattern": path} for path in PATHS], "derived": True}

    def test_a_rule_against_changing_files_warns_before_edits_to_its_paths(self):
        rules = (
            "Do not edit anything under src/gen/ by hand", "Nobody touches src/pages/checkout/",
            "Don't let anyone change these files", "Never modify the generated client", "src/legacy is frozen",
            "Hands off the vendored code", "Stop overwriting the fixtures",
        )
        for rule in rules:
            self.assertEqual(edit_ban(rule, self.PATHS), self.WARNED, rule)

    def test_other_words_that_close_a_folder_warn_too(self):
        rules = (
            "Leave src/checkout/ alone", "Leave the checkout folder alone until the redesign branch is merged",
            "Stay out of src/legacy/", "Keep out of the vendored code", "src/gen is read-only",
            "The migrations folder is locked", "Do not hand-edit the generated files", "Never change it by hand",
        )
        for rule in rules:
            self.assertEqual(edit_ban(rule, self.PATHS), self.WARNED, rule)

    def test_a_rule_about_what_the_code_does_gets_no_edit_ban(self):
        rules = (
            "Never write raw SQL in the data layer; use the query builder.", "Never modify props inside a component.",
            "Do not remove the license header from source files.", "Tests must not write to the real database.",
            "Never delete a migration; add a new one that reverts it.", "Do not write console.log in committed code.",
            "Don't touch the DOM directly in components; use refs.", "Avoid changing state directly",
            "Do not change the public API without a changelog entry.", "Stop writing inline styles",
            "API handlers must not alter the request object",
        )
        for rule in rules + CODE_RULES:
            self.assertIsNone(edit_ban(rule, self.PATHS), rule)

    def test_a_path_counts_as_the_files_only_right_after_the_verb(self):
        for rule in ("Never change src/gen/ by hand", "Do not touch anything in src/gen", "Never write to dist/",
                     "Do not modify the vendor/ folder", "Nobody deletes any src/legacy/*.js", "Don't remove files under src/a"):
            self.assertEqual(edit_ban(rule, self.PATHS), self.WARNED, rule)

    def test_a_rule_about_existing_files_or_one_that_asks_for_a_new_one_gets_no_edit_ban(self):
        for rule in ("Never edit an existing migration", "Do not edit migrations; add a new one", "Never overwrite a fixture, create a new file",
                     "Hands off existing snapshots", "Do not edit these files, adding a new one is fine"):
            self.assertIsNone(edit_ban(rule, self.PATHS), rule)

    def test_any_other_rule_and_a_rule_without_paths_get_none(self):
        rules = (
            "Use the legacy money helper", "Never use default exports", "Do not start the dev server",
            "Use pnpm, not npm", "Edit the changelog with every release",
        )
        for rule in rules:
            self.assertIsNone(edit_ban(rule, self.PATHS), rule)
        self.assertIsNone(edit_ban("Do not edit anything under src/gen/ by hand", []))


class ParseForbidTest(unittest.TestCase):
    def test_run_and_edit(self):
        self.assertEqual(parse_forbid(["run git push --force", "Edit: ./src/pages/checkout/"]), [
            {"action": "run", "pattern": "git push --force"},
            {"action": "edit", "pattern": "src/pages/checkout/**"},
        ])

    def test_entries_are_split_unwrapped_and_deduplicated(self):
        self.assertEqual(parse_forbid(["run `npm   install`; run npm install, edit src/*.{ts,tsx}"]), [
            {"action": "run", "pattern": "npm install"},
            {"action": "edit", "pattern": "src/*.{ts,tsx}"},
        ])

    def test_invalid_entries(self):
        for value in ("git push", "running tests", "run", "delete src/"):
            with self.assertRaises(InputError) as caught:
                parse_forbid([value])
            self.assertEqual(caught.exception.messages, [FORBID_ERROR], value)

    def test_empty(self):
        self.assertEqual(parse_forbid([]), [])
        self.assertEqual(parse_forbid([""]), [])


class EndCueTest(unittest.TestCase):
    CUES = (
        "until", "till", "unless", "for now", "for the moment", "today", "tonight", "tomorrow", "this session",
        "this chat", "this week", "this sprint", "this month", "this quarter", "this release", "temporary",
        "temporarily", "meanwhile", "while", "as long as", "before", "after", "once", "during", "freeze", "frozen",
        "merge", "merged", "merges", "release", "released", "releases", "ship", "ships", "shipped", "launch",
        "launches", "launched", "deadline", "expire", "expires", "expired", "ends", "2026-12-31", "january",
        "february", "march", "april", "june", "july", "august", "september", "october", "november", "december",
        "jan", "feb", "apr", "jun", "jul", "aug", "sep", "oct", "nov", "dec", "monday", "tuesday", "wednesday",
        "thursday", "friday", "saturday", "sunday",
    )

    def test_every_end_cue_counts_in_any_letter_case(self):
        for cue in self.CUES:
            self.assertTrue(says_when_it_ends(["Use pnpm.", "it holds {} the audit".format(cue)]), cue)
            self.assertTrue(says_when_it_ends([cue.upper()]), cue)

    def test_a_session_or_date_end_needs_a_time_word(self):
        rules = ("Run the tests before every commit", "Update the changelog after each merge", "Ask once before deleting",
                 "Never commit while the build is red", "Freeze the schema unless Ana agrees", "Ship it during the release")
        for rule in rules:
            for kind in ("session", "date"):
                self.assertFalse(says_when_it_ends([rule], kind), rule)
            for kind in ("merged", "tag", "version", "exists", "gone", "manual"):
                self.assertTrue(says_when_it_ends([rule], kind), rule)

    def test_time_limits_people_say(self):
        texts = ("use npm for the rest of the day", "use staging for the time being", "skip e2e in the meantime",
                 "skip the e2e tests for the next two weeks", "just this once use npm", "only in this conversation use npm",
                 "no deploys next sprint", "rest of the week", "not this afternoon", "until Friday",
                 "skip it to the end of the current session", "not before the end of the day")
        for text in texts:
            for kind in ("session", "date", "manual"):
                self.assertTrue(says_when_it_ends([text], kind), text)

    def test_text_that_names_no_end(self):
        texts = (
            "Use pnpm, not npm.", "npm rewrites the lockfile", "You may not edit it", "do not mar the output",
            "the merger of both teams", "an endless loop", "the frontends share it", "membership rules", "v2026-12-311",
            "a shipment of fixes", "the session store", "octal modes only", "it is always on", "",
        )
        for text in texts:
            self.assertFalse(says_when_it_ends([text]), text)
        self.assertFalse(says_when_it_ends([]))


if __name__ == "__main__":
    unittest.main()
