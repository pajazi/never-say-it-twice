from __future__ import annotations

import shutil
import unittest

from nsit.fsio import atomic_write_text
from nsit.stale import stale_paths
from tests.support import HookFlowTestCase, temp_root
from tests.test_hook_flow import NO_RULES, PNPM, PROTOCOL

STALE = (
    "These lines of CLAUDE.md name a path that is not in the project any more; tell the user and propose the fix (the"
    " new path, or removing the line; a line that ends in an id such as [R2] is changed with nsit: record it again with"
    " replaces: <id>, or nsit end <id> <reason>):"
)
SHOP = "# Shop\n\nThe checkout is in src/pages/checkout/.\nSetup: see `docs/setup.md`, then (docs/guide.md).\n"


class StalePathsTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        (self.root / "src" / "pages" / "cart").mkdir(parents=True)
        atomic_write_text(self.root / "docs" / "guide.md", "x\n")

    def found(self, text: str):
        return stale_paths(text, self.root)

    def test_a_path_that_exists_gives_nothing(self):
        self.assertEqual(self.found("Pages are in src/pages/cart/, the guide is docs/guide.md. See ./src/pages.\n"), [])

    def test_a_path_whose_first_segment_is_not_in_the_project_gives_nothing(self):
        self.assertEqual(self.found("Deploys go through infra/terraform/main.tf and @shop/ui/button.\n"), [])

    def test_a_moved_folder_and_a_moved_file_give_their_lines(self):
        self.assertEqual(self.found(SHOP), [(3, "src/pages/checkout/"), (4, "docs/setup.md")])

    def test_urls_slashed_words_and_dates_give_nothing(self):
        text = "\n".join([
            "See https://example.com/src/pages/checkout and http://localhost:3000/docs/setup.md.",
            "Tabs and/or spaces since 12/05, read/write access, src.example.com/docs/setup.md",
        ])
        self.assertEqual(self.found(text), [])

    def test_absolute_paths_and_paths_that_leave_the_project_are_skipped(self):
        text = "Never touch /src/pages/checkout, ~/src/old, ../src/pages/checkout or src/../docs/old.md.\n"
        self.assertEqual(self.found(text), [])

    def test_a_glob_is_checked_by_its_folder(self):
        text = "Generated: src/gen/**, src/pages/**/*.tsx, src/pages/cart/*.tsx, src/pages/ca*.\nAlso src/gen/*.ts.\n"
        self.assertEqual(self.found(text), [(1, "src/gen/"), (2, "src/gen/")])

    def test_each_line_and_path_is_named_once(self):
        self.assertEqual(self.found("src/old/a.ts, src/old/a.ts and ./src/old/a.ts.\n"), [(1, "src/old/a.ts")])


class SessionStartStaleTest(HookFlowTestCase):
    def test_the_line_appears_with_a_path_that_is_gone_and_not_without(self):
        (self.root / "src" / "pages" / "checkout").mkdir(parents=True)
        atomic_write_text(self.root / "docs" / "setup.md", "x\n")
        atomic_write_text(self.root / "docs" / "guide.md", "x\n")
        atomic_write_text(self.claude_md, SHOP)
        self.assertEqual(self.context("s1"), NO_RULES + "\n" + PROTOCOL)
        shutil.rmtree(self.root / "src" / "pages" / "checkout")
        (self.root / "docs" / "setup.md").unlink()
        named = " line 3 (src/pages/checkout/). line 4 (docs/setup.md)."
        self.assertEqual(self.context("s2"), "\n".join([NO_RULES, STALE + named, PROTOCOL]))
        self.assertFalse(self.paths.data_dir.exists())

    def test_it_follows_the_other_notes_and_names_at_most_five(self):
        (self.root / "src").mkdir()
        atomic_write_text(self.claude_md, "".join("Page {0}: src/old{0}.ts\n".format(number) for number in range(1, 8)))
        self.remember(PNPM)
        lines = self.context("s2").split("\n")
        named = " ".join("line {0} (src/old{0}.ts).".format(number) for number in range(1, 6))
        self.assertTrue(lines[0].startswith("never-say-it-twice keeps 1 rule for this project"), lines[0])
        self.assertEqual(lines[1], STALE + " " + named)

    def test_a_claude_md_that_is_a_folder_is_left_alone(self):
        self.claude_md.mkdir()
        self.assertEqual(self.context("s1"), NO_RULES + "\n" + PROTOCOL)
        self.assertFalse(self.paths.errors_log.exists())


if __name__ == "__main__":
    unittest.main()
