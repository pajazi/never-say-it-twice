from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from nsit.fsio import atomic_write_text
from nsit.gitinfo import GitInfo
from nsit.stale import MAX_ASKED, gone_paths, stale_paths
from tests.support import commit, git, git_repo, needs_git, temp_root

SHOP = "# Shop\n\nThe checkout is in src/pages/checkout/.\nSetup: see `docs/setup.md`, then (docs/guide.md).\n"
README = """# Shop

## Commands
- Run `npm run build/test` through `make ci/all`.
- Tests live in src/api/__tests__ and run with vitest.

## Conventions
- New features go in src/features/<name>/index.ts (create the folder).
- Name components like src/components/Button/Button.tsx.
- Never commit public/private key pairs.
- Keep the client/server boundary thin, and keep docs/tests in sync.
- For local settings copy config/default.json to config/local.json.
- The old importer is at app/importers/legacy_csv.rb.
- Deploys are in .github/workflows/deploy.yml.
- Use src/utils for helpers and/or shared code.
- Input/output types live in src/types.ts.
- Read/write access is checked in src/api/auth.ts.
- We use a src/test split per package.
- See docs/adr/0003-queue.md for the queue decision (to be written).

```ts
import { db } from "src/server/db";
```
"""
IN_THE_PROJECT = (
    "src/api/auth.ts", "src/api/__tests__/a.test.ts", "src/types.ts", "src/utils/a.ts", "public/index.html",
    "client/main.ts", "docs/readme.md", "build/keep.txt", "config/default.json", "app/models/a.rb",
    ".github/workflows/ci.yml", "tests/a.test.ts", "server/a.ts", "private/a.txt",
)


def committed(root: Path, *names: str) -> None:
    """Commits the named files, in a new repository when root is none yet."""
    if not (root / ".git").exists():
        git_repo(root)
    for name in names:
        atomic_write_text(root / name, "x\n")
    git(root, "add", "--", *names)
    commit(root, "add " + names[0])


def once_had(root: Path, *names: str) -> None:
    """Commits the named files and their removal: git had them once and the project has them no more."""
    committed(root, *names)
    git(root, "rm", "-q", "--", *names)
    commit(root, "remove " + names[0])


@needs_git
class StalePathsTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        (self.root / "src" / "pages" / "cart").mkdir(parents=True)
        atomic_write_text(self.root / "docs" / "guide.md", "x\n")

    def found(self, text: str):
        return stale_paths(text, GitInfo(self.root))

    def test_a_path_that_exists_gives_nothing(self):
        committed(self.root, "docs/guide.md", "src/pages/cart/index.tsx")
        self.assertEqual(self.found("Pages are in src/pages/cart/, the guide is docs/guide.md. See ./src/pages.\n"), [])

    def test_a_path_whose_first_segment_is_not_in_the_project_gives_nothing(self):
        once_had(self.root, "infra/terraform/main.tf", "@shop/ui/button")
        self.assertEqual(self.found("Deploys go through infra/terraform/main.tf and @shop/ui/button.\n"), [])

    def test_a_removed_folder_and_a_removed_file_give_their_lines(self):
        once_had(self.root, "src/pages/checkout/index.tsx", "docs/setup.md")
        self.assertEqual(self.found(SHOP), [(3, "src/pages/checkout/"), (4, "docs/setup.md")])

    def test_a_path_git_never_had_is_not_named(self):
        committed(self.root, *IN_THE_PROJECT)
        once_had(self.root, "app/importers/legacy_csv.rb")
        committed(self.root, ".github/workflows/deploy.yml")
        git(self.root, "mv", ".github/workflows/deploy.yml", ".github/workflows/release.yml")
        named = [(13, "app/importers/legacy_csv.rb"), (14, ".github/workflows/deploy.yml")]
        self.assertEqual(self.found(README), named)

    def test_a_file_moved_without_git_is_named_too(self):
        committed(self.root, "docs/setup.md")
        (self.root / "docs" / "setup.md").rename(self.root / "docs" / "install.md")
        self.assertEqual(self.found(SHOP), [(4, "docs/setup.md")])

    def test_a_path_only_another_branch_has_is_not_named(self):
        git_repo(self.root)
        git(self.root, "checkout", "-q", "-b", "redesign")
        committed(self.root, "src/pages/checkout/index.tsx", "docs/setup.md")
        git(self.root, "checkout", "-q", "main")
        self.assertEqual(self.found(SHOP), [])
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge redesign", "redesign")
        git(self.root, "rm", "-q", "docs/setup.md")
        self.assertEqual(self.found(SHOP), [(4, "docs/setup.md")])

    def test_without_git_or_before_the_first_commit_nothing_is_named(self):
        self.assertEqual(self.found(SHOP), [])
        git(self.root, "init", "-q")
        self.assertEqual(self.found(SHOP), [])
        atomic_write_text(self.root / "docs" / "setup.md", "x\n")
        git(self.root, "add", "docs/setup.md")
        (self.root / "docs" / "setup.md").unlink()
        self.assertEqual(self.found(SHOP), [])

    def test_the_project_may_be_a_folder_inside_the_repository(self):
        once_had(self.root, "src/pages/checkout/index.tsx", "docs/setup.md", "shop/docs/setup.md", "shop/src/old.ts")
        atomic_write_text(self.root / "shop" / "docs" / "guide.md", "x\n")
        (self.root / "shop" / "src").mkdir()
        text = SHOP + "Was src/old.ts.\n"
        self.assertEqual(stale_paths(text, GitInfo(self.root / "shop")), [(4, "docs/setup.md"), (5, "src/old.ts")])

    def test_urls_slashed_words_and_dates_give_nothing(self):
        once_had(self.root, "src/pages/checkout/index.tsx", "docs/setup.md")
        text = "\n".join([
            "See https://example.com/src/pages/checkout and http://localhost:3000/docs/setup.md.",
            "Tabs and/or spaces since 12/05, read/write access, src.example.com/docs/setup.md",
        ])
        self.assertEqual(self.found(text), [])

    def test_absolute_paths_and_paths_that_leave_the_project_are_skipped(self):
        once_had(self.root, "src/pages/checkout/index.tsx", "src/old/a.ts", "docs/old.md")
        text = "Never touch /src/pages/checkout, ~/src/old, ../src/pages/checkout or src/../docs/old.md.\n"
        self.assertEqual(self.found(text), [])

    def test_a_glob_is_checked_by_its_folder(self):
        once_had(self.root, "src/gen/a.ts")
        text = "Generated: src/gen/**, src/pages/**/*.tsx, src/pages/cart/*.tsx, src/pages/ca*.\nAlso src/gen/*.ts.\n"
        self.assertEqual(self.found(text), [(1, "src/gen/"), (2, "src/gen/")])

    def test_a_path_git_ignores_is_not_named(self):
        text = "Client: src/generated/client.ts, settings in docs/local.json.\nBuilt to docs/dist/app.js; was src/old/a.ts.\n"
        every = [(1, "src/generated/client.ts"), (1, "docs/local.json"), (2, "docs/dist/app.js"), (2, "src/old/a.ts")]
        once_had(self.root, *(path for _, path in every))
        self.assertEqual(self.found(text), every)
        atomic_write_text(self.root / ".gitignore", "src/generated/\ndocs/local.json\ndist/\n")
        self.assertEqual(self.found(text), [(2, "src/old/a.ts")])

    def test_a_tracked_file_that_git_ignores_is_not_named(self):
        committed(self.root, "docs/dist/app.js")
        (self.root / "docs" / "dist" / "app.js").unlink()
        self.assertEqual(self.found("Built to docs/dist/app.js.\n"), [(1, "docs/dist/app.js")])
        atomic_write_text(self.root / ".gitignore", "dist/\n")
        self.assertEqual(self.found("Built to docs/dist/app.js.\n"), [])

    def test_each_line_and_path_is_named_once(self):
        once_had(self.root, "src/old/a.ts")
        self.assertEqual(self.found("src/old/a.ts, src/old/a.ts and ./src/old/a.ts.\n"), [(1, "src/old/a.ts")])

    def test_only_the_first_paths_are_asked_about(self):
        once_had(self.root, "src/old/a.ts")
        never = ["src/never{}.ts".format(number) for number in range(MAX_ASKED)]
        self.assertEqual(self.found(" ".join(never + ["src/old/a.ts"])), [])
        self.assertEqual(self.found(" ".join(never[1:] + ["src/old/a.ts"])), [(1, "src/old/a.ts")])
        self.assertEqual(gone_paths(never + ["src/old/a.ts"], GitInfo(self.root)), set())

    def test_nothing_is_asked_when_no_path_is_missing(self):
        with mock.patch("nsit.gitinfo.subprocess.run") as run:
            self.assertEqual(self.found("The guide is docs/guide.md, see and/or https://example.com/a/b.\n"), [])
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
