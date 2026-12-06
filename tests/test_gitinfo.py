from __future__ import annotations

import os
import subprocess
import unittest
from datetime import datetime, timezone
from unittest import mock

from nsit.gitinfo import GitInfo
from tests.support import commit, git, git_repo, needs_git, temp_root


def answers(info: GitInfo) -> list:
    return [
        info.resolve("main"), info.is_ancestor("main", "HEAD"), info.commit_time("main"), info.current_branch(),
        info.tag_exists("v1.0"),
    ]


NOTHING = [None, None, None, None, False]


class NoAnswerTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)

    def test_a_folder_that_is_not_a_repository(self):
        self.assertEqual(answers(GitInfo(self.root)), NOTHING)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_a_folder_that_does_not_exist(self):
        self.assertEqual(answers(GitInfo(self.root / "nowhere")), NOTHING)

    def test_a_machine_without_git(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.root)}):
            self.assertEqual(answers(GitInfo(self.root)), NOTHING)

    def test_after_a_timeout_git_is_not_called_again(self):
        late = subprocess.TimeoutExpired("git", 3)
        with mock.patch("nsit.gitinfo.subprocess.run", side_effect=late) as run:
            self.assertEqual(answers(GitInfo(self.root)), NOTHING)
        self.assertEqual(run.call_count, 1)

    def test_how_git_is_called(self):
        done = subprocess.CompletedProcess([], 0, b"\n")
        with mock.patch("nsit.gitinfo.subprocess.run", return_value=done) as run:
            GitInfo(self.root).current_branch()
        command, options = run.call_args[0][0], run.call_args[1]
        self.assertEqual(command, ["git", "-C", str(self.root), "symbolic-ref", "--quiet", "--short", "HEAD"])
        self.assertEqual((options["timeout"], options["stderr"]), (3, subprocess.DEVNULL))
        self.assertEqual(options["env"]["GIT_OPTIONAL_LOCKS"], "0")


@needs_git
class RepositoryTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        git_repo(self.root)
        self.first = git(self.root, "rev-parse", "HEAD")
        git(self.root, "checkout", "-q", "-b", "redesign")
        self.second = commit(self.root, "redesign the checkout", when="2026-12-05T11:00:00Z")
        self.info = GitInfo(self.root)

    def test_resolve(self):
        self.assertEqual(self.info.resolve("main"), self.first)
        self.assertEqual(self.info.resolve(self.second[:12]), self.second)
        for ref in ("nothing-here", "", "--all", "-h", "main\0", None):
            self.assertIsNone(self.info.resolve(ref), ref)

    def test_is_ancestor(self):
        self.assertIs(self.info.is_ancestor("main", "redesign"), True)
        self.assertIs(self.info.is_ancestor("redesign", "main"), False)
        self.assertIsNone(self.info.is_ancestor("nothing-here", "main"))
        self.assertIsNone(self.info.is_ancestor("--all", "main"))

    def test_commit_time_is_in_utc(self):
        self.assertEqual(self.info.commit_time("redesign"), datetime(2026, 12, 5, 11, 0, tzinfo=timezone.utc))
        self.assertEqual(self.info.commit_time(self.first), datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc))
        self.assertIsNone(self.info.commit_time("nothing-here"))

    def test_current_branch(self):
        self.assertEqual(self.info.current_branch(), "redesign")
        git(self.root, "checkout", "-q", "--detach")
        self.assertIsNone(self.info.current_branch())

    def test_tag_exists(self):
        git(self.root, "tag", "v1.0")
        self.assertTrue(self.info.tag_exists("v1.0"))
        for name in ("v2.0", "redesign", "", "-d", None):
            self.assertIs(self.info.tag_exists(name), False, name)

    def test_nothing_is_written_to_the_repository(self):
        before = sorted(path.relative_to(self.root).as_posix() for path in self.root.rglob("*"))
        answers(self.info)
        self.assertEqual(sorted(path.relative_to(self.root).as_posix() for path in self.root.rglob("*")), before)


if __name__ == "__main__":
    unittest.main()
