from __future__ import annotations

import re
import unittest

from nsit.memory import Memory
from nsit.render import (
    SECTION_END, SECTION_START, claude_section, enforced_text, imports_section, item_line, list_text, rules_file,
    sentence, short_rule, source_text, until_phrase, where_text,
)
from tests.support import make_item


class SentenceTest(unittest.TestCase):
    def test_exactly_one_final_period(self):
        self.assertEqual(sentence("Use pnpm"), "Use pnpm.")
        self.assertEqual(sentence("Use pnpm."), "Use pnpm.")
        self.assertEqual(sentence("Use pnpm...  "), "Use pnpm.")
        self.assertEqual(sentence("Use pnpm;"), "Use pnpm.")
        self.assertEqual(sentence("Really?"), "Really?")
        self.assertEqual(sentence("Never!"), "Never!")
        self.assertEqual(sentence(""), "")
        self.assertEqual(sentence(None), "")


class ItemLineTest(unittest.TestCase):
    def test_full_line(self):
        item = make_item(
            "R1", rule="Leave src/pages/checkout/ alone.", why="The redesign rewrites the whole page",
            who="Mia (design lead)", paths="src/pages/checkout/", until="merged redesign",
        )
        self.assertEqual(item_line(item), (
            "- Leave src/pages/checkout/ alone. Why: The redesign rewrites the whole page. "
            "Applies to: src/pages/checkout/**. Until: branch redesign is merged. "
            "Source: Mia (design lead), said in chat, 2026-12-05. [R1]"
        ))

    def test_until_is_left_out_without_an_end_condition(self):
        line = item_line(make_item("R2", rule="Use pnpm", why="npm rewrites the lockfile."))
        self.assertEqual(line, (
            "- Use pnpm. Why: npm rewrites the lockfile. Applies to: whole project. "
            "Source: the user, said in chat, 2026-12-05. [R2]"
        ))

    def test_until_texts(self):
        self.assertIn(" Until: 2026-12-31. ", item_line(make_item(until="2026-12-31")))
        self.assertIn(" Until: the API is stable. ", item_line(make_item(until="the API is stable")))

    def test_a_session_condition_names_the_day_of_its_session(self):
        item = make_item(until="today", when="last sprint planning")
        self.assertIn(" Until: the end of the session of 2026-12-05. ", item_line(item))
        self.assertEqual(until_phrase(item), "the end of the session of 2026-12-05")
        del item["source"]["recorded"]
        self.assertEqual(until_phrase(item), "the end of this session")

    def test_short_rule_has_no_final_period_and_at_most_80_characters(self):
        self.assertEqual(short_rule({"rule": " Use pnpm,  not npm. "}), "Use pnpm, not npm")
        self.assertEqual(short_rule({"rule": "x" * 79 + " yz."}), "x" * 79)
        self.assertEqual(short_rule({"rule": "Really?"}), "Really?")
        self.assertEqual(short_rule({}), "")

    def test_where_text(self):
        self.assertEqual(where_text(make_item()), "whole project")
        self.assertEqual(where_text(make_item(paths="src/a/, lib/*.ts")), "src/a/**, lib/*.ts")
        self.assertEqual(where_text(make_item(commands="git push")), "before `git push`")
        self.assertEqual(where_text(make_item(commands="git push, npm publish")), "before `git push`, `npm publish`")
        self.assertEqual(where_text(make_item(tasks="releases, migrations")), "tasks about releases, migrations")

    def test_where_text_joins_every_scope_that_is_set(self):
        item = make_item(paths="src/checkout/", commands="git push", tasks="releases")
        self.assertEqual(where_text(item), "src/checkout/**; before `git push`; tasks about releases")
        self.assertEqual(where_text(make_item(commands="git push", tasks="releases")), "before `git push`; tasks about releases")
        self.assertIn(" Applies to: src/checkout/**; before `git push`; tasks about releases. ", item_line(item))

    def test_lesson_source(self):
        line = item_line(make_item("L1", kind="lesson", rule="Run tests with npm run test:unit", commands="npm test"))
        self.assertTrue(line.endswith("Source: Claude, learned from a failed command, 2026-12-05. [L1]"))

    def test_at_paths_are_put_in_code_spans_so_nothing_gets_imported(self):
        item = make_item(rule="Keep secrets in @.env.local, never in code.", why="ask @mia (or `@ops`).", who="Ana",
                         commands="npm publish @acme/ui --access public")
        line = item_line(item)
        self.assertIn("Keep secrets in `@.env.local`, never in code.", line)
        self.assertIn("Why: ask `@mia` (or `@ops`).", line)
        self.assertIn("before `npm publish` `@acme/ui --access public`", line)
        self.assertEqual(item_line(make_item(rule="Quote ` once, ask @mia")).count("`@mia`"), 1)
        self.assertNotIn("`", item_line(make_item(rule="Mail mia@example.com first")))

    def test_no_at_is_left_where_claude_code_would_import_it(self):
        rules = (
            "Test the hook with `curl -d @fixtures/order.json -H @headers.txt localhost:3000` first",
            "Keep keys in\ufeff@.env.local only",
            "Run `\ufeff@scripts/x` and ` @y`, then @z",
            "@start of the line",
        )
        imported = re.compile(r"(?:^|[\s\ufeff])@")
        for rule in rules:
            line = item_line(make_item(rule=rule))
            self.assertIsNone(imported.search(line[2:]), line)
            self.assertIn(rule.replace("`", "").replace(" ", ""), line.replace("`", "").replace(" ", ""))
        line = item_line(make_item(rule=rules[0]))
        self.assertIn("`curl -d` `@fixtures/order.json -H` `@headers.txt localhost:3000`", line)

    def test_line_stays_one_line_and_cannot_close_the_section(self):
        item = make_item(rule="Keep <!-- markers --> out", why="they\nbreak " + SECTION_END)
        line = item_line(item)
        self.assertNotIn("\n", line)
        self.assertNotIn("<!--", line)
        self.assertNotIn("-->", line)

    def test_what_the_plugin_enforces_stands_before_the_source(self):
        item = make_item(
            "R4", rule="Never force-push to main", why="It rewrites shared history", until="2026-12-31",
            forbid="run git push --force, edit src/gen/",
        )
        self.assertEqual(enforced_text(item), "the plugin blocks `git push --force`, edits to src/gen/**")
        self.assertEqual(item_line(item), (
            "- Never force-push to main. Why: It rewrites shared history. Applies to: whole project. Until: 2026-12-31. "
            "Enforced: the plugin blocks `git push --force`, edits to src/gen/**. "
            "Source: the user, said in chat, 2026-12-05. [R4]"
        ))
        self.assertEqual(source_text(item), "the user, said in chat, 2026-12-05")

    def test_remind_mode_and_no_forbid(self):
        item = make_item(rule="Do not skip the hooks", forbid="run git commit --no-verify", enforce="remind")
        self.assertEqual(enforced_text(item), "the plugin warns once per session before `git commit --no-verify`")
        self.assertIn(" Enforced: the plugin warns once per session before `git commit --no-verify`. Source: ", item_line(item))
        self.assertEqual(enforced_text(make_item()), "")
        self.assertNotIn("Enforced", item_line(make_item()))

    def test_an_enforced_command_cannot_break_the_code_span_or_import_a_file(self):
        item = make_item(rule="Never post the fixture", forbid="run curl -d @fixtures/order.json, run echo `date`, edit @types/")
        line = item_line(item)
        self.assertIn("Enforced: the plugin blocks `curl -d` `@fixtures/order.json`, `echo 'date'`, edits to `@types/**`.", line)
        self.assertIsNone(re.search(r"(?<![^\s])@", line))


class ClaudeSectionTest(unittest.TestCase):
    def test_no_items(self):
        self.assertEqual(claude_section([]), "")

    def test_imports_come_first(self):
        self.assertTrue(claude_section([make_item("R1")], ["@AGENTS.md"]).startswith(
            SECTION_START + "\n@AGENTS.md\n\n## Agreed rules and lessons\n\n- Use pnpm"
        ))

    def test_carried_lines_stay_above_the_items_even_without_items(self):
        carried = ["- Use tabs. Why: house style. [R7]"]
        section = claude_section([make_item("R9")], carried=carried)
        self.assertIn("## Agreed rules and lessons\n\n- Use tabs. Why: house style. [R7]\n- Use pnpm, not npm.", section)
        self.assertEqual(claude_section([], carried=carried), "\n".join([
            SECTION_START, "## Agreed rules and lessons", "", carried[0], SECTION_END,
        ]))

    def test_a_block_with_only_the_imports(self):
        self.assertEqual(imports_section(["@AGENTS.md"]), SECTION_START + "\n@AGENTS.md\n" + SECTION_END)

    def test_section(self):
        first, second = make_item("R1"), make_item("R2", rule="Write commit messages in English")
        self.assertEqual(claude_section([first, second]), "\n".join([
            SECTION_START, "## Agreed rules and lessons", "", item_line(first), item_line(second), SECTION_END,
        ]))
        self.assertTrue(SECTION_START.startswith("<!-- never-say-it-twice:start"))
        self.assertEqual(SECTION_END, "<!-- never-say-it-twice:end -->")


class RulesFileTest(unittest.TestCase):
    def test_rules_file(self):
        item = make_item("R1", paths="src/pages/checkout/")
        text = rules_file(["src/pages/checkout/**"], [item])
        self.assertEqual(text, (
            '---\npaths:\n  - "src/pages/checkout/**"\n---\n'
            "<!-- Kept by the never-say-it-twice plugin; full records in .claude/never-say-it-twice/memory.json. "
            "Change these with nsit, not by hand. -->\n"
            "# Rules for src/pages/checkout/**\n\n" + item_line(item) + "\n"
        ))

    def test_carried_lines_come_before_the_items(self):
        item = make_item("R4", paths="src/api/")
        text = rules_file(["src/api/**"], [item], ["- Old line. [R2]"])
        self.assertTrue(text.endswith("# Rules for src/api/**\n\n- Old line. [R2]\n" + item_line(item) + "\n"))

    def test_globs_are_sorted_and_yaml_quoted(self):
        text = rules_file(["src/**/*.{ts,tsx}", "*.md", 'odd "name"\\dir/**'], [])
        self.assertTrue(text.startswith(
            '---\npaths:\n  - "*.md"\n  - "odd \\"name\\"\\\\dir/**"\n  - "src/**/*.{ts,tsx}"\n---\n'
        ))
        self.assertIn("# Rules for *.md, odd \"name\"\\dir/**, src/**/*.{ts,tsx}\n", text)


class ListTextTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(list_text(Memory.empty()), "No active rules or lessons.")

    def test_active_and_archived(self):
        memory = Memory.empty()
        memory.add(make_item("R1", paths="src/api/", until="merged api-v2"))
        memory.add(make_item("R2", rule="Write commit messages in English"))
        memory.add(make_item("R3", rule="Run the tests first", commands="git push", until="session"))
        memory.add(make_item("R4", rule="Never force-push", forbid="run git push --force"))
        memory.archive_item("R2", "ended", "the team switched to German", "2026-12-06T09:00:00Z", "Mia")
        self.assertEqual(list_text(memory), (
            "Active (3):\n"
            "R1  Use pnpm, not npm.  (applies to: src/api/**; until branch api-v2 is merged; "
            "kept in: .claude/rules/never-say-it-twice/src-api.md)\n"
            "R3  Run the tests first.  (applies to: before `git push`; until the end of the session of 2026-12-05; "
            "kept in: CLAUDE.md)\n"
            "R4  Never force-push.  (applies to: whole project; enforced: the plugin blocks `git push --force`; "
            "kept in: CLAUDE.md)\n"
            "1 ended or replaced; nsit list --all shows them."
        ))
        self.assertTrue(list_text(memory, show_all=True).endswith(
            "\n\nEnded or replaced (1):\n"
            "R2  Write commit messages in English.  (ended 2026-12-06T09:00:00Z: the team switched to German.)"
        ))


if __name__ == "__main__":
    unittest.main()
