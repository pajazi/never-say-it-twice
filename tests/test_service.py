from __future__ import annotations

import unittest
from nsit.conditions import NO_END_CUE
from nsit.fsio import atomic_write_text, read_text
from nsit.render import SECTION_END, SECTION_START
from nsit.secrets import CHECK_PATTERNS
from nsit.service import Result
from tests.support import CHECKOUT, NOW, PNPM, ServiceTestCase

STAMP = NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
COMMITS = "rule: Write commit messages in English.\nwhy: The team is international."
NOT_THERE = "note: nothing in this project is at {} yet; if that is the wrong place, record it again with replaces: {}"
NO_BRANCH = "\nnote: git knows no branch redesign here yet; the rule ends once a branch of that name has been merged"


class RememberTest(ServiceTestCase):
    def test_saves_a_project_wide_rule(self):
        result = self.remember(PNPM)
        expected = "Saved R1: Use pnpm, not npm.\n  why: npm rewrites the lockfile.\n  applies to: whole project\n  kept in: CLAUDE.md"
        self.assertEqual(result, Result(0, expected))
        item = self.memory()["items"][0]
        self.assertEqual((item["id"], item["source"]["who"], item["source"]["session"]), ("R1", "Mia", "s1"))
        self.assertEqual(item["lives_in"], "CLAUDE.md")
        self.assertIn("- Use pnpm, not npm. Why: npm rewrites the lockfile.", read_text(self.root / "CLAUDE.md"))
        self.assertEqual(read_text(self.paths.gitignore), "state/\n")

    def test_path_scoped_rule_goes_to_its_rules_file(self):
        (self.root / "src" / "pages" / "checkout").mkdir(parents=True)
        result = self.remember(CHECKOUT)
        self.assertEqual(result.code, 0)
        self.assertIn("\n  kept in: .claude/rules/never-say-it-twice/src-pages-checkout.md\n", result.text)
        self.assertIn("\n  until: branch redesign is merged\n", result.text)
        warned = "\n  enforced: the plugin warns once per session before edits to src/pages/checkout/**"
        self.assertTrue(result.text.endswith(warned + NO_BRANCH), result.text)
        self.assertIn("[R1]", read_text(self.paths.rules_dir / "src-pages-checkout.md"))
        self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_rules_about_a_command_or_a_task_are_kept_in_claude_md(self):
        result = self.remember("rule: Run the tests before pushing.\nwhy: CI is slow.\ncommands: git push\ntasks: releases")
        self.assertEqual(result, Result(0, (
            "Saved R1: Run the tests before pushing.\n  why: CI is slow.\n"
            "  applies to: before `git push`; tasks about releases\n  kept in: CLAUDE.md"
        )))
        self.assertEqual(self.memory()["items"][0]["lives_in"], "CLAUDE.md")
        self.assertIn(" Applies to: before `git push`; tasks about releases. ", read_text(self.root / "CLAUDE.md"))
        self.assertIn("(applies to: before `git push`; tasks about releases; kept in: CLAUDE.md)", self.service().list().text)
        self.assertTrue(self.service().end("R1", "CI got faster").text.endswith("\n  removed from: CLAUDE.md"))
        self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_a_folder_named_without_a_slash_covers_its_files(self):
        (self.root / "src" / "pages" / "checkout").mkdir(parents=True)
        (self.root / "Makefile").write_text("all:\n", encoding="utf-8")
        self.remember("rule: Leave the checkout alone.\nwhy: redesign.\npaths: src/pages/checkout, Makefile")
        self.assertEqual(self.memory()["items"][0]["applies_to"]["paths"], ["src/pages/checkout/**", "Makefile"])

    def test_creating_claude_md_keeps_agents_md_loading(self):
        atomic_write_text(self.root / "AGENTS.md", "# Agents\n")
        self.remember(PNPM)
        self.assertTrue(read_text(self.root / "CLAUDE.md").startswith(SECTION_START + "\n@AGENTS.md\n\n## Agreed"))
        self.remember(COMMITS)
        self.assertEqual(read_text(self.root / "CLAUDE.md").count("@AGENTS.md"), 1)
        self.service().end("R1", "done")
        self.service().end("R2", "done")
        self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_names_the_plugin_builds_never_read_as_a_key(self):
        result = self.remember(
            "rule: Keep the handlers idempotent.\nwhy: The queue retries jobs.\npaths: src/task/notification-handlers/\n"
            "topic: Disk usage reporting for builds"
        )
        self.assertEqual(result.code, 0)
        names = " ".join(self.kept_files())
        self.assertRegex(names, r"\.claude/rules/never-say-it-twice/paths-[0-9a-f]{8}\.md")
        kept = names + read_text(self.paths.memory_file)
        self.assertEqual([name for name, pattern in CHECK_PATTERNS.items() if pattern.search(kept)], [])
        self.assertEqual(self.memory()["items"][0]["topic"], "disk_usage_reporting_for_builds")

    def test_a_path_that_is_not_in_the_project_gets_a_note(self):
        (self.root / "src" / "checkout").mkdir(parents=True)
        (self.root / "Makefile").write_text("all:\n", encoding="utf-8")
        missing = self.remember(CHECKOUT)
        self.assertTrue(missing.text.endswith("\n" + NOT_THERE.format("src/pages/checkout/**", "R1") + NO_BRANCH), missing.text)
        some = self.remember("rule: Keep builds fast.\nwhy: CI.\npaths: src/checkout, Makefile, src/*.ts, lib/**/*.js, docs")
        self.assertTrue(some.text.endswith("\n" + NOT_THERE.format("lib/**/*.js, docs", "R2")), some.text)
        again = self.remember(CHECKOUT, "s2")
        self.assertTrue(again.text.endswith("\n" + NOT_THERE.format("src/pages/checkout/**", "R1") + NO_BRANCH), again.text)
        self.assertNotIn("note:", self.remember(PNPM).text)

    def test_a_path_with_brackets_that_exists_is_escaped(self):
        (self.root / "app" / "[locale]" / "checkout").mkdir(parents=True)
        (self.root / "pages" / "blog").mkdir(parents=True)
        (self.root / "pages" / "blog" / "[slug].tsx").write_text("x\n", encoding="utf-8")
        body = "rule: Leave the routes alone.\nwhy: redesign.\npaths: app/[locale]/checkout, pages/blog/[slug].tsx, app/[id]/new/"
        result = self.remember(body)
        globs = ["app/\\[locale]/checkout/**", "pages/blog/\\[slug].tsx", "app/[id]/new/**"]
        self.assertEqual(self.memory()["items"][0]["applies_to"]["paths"], globs)
        self.assertNotIn("note:", result.text)
        rules = read_text(next(self.paths.rules_dir.glob("*.md")))
        self.assertIn('  - "app/\\\\[locale]/checkout/**"\n', rules)
        self.assertIn('  - "pages/blog/\\\\[slug].tsx"\n', rules)

    def test_input_errors_write_nothing(self):
        cases = {
            "why: there is no rule": "nsit: rule: missing; give one imperative sentence",
            "Use pnpm\nwhy: x": "nsit: line 1: expected 'key: value'",
            "": "nsit: rule: missing; give one imperative sentence\n"
                "nsit: why: missing; give the reason the user gave or clearly implied, or ask them for it",
        }
        for body, message in cases.items():
            self.assertEqual(self.remember(body), Result(1, message), body)
        self.assertFalse(self.paths.data_dir.exists())

    def test_ids_keep_counting(self):
        self.remember(PNPM)
        self.remember(CHECKOUT)
        self.assertEqual([item["id"] for item in self.memory()["items"]], ["R1", "R2"])

    def test_lives_in_follows_claude_md_under_dot_claude(self):
        atomic_write_text(self.root / ".claude" / "CLAUDE.md", "# Team\n")
        self.assertIn("kept in: .claude/CLAUDE.md", self.remember(PNPM).text)
        self.assertEqual(self.memory()["items"][0]["lives_in"], ".claude/CLAUDE.md")
        self.assertIn(SECTION_START, read_text(self.root / ".claude" / "CLAUDE.md"))
        self.assertFalse((self.root / "CLAUDE.md").exists())


class ReplaceAndEndTest(ServiceTestCase):
    def test_replaces_archives_the_old_item_in_place(self):
        atomic_write_text(self.root / "CLAUDE.md", "# Shop\r\n\r\nTabs, not spaces.  \n")
        self.remember(PNPM)
        self.remember(COMMITS)
        before = read_text(self.root / "CLAUDE.md")
        result = self.remember("rule: Use bun, not pnpm.\nwhy: bun is faster.\nwho: Ana\nreplaces: r1")
        self.assertTrue(result.text.startswith("Saved R3: Use bun, not pnpm."))
        self.assertTrue(result.text.endswith("\n  replaces: R1 (moved to the archive)"))
        old = self.memory()["archive"][0]
        self.assertEqual((old["id"], old["status"], old["lives_in"]), ("R1", "replaced", "archive (no longer loaded)"))
        self.assertEqual(old["ended"], {"when": STAMP, "why": "replaced by R3: Use bun, not pnpm.", "by": "Ana"})
        after = read_text(self.root / "CLAUDE.md")
        self.assertEqual(after[: after.index(SECTION_START)], before[: before.index(SECTION_START)])
        self.assertNotIn("[R1]", after)
        self.assertLess(after.index("[R2]"), after.index("[R3]"))
        self.assertTrue(after.endswith(SECTION_END + "\n"))

    def test_ids_are_read_as_they_are_shown(self):
        self.remember(PNPM)
        self.remember(COMMITS)
        self.remember("rule: Tag every release.\nwhy: The changelog needs it.")
        both = "rule: Use bun, not pnpm, and write commit messages in German.\nwhy: The team moved.\n"
        result = self.remember(both + "replaces: [R1], R2 (Write commit messages, in English); r2")
        self.assertTrue(result.text.endswith("\n  replaces: R1, R2 (moved to the archive)"), result.text)
        self.assertEqual(self.service().end("[R3].", "releases are automated").text.split("\n")[0], "Ended R3: Tag every release.")
        self.assertEqual([item["id"] for item in self.memory()["items"]], ["R4"])

    def test_replacing_an_unknown_id_writes_nothing(self):
        self.remember(PNPM)
        before = self.kept_files()
        result = self.remember("rule: Use bun.\nwhy: faster.\nreplaces: R9")
        self.assertEqual(result, Result(1, "nsit: there is no active item R9; nsit list shows the ids"))
        result = self.remember("rule: Use bun.\nwhy: faster.\nreplaces: the pnpm rule")
        self.assertEqual(result, Result(1, "nsit: there is no active item the pnpm rule; nsit list shows the ids"))
        self.assertEqual(self.kept_files(), before)

    def test_end_archives_with_the_reason(self):
        self.remember(PNPM)
        result = self.service().end("r1", "  we moved to bun ")
        expected = "Ended R1: Use pnpm, not npm.\n  why: we moved to bun.\n  removed from: CLAUDE.md"
        self.assertEqual(result, Result(0, expected))
        archived = self.memory()["archive"][0]
        self.assertEqual(archived["status"], "ended")
        self.assertEqual(archived["ended"], {"when": STAMP, "why": "we moved to bun", "by": "the user"})
        self.assertEqual(self.memory()["items"], [])
        self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_end_needs_a_reason_and_an_active_id(self):
        self.remember(PNPM)
        before = self.kept_files()
        self.assertEqual(self.service().end("R1", " "), Result(1, "nsit: give the reason it stops applying: nsit end R1 <reason>"))
        self.assertEqual(self.service().end("R7", "done").text, "nsit: there is no active item R7; nsit list shows the ids")
        self.assertEqual(self.kept_files(), before)

    def test_list(self):
        self.assertEqual(self.service().list(), Result(0, "No active rules or lessons."))
        self.remember(PNPM)
        self.remember(CHECKOUT)
        self.service().end("R2", "merged")
        self.assertIn("R1  Use pnpm, not npm.", self.service().list().text)
        self.assertIn("1 ended or replaced; nsit list --all shows them.", self.service().list().text)
        self.assertIn("R2  Leave src/pages/checkout/ alone.  (ended", self.service().list(show_all=True).text)


class UntilGuardTest(ServiceTestCase):
    """An until that nothing the user said stands for is refused: a small model makes one up for a lasting rule."""

    def test_an_until_without_an_end_cue_is_refused(self):
        for until in ("session", "merged main", "2026-12-31", "tag v2.0", "the API is stable"):
            self.assertEqual(self.remember(PNPM + "until: " + until), Result(1, "nsit: " + NO_END_CUE), until)
        self.assertEqual(NO_END_CUE, (
            "until: nothing in the rule, why or quote says when this ends. Leave the until line out unless the user said"
            " when it ends; if they did, put their words in quote."
        ))
        self.assertEqual(self.kept_files(), {})

    def test_an_end_cue_in_the_rule_the_why_or_only_the_quote_lets_it_through(self):
        bodies = (
            "rule: Do not start the dev server this session.\nwhy: The port is taken.\nuntil: session",
            "rule: Leave the API as it is.\nwhy: It is frozen for the launch.\nuntil: tag v2.0",
            COMMITS + "\nquote: English only, till the audit is over on 2026-12-31\nuntil: 2026-12-31",
        )
        for body in bodies:
            self.assertEqual(self.remember(body).code, 0, body)
        self.assertEqual([item["until"]["type"] for item in self.memory()["items"]], ["session", "tag", "date"])

    def test_no_until_and_an_until_that_means_no_end_need_no_cue(self):
        self.assertEqual(self.remember(PNPM + "until: never").code, 0)
        self.assertEqual(self.remember(COMMITS).code, 0)
        self.assertEqual([item["until"] for item in self.memory()["items"]], [None, None])


class LostMemoryTest(ServiceTestCase):
    """memory.json lost or older than the files: nothing gets stuck and no line is dropped."""

    def setUp(self):
        super().setUp()
        (self.root / "src" / "pages" / "checkout").mkdir(parents=True)
        for body in (PNPM, CHECKOUT, COMMITS):
            self.remember(body)
        self.shown = read_text(self.root / "CLAUDE.md").split("\n")[3:5]
        self.rules = read_text(self.paths.rules_dir / "src-pages-checkout.md")
        self.paths.memory_file.unlink()

    def test_the_lines_stay_and_new_ids_start_above_them(self):
        result = self.remember("rule: Run make lint before pushing.\nwhy: CI is slow.")
        self.assertEqual(result.text.split("\n")[0], "Saved R4: Run make lint before pushing.")
        lines = read_text(self.root / "CLAUDE.md").split("\n")
        self.assertEqual(lines[3:5], self.shown)
        self.assertTrue(lines[5].endswith("[R4]"))
        self.assertEqual(read_text(self.paths.rules_dir / "src-pages-checkout.md"), self.rules)
        self.assertEqual([item["id"] for item in self.memory()["items"]], ["R4"])

    def test_list_says_which_ids_have_no_record(self):
        self.assertEqual(self.service().list().text, (
            "No active rules or lessons.\n"
            "CLAUDE.md also shows R1, R3: no record in memory.json, kept as they are.\n"
            ".claude/rules/never-say-it-twice/src-pages-checkout.md also shows R2: no record in memory.json, kept as they are."
        ))
        self.remember("rule: Run make lint before pushing.\nwhy: CI is slow.\npaths: src/pages/checkout/")
        self.assertIn("[R2]", read_text(self.paths.rules_dir / "src-pages-checkout.md"))
        self.assertIn("\nCLAUDE.md also shows R1, R3: no record in memory.json, kept as they are.\n", self.service().list().text)

    def test_ending_what_no_file_shows_explains_itself_and_changes_nothing(self):
        before = self.kept_files()
        result = self.service().end("R9", "we moved to bun")
        self.assertEqual(result, Result(1, "nsit: there is no active item R9; nsit list shows the ids"))
        self.assertEqual(self.kept_files(), before)

    def test_an_older_memory_file_keeps_the_newer_lines(self):
        self.remember("rule: Run make lint before pushing.\nwhy: CI is slow.")
        older = read_text(self.paths.memory_file)
        self.remember("rule: Tag every release.\nwhy: The changelog needs it.")
        atomic_write_text(self.paths.memory_file, older)
        self.assertEqual(self.remember("rule: Squash before merging.\nwhy: History stays readable.").text.split(":")[0], "Saved R6")
        text = read_text(self.root / "CLAUDE.md")
        self.assertEqual([text.count("[R{}]".format(number)) for number in (1, 3, 4, 5, 6)], [1, 1, 1, 1, 1])
