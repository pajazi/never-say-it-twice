from __future__ import annotations

import json
import unittest

from nsit.fsio import atomic_write_text
from nsit.globs import covers
from nsit.guard import broken_rules, decide, guarded_items
from nsit.paths import Paths
from nsit.shellwords import segments
from tests.support import make_context, make_item, temp_root

ROOT = "/project"


def rule(item_id: str, *forbid: str, mode: str = "block") -> dict:
    entries = [dict(zip(("action", "pattern"), entry.split(" ", 1))) for entry in forbid]
    return {"id": item_id, "enforce": {"mode": mode, "forbid": entries}}


def bash(command: str, cwd: str = ROOT) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd}


def edit(path: str, tool: str = "Edit", key: str = "file_path") -> dict:
    return {"tool_name": tool, "tool_input": {key: path}, "cwd": ROOT}


class GuardTestCase(unittest.TestCase):
    def assertBreaks(self, payload: dict, *forbid: str):
        self.assertEqual(len(broken_rules(payload, [rule("R1", *forbid)], ROOT)), 1, payload)

    def assertAllowed(self, payload: dict, *forbid: str):
        self.assertEqual(broken_rules(payload, [rule("R1", *forbid)], ROOT), [], payload)


class SegmentsTest(unittest.TestCase):
    def test_a_line_is_split_into_its_commands(self):
        self.assertEqual(segments("cd app && npm ci || exit 1; ls | wc -l\ngit status"), [
            ["cd", "app"], ["npm", "ci"], ["exit", "1"], ["ls"], ["wc", "-l"], ["git", "status"],
        ])

    def test_what_stands_before_the_command_is_dropped_and_its_folder_too(self):
        self.assertEqual(segments("env CI=1 FORCE='a b' /usr/bin/git push"), [["git", "push"]])
        self.assertEqual(segments("CI=1"), [])

    def test_a_command_behind_a_wrapper_program_is_also_a_command_of_that_program(self):
        self.assertEqual(segments("sudo env CI=1 git push"), [["git", "push"], ["sudo", "env", "CI=1", "git", "push"]])
        self.assertEqual(segments("time sudo rm x"), [["rm", "x"], ["time", "sudo", "rm", "x"], ["sudo", "rm", "x"]])
        self.assertEqual(segments("env | sort"), [["env"], ["sort"]])
        self.assertEqual(segments("sudo env > e"), [[">", "e"], ["sudo", "env", ">", "e"], ["env", ">", "e"]])

    def test_quoted_text_stays_one_word(self):
        self.assertEqual(segments('git commit -m "one; two && three"'), [["git", "commit", "-m", "one; two && three"]])
        self.assertEqual(segments("sed -i '' s/a/b/ $(ls) x.js"), [["sed", "-i", "", "s/a/b/", "$", "x.js"], ["ls"]])

    def test_a_redirect_stays_in_its_command(self):
        self.assertEqual(segments("echo hi>out.txt"), [["echo", "hi", ">", "out.txt"]])
        self.assertEqual(segments("sort < in.txt >> out.txt"), [["sort", "<", "in.txt", ">>", "out.txt"]])

    def test_a_line_shlex_cannot_read_is_split_on_blanks(self):
        self.assertEqual(segments("echo 'open; git push --force"), [["echo", "'open"], ["git", "push", "--force"]])


class RunTest(GuardTestCase):
    FORCE = "run git push --force"

    def test_the_command_in_any_part_of_the_line(self):
        for command in (
            "git push --force", "git push origin main --force", "cd app && git push --force", "npm test; git push --force",
            "true || git push --force", "echo done | git push --force", "npm test\ngit push --force origin main",
            "sudo git push --force", "env GIT_TRACE=1 git push --force", "CI=1 /usr/bin/git push --force",
            "git -C app push --force",
        ):
            self.assertBreaks(bash(command), self.FORCE)

    def test_a_long_flag_also_stands_for_its_other_forms(self):
        for command in ("git push -f", "git push --force-with-lease", "git push --force-with-lease=main", "git push -f origin"):
            self.assertBreaks(bash(command), self.FORCE)
        self.assertBreaks(bash("git commit -n -m wip"), "run git commit --no-verify")
        self.assertBreaks(bash("git commit --no-verify -m wip"), "run git commit --no-verify")

    def test_other_commands_are_left_alone(self):
        for command in (
            "git push", "git push origin main", "git pull --force", "npm push --force", "git --force push",
            "echo git push --force", "git commit -m 'never git push --force'", "gitx push --force", "git push --forced",
            "git push -u", "",
        ):
            self.assertAllowed(bash(command), self.FORCE)

    def test_a_pattern_of_one_word_stops_every_use_of_that_command(self):
        self.assertBreaks(bash("npm install left-pad"), "run npm")
        self.assertAllowed(bash("pnpm install"), "run npm")

    def test_run_entries_are_for_bash_only(self):
        self.assertAllowed(edit("/project/git push --force"), self.FORCE)
        self.assertAllowed({"tool_name": "Read", "tool_input": {"command": "git push --force"}}, self.FORCE)


class EditTest(GuardTestCase):
    GEN = "edit src/gen/**"

    def test_edit_tools_inside_the_folder(self):
        for payload in (
            edit("/project/src/gen/api.ts"), edit("src/gen/api.ts"), edit("./src/gen/deep/er/api.ts", "Write"),
            edit("/project/src/gen/a.ts", "MultiEdit"), edit("/project/src/gen/nb.ipynb", "NotebookEdit", "notebook_path"),
            edit("/project/src/../src/gen/api.ts"),
        ):
            self.assertBreaks(payload, self.GEN)
            self.assertBreaks(payload, "edit src/gen/")

    def test_other_paths_and_other_tools_are_left_alone(self):
        for payload in (
            edit("/project/src/api.ts"), edit("/project/src/generated/api.ts"), edit("/other/src/gen/api.ts"),
            edit("../src/gen/api.ts"), edit("/project/src/gen/api.ts", "Read"), edit("/project/src/gen/api.ts", "Edit", "path"),
            {"tool_name": "Edit", "tool_input": {"file_path": 7}}, {"tool_name": "Edit", "tool_input": "src/gen/a.ts"},
        ):
            self.assertAllowed(payload, self.GEN)

    def test_bash_commands_that_change_files(self):
        for command in (
            "rm src/gen/api.ts", "rm -rf src/gen", "rm -rf ./src/gen/", "mv src/gen/a.ts src/a.ts", "cp tmpl.ts src/gen/a.ts",
            "touch src/gen/new.ts", "truncate -s 0 src/gen/a.ts", "echo x | tee src/gen/a.ts", "sed -i '' s/a/b/ src/gen/a.ts",
            "sed -i.bak s/a/b/ src/gen/a.ts", "perl -pi -e s/a/b/ src/gen/a.ts", "git checkout -- src/gen/a.ts",
            "git rm src/gen/a.ts", "git mv src/gen/a.ts src/a.ts", "git restore src/gen/a.ts", "echo x > src/gen/a.ts",
            "echo x >>src/gen/a.ts", "codegen>src/gen/a.ts", "cd src && rm /project/src/gen/a.ts", "sudo rm 'src/gen/a b.ts'",
        ):
            self.assertBreaks(bash(command), self.GEN)

    def test_bash_commands_that_only_read_are_left_alone(self):
        for command in (
            "cat src/gen/api.ts", "ls src/gen", "sed -n 1,5p src/gen/a.ts", "grep -r foo src/gen", "git diff src/gen/a.ts",
            "git add src/gen/a.ts", "cat src/gen/a.ts > out.txt", "rm src/api.ts", "rm /other/src/gen/a.ts",
            "wc -l < src/gen/a.ts", "perl -ne print src/gen/a.ts",
        ):
            self.assertAllowed(bash(command), self.GEN)

    def test_a_relative_path_is_read_from_the_folder_the_command_runs_in(self):
        self.assertBreaks(bash("rm gen/a.ts", cwd="/project/src"), self.GEN)
        self.assertAllowed(bash("rm src/gen/a.ts", cwd="/project/app"), self.GEN)

    def test_edit_entries_do_not_stop_a_command_by_its_name(self):
        self.assertAllowed(bash("src/gen/run.sh"), self.GEN)


class CoversTest(unittest.TestCase):
    def test_wildcards(self):
        for glob, path in (
            ("src/gen/**", "src/gen/a.ts"), ("src/gen/**", "src/gen/a/b/c.ts"), ("src/gen/**", "src/gen"),
            ("src/gen/", "src/gen/a.ts"), ("src/gen", "src/gen/a.ts"), ("package-lock.json", "package-lock.json"),
            ("*.md", "README.md"), ("src/**/*.ts", "src/a.ts"), ("src/**/*.ts", "src/a/b/c.ts"), ("**/*.snap", "a/b/c.snap"),
            ("src/*.{ts,tsx}", "src/a.tsx"), ("src/file?.ts", "src/file1.ts"), ("src/[ab].ts", "src/a.ts"),
            ("src/[!ab].ts", "src/c.ts"), ("src/app/[id]/page.tsx", "src/app/[id]/page.tsx"), ("src/\\[id]/**", "src/[id]/a.ts"),
            ("./src/gen/", "src/gen/a.ts"),
        ):
            self.assertTrue(covers(glob, path), (glob, path))

    def test_what_a_glob_does_not_cover(self):
        for glob, path in (
            ("src/gen/**", "src/generated/a.ts"), ("src/gen/**", "src"), ("*.md", "docs/README.md"), ("src/*.ts", "src/a/b.ts"),
            ("src/*.{ts,tsx}", "src/a.js"), ("src/file?.ts", "src/file12.ts"), ("src/[ab].ts", "src/c.ts"),
            ("src/[!ab].ts", "src/a.ts"), ("package-lock.json", "app/package-lock.json"), ("src/gen/**", "."),
            ("src/[z-a].ts", "src/b.ts"),
        ):
            self.assertFalse(covers(glob, path), (glob, path))


class EnforcedItemsTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        self.paths = Paths(self.root)
        self.ctx = make_context(self.root)

    def test_only_active_items_with_a_forbid_count(self):
        kept = make_item("R1", rule="Never force-push.", forbid="run git push --force")
        plain = make_item("R2")
        ended = make_item("R3", rule="Never deploy on Friday.", forbid="run deploy")
        atomic_write_text(self.paths.memory_file, json.dumps({"items": [kept, plain], "archive": [ended]}))
        self.assertEqual(guarded_items(self.paths), [kept])
        self.assertIsNone(decide(bash("deploy", str(self.root)), self.ctx))

    def test_a_missing_or_broken_memory_file_stops_nothing(self):
        payload = bash("git push --force", str(self.root))
        self.assertEqual(guarded_items(self.paths), [])
        self.assertIsNone(decide(payload, self.ctx))
        broken = ("", "{ broken", "[]", "null", '{"items": 3}', '{"items": ["R1", null]}', '{"items": [{"enforce": "block"}]}',
                  '{"items": [{"enforce": {"forbid": "run git push"}}]}', '{"items": [{"enforce": {"forbid": [3, {"pattern": 4}]}}]}')
        for text in broken:
            atomic_write_text(self.paths.memory_file, text)
            self.assertEqual(guarded_items(self.paths), [], text)
            self.assertIsNone(decide(payload, self.ctx), text)
        self.assertFalse(self.paths.state_dir.exists())

    def test_an_error_in_the_guard_is_logged_and_stops_nothing(self):
        item = dict(rule("R1", "run git push --force"), source="nobody")
        atomic_write_text(self.paths.memory_file, json.dumps({"items": [item]}))
        self.assertIsNone(decide(bash("git push --force", str(self.root)), self.ctx))
        self.assertIn(" PreToolUse AttributeError: ", self.paths.errors_log.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
