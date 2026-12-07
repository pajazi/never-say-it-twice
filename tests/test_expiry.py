from __future__ import annotations

import os
import subprocess
import time
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from unittest import mock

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

    def test_when_the_session_is_over_only_a_session_condition_is_looked_at(self):
        over = replace(make_context(self.root, "s2"), session_over=True)
        (self.root / "dist").mkdir()
        untils = ("2026-12-01", "merged redesign", "tag v2.0", "version 2.0", "exists dist", "gone legacy/")
        items = [make_item(root=self.root, until=until) for until in untils]
        kinds = [item["until"]["type"] for item in items]
        self.assertEqual(kinds, ["date", "merged", "tag", "version", "exists", "gone"])
        session = make_item(root=self.root, session_id="s2", until="session")
        with mock.patch("nsit.gitinfo.subprocess.run") as run:
            self.assertEqual([ended_reason(item, over, GitInfo(self.root)) for item in items], [None] * len(items))
            self.assertEqual(ended_reason(session, over, GitInfo(self.root)), "the session it was for is over")
        run.assert_not_called()
        self.assertNotIn("seen", items[1]["until"])
        ctx = make_context(self.root, "s2")
        met = [ended_reason(item, ctx, FakeGit("v2.0")) for item in items if item["until"]["type"] != "merged"]
        passed = "its end date 2026-12-01 has passed"
        self.assertEqual(met, [passed, "tag v2.0 exists", "tag v2.0 exists", "dist exists", "legacy/ is gone"])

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
class LocalDayTest(unittest.TestCase):
    """The day is the one on the user's machine: Claude Code gives the model that date as today."""

    def setUp(self):
        self.addCleanup(self.zone, os.environ.get("TZ"))
        self.zone("America/Los_Angeles")
        self.item = make_item(until="2026-12-07", quote="until Monday")

    @staticmethod
    def zone(name):
        os.environ.pop("TZ", None)
        if name is not None:
            os.environ["TZ"] = name
        time.tzset()

    def at(self, day: int, hour: int) -> Context:
        return Context.create("/project", session_id="s1", now=datetime(2026, 12, day, hour, 30, tzinfo=timezone.utc))

    def test_an_end_date_lasts_through_the_local_day(self):
        evening = self.at(8, 1)
        self.assertEqual((evening.today, evening.timestamp), ("2026-12-07", "2026-12-08T01:30:00Z"))
        self.assertIsNone(ended_reason(self.item, evening, FakeGit()))
        after_midnight = self.at(8, 8)
        self.assertEqual(after_midnight.today, "2026-12-08")
        self.assertEqual(ended_reason(self.item, after_midnight, FakeGit()), "its end date 2026-12-07 has passed")

    def test_a_rule_is_dated_by_the_local_day_and_stamped_in_utc(self):
        item = make_item()
        self.assertEqual((item["source"]["when"], item["source"]["recorded"]), ("2026-12-05", "2026-12-05T10:15:00Z"))
        self.zone("Pacific/Auckland")
        late = Context.create("/project", now=datetime(2026, 12, 5, 12, 30, tzinfo=timezone.utc))
        self.assertEqual((late.today, late.timestamp), ("2026-12-06", "2026-12-05T12:30:00Z"))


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

    @needs_git
    def test_git_is_asked_about_the_trunk_once_for_all_the_rules(self):
        git_repo(self.root)
        branches = ["redesign", "checkout-v2", "search", "billing", "i18n"]
        for branch in branches:
            git(self.root, "checkout", "-q", "-b", branch, "main")
            commit(self.root, "work on " + branch, when=AFTER)
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge search", "search", when=AFTER)
        items = [make_item(root=self.root, until="merged " + branch) for branch in branches]
        info, ctx = GitInfo(self.root), make_context(self.root, "s2")
        with mock.patch("nsit.gitinfo.subprocess.run", wraps=subprocess.run) as run:
            reasons = [ended_reason(item, ctx, info) for item in items]
        self.assertEqual(reasons, [None, None, "branch search is merged", None, None])
        asked = [call[0][0][3:] for call in run.call_args_list]
        self.assertEqual(asked.count(["rev-parse", "--verify", "--quiet", "main^{commit}"]), 1)
        self.assertEqual([args[0] for args in asked], ["rev-parse"] * 2 + ["rev-parse", "merge-base"] * 2
                         + ["rev-parse", "merge-base", "show"] + ["rev-parse", "merge-base"] * 2)
        with mock.patch("nsit.gitinfo.subprocess.run", wraps=subprocess.run) as run:
            self.assertEqual([ended_reason(item, ctx, info) for item in items], reasons)
        run.assert_not_called()

    def test_no_repository_no_branch_or_a_stored_value_that_is_no_hash(self):
        self.assertIsNone(self.reason())
        git_repo(self.root)
        self.assertIsNone(self.reason())
        self.until.update(seen="main", unmerged=True)
        self.assertIsNone(self.reason())
        self.assertEqual(self.until["seen"], "main")


if __name__ == "__main__":
    unittest.main()
