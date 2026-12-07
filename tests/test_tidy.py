from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from unittest import mock

from nsit.fsio import atomic_write_text, read_text
from nsit.paths import Paths
from nsit.render import SECTION_END, SECTION_START, item_line
from nsit.tidy import Asked, findings, new_findings
from tests.support import PNPM, FakeRedactor, HookFlowTestCase, make_context, make_item, needs_git, temp_root
from tests.test_hook_flow import NO_RULES, PROTOCOL
from tests.test_hook_reminder import STATED, STOP_REASON, block
from tests.test_stale import committed, once_had

STALE = (
    "CLAUDE.md line {} names {}, which is not in the project any more: put the new path if the code moved (git log"
    " --diff-filter=R --name-status shows renames), or remove the line."
)
MISSING = (
    "[R4] applies to src/pages/checkout/**, which is not in the project any more: record it again with the new path and"
    " replaces: R4, or run nsit end R4 <reason>."
)
REPEATS = "CLAUDE.md line {} repeats line {}: remove one of them."
CLOSE = "CLAUDE.md line {} may say the same as or the opposite of [{}]: `{}`. Remove that line if it does."
TIDY_REASON = (
    "never-say-it-twice: before you finish, tidy the project instructions. The user accepts these edits: make them now "
    "with the Edit tool (use nsit for a line that ends in an id). Leave a line alone if the finding is wrong."
)
SHOP = "# Shop\n\nThe checkout is in src/pages/checkout/.\n"
CHECKOUT = "rule: Leave the checkout alone\nwhy: the redesign rewrites it\npaths: src/pages/checkout/"
CHECKOUT_PAGE = "src/pages/checkout/index.tsx"
WISHLIST = (
    "rule: Keep the wishlist small\nwhy: it is new\npaths: src/pages/wishlist/\nforbid: edit src/pages/wishlist/**"
)
GENERATED = "rule: Never edit the files in gen/ by hand\nwhy: the build writes them\npaths: gen/\nforbid: edit gen/**"
FENCE, LONG_FENCE = "`" * 3, "`" * 4
SERVICE = "\n".join([
    "# Service", "", "## Folders", "| Folder | What it holds | Owner |", "|---|---|---|",
    "| api/ | the HTTP layer | Ana |", "",
    "## Jobs", "| Folder | What it holds | Owner |", "|---|---|---|", "| jobs/ | the cron jobs | Marko |", "",
    "## Set up", "1. Install the dependencies.", "2. Run the test suite.", "3. Open a pull request.", "",
    "## Release", "1. Bump the version number.", "2. Run the test suite.", "3) Open a pull request.", "",
    "## Examples", LONG_FENCE + "md", FENCE + "bash", "npm run build now", FENCE, "and then", FENCE + "bash",
    "npm run build now", FENCE, LONG_FENCE, "", "## Frontend", "- Ask before adding a dependency.", "",
    "## Backend", "- Ask before adding a dependency.", "", "## Notes", "Use pnpm for everything here.", "",
    "Use pnpm for everything here.", "",
])
WORK_LOG = "\n".join([
    "# This repo", "", "<work-log>", "<!-- DO NOT EDIT -->", "Keep a work log in `.worklog/` as you go.",
    "Only ever add a new file: never open, change or delete an earlier entry.", "</work-log>", "",
    "Use the staging database for local testing.", "<testing-notes>", "",
])


class FindingsTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        self.paths = Paths(self.root)
        self.ctx = make_context(self.root)
        (self.root / "src" / "pages" / "cart").mkdir(parents=True)

    def found(self, text: str, items=()) -> list:
        atomic_write_text(self.root / "CLAUDE.md", text)
        return findings(self.ctx, self.paths, list(items), FakeRedactor().redact)

    def said(self, text: str, items=()) -> list:
        return [said for _, said in self.found(text, items)]

    @needs_git
    def test_a_hand_written_line_that_names_a_path_that_is_gone(self):
        once_had(self.root, CHECKOUT_PAGE, "src/pages/old/a.tsx")
        text = SHOP + "Pages: src/pages/cart/ and src/pages/old/a.tsx, see docs/setup.md.\n"
        named = [STALE.format(3, "src/pages/checkout/"), STALE.format(4, "src/pages/old/a.tsx")]
        self.assertEqual(self.said(text), named)

    @needs_git
    def test_a_kept_rule_whose_paths_are_gone(self):
        once_had(self.root, CHECKOUT_PAGE)
        gone = make_item("R4", root=self.root, rule="Leave the checkout alone.", paths="src/pages/checkout/")
        there = make_item("R5", root=self.root, rule="Keep the cart fast.", paths="src/pages/cart/")
        self.assertEqual(self.said("# Shop\n", [make_item("R1"), gone, there]), [MISSING])

    @needs_git
    def test_a_kept_rule_on_a_path_git_never_had_or_ignores_is_not_called_gone(self):
        to_come = make_item("R4", root=self.root, rule="Keep the wishlist small.", paths="src/pages/wishlist/")
        built = make_item("R5", root=self.root, rule="Never edit the build output.", paths="dist/, src/gen/*.ts")
        both = make_item("R6", root=self.root, rule="Leave these alone.", paths="src/pages/checkout/, src/new/, dist/")
        outside = make_item("R7", root=self.root, rule="Leave the sibling alone.", paths="../sibling/src/")
        items = [to_come, built, both, outside]
        self.assertEqual(self.said("# Shop\n", items), [])
        once_had(self.root, CHECKOUT_PAGE, "dist/app.js", "src/gen/client.ts")
        atomic_write_text(self.root / ".gitignore", "dist/\nsrc/gen/\n")
        self.assertEqual(self.said("# Shop\n", items), [MISSING.replace("R4", "R6")])

    @needs_git
    def test_git_is_asked_once_for_the_paths_of_all_the_rules(self):
        once_had(self.root, CHECKOUT_PAGE, "lib/a.py")
        items = [make_item("R{}".format(number), paths="lib/, src/pages/checkout/") for number in range(1, 9)]
        with mock.patch("nsit.gitinfo.subprocess.run", wraps=subprocess.run) as run:
            self.assertEqual(len(self.found("# Shop\n", items)), 8)
        asked = [call[0][0][3:] for call in run.call_args_list]
        self.assertEqual(["log" in args for args in asked], [False, True, False])
        self.assertEqual(["check-ignore" in args for args in asked], [False, False, True])

    def test_a_hand_written_line_that_repeats_an_earlier_one(self):
        text = "\n".join([
            "- Use tabs for indentation.", "", "## Style guide here", "+ use tabs for indentation",
            "## Style guide here", "<!-- keep this one -->", "<!-- keep this one -->", "- Be kind", "- Be kind",
            "```sh", "make all the things", "```", "~~~", "make all the things", "~~~", "make all the things",
            "* Use tabs, for indentation!", "1. Use tabs for indentation.", "Mind the gap - use tabs for indentation",
            "<use-tabs-for-indentation>", "<use-tabs-for-indentation>", "",
        ])
        self.assertEqual(self.said(text), [REPEATS.format(4, 1), REPEATS.format(17, 1)])

    def test_table_rows_numbered_steps_and_a_long_fence_are_not_repeats(self):
        self.assertEqual(self.said(SERVICE), [REPEATS.format(38, 35), REPEATS.format(43, 41)])
        unclosed = "\n".join(["One two three.", FENCE, "One two three.", "~~~", "``", "One two three.", ""])
        self.assertEqual(self.said(unclosed), [])
        tildes = "\n".join(["One two three.", "~~~~", FENCE, "One two three.", "~~~", "~~~~~", "- One two three!", ""])
        self.assertEqual(self.said(tildes), [REPEATS.format(7, 1)])
        bare = "\n".join(["Folder | What it holds", "--- | ---", "api/ | the HTTP layer", ""] * 2 + ["1) One two three."] * 2)
        self.assertEqual(self.said(bare), [])

    def test_a_hand_written_line_close_to_a_kept_rule(self):
        commits = make_item("R2", rule="Write commit messages in English.")
        long_line = "Use `npm` with the token " + FakeRedactor.MARKER + " for installs " + "x" * 200
        text = "# Use pnpm, not npm\n- Use npm for installs.\n@use/pnpm/npm\n" + long_line + "\nTabs, not spaces.\n"
        text += "<pnpm-npm>\n</pnpm-npm>\n<npm:pnpm.v2>\n"
        quoted = ("Use 'npm' with the token [redacted] for installs " + "x" * 200)[:160]
        self.assertEqual(self.said(text, [commits, make_item("R1")]), [
            CLOSE.format(2, "R1", "- Use npm for installs."), CLOSE.format(4, "R1", quoted),
        ])

    def test_a_line_that_is_only_a_tag_is_never_close_to_a_rule(self):
        short = make_item("R1", rule="Keep the work log entries short.")
        earlier = make_item("R2", rule="Never edit an earlier work log entry.")
        notes = make_item("R3", rule="Notes about testing go in the PR description.")
        named = [CLOSE.format(5, "R1", "Keep a work log in '.worklog/' as you go.")]
        self.assertEqual(self.said(WORK_LOG, [short, earlier, notes]), named)

    @needs_git
    def test_the_kinds_come_in_one_order(self):
        once_had(self.root, CHECKOUT_PAGE)
        gone = make_item("R4", root=self.root, rule="Leave the checkout alone.", paths="src/pages/checkout/")
        text = "Leave the checkout alone, please.\n" + SHOP + "The checkout is in src/pages/checkout/.\n"
        self.assertEqual(self.said(text, [gone]), [
            STALE.format(4, "src/pages/checkout/"), STALE.format(5, "src/pages/checkout/"), MISSING,
            REPEATS.format(5, 4), CLOSE.format(1, "R4", "Leave the checkout alone, please."),
        ])

    @needs_git
    def test_lines_inside_the_plugins_block_are_never_named(self):
        once_had(self.root, CHECKOUT_PAGE)
        kept = make_item("R1", rule="Leave src/pages/checkout/ alone.")
        line = item_line(kept)
        text = "\n".join(["# Shop", "", SECTION_START, "## Agreed rules and lessons", "", line, line, SECTION_END, ""])
        self.assertEqual(self.found(text, [kept]), [])
        self.assertEqual(self.said(text + line + "\n", [kept]), [
            STALE.format(9, "src/pages/checkout/"), CLOSE.format(9, "R1", line[:160]),
        ])

    @needs_git
    def test_a_damaged_block_raises_nothing_at_all(self):
        once_had(self.root, CHECKOUT_PAGE)
        kept = make_item("R1", rule="Leave src/pages/checkout/ alone.", paths="src/pages/checkout/")
        text = "\n".join([SHOP, SECTION_START, item_line(kept), item_line(kept), ""])
        self.assertEqual(self.said(text, [kept]), [])
        repaired = [
            STALE.format(3, "src/pages/checkout/"), MISSING.replace("R4", "R1"),
            CLOSE.format(3, "R1", "The checkout is in src/pages/checkout/."),
        ]
        self.assertEqual(self.said(text + SECTION_END + "\n", [kept]), repaired)
        atomic_write_text(self.root / ".claude" / "CLAUDE.md", "# Shop\n" + SECTION_END + "\n")
        self.assertEqual(self.said(text + SECTION_END + "\n", [kept]), [])

    @needs_git
    def test_a_key_stands_for_the_line_whatever_its_number_and_holds_none_of_its_text(self):
        once_had(self.root, CHECKOUT_PAGE, "lib/a.py")
        (key, _), = self.found(SHOP)
        self.assertRegex(key, r"^[0-9a-f]{16}$")
        self.assertEqual([key for key, _ in self.found("\n\n" + SHOP)], [key])
        self.assertNotEqual([key for key, _ in self.found(SHOP.replace("is in", "lives in"))], [key])
        twice = SHOP + "- one two three\n- one two three\n"
        keys = [key for key, _ in self.found(twice, [make_item("R4", paths="lib/")])]
        self.assertEqual(len(set(keys + [key])), 3)

    def test_a_claude_md_that_is_missing_or_a_folder_has_no_lines(self):
        self.assertEqual(findings(self.ctx, self.paths, [], FakeRedactor().redact), [])
        (self.root / "CLAUDE.md").mkdir()
        self.assertEqual(findings(self.ctx, self.paths, [], FakeRedactor().redact), [])

    def test_only_the_newest_keys_are_kept(self):
        asked = Asked(self.paths)
        asked.add(["k{}".format(number) for number in range(499)])
        asked.add(["new1", "new2"])
        self.assertEqual((len(asked.keys()), asked.keys()[0], asked.keys()[-2:]), (500, "k1", ["new1", "new2"]))
        for text in ("", "{ broken", "[]", '{"asked": "k1"}', '{"asked": [1, null]}'):
            atomic_write_text(self.paths.tidy_file, text)
            self.assertEqual(asked.keys(), [], text)

    @needs_git
    def test_new_findings_are_handed_out_once(self):
        once_had(self.root, CHECKOUT_PAGE)
        atomic_write_text(self.root / "CLAUDE.md", SHOP)
        self.assertEqual(new_findings(self.ctx, self.paths, 5), [STALE.format(3, "src/pages/checkout/")])
        self.assertEqual(new_findings(self.ctx, self.paths, 5), [])
        self.assertEqual(read_text(self.paths.gitignore), "state/\n")


@needs_git
class StopTidyTest(HookFlowTestCase):
    def setUp(self):
        super().setUp()
        (self.root / "src" / "pages" / "cart").mkdir(parents=True)
        once_had(self.root, CHECKOUT_PAGE)

    def stop(self, session: str = "s1", active: bool = False) -> str:
        return self.hook("Stop", {"session_id": session, "stop_hook_active": active})

    def tidy(self, *found: str) -> str:
        return "\n".join((TIDY_REASON,) + tuple("- " + said for said in found))

    def test_a_finding_is_raised_once_and_never_again(self):
        atomic_write_text(self.claude_md, SHOP)
        self.assertEqual(self.stop(active=True), "")
        self.assertFalse(self.paths.data_dir.exists())
        self.assertEqual(self.stop(), block(self.tidy(STALE.format(3, "src/pages/checkout/"))))
        self.assertEqual((self.stop(), self.stop("s2")), ("", ""))
        state = read_text(self.paths.tidy_file)
        self.assertRegex(state, r'^\{"asked": \["[0-9a-f]{16}"\]\}\n$')
        self.assertEqual(self.paths.rel(self.paths.tidy_file), ".claude/never-say-it-twice/state/tidy.json")
        self.assertEqual(read_text(self.paths.gitignore), "state/\n")

    def test_a_changed_line_is_a_new_finding(self):
        atomic_write_text(self.claude_md, SHOP)
        self.stop()
        atomic_write_text(self.claude_md, "\n" + SHOP)
        self.assertEqual(self.stop("s2"), "")
        atomic_write_text(self.claude_md, SHOP.replace("is in", "lives in"))
        self.assertEqual(self.stop("s2"), block(self.tidy(STALE.format(3, "src/pages/checkout/"))))

    def test_at_most_five_are_raised_per_stop(self):
        once_had(self.root, *("src/old{}.ts".format(number) for number in range(1, 8)))
        atomic_write_text(self.claude_md, "".join("Page {0}: src/old{0}.ts\n".format(number) for number in range(1, 8)))
        named = [STALE.format(number, "src/old{}.ts".format(number)) for number in range(1, 8)]
        self.assertEqual(self.stop(), block(self.tidy(*named[:5])))
        self.assertEqual(self.stop(active=True), "")
        self.assertEqual(self.stop(), block(self.tidy(*named[5:])))
        self.assertEqual(self.stop(), "")

    def test_nothing_is_raised_or_written_when_all_is_fine(self):
        atomic_write_text(self.claude_md, "# Shop\n\nPages are in src/pages/cart/.\n- Tabs, not spaces.\n")
        self.assertEqual(self.stop(), "")
        self.assertFalse(self.paths.data_dir.exists())
        self.remember(PNPM)
        self.assertEqual(self.stop(), "")
        self.assertFalse(self.paths.tidy_file.exists())

    def test_a_flag_and_findings_come_in_one_block(self):
        self.remember(CHECKOUT)
        atomic_write_text(self.claude_md, "- Leave the checkout alone for now.\n" + read_text(self.claude_md))
        self.hook("UserPromptSubmit", {"session_id": "s1", "prompt": STATED})
        close = CLOSE.format(1, "R1", "- Leave the checkout alone for now.")
        self.assertEqual(self.stop(), block(STOP_REASON, self.tidy(MISSING.replace("R4", "R1"), close)))
        self.assertEqual(self.stop(), "")
        self.assertFalse(self.paths.pending_file.exists())

    def test_a_rule_saved_for_a_path_not_there_yet_is_not_raised_at_stop(self):
        self.remember(WISHLIST)
        self.remember("rule: Number every migration\nwhy: they run in order\npaths: db/migrations/")
        self.assertEqual((self.stop(), self.stop("s2")), ("", ""))
        self.assertFalse(self.paths.tidy_file.exists())
        self.assertEqual([item["id"] for item in self.memory()["items"]], ["R1", "R2"])

    def test_a_rule_on_a_build_folder_git_ignores_is_not_raised_at_stop(self):
        atomic_write_text(self.root / ".gitignore", "gen/\nout/\n")
        self.remember(GENERATED)
        self.assertEqual(self.stop(), "")
        atomic_write_text(self.root / "out" / "main.js", "x\n")
        self.remember(GENERATED.replace("gen/", "out/") + "\nnew: yes", "s2")
        shutil.rmtree(self.root / "out")
        self.assertEqual((self.stop("s2"), self.stop("s3")), ("", ""))
        self.assertFalse(self.paths.tidy_file.exists())
        self.assertEqual([item["applies_to"]["paths"] for item in self.memory()["items"]], [["gen/**"], ["out/**"]])

    def test_a_rule_whose_folder_was_committed_and_removed_is_raised_at_stop(self):
        committed(self.root, "src/pages/account/index.tsx")
        self.remember("rule: Leave the account pages alone\nwhy: they are audited\npaths: src/pages/account/")
        self.assertEqual(self.stop(), "")
        (self.root / "src" / "pages" / "account").rename(self.root / "src" / "pages" / "profile")
        gone = MISSING.replace("R4", "R1").replace("checkout", "account")
        self.assertEqual((self.stop(), self.stop()), (block(self.tidy(gone)), ""))

    def test_a_project_without_git_gets_no_finding_about_a_path(self):
        shutil.rmtree(self.root / ".git")
        atomic_write_text(self.claude_md, SHOP + "- one two three\n- one two three\n")
        self.remember(CHECKOUT)
        self.assertEqual(self.stop(), block(self.tidy(REPEATS.format(5, 4))))

    def test_session_start_leaves_stale_lines_and_paths_to_stop(self):
        atomic_write_text(self.claude_md, SHOP)
        self.assertEqual(self.context("s1"), NO_RULES + "\n" + PROTOCOL)
        self.remember(CHECKOUT)
        lines = self.context("s2").split("\n")
        self.assertTrue(lines[0].startswith("never-say-it-twice keeps 1 rule for this project: 1 in .claude/rules/"))
        self.assertEqual(lines[1:], PROTOCOL.split("\n"))

    def test_a_claude_md_that_cannot_be_read_does_not_break_stop(self):
        self.claude_md.mkdir()
        self.hook("UserPromptSubmit", {"session_id": "s1", "prompt": STATED})
        self.assertEqual(self.stop(), block(STOP_REASON))
        self.assertFalse(self.paths.errors_log.exists())

    @unittest.skipIf(os.geteuid() == 0, "root can read everything")
    def test_a_claude_md_without_read_permission_does_not_break_stop(self):
        atomic_write_text(self.claude_md, SHOP)
        os.chmod(self.claude_md, 0o000)
        self.addCleanup(os.chmod, self.claude_md, 0o644)
        self.assertEqual(self.stop(), "")

    def test_an_error_is_logged_and_the_flags_are_still_asked_about(self):
        atomic_write_text(self.claude_md, SHOP)
        self.paths.tidy_file.mkdir(parents=True)
        self.hook("UserPromptSubmit", {"session_id": "s1", "prompt": STATED})
        self.assertEqual(self.stop(), block(STOP_REASON))
        self.assertIn(" Stop ", read_text(self.paths.errors_log))
        self.assertEqual(self.stop(), "")

    def test_a_memory_file_that_cannot_be_read_still_gets_its_lines_checked(self):
        atomic_write_text(self.claude_md, SHOP)
        atomic_write_text(self.paths.memory_file, "{ broken")
        self.assertEqual(self.stop(), block(self.tidy(STALE.format(3, "src/pages/checkout/"))))
        self.assertFalse(self.paths.errors_log.exists())


if __name__ == "__main__":
    unittest.main()
