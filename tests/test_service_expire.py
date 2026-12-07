from __future__ import annotations

import json
import os
import shutil
import unittest
from unittest import mock

from datetime import timedelta

from nsit.context import Context
from nsit.errors import SecretBlocked
from nsit.fsio import atomic_write_text, read_text
from nsit.secrets import Redactor
from nsit.service import MemoryService
from nsit.store import Store
from tests.support import CHECKOUT, NOW, PNPM, ServiceTestCase, commit, fake, git, git_repo, needs_git

STAMP = NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
DEV_SERVER = "rule: Do not start the dev server this session.\nwhy: The port is taken.\nuntil: session"
FREEZE = "rule: Leave src/api/ as it is.\nwhy: It is frozen until the audit ends.\npaths: src/api/\nuntil: "
HEX = "0123456789abcdef"


class ExpireTest(ServiceTestCase):
    def ended(self, session_id: str = "s1") -> list:
        return [(item["id"], item["ended"]["why"]) for item in self.service(session_id).expire()]

    def test_a_met_condition_ends_the_item_and_updates_the_files(self):
        (self.root / "src" / "api").mkdir(parents=True)
        for body in (PNPM, DEV_SERVER):
            self.assertEqual(self.remember(body).code, 0)
        last_week = Context.create(self.root, session_id="s1", now=NOW - timedelta(days=7))
        self.assertEqual(MemoryService.for_context(last_week).remember(FREEZE + "2026-12-04").code, 0)
        rules = self.paths.rules_dir / "src-api.md"
        self.assertIn("[R3]", read_text(rules))
        self.assertEqual(self.ended(), [("R3", "its end date 2026-12-04 has passed")])
        self.assertFalse(rules.exists())
        self.assertEqual(self.ended("s2"), [("R2", "the session it was for is over")])
        claude_md = read_text(self.root / "CLAUDE.md")
        self.assertEqual((claude_md.count("[R1]"), claude_md.count("[R2]")), (1, 0))
        memory = self.memory()
        self.assertEqual([item["id"] for item in memory["items"]], ["R1"])
        self.assertEqual([(item["id"], item["status"], item["lives_in"]) for item in memory["archive"]], [
            ("R3", "ended", "archive (no longer loaded)"), ("R2", "ended", "archive (no longer loaded)"),
        ])
        self.assertEqual(memory["archive"][1]["ended"], {
            "when": STAMP, "why": "the session it was for is over", "by": "never-say-it-twice",
        })
        before = self.kept_files()
        self.assertEqual(self.ended("s3"), [])
        self.assertEqual(self.kept_files(), before)

    def test_a_condition_that_is_not_met_changes_nothing(self):
        for body in (DEV_SERVER, FREEZE + "2026-12-05", CHECKOUT, PNPM + "quote: until the audit is over\nuntil: the audit is over"):
            self.assertEqual(self.remember(body).code, 0)
        before = self.kept_files()
        self.assertEqual(self.ended(), [])
        self.assertEqual(self.kept_files(), before)

    def test_without_a_memory_file_nothing_is_created(self):
        self.assertEqual(self.ended("s2"), [])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_without_an_active_until_nothing_is_locked_or_written(self):
        self.remember(PNPM)
        self.remember(DEV_SERVER)
        self.service().end("R2", "the port is free again")
        shutil.rmtree(self.paths.state_dir)
        self.paths.gitignore.unlink()
        before = self.kept_files()
        self.assertEqual(self.ended("s2"), [])
        self.assertEqual(self.kept_files(), before)
        self.assertFalse(self.paths.state_dir.exists() or self.paths.gitignore.exists())

    def test_a_kept_text_that_names_a_secret_today_is_cleaned_also_without_an_until(self):
        self.remember(PNPM)
        self.remember("rule: Start the stack first.\nwhy: The tests need it.\ncommands: docker compose up billing")
        self.service("s2").end("R1", "pnpm is gone")
        shutil.rmtree(self.paths.state_dir)
        ended = self.service("s2", redactor=Redactor(["pnpm", "billing"])).expire()
        why = "its commands now matches a secret; record it again without that part"
        self.assertEqual([(item["id"], item["ended"]["why"], item["ended"]["by"]) for item in ended], [("R2", why, "never-say-it-twice")])
        kept = "".join(text.decode("utf-8") for text in self.kept_files().values())
        self.assertEqual((kept.count("pnpm"), kept.count("billing"), self.memory()["items"]), (0, 0, []))
        self.assertEqual(self.memory()["archive"][0]["rule"], "Use [redacted], not npm.")
        before = self.kept_files()
        self.assertEqual(self.service("s3", redactor=Redactor(["pnpm", "billing"])).expire(), [])
        self.assertEqual(self.kept_files(), before)

    def test_what_ended_for_a_secret_is_returned_with_what_ended_by_itself(self):
        self.remember(DEV_SERVER)
        self.remember("rule: Start the stack first.\nwhy: The tests need it.\ncommands: docker compose up billing")
        ended = self.service("s2", redactor=Redactor(["billing"])).expire()
        self.assertEqual([item["id"] for item in ended], ["R2", "R1"])
        self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_a_memory_file_that_cannot_be_read_ends_nothing(self):
        atomic_write_text(self.paths.memory_file, "{ broken")
        self.assertEqual(self.ended("s2"), [])
        self.assertEqual(read_text(self.paths.memory_file), "{ broken")
        self.paths.memory_file.unlink()
        self.paths.memory_file.mkdir()
        self.assertEqual(self.ended("s2"), [])

    def test_a_save_that_fails_ends_nothing(self):
        self.remember(DEV_SERVER)
        before = self.kept_files()
        for error in (SecretBlocked("fake marker"), PermissionError(13, "Permission denied")):
            with mock.patch.object(Store, "save", side_effect=error):
                self.assertEqual(self.ended("s2"), [])
        with mock.patch("nsit.service.locked", side_effect=PermissionError(13, "Permission denied")):
            self.assertEqual(self.ended("s2"), [])
        self.assertEqual(self.kept_files(), before)

    @unittest.skipIf(os.geteuid() == 0, "root can write everywhere")
    def test_a_read_only_claude_md_ends_nothing(self):
        self.remember(DEV_SERVER)
        os.chmod(self.root / "CLAUDE.md", 0o444)
        before = self.kept_files()
        self.assertEqual(self.ended("s2"), [])
        self.assertEqual(self.kept_files(), before)

    def test_an_item_without_a_usable_id_is_left_alone(self):
        self.remember(DEV_SERVER)
        memory = self.memory()
        memory["items"][0]["id"] = "the dev server rule"
        atomic_write_text(self.paths.memory_file, json.dumps(memory))
        self.assertEqual(self.ended("s2"), [])

    def test_a_stored_hash_never_stops_a_save(self):
        self.remember(CHECKOUT)
        for seed in range(20):
            seen = fake(12, seed, HEX)
            memory = self.memory()
            memory["items"][0]["until"].update(seen=seen, unmerged=True)
            atomic_write_text(self.paths.memory_file, json.dumps(memory))
            self.assertEqual(self.remember(PNPM, "s{}".format(seed)).code, 0, seen)
            self.assertEqual(self.memory()["items"][0]["until"]["seen"], seen)
        self.assertEqual(self.memory()["items"][1]["times_said"], 20)


@needs_git
class MergedExpireTest(ServiceTestCase):
    def test_what_was_seen_of_the_branch_is_saved_and_ends_it_after_the_merge(self):
        git_repo(self.root)
        (self.root / "src" / "pages" / "checkout").mkdir(parents=True)
        git(self.root, "checkout", "-q", "-b", "redesign")
        tip = commit(self.root, "redesign the checkout")
        git(self.root, "checkout", "-q", "main")
        self.remember(CHECKOUT)
        rules = self.paths.rules_dir / "src-pages-checkout.md"
        self.assertEqual(self.service("s2").expire(), [])
        self.assertEqual(self.memory()["items"][0]["until"], {
            "type": "merged", "value": "redesign", "text": "until branch redesign is merged", "seen": tip[:12],
            "unmerged": True,
        })
        self.assertEqual(self.remember(PNPM, "s2").code, 0)
        self.assertEqual(self.memory()["items"][0]["until"]["seen"], tip[:12])
        before = self.kept_files()
        self.assertEqual(self.service("s2").expire(), [])
        self.assertEqual(self.kept_files(), before)
        self.assertIn("[R1]", read_text(rules))
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge redesign", "redesign")
        git(self.root, "branch", "-q", "-d", "redesign")
        ended = self.service("s3").expire()
        self.assertEqual([(item["id"], item["ended"]["why"]) for item in ended], [("R1", "branch redesign is merged")])
        self.assertFalse(rules.exists())
        self.assertEqual([item["id"] for item in self.memory()["items"]], ["R2"])

    def test_a_branch_merged_before_the_next_check_still_ends_the_rule(self):
        git_repo(self.root)
        git(self.root, "checkout", "-q", "-b", "redesign")
        tip = commit(self.root, "redesign the checkout")
        git(self.root, "checkout", "-q", "main")
        self.assertEqual(self.remember(CHECKOUT).code, 0)
        self.assertEqual((self.memory()["items"][0]["until"]["seen"], self.memory()["items"][0]["until"]["unmerged"]), (tip[:12], True))
        git(self.root, "merge", "-q", "--ff-only", "redesign")
        ended = self.service("s1").expire()
        self.assertEqual([(item["id"], item["ended"]["why"]) for item in ended], [("R1", "branch redesign is merged")])

    def test_a_branch_merged_before_the_rule_was_recorded_does_not_end_it(self):
        git_repo(self.root)
        git(self.root, "checkout", "-q", "-b", "redesign")
        tip = commit(self.root, "the first redesign")
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--ff-only", "redesign")
        self.assertEqual(self.remember(CHECKOUT).code, 0)
        self.assertEqual(self.memory()["items"][0]["until"].get("seen"), tip[:12])
        self.assertNotIn("unmerged", self.memory()["items"][0]["until"])
        self.assertEqual(self.service("s2").expire(), [])
        self.assertEqual(self.remember(CHECKOUT, "s2").code, 0)
        self.assertEqual([item["id"] for item in self.memory()["items"]], ["R1"])


if __name__ == "__main__":
    unittest.main()
