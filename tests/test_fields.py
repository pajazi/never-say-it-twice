from __future__ import annotations

import unittest

from nsit.fields import ALIASES, KNOWN_KEYS, field_key, normalize_glob, parse_fields, split_all, split_list, unwrap

NOT_A_FIELD = (
    "line {}: '{}' is not a field; the fields are rule, why, who, when, how, quote, paths, commands, tasks, until, "
    "forbid, enforce, topic, replaces, same, kind, new"
)


class ParseFieldsTest(unittest.TestCase):
    def test_known_keys(self):
        values, errors = parse_fields("rule: Use pnpm\nwhy: npm rewrites the lockfile\n")
        self.assertEqual(errors, [])
        self.assertEqual(values, {"rule": ["Use pnpm"], "why": ["npm rewrites the lockfile"]})

    def test_every_known_key_starts_a_field(self):
        text = "\n".join("{}: value {}".format(key, index) for index, key in enumerate(KNOWN_KEYS))
        values, errors = parse_fields(text)
        self.assertEqual(errors, [])
        self.assertEqual(values, {key: ["value {}".format(index)] for index, key in enumerate(KNOWN_KEYS)})

    def test_aliases(self):
        text = (
            "reason: a\nbecause: b\nby: c\nsaid by: d\napplies to: e\nwhere: f\npath: g\n"
            "command: h\ntask: i\nsource: j\n"
        )
        values, errors = parse_fields(text)
        self.assertEqual(errors, [])
        self.assertEqual(values, {
            "why": ["a", "b"], "who": ["c", "d"], "paths": ["e", "f", "g"],
            "commands": ["h"], "tasks": ["i"], "how": ["j"],
        })

    def test_aliases_for_the_words_models_reach_for(self):
        text = (
            "scope: a\nfiles: b\nfolder: c\nfolders: d\nglob: e\nglobs: f\nexpires: g\nexpiry: h\nends: i\n"
            "author: j\ndate: k\nrationale: l\nagain: R1\nrepeats: R2\n"
        )
        values, errors = parse_fields(text)
        self.assertEqual(errors, [])
        self.assertEqual(values, {
            "paths": ["a", "b", "c", "d", "e", "f"], "until": ["g", "h", "i"], "who": ["j"], "when": ["k"],
            "why": ["l"], "same": ["R1", "R2"],
        })

    def test_every_alias_points_at_a_known_key(self):
        for alias, key in ALIASES.items():
            self.assertIn(key, KNOWN_KEYS, alias)
            self.assertEqual(field_key(alias), key)

    def test_keys_are_normalised(self):
        self.assertEqual(field_key("Said-By"), "who")
        self.assertEqual(field_key("APPLIES_TO"), "paths")
        self.assertEqual(field_key("applies  to "), "paths")
        self.assertIsNone(field_key("note"))
        values, _ = parse_fields("Rule : Use pnpm\nSAID BY: Mia")
        self.assertEqual(values, {"rule": ["Use pnpm"], "who": ["Mia"]})

    def test_colon_inside_a_value_is_kept(self):
        values, _ = parse_fields("rule: Use pnpm: npm breaks the lockfile")
        self.assertEqual(values["rule"], ["Use pnpm: npm breaks the lockfile"])

    def test_a_word_that_is_no_field_is_an_error_not_a_continuation(self):
        values, errors = parse_fields("rule: Use pnpm\nwhy: npm rewrites the lockfile\nstatus: apps/web/\n- Note: x")
        self.assertEqual(errors, [NOT_A_FIELD.format(3, "status"), NOT_A_FIELD.format(4, "Note")])
        self.assertEqual(values, {"rule": ["Use pnpm"], "why": ["npm rewrites the lockfile"]})

    def test_lines_that_only_hold_a_colon_still_continue_the_field(self):
        text = "why: see\nhttps://example.com/adr/7\nPlease note: it broke twice\nlocalhost:3000 was down\nC:\\tools too"
        values, errors = parse_fields(text)
        self.assertEqual(errors, [])
        self.assertEqual(values, {"why": [
            "see https://example.com/adr/7 Please note: it broke twice localhost:3000 was down C:\\tools too"
        ]})

    def test_continuation_lines_join_with_one_space(self):
        values, _ = parse_fields("rule: Leave the\n     checkout page\talone\nwhy: redesign")
        self.assertEqual(values["rule"], ["Leave the checkout page\talone"])

    def test_empty_field_takes_the_next_line(self):
        values, _ = parse_fields("rule:\n  Use pnpm\nwhy: lockfile")
        self.assertEqual(values["rule"], ["Use pnpm"])

    def test_bullets_before_fields_are_ignored(self):
        values, errors = parse_fields("- rule: Use pnpm\n-   why: lockfile")
        self.assertEqual(errors, [])
        self.assertEqual(values, {"rule": ["Use pnpm"], "why": ["lockfile"]})

    def test_bulleted_lines_under_a_field_are_separate_entries(self):
        values, errors = parse_fields("paths:\n  - src/a/\n  - src/b/\nwhy: x")
        self.assertEqual(errors, [])
        self.assertEqual(values["paths"], ["src/a/", "src/b/"])

    def test_blank_lines_are_ignored(self):
        values, errors = parse_fields("\n\nrule: Use pnpm\n\n\nwhy: lockfile\n\n")
        self.assertEqual(errors, [])
        self.assertEqual(values, {"rule": ["Use pnpm"], "why": ["lockfile"]})

    def test_repeated_keys_accumulate_in_order(self):
        values, _ = parse_fields("paths: src/a/**\nwhy: x\npaths: src/b/**\npath: src/c/**")
        self.assertEqual(values["paths"], ["src/a/**", "src/b/**", "src/c/**"])

    def test_a_second_rule_line_is_an_error(self):
        one_rule = "one rule per nsit remember: run it once for each rule"
        fields, errors = parse_fields("rule: Use pnpm\nwhy: lockfile\nrule: Commit in English\nwhy: the team\nrule: Tabs")
        self.assertEqual(errors, [one_rule])
        _, errors = parse_fields("rule: Never edit src/api by hand\npaths: src/api/\n\n- Rule: Use pnpm\nwhy: lockfile")
        self.assertEqual(errors, [one_rule])
        fields, errors = parse_fields("rule: Use pnpm\npaths: a/\npaths: b/\nforbid: run x\nforbid: run y\ntasks: a\ntasks: b")
        self.assertEqual((errors, fields["paths"], fields["forbid"], fields["tasks"]), ([], ["a/", "b/"], ["run x", "run y"], ["a", "b"]))

    def test_line_before_any_field_is_an_error(self):
        values, errors = parse_fields("Please remember this\nrule: Use pnpm")
        self.assertEqual(errors, ["line 1: expected 'key: value'"])
        self.assertEqual(values, {"rule": ["Use pnpm"]})

    def test_unknown_key_before_any_field_is_an_error(self):
        _, errors = parse_fields("\nnote: hello\n- bullet\nrule: x")
        self.assertEqual(errors, [NOT_A_FIELD.format(2, "note"), "line 3: expected 'key: value'"])

    def test_empty_values_are_dropped(self):
        values, errors = parse_fields("rule:\nwhy: x")
        self.assertEqual(errors, [])
        self.assertEqual(values, {"rule": [], "why": ["x"]})

    def test_template_text_counts_as_not_given(self):
        text = (
            "rule: Use pnpm\nwhy: <the reason given or clearly implied; required>\nwho: <who said or agreed it>\n"
            "paths: <only if it is limited to some files or folders, e.g. src/pages/checkout/>\n"
            "until: <only if it ends: YYYY-MM-DD, session, merged <branch>, tag <name>, or a few words>\n"
            "commands: Free text\nquote: free text\nsame: <only if it repeats a kept rule: the id at the end of that rule's line, such as R2>\n"
        )
        values, errors = parse_fields(text)
        self.assertEqual(errors, [])
        self.assertEqual({key: entries for key, entries in values.items() if entries}, {"rule": ["Use pnpm"]})

    def test_a_placeholder_left_inside_an_exact_value_is_an_error(self):
        text = (
            "rule: Wrap <Suspense> around lazy routes\nwhy: <Lazy> needs it\nuntil: merged <branch>\n"
            "paths: src/<folder>/**, lib/\ncommands: git checkout <branch>\nsame: <id>\nreplaces: R1 or <id>\n"
        )
        values, errors = parse_fields(text)
        self.assertEqual(errors, [
            "until: fill in <branch> or leave the line out",
            "paths: fill in <folder> or leave the line out",
            "commands: fill in <branch> or leave the line out",
            "replaces: fill in <id> or leave the line out",
        ])
        self.assertEqual(values["rule"], ["Wrap <Suspense> around lazy routes"])
        self.assertEqual(values["same"], [])

    def test_empty_text(self):
        self.assertEqual(parse_fields(""), ({}, []))
        self.assertEqual(parse_fields("  \n\n"), ({}, []))

    def test_windows_line_endings(self):
        values, errors = parse_fields("rule: Use pnpm\r\nwhy: lockfile\r\n")
        self.assertEqual(errors, [])
        self.assertEqual(values, {"rule": ["Use pnpm"], "why": ["lockfile"]})


class SplitListTest(unittest.TestCase):
    def test_commas_and_semicolons(self):
        self.assertEqual(split_list("a, b;c ;  d"), ["a", "b", "c", "d"])

    def test_empty_parts_are_dropped(self):
        self.assertEqual(split_list(" a,, ;b, "), ["a", "b"])
        self.assertEqual(split_list(""), [])
        self.assertEqual(split_list(" , ; "), [])

    def test_braces_and_brackets_are_kept_together(self):
        self.assertEqual(split_list("src/**/*.{ts,tsx}, lib/**"), ["src/**/*.{ts,tsx}", "lib/**"])
        self.assertEqual(split_list("src/{a,{b,c}}/**; x"), ["src/{a,{b,c}}/**", "x"])
        self.assertEqual(split_list("[1,2], [3;4]"), ["[1,2]", "[3;4]"])

    def test_quotes_are_kept_together(self):
        self.assertEqual(split_list('"a, b", c'), ['"a, b"', "c"])
        self.assertEqual(split_list("'x; y', z"), ["'x; y'", "z"])
        self.assertEqual(split_list("`npm run a, b`, git push"), ["`npm run a, b`", "git push"])

    def test_apostrophes_inside_words_are_not_quotes(self):
        self.assertEqual(split_list("the user's guide, the team's notes"), ["the user's guide", "the team's notes"])

    def test_unbalanced_groups_fall_back_to_a_plain_split(self):
        self.assertEqual(split_list("'a, b"), ["'a", "b"])
        self.assertEqual(split_list("src/{a, b"), ["src/{a", "b"])

    def test_stray_closing_brace(self):
        self.assertEqual(split_list("a}, b"), ["a}", "b"])


class ValueHelpersTest(unittest.TestCase):
    def test_split_all(self):
        self.assertEqual(split_all(["a, b", "", "c; {d,e}"]), ["a", "b", "c", "{d,e}"])

    def test_unwrap(self):
        self.assertEqual(unwrap(" `git push` "), "git push")
        self.assertEqual(unwrap("\"'nested'\""), "nested")
        self.assertEqual(unwrap("\u201cquoted\u201d"), "quoted")
        self.assertEqual(unwrap("'half"), "'half")
        self.assertEqual(unwrap("it's"), "it's")

    def test_normalize_glob(self):
        self.assertEqual(normalize_glob("./src/pages/"), "src/pages/**")
        self.assertEqual(normalize_glob("././lib/a.ts"), "lib/a.ts")
        self.assertEqual(normalize_glob("`docs/`"), "docs/**")
        self.assertEqual(normalize_glob("/repo/app/src/", "/repo/app"), "src/**")
        self.assertEqual(normalize_glob("/repo/application/x", "/repo/app"), "/repo/application/x")
        self.assertEqual(normalize_glob("/*.md"), "/*.md")


if __name__ == "__main__":
    unittest.main()
