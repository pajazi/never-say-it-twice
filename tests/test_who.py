from __future__ import annotations

import os
import unittest
from unittest import mock

from nsit.fsio import read_text
from tests.support import FakeRedactor, ServiceTestCase, git, git_repo, needs_git

RULE = "rule: Use pnpm, not npm.\nwhy: npm rewrites the lockfile.\n"
TAGS = "rule: Tag every release.\nwhy: The changelog needs it.\n"
SQUASH = "rule: Squash before merging.\nwhy: History stays readable.\n"
LESSON = "kind: lesson\nrule: Run pnpm install before pnpm test.\nwhy: node_modules was missing.\ncommands: pnpm test\n"
NOBODY = (
    "user", "The User", "me", "I", "myself", "human", "the human", "Developer", "the developer", "you",
    "The user, in this session.", "the user (said in chat)", "User - current conversation", "by the user",
)


class WhoTest(ServiceTestCase):
    def who(self, body: str, redactor=None) -> str:
        self.assertEqual(self.service(redactor=redactor).remember(body).code, 0, body)
        memory = self.memory()
        return (memory["items"] + memory["archive"])[-1]["source"]["who"]

    def named(self, name: str) -> None:
        git_repo(self.root)
        git(self.root, "config", "user.name", name)

    def test_without_a_repository_a_rule_that_names_nobody_is_the_users(self):
        for number, who in enumerate(NOBODY):
            body = "rule: Keep agreement {} in mind.\nwhy: It was agreed.\nnew: yes\nwho: {}\n".format(number, who)
            self.assertEqual(self.who(body), "the user", who)
        self.assertEqual(self.who(RULE), "the user")

    @needs_git
    def test_in_a_repository_it_is_the_name_commits_are_made_with(self):
        self.named("Dana Okafor")
        self.assertEqual(self.who(RULE + "who: user\n"), "Dana Okafor")
        self.assertIn(" Source: Dana Okafor, said in chat, 2026-12-05. [R1]", read_text(self.root / "CLAUDE.md"))
        self.assertEqual(self.who(TAGS), "Dana Okafor")
        self.assertEqual(self.who(SQUASH + "who: The user, in this session.\n"), "Dana Okafor")

    @needs_git
    def test_a_name_claude_gave_stays(self):
        self.named("Dana Okafor")
        self.assertEqual(self.who(RULE + "who: Mia (tech lead)\n"), "Mia (tech lead)")
        self.assertEqual(self.who(TAGS + "who: the user and Dana\n"), "the user and Dana")
        self.assertEqual(self.who(SQUASH + "who: the team\n"), "the team")

    @needs_git
    def test_a_lesson_keeps_claude(self):
        self.named("Dana Okafor")
        self.assertEqual(self.who(LESSON), "Claude")
        self.assertEqual(self.who(LESSON.replace("pnpm test", "pnpm build") + "new: yes\nwho: user\n"), "user")

    @needs_git
    def test_a_repository_without_a_user_name_gives_the_user(self):
        git_repo(self.root)
        with mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}):
            self.assertEqual(self.who(RULE + "who: me\n"), "the user")

    @needs_git
    def test_the_name_is_redacted_like_other_text(self):
        self.named("Dana " + FakeRedactor.MARKER)
        self.assertEqual(self.who(RULE, FakeRedactor()), "Dana [redacted]")
        self.assertNotIn(FakeRedactor.MARKER, read_text(self.paths.memory_file) + read_text(self.root / "CLAUDE.md"))


if __name__ == "__main__":
    unittest.main()
