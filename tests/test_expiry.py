from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timezone

from nsit.context import Context
from nsit.expiry import ended_reason
from nsit.gitinfo import GitInfo
from tests.support import commit, git, git_repo, make_context, make_item, needs_git, temp_root

MERGED = "branch redesign is merged"
AFTER = "2026-12-05T11:00:00Z"


class FakeGit:
    def __init__(self, *tags: str) -> None:
        self.tags = tags

    def tag_exists(self, name: str) -> bool:
        return name in self.tags


class ConditionTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)

    def reason(self, until: str, session: str = "s1", git=None, day: int = 5):
        item = make_item(root=self.root, until=until)
        ctx = Context.create(self.root, session_id=session, now=datetime(2026, 12, day, 10, 15, tzinfo=timezone.utc))
        return ended_reason(item, ctx, git or FakeGit())

    def test_a_session_rule_ends_when_its_own_session_is_over(self):
        item = make_item(root=self.root, until="session")
        over = Context.create(self.root, session_id="s1", now=datetime(2026, 12, 5, 10, 15, tzinfo=timezone.utc))
        self.assertIsNone(ended_reason(item, over, FakeGit()))
        self.assertEqual(ended_reason(item, replace(over, session_over=True), FakeGit()), "the session it was for is over")
        dated = make_item(root=self.root, until="2026-12-09")
        self.assertIsNone(ended_reason(dated, replace(over, session_over=True), FakeGit()))

    def test_a_date_ends_the_day_after(self):
        self.assertEqual(self.reason("2026-12-04"), "its end date 2026-12-04 has passed")
        self.assertIsNone(self.reason("2026-12-05"))
        self.assertIsNone(self.reason("2026-12-06"))
        self.assertEqual(self.reason("2026-12-05", day=6), "its end date 2026-12-05 has passed")

    def test_a_session_ends_when_another_one_asks(self):
        self.assertIsNone(self.reason("session"))
        self.assertIsNone(self.reason("this session", session=""))
        self.assertEqual(self.reason("session", session="s2"), "the session it was for is over")

    def test_a_tag(self):
        self.assertEqual(self.reason("tag v2.0", git=FakeGit("v2.0")), "tag v2.0 exists")
        self.assertIsNone(self.reason("tag v2.0", git=FakeGit("2.0", "v2.1")))

    def test_a_version_is_a_tag_with_or_without_v(self):
        self.assertEqual(self.reason("version 2.0", git=FakeGit("2.0")), "tag 2.0 exists")
        self.assertEqual(self.reason("release 2.0", git=FakeGit("v2.0")), "tag v2.0 exists")
        self.assertIsNone(self.reason("version 2.0", git=FakeGit("v2.0.1")))

    def test_a_path_that_exists(self):
        self.assertIsNone(self.reason("exists dist/app.js"))
        (self.root / "dist").mkdir()
        (self.root / "dist" / "app.js").write_text("", encoding="utf-8")
        self.assertEqual(self.reason("exists dist/app.js"), "dist/app.js exists")
        self.assertEqual(self.reason("exists dist"), "dist exists")

    def test_a_path_that_is_gone(self):
        (self.root / "legacy").mkdir()
        self.assertIsNone(self.reason("gone legacy/"))
        (self.root / "legacy").rmdir()
        self.assertEqual(self.reason("gone legacy/"), "legacy/ is gone")

    def test_a_path_outside_the_project_is_never_met(self):
        outside = temp_root(self)
        (outside / "there").write_text("", encoding="utf-8")
        (self.root / "src").mkdir()
        up = "../{}/".format(outside.name)
        for kind, value in (
            ("exists", up + "there"), ("exists", str(outside / "there")), ("exists", "src/../../{}/there".format(outside.name)),
            ("gone", up + "nothing"), ("gone", str(outside / "nothing")), ("gone", "src/../nothing"),
        ):
            item = make_item(root=self.root)
            item["until"] = {"type": kind, "value": value, "text": "until " + value}
            self.assertIsNone(ended_reason(item, make_context(self.root), FakeGit()), value)

    def test_what_the_plugin_cannot_check_never_ends(self):
        self.assertIsNone(self.reason("the audit is over", session="s2", git=FakeGit("the audit is over")))
        self.assertIsNone(ended_reason(make_item(root=self.root), make_context(self.root, "s2"), FakeGit()))
        for until in ({"type": "moon", "value": "full"}, {"type": ["date"], "value": "2020-01-01"}, {"value": "x"},
                      {"type": "date", "value": 20200101}, {"type": "date", "value": "yesterday"}, {"type": "tag"},
                      {"type": "gone", "value": ""}):
            item = make_item(root=self.root)
            item["until"] = until
            self.assertIsNone(ended_reason(item, make_context(self.root, "s2"), FakeGit("x")), until)


@needs_git
class MergedTest(unittest.TestCase):
    """The rule is recorded at 10:15 on 2026-12-05; the first commit of each repository is from 2026-12-01."""

    def setUp(self):
        self.root = temp_root(self)
        self.item = make_item(root=self.root, until="merged redesign")
        self.until = self.item["until"]

    def reason(self):
        return ended_reason(self.item, make_context(self.root, "s2"), GitInfo(self.root))

    def branch_with_a_commit(self, when: str = AFTER) -> str:
        git(self.root, "checkout", "-q", "-b", "redesign")
        tip = commit(self.root, "redesign the checkout", when=when)
        git(self.root, "checkout", "-q", "-")
        return tip

    def merge(self) -> None:
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge redesign", "redesign", when=AFTER)

    def test_a_branch_seen_unmerged_ends_it_once_it_is_merged(self):
        git_repo(self.root)
        tip = self.branch_with_a_commit(when="2026-12-02T09:00:00Z")
        self.assertIsNone(self.reason())
        self.assertEqual((self.until["seen"], self.until["unmerged"]), (tip[:12], True))
        self.assertIsNone(self.reason())
        self.merge()
        self.assertEqual(self.reason(), MERGED)

    def test_a_branch_without_a_commit_of_its_own_is_not_merged(self):
        git_repo(self.root)
        git(self.root, "branch", "redesign")
        self.assertIsNone(self.reason())
        self.assertEqual(self.until["seen"], git(self.root, "rev-parse", "main")[:12])
        self.assertNotIn("unmerged", self.until)
        commit(self.root, "main moves on", when=AFTER)
        self.assertIsNone(self.reason())

    def test_a_branch_deleted_after_the_merge_still_ends_it(self):
        git_repo(self.root)
        self.branch_with_a_commit()
        self.assertIsNone(self.reason())
        self.merge()
        git(self.root, "branch", "-q", "-d", "redesign")
        self.assertEqual(self.reason(), MERGED)

    def test_a_branch_merged_before_it_was_ever_seen(self):
        git_repo(self.root)
        self.branch_with_a_commit()
        self.merge()
        self.assertEqual(self.reason(), MERGED)

    def test_a_branch_that_was_merged_before_the_rule_was_recorded_is_another_one(self):
        git_repo(self.root)
        self.branch_with_a_commit(when="2026-12-02T09:00:00Z")
        self.merge()
        self.assertIsNone(self.reason())
        self.assertNotIn("unmerged", self.until)

    def test_recorded_on_the_branch_itself_without_a_trunk(self):
        git_repo(self.root, branch="redesign")
        commit(self.root, "redesign the checkout", when=AFTER)
        self.assertIsNone(self.reason())
        self.assertNotIn("seen", self.until)

    def test_without_a_trunk_the_branch_checked_out_is_the_target(self):
        git_repo(self.root, branch="develop")
        self.branch_with_a_commit()
        self.assertIsNone(self.reason())
        self.merge()
        self.assertEqual(self.reason(), MERGED)

    def test_a_branch_known_only_from_origin(self):
        git_repo(self.root)
        tip = self.branch_with_a_commit()
        git(self.root, "update-ref", "refs/remotes/origin/redesign", tip)
        git(self.root, "branch", "-q", "-D", "redesign")
        self.assertIsNone(self.reason())
        self.assertEqual((self.until["seen"], self.until["unmerged"]), (tip[:12], True))
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge redesign", "origin/redesign", when=AFTER)
        self.assertEqual(self.reason(), MERGED)

    def test_the_trunk_is_never_merged_into_itself(self):
        git_repo(self.root)
        commit(self.root, "main moves on", when=AFTER)
        git(self.root, "update-ref", "refs/remotes/origin/main", "HEAD")
        for branch in ("main", "origin/main"):
            self.until.update(value=branch, unmerged=True)
            self.assertIsNone(self.reason(), branch)

    def test_no_repository_no_branch_or_a_stored_value_that_is_no_hash(self):
        self.assertIsNone(self.reason())
        git_repo(self.root)
        self.assertIsNone(self.reason())
        self.until.update(seen="main", unmerged=True)
        self.assertIsNone(self.reason())
        self.assertEqual(self.until["seen"], "main")


if __name__ == "__main__":
    unittest.main()
