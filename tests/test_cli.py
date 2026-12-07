from __future__ import annotations

import json
import unittest

from nsit import cli
from nsit.fsio import read_text
from nsit.paths import Paths
from nsit.secrets import REDACTED
from nsit.service import Result
from tests.support import make_context, temp_root

PNPM = "rule: Use pnpm, not npm.\nwhy: npm rewrites the lockfile.\n"
TEMPLATE = """nsit remember <<'EOF'
rule: <one imperative sentence>
why: <the reason given or clearly implied; required>
who: <who said or agreed it>
quote: <their words, without any password, key or token value>
paths: <only if it is limited to some files or folders, e.g. src/pages/checkout/>
commands: <only if it is about running one command, e.g. git push>
until: <only if it ends: YYYY-MM-DD, session, merged <branch>, tag <name>, exists <path>, gone <path>, or a few words>
forbid: <only if it bans a command or editing files: run git push --force, or edit src/gen/**>
same: <only if it repeats a kept rule: the id at the end of that rule's line, such as R2>
replaces: <only if it changes a kept rule: that rule's id; never for a line without an id>
EOF"""


class CliTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        self.paths = Paths(self.root)
        self.ctx = make_context(self.root)

    def run_cli(self, *argv: str, stdin: str = "") -> Result:
        return cli.run(argv, stdin, self.ctx)

    def archived(self) -> dict:
        return json.loads(read_text(self.paths.memory_file))["archive"][0]

    def test_help(self):
        for argv in ((), ("help",), ("--help",), ("-h",), ("help", "remember")):
            self.assertEqual(self.run_cli(*argv), Result(0, cli.USAGE), argv)
        for part in ("nsit remember <<'EOF'", "rule: ", "why: ", "until: ", "nsit list [--all]", "nsit end <id> <reason>"):
            self.assertIn(part, cli.USAGE)

    def test_the_template(self):
        self.assertEqual(cli.REMEMBER_TEMPLATE, TEMPLATE)
        self.assertIn("\n\n" + TEMPLATE + "\n  Leave out every line that does not apply.\n  More fields: when, ", cli.USAGE)
        new = ", new (yes, when nsit took it for a kept rule and it is another one).\nnsit list"
        self.assertIn(", kind (rule or lesson), enforce (block, the default, or remind)" + new, cli.USAGE)
        self.assertEqual(cli.USAGE.count("forbid"), 1)
        self.assertEqual(cli.REMEMBER_HINT, "remember reads its fields from a heredoc:\n" + TEMPLATE)

    def test_the_template_itself_records_nothing(self):
        result = self.run_cli("remember", stdin=TEMPLATE.split("\n", 1)[1].rsplit("\n", 1)[0])
        self.assertEqual(result.code, 1)
        self.assertTrue(result.text.startswith("nsit: rule: missing; give one imperative sentence\nnsit: why: missing;"))
        self.assertFalse(self.paths.memory_file.exists())

    def test_unknown_command(self):
        result = self.run_cli("forget", "R1")
        self.assertEqual(result.code, 1)
        self.assertTrue(result.text.startswith("nsit: unknown command 'forget'\n\n"))
        self.assertTrue(result.text.endswith(cli.USAGE))

    def test_an_unknown_command_is_shown_redacted(self):
        result = self.run_cli("gh" + "p_" + "A1b2C3d4" * 5, "list")
        self.assertTrue(result.text.startswith("nsit: unknown command '{}'\n\n".format(REDACTED)), result.text)

    def test_remember_needs_a_heredoc(self):
        for argv, stdin in ((("remember",), ""), (("remember",), " \n "), (("remember", "rule:", "x"), PNPM)):
            result = self.run_cli(*argv, stdin=stdin)
            self.assertEqual(result.code, 1)
            self.assertTrue(result.text.startswith("nsit: remember reads its fields from a heredoc"))
        self.assertFalse(self.paths.data_dir.exists())

    def test_two_rules_in_one_call_save_nothing(self):
        both = PNPM + "rule: Write commit messages in English.\nwhy: The team is international.\n"
        result = self.run_cli("remember", stdin=both)
        self.assertEqual(result, Result(1, "nsit: one rule per nsit remember: run it once for each rule"))
        self.assertFalse(self.paths.memory_file.exists())
        self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_remember(self):
        result = self.run_cli("remember", stdin=PNPM)
        self.assertEqual(result.code, 0)
        self.assertTrue(result.text.startswith("Saved R1: Use pnpm, not npm."))

    def test_remember_with_the_text_flag_works_exactly_like_remember(self):
        plain = self.run_cli("remember", stdin=PNPM)
        self.run_cli("end", "R1", "moved", "to", "bun")
        marked = self.run_cli("remember", "--text", stdin=PNPM)
        self.assertEqual(marked, Result(0, plain.text.replace("R1", "R2")))
        for argv in (("remember", "--text", "--text"), ("remember", "--texts"), ("remember", "--text", "x")):
            self.assertTrue(self.run_cli(*argv, stdin=PNPM).text.startswith("nsit: remember reads its fields from"), argv)

    def test_list(self):
        self.assertEqual(self.run_cli("list"), Result(0, "No active rules or lessons."))
        self.run_cli("remember", stdin=PNPM)
        self.run_cli("end", "R1", "moved", "to", "bun")
        self.assertIn("1 ended or replaced", self.run_cli("list").text)
        self.assertIn("R1  Use pnpm, not npm.  (ended", self.run_cli("list", "--all").text)
        self.assertEqual(self.run_cli("list", "--everything"), Result(1, "nsit: list takes no arguments except --all"))

    def test_end_with_reason_words(self):
        self.run_cli("remember", stdin=PNPM)
        result = self.run_cli("end", "R1", "moved", "to", "bun")
        self.assertTrue(result.text.startswith("Ended R1: Use pnpm, not npm.\n  why: moved to bun."))
        self.assertEqual(self.archived()["ended"]["why"], "moved to bun")

    def test_end_reads_the_id_as_it_is_shown(self):
        self.run_cli("remember", stdin=PNPM)
        result = self.run_cli("end", "[R1]", "moved", "to", "bun")
        self.assertTrue(result.text.startswith("Ended R1: Use pnpm, not npm.\n"), result.text)

    def test_end_with_a_heredoc(self):
        self.run_cli("remember", stdin=PNPM)
        result = self.run_cli("end", "R1", stdin="why: we moved to bun\nwho: Ana\n")
        self.assertEqual(result.code, 0)
        self.assertEqual(self.archived()["ended"]["why"], "we moved to bun")
        self.assertEqual(self.archived()["ended"]["by"], "Ana")

    def test_end_with_plain_heredoc_text(self):
        self.run_cli("remember", stdin=PNPM)
        self.assertEqual(self.run_cli("end", "R1", stdin="the team moved\nto bun\n").code, 0)
        self.assertEqual(self.archived()["ended"]["why"], "the team moved to bun")

    def test_end_needs_an_id_and_a_reason(self):
        self.run_cli("remember", stdin=PNPM)
        missing_id = self.run_cli("end")
        self.assertEqual(missing_id, Result(1, "nsit: end needs the id and the reason: nsit end R2 <why it stops applying>"))
        self.assertEqual(self.run_cli("end", "R1").text, "nsit: give the reason it stops applying: nsit end R1 <reason>")
        self.assertEqual(self.run_cli("end", "R1", stdin="who: Ana\n").code, 1)
        self.assertEqual(len(json.loads(read_text(self.paths.memory_file))["items"]), 1)
