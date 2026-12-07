from __future__ import annotations

import unittest

from nsit.guard import lessons_before
from nsit.shellwords import named_command, segments
from tests.test_guard import ROOT, GuardTestCase, bash

FORCE = "run git push --force"
DEPLOY = "run make deploy"
INSTALL = "run npm install"
NO_VERIFY = "run git push --no-verify"
GEN = "edit src/gen/**"
COMMIT_BODY = "git commit -m \"$(cat <<'EOF'\nNever `git push --force` again; $(git push --force) neither.\nEOF\n)\""
TYPED = (
    "npm test", "npm test 2>&1 | tail -20", "cd web && npm test", "npm test (in web/)", "CI=1 npm test",
    "npm test > test.log 2>&1", "cd web && npm test 2>&1 | tail -30",
)


def lesson(*commands: str) -> dict:
    return {"id": "L1", "kind": "lesson", "applies_to": {"commands": list(commands)}}


class SubstitutionTest(GuardTestCase):
    def test_a_flag_after_a_command_substitution_is_still_seen(self):
        self.assertEqual(
            segments("git push origin $(git branch --show-current) --force"),
            [["git", "push", "origin", "$", "--force"], ["git", "branch", "--show-current"]],
        )
        for command in (
            "git push origin $(git branch --show-current) --force",
            "git push origin $(git rev-parse --abbrev-ref HEAD) -f",
            "git push -u origin $(git branch --show-current) --force-with-lease",
            "git push --force origin $(git branch --show-current)",
            'git push origin "$(git branch --show-current)" --force',
            "git push origin `git branch --show-current` --force",
            "git push origin $(echo $(git branch --show-current)) -f",
        ):
            self.assertBreaks(bash(command), FORCE)
        self.assertBreaks(bash("make VERSION=$(git describe --tags) deploy"), DEPLOY)
        self.assertBreaks(bash("VERSION=$(git describe --tags) make deploy"), DEPLOY)
        for command in (
            "cp $(ls -t /tmp/*.js | head -1) src/gen/a.js", "cp `ls -t /tmp/*.js | head -1` src/gen/a.js",
            "echo $(date) > src/gen/a.js", "echo $(date)>src/gen/a.js",
        ):
            self.assertBreaks(bash(command), GEN)
        self.assertAllowed(bash("git push origin $(git branch --show-current)"), FORCE)
        self.assertAllowed(bash("make VERSION=$(git describe --tags) build"), DEPLOY)
        self.assertAllowed(bash("cat $(ls src/gen/*.js | head -1) > /tmp/a.js"), GEN)

    def test_what_stands_in_a_substitution_is_a_command_of_its_own(self):
        for command in (
            "echo $(git push --force)", "echo `git push --force`", "x=$(git push --force)",
            "ls `git push --force | tail`", "echo $(echo $(git push --force))", "echo $(date; git push --force) done",
        ):
            self.assertBreaks(bash(command), FORCE)
        nested = [["echo", "$", "x"], ["echo", "$"], ["date"], ["rm", "y"]]
        self.assertEqual(segments("echo $(echo $(date)) x; rm y"), nested)
        self.assertEqual(segments("(cd x && make deploy)"), [["cd", "x"], ["make", "deploy"]])

    def test_a_substitution_that_is_only_text_is_left_alone(self):
        for command in (
            "git commit -m 'never `git push --force`'", "git commit -m 'never $(git push --force)'", COMMIT_BODY,
            "cat > notes.md <<'EOF'\nNever run `git push --force` here.\nEOF", "echo \\`git push --force\\`",
        ):
            self.assertAllowed(bash(command), FORCE)


class WrapperItselfTest(GuardTestCase):
    def test_a_forbid_on_sudo_stops_a_command_run_with_sudo(self):
        for command in (
            "sudo rm -rf /var/cache/x", "sudo apt-get install jq", "sudo -u postgres psql", "time sudo rm x",
            "cd /tmp && sudo make install", "if sudo true; then ls; fi", "FOO=1 sudo ls",
        ):
            self.assertBreaks(bash(command), "run sudo")
        for command in ("rm -rf /var/cache/x", "echo sudo rm x", "pseudo x", "git commit -m 'no sudo'", "man sudo"):
            self.assertAllowed(bash(command), "run sudo")
        self.assertBreaks(bash("sudo rm -rf build"), "run rm -rf")
        self.assertBreaks(bash("nohup npm start &"), "run nohup")

    def test_a_forbid_on_env_stops_env_only_when_it_runs_nothing(self):
        for command in ("env", "env | grep API", "sudo env", "env > /tmp/env.txt", "env FOO=1"):
            self.assertBreaks(bash(command), "run env")
        for command in ("env FOO=1 npm test", "env CI=1 make build", "printenv", "npm test", "sudo env FOO=1 ls"):
            self.assertAllowed(bash(command), "run env")


class OtherNameTest(GuardTestCase):
    def test_a_run_forbid_is_seen_under_the_commands_short_name(self):
        for command in ("npm install", "npm i", "npm i lodash", "npm i -D vitest", "cd web && npm i", "npm --silent i"):
            self.assertBreaks(bash(command), INSTALL)
            self.assertBreaks(bash(command), "run npm i")
        for command in ("npm ci", "npm run build", "npm init -y", "npm t", "pnpm i"):
            self.assertAllowed(bash(command), INSTALL)
        self.assertBreaks(bash("npm t"), "run npm test")
        self.assertBreaks(bash("npm test"), "run npm t")
        self.assertAllowed(bash("npm i"), "run npm test")

    def test_python_and_pip_are_also_python3_and_pip3(self):
        for command in ("python manage.py flush", "python3 manage.py flush", "cd api && python3 manage.py flush --yes"):
            self.assertBreaks(bash(command), "run python manage.py flush")
            self.assertBreaks(bash(command), "run python3 manage.py flush")
        self.assertAllowed(bash("python3 manage.py migrate"), "run python manage.py flush")
        self.assertAllowed(bash("python3.12 manage.py flush"), "run python manage.py flush")
        for command in ("pip install requests", "pip3 install requests"):
            self.assertBreaks(bash(command), "run pip install")
            self.assertBreaks(bash(command), "run pip3 install")
        self.assertAllowed(bash("pipx install requests"), "run pip install")

    def test_a_script_run_through_a_shell_is_the_same_script(self):
        for command in (
            "./scripts/deploy.sh", "scripts/deploy.sh", "bash scripts/deploy.sh", "sh ./scripts/deploy.sh prod",
            "bash -x scripts/deploy.sh", "zsh scripts/deploy.sh", "cd ops && bash deploy.sh",
        ):
            for forbid in ("run ./scripts/deploy.sh", "run bash scripts/deploy.sh", "run sh ./scripts/deploy.sh"):
                self.assertBreaks(bash(command), forbid)
        for command in (
            "bash scripts/build.sh", "cat scripts/deploy.sh", "bash -c 'echo deploy.sh'", "bash --version",
            "chmod +x scripts/deploy.sh", "bash < scripts/deploy.sh",
        ):
            self.assertAllowed(bash(command), "run ./scripts/deploy.sh")
            self.assertAllowed(bash(command), "run bash scripts/deploy.sh")
        self.assertBreaks(bash("bash scripts/deploy.sh"), "run bash")
        self.assertBreaks(bash("bash scripts/deploy.sh --force"), "run deploy.sh --force")
        self.assertAllowed(bash("bash scripts/deploy.sh --force"), FORCE)


class NotARunTest(GuardTestCase):
    def test_a_dry_run_of_make_runs_nothing(self):
        for command in ("make -n deploy", "make --dry-run deploy", "make --just-print deploy", "make deploy -n"):
            self.assertAllowed(bash(command), DEPLOY)
        for command in ("make deploy", "make -j4 deploy", "make -k deploy", "make -f n.mk deploy"):
            self.assertBreaks(bash(command), DEPLOY)

    def test_words_after_a_bare_double_dash_are_not_the_subcommand(self):
        for command in ("npm test -- -t install", "npm test -- install", "npm run lint -- install", "npm test -- -t i"):
            self.assertAllowed(bash(command), INSTALL)
        self.assertBreaks(bash("npm install -- left-pad"), INSTALL)
        self.assertBreaks(bash("npm test -- --coverage"), "run npm test -- --coverage")
        self.assertAllowed(bash("npm test"), "run npm test -- --coverage")

    def test_for_git_push_n_is_a_dry_run_and_not_no_verify(self):
        for command in ("git push -n", "git push -n origin main", "git push --dry-run", "git push -nv"):
            self.assertAllowed(bash(command), NO_VERIFY)
        self.assertBreaks(bash("git push --no-verify"), NO_VERIFY)
        self.assertBreaks(bash("git push -n --force"), FORCE)
        for command in ("git commit -n -m wip", "git -C app commit -nm wip", "git commit --no-verify"):
            self.assertBreaks(bash(command), "run git commit --no-verify")
            self.assertBreaks(bash(command), "run git commit -n")
        self.assertAllowed(bash("git commit -m 'run with -n'"), "run git commit --no-verify")


class LessonCommandTest(unittest.TestCase):
    def brought_up(self, typed: str, command: str) -> bool:
        return bool(lessons_before(bash(command), [lesson(typed)], ROOT))

    def test_a_lesson_recorded_with_the_command_line_as_typed_is_matched_by_its_command(self):
        for typed in TYPED:
            self.assertEqual(named_command(typed), ["npm", "test"], typed)
            for command in ("npm test", "cd web && npm test", "npm test 2>&1 | tail -20", "CI=1 npm run test", "npm t"):
                self.assertTrue(self.brought_up(typed, command), (typed, command))
            for command in ("tail -20 app.log", "cd web", "npm run build", "npm install", "echo npm test"):
                self.assertFalse(self.brought_up(typed, command), (typed, command))

    def test_the_command_a_line_names(self):
        for line, words in (
            ("npm run build > build.log", ["npm", "run", "build"]), ("cd web", ["cd", "web"]), ("sudo", ["sudo"]),
            ("pushd api && python3 -m unittest 2>&1 | tail -30", ["python3", "-m", "unittest"]),
            ("bash scripts/test.sh 2>&1 | tail", ["test.sh"]), ('git commit -m "wip"', ["git", "commit", "-m", "wip"]),
            ("sudo rm -rf", ["rm", "-rf"]), ("seq 3", ["seq", "3"]), ("echo don't", ["echo", "don't"]), ("", []),
            ("then", []),
        ):
            self.assertEqual(named_command(line), words, line)

    def test_a_lesson_is_matched_under_the_other_names_of_its_command(self):
        self.assertTrue(self.brought_up("python3 -m unittest 2>&1 | tail -30", "python -m unittest discover -s tests"))
        self.assertTrue(self.brought_up("./scripts/test.sh", "bash scripts/test.sh --fast"))
        self.assertTrue(self.brought_up("bash scripts/test.sh", "./scripts/test.sh"))
        self.assertFalse(self.brought_up("make deploy", "make -n deploy"))


if __name__ == "__main__":
    unittest.main()
