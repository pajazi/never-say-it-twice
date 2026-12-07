from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import nsit.conditions
from nsit.conditions import FORBID_ERROR
from nsit.context import Context
from nsit.errors import InputError
from nsit.model import (
    build_item, in_rules_file, parse_forbid, parse_until, placement, redact_written, scope_of, written_texts,
)
from tests.support import NOW, make_context, make_item

SCHEMA_KEYS = [
    "id", "kind", "rule", "why", "applies_to", "until", "source", "times_said", "enforce", "topic", "lives_in",
    "status", "history",
]


def fields(**values):
    return {key: [value] for key, value in values.items()}


class BuildItemTest(unittest.TestCase):
    def test_full_item(self):
        item = build_item(fields(
            rule="Leave src/pages/checkout/ alone.", why="The redesign rewrites the page.", who="Mia (design lead)",
            quote='"leave the checkout page alone"', paths="src/pages/checkout/", until="merged redesign",
            forbid="edit src/pages/checkout/", enforce="block",
        ), make_context(), "R1")
        self.assertEqual(list(item), SCHEMA_KEYS)
        self.assertEqual(item["applies_to"], {"paths": ["src/pages/checkout/**"], "commands": [], "tasks": []})
        self.assertEqual(item["until"], {"type": "merged", "value": "redesign", "text": "until branch redesign is merged"})
        self.assertEqual(item["source"], {
            "who": "Mia (design lead)", "when": "2026-12-05", "how": "said in chat",
            "quote": "leave the checkout page alone", "session": "s1", "recorded": "2026-12-05T10:15:00Z",
        })
        self.assertEqual(item["enforce"], {"mode": "block", "forbid": [{"action": "edit", "pattern": "src/pages/checkout/**"}]})
        self.assertEqual(item["topic"], "src-pages-checkout")
        self.assertEqual(item["lives_in"], ".claude/rules/never-say-it-twice/src-pages-checkout.md")
        self.assertEqual(item["history"], [{"when": "2026-12-05T10:15:00Z", "event": "created", "session": "s1"}])

    def test_defaults(self):
        item = make_item()
        self.assertEqual((item["id"], item["kind"], item["status"], item["times_said"]), ("R1", "rule", "active", 1))
        self.assertEqual(item["source"]["who"], "the user")
        self.assertEqual(item["source"]["when"], "2026-12-05")
        self.assertEqual(item["source"]["how"], "said in chat")
        self.assertEqual(item["source"]["quote"], "")
        self.assertIsNone(item["until"])
        self.assertIsNone(item["enforce"])
        self.assertEqual(item["applies_to"], {"paths": [], "commands": [], "tasks": []})
        self.assertEqual(item["lives_in"], "CLAUDE.md")

    def test_lesson_defaults(self):
        item = make_item("L1", kind="Lesson")
        self.assertEqual(item["kind"], "lesson")
        self.assertEqual(item["source"]["how"], "learned from a failed command")
        self.assertEqual(item["source"]["who"], "Claude")
        self.assertEqual(make_item("L1", kind="lesson", who="Mia")["source"]["who"], "Mia")

    def test_given_source_text_is_kept(self):
        item = make_item(when="last sprint planning", how="agreed in review", who="the team")
        self.assertEqual(item["source"]["when"], "last sprint planning")
        self.assertEqual(item["source"]["how"], "agreed in review")
        self.assertEqual(item["source"]["who"], "the team")

    def test_repeated_values_are_joined(self):
        item = build_item({"rule": ["Use pnpm", "for every install"], "why": ["lockfile"]}, make_context(), "R1")
        self.assertEqual(item["rule"], "Use pnpm for every install")

    def test_rule_and_why_are_required(self):
        with self.assertRaises(InputError) as caught:
            build_item({"who": ["Mia"]}, make_context(), "R1")
        self.assertEqual(len(caught.exception.messages), 2)
        self.assertTrue(caught.exception.messages[0].startswith("rule:"))
        self.assertTrue(caught.exception.messages[1].startswith("why:"))

    def test_length_limits(self):
        build_item(fields(rule="x" * 300, why="y" * 400), make_context(), "R1")
        with self.assertRaises(InputError) as caught:
            build_item(fields(rule="x" * 301, why="y" * 401), make_context(), "R1")
        self.assertIn("keep it to one sentence", caught.exception.messages[0])
        self.assertTrue(caught.exception.messages[1].startswith("why: 401 characters"))

    def test_invalid_kind_and_enforce(self):
        with self.assertRaises(InputError) as caught:
            make_item(kind="habit", enforce="shout")
        self.assertEqual(caught.exception.messages, ["kind: use rule or lesson", "enforce: use remind or block"])

    def test_all_errors_are_reported_together(self):
        with self.assertRaises(InputError) as caught:
            build_item(fields(rule="Use pnpm", until="2026-02-30", forbid="never npm"), make_context(), "R1")
        self.assertEqual(len(caught.exception.messages), 3)
        self.assertIn(FORBID_ERROR, caught.exception.messages)

    def test_quote_is_truncated(self):
        quote = make_item(quote="word " * 200)["source"]["quote"]
        self.assertEqual(quote, " ".join(["word"] * 99) + "...")
        self.assertLessEqual(len(quote), 500)
        self.assertEqual(make_item(quote="'short'")["source"]["quote"], "short")

    def test_paths_are_normalised(self):
        item = make_item(paths="./src/pages/, lib/util.ts; `docs/`, src/**/*.{ts,tsx}, ./src/pages/")
        self.assertEqual(item["applies_to"]["paths"], ["src/pages/**", "lib/util.ts", "docs/**", "src/**/*.{ts,tsx}"])

    def test_whole_project_words_mean_no_paths(self):
        for word in ("everywhere", "whole project", "Whole Project", "project", "all", "(whole project)", "**",
                     "n/a", "-", "everything", "whole repo", "entire codebase", "global", "whole project.", "N/A.",
                     "project-wide", "Repo-wide.", ".", "./"):
            self.assertEqual(make_item(paths=word)["applies_to"]["paths"], [], word)

    def test_a_list_written_in_brackets_is_unpacked(self):
        item = make_item(paths='["src/a/", "src/b/"], [abc]*.ts')
        self.assertEqual(item["applies_to"]["paths"], ["src/a/**", "src/b/**", "[abc]*.ts"])

    def test_a_phrase_is_not_a_path(self):
        with self.assertRaises(InputError) as caught:
            make_item(paths="the checkout page")
        self.assertEqual(caught.exception.messages, [
            "paths: 'the checkout page' is not a path; give globs such as src/** or leave paths out for the whole project"
        ])
        with self.assertRaises(InputError) as caught:
            make_item(paths="the checkout page.")
        self.assertTrue(caught.exception.messages[0].startswith("paths: 'the checkout page.' is not a path;"))
        self.assertEqual(make_item(paths="docs/the guide v1.")["applies_to"]["paths"], ["docs/the guide v1."])

    def test_absolute_paths_inside_the_project_become_relative(self):
        item = make_item(root=Path("/work/app"), paths="/work/app/src/api/, /elsewhere/x")
        self.assertEqual(item["applies_to"]["paths"], ["src/api/**", "/elsewhere/x"])

    def test_commands_and_tasks(self):
        item = make_item(commands="`git push`, 'npm   publish'; git push", tasks="Releases, DB Migrations")
        self.assertEqual(item["applies_to"]["commands"], ["git push", "npm publish"])
        self.assertEqual(item["applies_to"]["tasks"], ["releases", "db migrations"])

    def test_contract_names_are_importable_from_model(self):
        self.assertIs(parse_until, nsit.conditions.parse_until)
        self.assertIs(parse_forbid, nsit.conditions.parse_forbid)

    def test_enforce_defaults_to_block_and_needs_forbid(self):
        forbid = [{"action": "run", "pattern": "git push --force"}]
        self.assertEqual(make_item(forbid="run git push --force")["enforce"], {"mode": "block", "forbid": forbid})
        self.assertEqual(make_item(forbid="run git push --force", enforce="Remind")["enforce"]["mode"], "remind")
        self.assertIsNone(make_item(enforce="block")["enforce"])


class PlacementTest(unittest.TestCase):
    def test_only_items_with_paths_leave_claude_md(self):
        self.assertEqual(placement(make_item(paths="src/api/")), ".claude/rules/never-say-it-twice/src-api.md")
        for scoped in (make_item(commands="git push, npm publish"), make_item(tasks="releases"), make_item()):
            self.assertEqual(placement(scoped), "CLAUDE.md")
            self.assertEqual(scoped["lives_in"], "CLAUDE.md")
            self.assertEqual(placement(scoped, ".claude/CLAUDE.md"), ".claude/CLAUDE.md")

    def test_scope_of(self):
        scopes = [scope_of(make_item(**fields)) for fields in ({}, {"tasks": "releases"}, {"commands": "git push"},
                                                              {"paths": "src/", "commands": "git push"})]
        self.assertEqual(scopes, ["project", "tasks", "commands", "paths"])

    def test_only_an_item_limited_to_paths_leaves_claude_md(self):
        self.assertEqual(placement(make_item(paths="src/api/**")), ".claude/rules/never-say-it-twice/src-api.md")
        self.assertEqual((in_rules_file(make_item()), in_rules_file(make_item(paths="src/api/**"))), (False, True))
        for more in ({"commands": "git push"}, {"tasks": "releases"}, {"commands": "git push", "tasks": "releases"}):
            item = make_item(paths="src/api/**", **more)
            self.assertEqual((in_rules_file(item), placement(item, "docs/CLAUDE.md")), (False, "docs/CLAUDE.md"), more)


class WrittenTextTest(unittest.TestCase):
    """The text people wrote is redacted and checked; what the plugin wrote itself never is."""

    def item(self):
        item = make_item(
            "R1", rule="Keep X out.", why="X leaked.", who="X Mia", quote="said X", topic="X notes", when="X day",
            how="X chat", paths="src/X/", commands="run X", tasks="X work", until="merged X", forbid="run X now",
        )
        item["history"].append({
            "when": "X", "event": "said again", "session": "X",
            "source": {"who": "X Ana", "quote": "X again", "why": "X is risky", "when": "X", "paths": ["lib/X/**"]},
        })
        item["ended"] = {"when": "X", "why": "X is gone", "by": "X Sam"}
        return item

    def test_written_texts_are_the_fields_people_wrote(self):
        self.assertEqual(written_texts(self.item()), [
            "Keep X out.", "X leaked.", "x-notes", "X Mia", "said X", "X chat", "X day", "X is gone", "X Sam", "X Ana",
            "X again", "X is risky", "X", "lib/X/**", "src/X/**", "run X", "x work", "X", "until branch X is merged",
            "X now",
        ])

    def test_redaction_leaves_what_the_plugin_wrote(self):
        item = self.item()
        item.update(id="X1", kind="X", status="X", lives_in="X.md")
        item["source"].update(session="X", recorded="X")
        changed = redact_written(item, lambda text: text.replace("X", "#"))
        self.assertEqual(changed, {"paths": "src/#/**", "commands": "run #", "until": "#", "forbid": "# now"})
        self.assertEqual((item["rule"], item["why"], item["source"]["who"], item["source"]["quote"]),
                         ("Keep # out.", "# leaked.", "# Mia", "said #"))
        self.assertEqual(item["ended"], {"when": "X", "why": "# is gone", "by": "# Sam"})
        self.assertEqual(item["history"][-1], {
            "when": "X", "event": "said again", "session": "X",
            "source": {"who": "# Ana", "quote": "# again", "why": "# is risky", "when": "#", "paths": ["lib/#/**"]},
        })
        self.assertEqual((item["id"], item["kind"], item["status"], item["lives_in"]), ("X1", "X", "X", "X.md"))
        self.assertEqual((item["source"]["when"], item["source"]["how"]), ("# day", "# chat"))
        self.assertEqual((item["source"]["session"], item["source"]["recorded"]), ("X", "X"))
        self.assertEqual(item["until"], {"type": "merged", "value": "#", "text": "until branch # is merged"})
        self.assertEqual(item["enforce"], {"mode": "block", "forbid": [{"action": "run", "pattern": "# now"}]})

    def test_a_how_or_when_of_the_plugins_own_is_not_text_a_person_wrote(self):
        for how in ("said in chat", "learned from a failed command", "found in the instruction files"):
            item = make_item(rule="Keep it.", how=how, when="2026-11-02")
            item["history"].append({"event": "said again", "source": {"how": how, "when": "2026-12-01"}})
            self.assertEqual(written_texts(item), ["Keep it.", "npm rewrites the lockfile.", "general", "the user", ""])
            redact_written(item, lambda text: "#")
            self.assertEqual((item["source"]["how"], item["source"]["when"]), (how, "2026-11-02"))
            self.assertEqual(item["history"][-1]["source"], {"how": how, "when": "2026-12-01"})
        typed = make_item(rule="Keep it.", how="said in chat about db-1", when="2026-11-02, the day db-1 went down")
        self.assertEqual(written_texts(typed)[5:7], ["said in chat about db-1", "2026-11-02, the day db-1 went down"])

    def test_free_text_alone_changes_no_match_field(self):
        item = make_item(rule="Keep X out.", paths="src/api/")
        self.assertEqual(redact_written(item, lambda text: text.replace("X", "#")), {})
        self.assertEqual(item["rule"], "Keep # out.")

    def test_the_words_of_a_session_condition_are_the_plugins_own(self):
        item = make_item(rule="Keep the debug toolbar on.", until="this session")
        self.assertEqual(written_texts(item), ["Keep the debug toolbar on.", "npm rewrites the lockfile.", "debug-toolbar",
                                               "the user", ""])
        self.assertEqual(redact_written(item, lambda text: text.replace("session", "#")), {})
        self.assertEqual(item["until"], {"type": "session", "value": "session", "text": "until the end of this session"})

    def test_odd_shapes_from_a_hand_edit_are_skipped(self):
        item = {"rule": 5, "source": None, "history": ["x", {"source": "chat"}], "applies_to": {"paths": "src"},
                "until": None, "enforce": {"forbid": "run x"}}
        self.assertEqual(written_texts(item), [])
        self.assertEqual(redact_written(item, str.upper), {})


class ContextTest(unittest.TestCase):
    def test_create(self):
        ctx = Context.create("/p", session_id="abc", now=NOW)
        self.assertEqual((ctx.root, ctx.session_id, ctx.today, ctx.timestamp),
                         (Path("/p"), "abc", "2026-12-05", "2026-12-05T10:15:00Z"))

    def test_now_is_aware_utc(self):
        self.assertEqual(Context.create("/p").now.utcoffset(), timedelta(0))
        self.assertEqual(Context.create("/p", now=datetime(2026, 12, 5, 23, 30)).timestamp, "2026-12-05T23:30:00Z")
        later = datetime(2026, 12, 6, 0, 30, tzinfo=timezone(timedelta(hours=2)))
        self.assertEqual(Context.create("/p", now=later).timestamp, "2026-12-05T22:30:00Z")

    def test_from_hook(self):
        payload = {"cwd": "/from/cwd", "session_id": "sess"}
        self.assertEqual(Context.from_hook(payload, {"CLAUDE_PROJECT_DIR": "/from/env"}).root, Path("/from/env"))
        ctx = Context.from_hook(payload, {})
        self.assertEqual((ctx.root, ctx.session_id), (Path("/from/cwd"), "sess"))
        with mock.patch("os.getcwd", return_value="/from/getcwd"):
            self.assertEqual(Context.from_hook({}, {}).root, Path("/from/getcwd"))
        self.assertEqual(Context.from_hook({}, {}).session_id, "")


if __name__ == "__main__":
    unittest.main()
