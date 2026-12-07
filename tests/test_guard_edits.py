from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

from nsit.guard import broken_rules
from nsit.shellwords import QUOTED_OPERATOR, segments
from tests.support import temp_root
from tests.test_guard import GuardTestCase, bash, edit, rule

GEN = "edit src/gen/**"


class ReadOnlyTest(GuardTestCase):
    def test_reading_from_a_folder_with_an_edit_ban_is_not_an_edit(self):
        for command in (
            "cp src/gen/a.js /tmp/a.bak", "cp -r src/gen /tmp/gen-copy", "cp src/gen/a.js src/other/a.js",
            "tee /tmp/copy.md < src/gen/index.md", "wc -l < src/gen/a.js", "sort < src/gen/a.js > /tmp/sorted",
            'git log --grep "checkout" -- src/gen/a.js', "git log --grep rm src/gen/a.js",
            "git show restore src/gen/a.js", "git stash push -- src/gen/a.js", "git checkout src/gen/update-readme",
            "git checkout -b src/gen/fix-typos", "git checkout -B src/gen/fix-typos", "git switch src/gen/fix-typos",
        ):
            self.assertAllowed(bash(command), GEN)

    def test_what_changes_the_folder_is_still_stopped(self):
        for command in (
            "cp /tmp/x.js src/gen/a.js", "cp -r /tmp/gen src/gen", "mv src/gen/a.js /tmp/a.js",
            "mv /tmp/a.js src/gen/a.js", "sort < /tmp/x > src/gen/sorted", "tee src/gen/a.js < /tmp/x",
            "git checkout -- src/gen/a.js", "git checkout HEAD~1 -- src/gen/a.js", "git -C . rm src/gen/a.js",
            "git --no-pager restore src/gen/a.js",
            "xargs rm -f src/gen/a.js < list.txt", "ls | xargs -I {} rm src/gen/{}", "timeout 5 rm src/gen/a.js",
            "for f in a b; do rm src/gen/$f.js; done", "if [ -f src/gen/a.js ]; then rm src/gen/a.js; fi",
            "rm -f \\\n  src/gen/a.js", "sed -i '' 's/a/b/' \\\n  src/gen/a.js", "bash -c 'echo x > src/gen/a.js'",
        ):
            self.assertBreaks(bash(command), GEN)

    def test_unstaging_a_file_is_no_edit(self):
        for command in (
            "git restore --staged src/gen/a.js", "git restore -S src/gen/a.js", "git restore --staged -- src/gen/a.js",
            "git -C . restore --staged src/gen", "git rm --cached src/gen/a.js", "git rm -r --cached src/gen",
            "git reset HEAD src/gen/a.js",
        ):
            self.assertAllowed(bash(command), GEN)
        for command in (
            "git restore src/gen/a.js", "git restore --staged --worktree src/gen/a.js", "git rm src/gen/a.js",
            "git restore -S -W src/gen/a.js", "git restore --source HEAD~1 src/gen/a.js", "git rm -f src/gen/a.js",
            "git restore --staged src/gen/a.js && rm src/gen/a.js",
        ):
            self.assertBreaks(bash(command), GEN)

    def test_a_quoted_operator_is_text_and_no_redirect(self):
        self.assertEqual(
            segments('grep ";" a.txt && echo "|" \\> b'),
            [["grep", QUOTED_OPERATOR, "a.txt"], ["echo", QUOTED_OPERATOR, QUOTED_OPERATOR, "b"]],
        )
        for command in (
            'grep -n ">" src/gen/a.js', "grep -c '>' src/gen/a.js", 'grep -c ">>" src/gen/a.js',
            "awk -F '|' '{print $2}' src/gen/a.js", "grep -n 'a > b' src/gen/a.js", 'grep "&&" src/gen/a.js',
            "echo \\> src/gen/a.js",
        ):
            self.assertAllowed(bash(command), GEN)
        for command in (
            'echo ">" > src/gen/a.js', 'grep ">" x.js > src/gen/a.js', "echo ';' ; rm src/gen/a.js",
            'echo "|" | tee src/gen/a.js',
        ):
            self.assertBreaks(bash(command), GEN)


class OnDiskTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        self.file = self.root / "src" / "gen" / "a.js"
        self.file.parent.mkdir(parents=True)
        self.file.write_text("x\n", encoding="utf-8")

    def broken(self, payload: dict, forbid: str = GEN, root: object = None) -> bool:
        folder = str(root or self.root)
        return bool(broken_rules(dict(payload, cwd=folder), [rule("R1", forbid)], folder))

    def test_git_checkout_counts_a_file_on_disk_and_not_a_branch(self):
        self.assertTrue(self.broken(bash("git checkout src/gen/a.js")))
        self.assertTrue(self.broken(bash("git checkout main src/gen/a.js")))
        self.assertTrue(self.broken(bash("git checkout src/gen")))
        self.assertFalse(self.broken(bash("git checkout src/gen/update-readme")))
        self.assertFalse(self.broken(bash("git checkout -b src/gen/a.js")))

    def test_an_edit_through_a_link_into_the_folder_is_stopped(self):
        os.symlink("src/gen", self.root / "generated")
        os.symlink(self.root / "src", self.root / "source")
        for payload in (
            edit(str(self.root / "generated" / "a.js")), edit("generated/new.js", "Write"), edit("source/gen/a.js"),
            bash("rm generated/a.js"), bash("echo x > source/gen/a.js"),
        ):
            self.assertTrue(self.broken(payload), payload)
        self.assertFalse(self.broken(edit("source/other.js")))
        self.assertFalse(self.broken(bash("cat generated/a.js")))

    def test_a_link_inside_the_folder_is_still_part_of_the_folder(self):
        os.symlink(temp_root(self), self.root / "src" / "gen" / "out")
        self.assertTrue(self.broken(bash("rm src/gen/out")))
        self.assertTrue(self.broken(edit("src/gen/out/a.js")))

    def test_the_project_folder_under_another_name_is_the_same_folder(self):
        alias = temp_root(self) / "alias"
        os.symlink(self.root, alias)
        self.assertTrue(self.broken(edit(str(alias / "src" / "gen" / "a.js"))))
        self.assertTrue(self.broken(edit(str(self.file)), root=alias))
        self.assertTrue(self.broken(edit(str(alias / "src" / "gen" / "a.js")), root=alias))
        self.assertTrue(self.broken(bash("rm src/gen/a.js"), root=alias))
        self.assertFalse(self.broken(edit(str(alias / "src" / "other.js"))))

    def test_an_absolute_forbid_pattern_inside_the_project_is_read_from_the_project(self):
        alias = temp_root(self) / "alias"
        os.symlink(self.root, alias)
        for typed_with, root in ((self.root, self.root), (alias, alias), (self.root, alias)):
            typed = "edit {}/src/gen/**".format(typed_with)
            self.assertTrue(self.broken(edit(str(self.file)), typed, root))
            self.assertTrue(self.broken(edit("src/gen/a.js"), typed, root))
            self.assertTrue(self.broken(bash("rm src/gen/a.js"), typed, root))
            self.assertFalse(self.broken(edit("src/other.js"), typed, root))
        self.assertFalse(self.broken(edit(str(self.file)), "edit /elsewhere/src/gen/**"))

    def test_a_path_typed_with_tilde_or_home_is_inside_the_project(self):
        inside = "/{}/src/gen/a.js".format(self.root.name)
        with mock.patch.dict(os.environ, {"HOME": str(self.root.parent)}):
            for home in ("~", "$HOME", "${HOME}"):
                self.assertTrue(self.broken(bash("rm " + home + inside)), home)
                self.assertTrue(self.broken(bash("echo x > " + home + inside)), home)
                self.assertFalse(self.broken(bash("rm {}/elsewhere/src/gen/a.js".format(home))), home)
                self.assertFalse(self.broken(bash("cat " + home + inside)), home)
            self.assertTrue(self.broken(bash('rm "$HOME{}"'.format(inside))))
            self.assertFalse(self.broken(bash("rm $HOMEWORK" + inside)))
            self.assertFalse(self.broken(bash("rm ~other" + inside)))

    def test_a_path_typed_with_the_working_folder_is_read_from_it(self):
        for command in (
            "echo x > $PWD/src/gen/a.js", 'echo x > "$(pwd)/src/gen/a.js"', "rm ${PWD}/src/gen/a.js",
            "rm $(pwd)/src/gen/a.js", "rm `pwd`/src/gen/a.js", 'sed -i "" s/a/b/ "$PWD/src/gen/a.js"',
        ):
            self.assertTrue(self.broken(bash(command)), command)
        in_the_folder = bash("rm $PWD/a.js", cwd=str(self.file.parent))
        self.assertEqual(len(broken_rules(in_the_folder, [rule("R1", GEN)], str(self.root))), 1)
        for command in ("cat $PWD/src/gen/a.js", "rm $PWD/src/other.js", "rm $PWDX/src/gen/a.js", "echo $PWD > /tmp/x"):
            self.assertFalse(self.broken(bash(command)), command)

    def test_a_path_that_cannot_be_resolved_is_compared_as_typed(self):
        self.assertTrue(self.broken(edit("src/gen/a\0.js")))
        self.assertTrue(self.broken(bash("rm src/gen/a.js 'b\0'")))

    @unittest.skipUnless(sys.platform == "darwin", "only macOS takes another letter case for the same file")
    def test_on_macos_another_letter_case_is_the_same_path(self):
        self.assertTrue(self.broken(edit(str(self.root / "SRC" / "Gen" / "a.js"))))
        self.assertTrue(self.broken(bash("rm SRC/GEN/a.js")))
        self.assertTrue(self.broken(edit("src/gen/a.js"), "edit SRC/Gen/**"))
        self.assertTrue(self.broken(edit(str(self.file).upper())))
        self.assertFalse(self.broken(edit("SRC/other.js")))

    @unittest.skipIf(sys.platform == "darwin", "macOS takes another letter case for the same file")
    def test_elsewhere_another_letter_case_is_another_path(self):
        self.assertFalse(self.broken(edit("SRC/Gen/a.js")))


if __name__ == "__main__":
    unittest.main()
