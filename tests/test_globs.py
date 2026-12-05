from __future__ import annotations

import unittest

from nsit.globs import folder_globs, missing_paths
from tests.support import temp_root


class GlobsTestCase(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        for folder in ("src/pages/checkout", "app/[locale]/checkout", "pages/blog", "docs"):
            (self.root / folder).mkdir(parents=True)
        for name in ("Makefile", "pages/blog/[slug].tsx", "docs/a*b.md"):
            (self.root / name).write_text("x\n", encoding="utf-8")


class FolderGlobsTest(GlobsTestCase):
    def check(self, paths, globs):
        self.assertEqual(folder_globs(paths, self.root), globs)

    def test_a_folder_that_exists_covers_its_files(self):
        self.check(["src/pages/checkout", "src/pages/checkout/**", "docs"], ["src/pages/checkout/**", "docs/**"])

    def test_a_file_stays_a_file(self):
        self.check(["Makefile", "src/pages/checkout/index.ts"], ["Makefile", "src/pages/checkout/index.ts"])

    def test_brackets_of_a_path_that_exists_are_escaped(self):
        self.check(["app/[locale]/checkout", "app/[locale]/checkout/**"], ["app/\\[locale]/checkout/**"])
        self.check(["app/[locale]", "pages/blog/[slug].tsx"], ["app/\\[locale]/**", "pages/blog/\\[slug].tsx"])

    def test_what_is_not_there_is_left_as_written(self):
        paths = ["app/[id]/new/**", "build/clients", "src/[abc]*.ts", "src/**/*.{ts,tsx}", "*.md", "docs/a*.md"]
        self.check(paths, paths)

    def test_a_name_too_long_for_the_file_system_is_not_there(self):
        paths = ["src/" + "x" * 600, "y" * 600 + "/**"]
        self.check(paths, paths)
        self.assertEqual(missing_paths(paths, self.root), paths)

    def test_paths_outside_the_project_are_left_as_written(self):
        paths = [str(self.root), "/etc", "../" + self.root.name + "/docs"]
        self.check(paths, paths)


class MissingPathsTest(GlobsTestCase):
    def test_globs_whose_fixed_part_exists_are_not_missing(self):
        globs = ["src/pages/checkout/**", "Makefile", "docs/*.md", "*.md", "**/*.ts", "src/pa*/x", "app/\\[locale]/checkout/**",
                 "pages/blog/\\[slug].tsx", "app/[id]/new/**", "src/{pages,lib}/**"]
        self.assertEqual(missing_paths(globs, self.root), [])

    def test_globs_whose_fixed_part_is_not_there_are_missing(self):
        globs = ["src/checkout/**", "lib/**/*.js", "Dockerfile", "src/pages/cart/*.ts", "/nowhere/else/**", "app/\\[lang]/**"]
        self.assertEqual(missing_paths(globs + ["docs/**"], self.root), globs)


if __name__ == "__main__":
    unittest.main()
