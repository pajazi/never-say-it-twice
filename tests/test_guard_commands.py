from __future__ import annotations

import unittest

from nsit.shellwords import segments
from tests.test_guard import GuardTestCase, bash

FORCE = "run git push --force"
PUSH = "run git push"
APPLY = "run terraform apply -auto-approve"
RESET = "run prisma migrate reset"


class ContinuedLineTest(GuardTestCase):
    def test_a_command_continued_with_a_backslash_reads_like_one_line(self):
        self.assertEqual(segments("git push \\\n  --force"), [["git", "push", "--force"]])
        self.assertEqual(segments("git push \\\r\n  --force"), [["git", "push", "--force"]])
        for command in (
            "git push \\\n  --force origin main", "git push origin main \\\n  --force-with-lease",
            "git push \\\r\n  --force",
        ):
            self.assertBreaks(bash(command), FORCE)
        self.assertBreaks(bash("terraform apply \\\n  -auto-approve \\\n  -var-file=prod.tfvars"), APPLY)
        self.assertAllowed(bash("git push \\\n  origin main"), FORCE)

    def test_a_line_that_ends_in_an_escaped_backslash_is_not_continued(self):
        self.assertEqual(segments("echo a\\\\\ngit push --force"), [["echo", "a\\"], ["git", "push", "--force"]])
        self.assertAllowed(bash("echo git push\\\\\n--force"), FORCE)


class WrappedCommandTest(GuardTestCase):
    def test_a_forbidden_command_behind_a_runner_a_wrapper_or_a_shell_keyword_is_stopped(self):
        for command in (
            "npx prisma migrate reset", "npx --yes prisma migrate reset", "pnpm prisma migrate reset --force",
            "pnpm exec prisma migrate reset", "pnpm dlx prisma migrate reset", "yarn prisma migrate reset",
            "yarn run prisma migrate reset", "bunx prisma migrate reset", "timeout 120 prisma migrate reset",
            "timeout 1.5m npx prisma migrate reset", "time prisma migrate reset",
            "ls | xargs -n 1 prisma migrate reset",
        ):
            self.assertBreaks(bash(command), RESET)
        for command in (
            "time git push --force", "command git push --force", "builtin command git push --force",
            "exec git push --force", "nohup git push --force &", "nice git push --force",
            "if git diff --quiet; then git push --force; fi",
            "if ! git push --force; then echo no; fi", "if a; then b; elif c; then d; else git push --force; fi",
            "test -f x && { git push --force; }", "! git push --force", "while true; do git push --force; done",
            "until git push --force; do sleep 1; done", "(git push --force)", "echo $(git push --force)",
        ):
            self.assertBreaks(bash(command), FORCE)
        self.assertBreaks(bash("if terraform plan; then terraform apply -auto-approve; fi"), APPLY)

    def test_a_command_in_a_string_handed_to_a_shell_is_stopped(self):
        for command in (
            'bash -c "git push --force"', "sh -c 'git push --force'", "zsh -c 'git push --force'",
            'eval "git push --force"', "eval git push --force", "bash -lc 'cd app && git push --force'",
            "sudo bash -c 'timeout 60 git push --force'",
        ):
            self.assertBreaks(bash(command), FORCE)
        self.assertBreaks(bash("bash -c 'terraform apply -auto-approve'"), APPLY)
        self.assertBreaks(bash("bash -c 'cd app && timeout 60 npx prisma migrate reset'"), RESET)

    def test_a_runner_can_still_be_forbidden_itself(self):
        self.assertBreaks(bash("yarn install"), "run yarn")
        self.assertBreaks(bash("npx cowsay hi"), "run npx")
        self.assertBreaks(bash("pnpm install"), "run pnpm install")
        self.assertBreaks(bash("npx --yes prisma migrate reset"), "run npx prisma migrate reset")

    def test_text_that_only_names_the_command_is_left_alone(self):
        for command in (
            'echo "git push --force"', 'grep -rn "git push --force" .', 'git commit -m "never git push --force"',
            "bash -c 'echo \"git push --force\"'", "bash deploy.sh --force", 'eval "$(ssh-agent)"', "time git push",
            "npx cowsay git push",
        ):
            self.assertAllowed(bash(command), FORCE)
        self.assertAllowed(bash("npx prisma migrate dev"), RESET)

    def test_a_string_inside_a_string_is_read_only_so_deep(self):
        nested = "git push --force"
        for _ in range(8):
            nested = "eval " + repr(nested)
        self.assertAllowed(bash(nested), FORCE)
        self.assertLess(len(segments("eval " * 2000 + "ls")), 10)


class FlagFormsTest(GuardTestCase):
    def test_a_forbid_typed_with_the_short_flag_also_stops_the_long_flag(self):
        for command in ("git push -f", "git push -f origin main", "git push --force", "git push --force-with-lease"):
            self.assertBreaks(bash(command), "run git push -f")
        self.assertAllowed(bash("git push origin main"), "run git push -f")
        self.assertBreaks(bash("git commit --no-verify -m wip"), "run git commit -n")
        self.assertBreaks(bash("tail -f app.log"), "run tail -f")
        self.assertAllowed(bash("tail -n 5 app.log"), "run tail -f")

    def test_a_short_flag_bundled_with_others_is_seen(self):
        for command in ("git push -fu origin main", "git push -uf origin main", "git push -vf", "git push -qf origin"):
            self.assertBreaks(bash(command), FORCE)
        self.assertBreaks(bash("git clean -fd"), "run git clean -f")
        self.assertBreaks(bash("git commit -nm wip"), "run git commit --no-verify")
        for command in (
            "git push -u origin feature", "git push -F", "git push -o ci.skip", "git push --follow-tags",
            "git push origin fix-force", "git push -j4",
        ):
            self.assertAllowed(bash(command), FORCE)


class SubcommandTest(GuardTestCase):
    def test_a_forbidden_git_subcommand_is_not_seen_in_another_git_command(self):
        for command in (
            "git stash push", "git stash push -m wip", "git stash push -- src/x.js", "git commit -m push",
            "git log --oneline --grep push", "git checkout push", "git add push", "git add src/push.js",
            "git checkout push-notifications", "git status",
        ):
            self.assertAllowed(bash(command), PUSH)
        for command in ("git stash push -f", "git log --grep push --force", "git commit -m push --force"):
            self.assertAllowed(bash(command), FORCE)

    def test_the_subcommand_is_found_after_the_options_of_the_command(self):
        for command in (
            "git push", "git push origin main", "git -C sub push", "git --no-pager push origin",
            "git -c user.name=x push", "git -C sub -c user.name=x --no-pager push",
        ):
            self.assertBreaks(bash(command), PUSH)
        self.assertBreaks(bash("git -C . push --force"), FORCE)
        self.assertBreaks(bash("git reset --hard HEAD~1"), "run git reset --hard")

    def test_other_commands_with_a_subcommand_are_read_the_same_way(self):
        self.assertBreaks(bash("docker compose -f x.yml down -v"), "run docker compose down -v")
        self.assertBreaks(bash("kubectl -n prod delete pod x"), "run kubectl delete")
        self.assertBreaks(bash("npm --silent install left-pad"), "run npm install")
        self.assertAllowed(bash("kubectl -n prod get pod delete"), "run kubectl delete")
        self.assertAllowed(bash("docker image rm old"), "run docker rm")

    def test_a_command_without_subcommands_may_have_the_word_anywhere(self):
        self.assertBreaks(bash("make build deploy"), "run make deploy")
        self.assertBreaks(bash("npm run test"), "run npm test")
        self.assertAllowed(bash("make build"), "run make deploy")


class CommentTest(GuardTestCase):
    def test_banned_words_in_a_comment_are_not_the_command(self):
        for command in (
            "git push # --force is banned here", "git push origin main  # no --force", "git push # don't --force",
            "# never git push --force\ngit push origin main", "git push;# --force",
        ):
            self.assertAllowed(bash(command), FORCE)
        self.assertAllowed(bash("terraform apply plan.out  # never -auto-approve"), APPLY)

    def test_a_hash_inside_quotes_or_inside_a_word_is_no_comment(self):
        self.assertEqual(
            segments("echo 'a # b' \"c # d\" PR#12 $# \\# # the rest"), [["echo", "a # b", "c # d", "PR#12", "$#", "#"]]
        )
        for command in (
            "git push --force # yes", "echo 'a # b' && git push --force", "echo issue#3 && git push --force",
            "git commit -m 'one\n# two' && git push --force", "# first\ngit push --force",
        ):
            self.assertBreaks(bash(command), FORCE)


if __name__ == "__main__":
    unittest.main()
