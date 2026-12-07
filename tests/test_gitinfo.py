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

    @needs_git
    def test_ignored_names_what_a_gitignore_rule_covers(self):
        asked = ["dist/app.js", "src/a.ts", "local.json", "-n"]
        self.assertEqual(GitInfo(self.root).ignored(asked), set())
        git(self.root, "init", "-q")
        (self.root / ".gitignore").write_text("dist/\nlocal.json\ncaf\u00e9 notes/\n", encoding="utf-8")
        self.assertEqual(GitInfo(self.root).ignored(asked), {"dist/app.js", "local.json"})
        self.assertEqual(GitInfo(self.root).ignored(["caf\u00e9 notes/a b.md", "src/"]), {"caf\u00e9 notes/a b.md"})
        self.assertEqual(GitInfo(self.root).ignored([]), set())

    @needs_git
    def test_ignored_names_a_tracked_file_too(self):
        git_repo(self.root)
        (self.root / "dist").mkdir()
        (self.root / "dist" / "app.js").write_text("x\n", encoding="utf-8")
        git(self.root, "add", "dist/app.js")
        commit(self.root, "build output, by mistake")
        (self.root / ".gitignore").write_text("dist/\n", encoding="utf-8")
        self.assertEqual(GitInfo(self.root).ignored(["dist/app.js", "dist/", "src/"]), {"dist/app.js", "dist/"})

    @needs_git
    def test_once_committed_is_nothing_without_a_repository_or_a_commit(self):
        asked = ["src/a.ts", "src/"]
        self.assertEqual(GitInfo(self.root).once_committed(asked), set())
        git(self.root, "init", "-q")
        (self.root / "src").mkdir()
        (self.root / "src" / "a.ts").write_text("x\n", encoding="utf-8")
        git(self.root, "add", "src/a.ts")
        self.assertEqual(GitInfo(self.root).once_committed(asked), set())
        commit(self.root, "start")
        self.assertEqual(GitInfo(self.root).once_committed(asked), set(asked))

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
            info = GitInfo(self.root)
            self.assertEqual(answers(info), NOTHING)
            self.assertEqual((info.once_committed(["src/a.ts"]), info.ignored(["src/a.ts"])), (set(), set()))
        self.assertEqual(run.call_count, 1)

    def test_the_same_question_is_asked_once(self):
        done = subprocess.CompletedProcess([], 0, b"0123456789abcdef\n")
        with mock.patch("nsit.gitinfo.subprocess.run", return_value=done) as run:
            info = GitInfo(self.root)
            for _ in range(3):
                info.resolve("main")
                info.is_ancestor("redesign", "main")
                info.tag_exists("v1.0")
            info.resolve("master")
        asked = [call[0][0][3:] for call in run.call_args_list]
        self.assertEqual(asked, [
            ["rev-parse", "--git-dir"], ["rev-parse", "--verify", "--quiet", "main^{commit}"],
            ["merge-base", "--is-ancestor", "redesign", "main"], ["show-ref", "--verify", "--quiet", "refs/tags/v1.0"],
            ["rev-parse", "--verify", "--quiet", "master^{commit}"],
        ])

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
        self.assertIsNone(GitInfo(self.root).current_branch())

    def test_an_answer_is_kept_for_the_life_of_the_object(self):
        self.assertEqual(self.info.current_branch(), "redesign")
        git(self.root, "checkout", "-q", "main")
        self.assertEqual((self.info.current_branch(), GitInfo(self.root).current_branch()), ("redesign", "main"))

    def test_once_committed(self):
        for name in ("src/old/a.ts", "src/kept.ts", "docs/[id]/page.md"):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text("x\n", encoding="utf-8")
        git(self.root, "add", "src", "docs")
        commit(self.root, "add")
        git(self.root, "rm", "-q", "-r", "src/old", "docs")
        commit(self.root, "remove")
        git(self.root, "mv", "src/kept.ts", "src/moved.ts")
        had = ["src/old/a.ts", "src/old/", "src/old", "src", "src/kept.ts", "docs/[id]/", "docs/[id]/page.md"]
        never = ["src/moved.ts", "src/ol", "src/old/a", "src/o*", "docs/?id?/", "lib/", "-n", "", "/", None,
                 "../" + self.root.name + "/src/old/", str(self.root / "src" / "old")]
        self.assertEqual(self.info.once_committed(had + never), set(had))
        self.assertEqual(self.info.once_committed(never), set())
        self.assertEqual(GitInfo(self.root / "src").once_committed(["old/a.ts", "old/", "src/old/", "kept.ts"]),
                         {"old/a.ts", "old/", "kept.ts"})
        git(self.root, "reset", "-q", "--hard")
        git(self.root, "checkout", "-q", "main")
        self.assertEqual(GitInfo(self.root).once_committed(had), set())

    def test_once_committed_asks_git_once(self):
        with mock.patch("nsit.gitinfo.subprocess.run", wraps=subprocess.run) as run:
            self.info.once_committed(["src/{}.ts".format(number) for number in range(50)])
        self.assertEqual([call[0][0][3] for call in run.call_args_list], ["rev-parse", "--literal-pathspecs"])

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
