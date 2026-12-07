from __future__ import annotations

import json
import unittest

from nsit.fsio import atomic_write_text, read_text
from nsit.render import SECTION_END, SECTION_START, claude_section, rules_file
from nsit.secrets import REDACTED
from tests.support import README_HEREDOC, HookFlowTestCase

PNPM = "rule: Use pnpm, not npm\nwhy: npm rewrites the lockfile\nwho: Mia (tech lead)"
CHECKOUT = (
    "rule: Leave src/pages/checkout/ alone\nwhy: the redesign branch rewrites the whole page\n"
    "paths: src/pages/checkout/\nuntil: merged redesign\nquote: hands off the checkout until redesign is merged"
)
TESTS_FIRST = "rule: Run the tests before pushing\nwhy: CI is slow\ncommands: git push"
NO_RULES = "never-say-it-twice: no rules kept yet for this project."
ON_ITS_OWN = "nsit: run nsit as a command on its own (no pipes, redirects or chained commands)\n"
PROTOCOL = """When the user states a rule, decision, convention or constraint for this project (even in passing, and \
including ones that last only until something happens), record it at once with the Bash tool; the plugin runs it, and \
nothing may be chained to it:
nsit remember <<'EOF'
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
EOF
Leave out every line that does not apply, and never write a password, key or token value in any field. Kept rules \
end in their id, like [R2]: change or end them only with nsit, never by editing their lines. When one stops applying: \
nsit end <id> <reason>. nsit list shows them all. A rule with a forbid line is enforced: the plugin stops that command \
or edit before it runs. When a command fails for a reason a later session would hit again, record the fix the same way \
with a kind: lesson line. Without a Bash tool, write the block as plain text at the very end of your reply, with \
--text after remember (nsit remember --text <<'EOF' ... EOF); the plugin reads it from there."""


class SessionFlowTest(HookFlowTestCase):
    def test_session_one_records_and_session_two_reports(self):
        (self.root / "src" / "pages" / "checkout").mkdir(parents=True)
        self.assertEqual(self.context("s1"), NO_RULES + "\n" + PROTOCOL)
        code, out, _ = self.remember(PNPM)
        expected = "Saved R1: Use pnpm, not npm.\n  why: npm rewrites the lockfile.\n  applies to: whole project\n"
        self.assertEqual((code, out), (0, expected + "  kept in: CLAUDE.md\n"))
        code, out, _ = self.remember(CHECKOUT)
        self.assertEqual(code, 0)
        self.assertIn("\n  kept in: .claude/rules/never-say-it-twice/src-pages-checkout.md\n", out)
        code, out, _ = self.remember(TESTS_FIRST)
        self.assertTrue(out.endswith("\n  applies to: before `git push`\n  kept in: CLAUDE.md\n"), out)
        wide, scoped, command = self.memory()["items"]
        self.assertEqual((wide["id"], wide["source"]["who"], wide["source"]["session"]), ("R1", "Mia (tech lead)", "s1"))
        self.assertEqual(scoped["until"]["text"], "until branch redesign is merged")
        self.assertEqual(read_text(self.claude_md), claude_section([wide, command]) + "\n")
        self.assertIn("- Use pnpm, not npm. Why: npm rewrites the lockfile. Applies to: whole project.", read_text(self.claude_md))
        self.assertIn("- Run the tests before pushing. Why: CI is slow. Applies to: before `git push`.", read_text(self.claude_md))
        rules = read_text(self.paths.rules_dir / "src-pages-checkout.md")
        self.assertEqual(rules, rules_file(["src/pages/checkout/**"], [scoped]))
        self.assertTrue(rules.startswith('---\npaths:\n  - "src/pages/checkout/**"\n---\n'))
        warned = "Enforced: the plugin warns once per session before edits to src/pages/checkout/**. "
        self.assertIn("Until: branch redesign is merged. " + warned + "Source: the user, said in chat, ", rules)
        self.assertEqual(read_text(self.paths.gitignore), "state/\n")
        self.assertEqual(self.context("s2"), (
            "never-say-it-twice keeps 3 rules for this project: 2 in CLAUDE.md, 1 in .claude/rules/never-say-it-twice/"
            " (Claude Code loads those when you work on their paths). Full records: .claude/never-say-it-twice/memory.json.\n"
        ) + PROTOCOL)
        self.assertNotIn("shown before", self.context("s2") + "".join(self.kept_texts()))

    def test_a_repeat_from_another_session_raises_times_said(self):
        self.remember(PNPM, "s1")
        code, out, _ = self.remember(PNPM.replace("Use pnpm, not npm", "use pnpm not npm"), "s2")
        self.assertTrue(out.startswith("Updated R1 (said again, 2 times now): Use pnpm, not npm.\n"))
        items = self.memory()["items"]
        self.assertEqual((len(items), items[0]["times_said"]), (1, 2))
        self.assertEqual([entry["session"] for entry in items[0]["history"]], ["s1", "s2"])
        self.assertIn("keeps 1 rule for this project: 1 in CLAUDE.md.", self.context("s3"))

    def test_same_says_a_kept_rule_again_in_other_words(self):
        self.remember(PNPM, "s1")
        again = "rule: Only pnpm in this repo, never npm\nwhy: pnpm is faster in CI\nwho: Ana\npaths: apps/web/\nsame: [R1]"
        code, out, _ = self.remember(again, "s2")
        expected = "Updated R1 (said again, 2 times now): Use pnpm, not npm.\n  why: npm rewrites the lockfile.\n"
        self.assertEqual((code, out), (0, expected + "  applies to: whole project\n  kept in: CLAUDE.md\n"))
        item = self.memory()["items"][0]
        self.assertEqual(item["history"][-1]["source"], {"who": "Ana", "why": "pnpm is faster in CI", "paths": ["apps/web/**"]})
        self.assertEqual(read_text(self.claude_md), claude_section([item]) + "\n")
        self.assertIn("Source: Mia (tech lead), said in chat, ", read_text(self.claude_md))
        code, _, err = self.remember(again.replace("[R1]", "R7"), "s3")
        self.assertEqual((code, err), (1, "nsit: same: there is no active item R7; nsit list shows the ids\n"))

    def test_template_text_left_in_is_not_taken_for_a_value(self):
        template = PROTOCOL.split("\n")
        copied = [PNPM] + [line for line in template if line.startswith(("paths:", "commands:", "until:", "forbid:", "same:", "replaces:"))]
        code, out, _ = self.remember("\n".join(copied + ["quote: free text"]))
        self.assertEqual((code, out.split("\n")[2:4]), (0, ["  applies to: whole project", "  kept in: CLAUDE.md"]))
        item = self.memory()["items"][0]
        self.assertEqual((item["until"], item["enforce"], item["source"]["quote"]), (None, None, ""))
        code, _, err = self.remember("rule: Freeze the API\nwhy: launch\nuntil: merged <branch>\ncommands: git checkout <branch>")
        self.assertEqual((code, err), (1, (
            "nsit: until: fill in <branch> or leave the line out\nnsit: commands: fill in <branch> or leave the line out\n"
        )))
        code, _, err = self.remember(PNPM + "\nexpiry date: 2026-12-31\nstatus: agreed")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("nsit: line 5: 'status' is not a field; the fields are rule, why, who, "), err)
        self.assertEqual(len(self.memory()["items"]), 1)

    def test_a_changed_rule_replaces_the_old_one(self):
        self.remember("rule: Use tabs, not spaces\nwhy: the team agreed", "s1")
        code, out, _ = self.remember("rule: Use spaces, not tabs\nwhy: the linter wants them", "s2")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("Saved R2: Use spaces, not tabs.\n"))
        self.assertTrue(out.endswith("\n  replaces: R1 (moved to the archive)\n"))
        text = read_text(self.claude_md)
        self.assertEqual((text.count("[R1]"), text.count("[R2]")), (0, 1))
        self.assertEqual(self.memory()["archive"][0]["ended"]["why"], "replaced by R2: Use spaces, not tabs")

    def test_replace_and_end_keep_the_users_text_byte_for_byte(self):
        top, bottom = "# Shop\r\n\r\nHouse rules: tabs, not spaces.  \nCafé ✓\n", "\n## Notes by hand\nKeep this.\n"
        atomic_write_text(self.claude_md, top)
        self.remember(PNPM)
        self.assertTrue(read_text(self.claude_md).startswith(top + "\n" + SECTION_START + "\n"))
        atomic_write_text(self.claude_md, read_text(self.claude_md) + bottom)
        code, out, _ = self.remember("rule: Use bun, not pnpm\nwhy: bun installs faster\nreplaces: [R1]")
        self.assertTrue(out.endswith("\n  replaces: R1 (moved to the archive)\n"))
        text = read_text(self.claude_md)
        self.assertEqual(text.split(SECTION_START)[0], top + "\n")
        self.assertTrue(text.endswith(SECTION_END + "\n" + bottom))
        self.assertEqual((text.count("[R2]"), text.count("[R1]")), (1, 0))
        archived = self.memory()["archive"][0]
        self.assertEqual((archived["id"], archived["status"]), ("R1", "replaced"))
        self.assertEqual(archived["ended"]["why"], "replaced by R2: Use bun, not pnpm")
        code, out, _ = self.bash("nsit end [R2] the team went back to pnpm")
        self.assertEqual(out, "Ended R2: Use bun, not pnpm.\n  why: the team went back to pnpm.\n  removed from: CLAUDE.md\n")
        self.assertEqual(read_text(self.claude_md), top + bottom)
        self.assertEqual(self.memory()["archive"][1]["ended"]["why"], "the team went back to pnpm")
        self.assertEqual(self.memory()["items"], [])


class CommandFlowTest(HookFlowTestCase):
    def test_other_commands_and_tools_get_no_output(self):
        commands = ("ls -la", "git status", 'echo "nsit remember"', "cat > notes.txt <<'EOF'\nnsit list\nEOF", README_HEREDOC,
                    "echo `date +%Y` nsit list", "args=(nsit list --all)\necho \"${args[@]}\"",
                    "[[ $x =~ ^(nsit list|foo)$ ]] && echo match", "echo $'it\\'s done; nsit list'", "cat solution/nsit/cli.py")
        for command in commands:
            self.assertEqual(self.pre_tool_use(command), "", command)
        self.assertEqual(self.pre_tool_use("nsit list", tool="Read"), "")
        self.assertEqual(self.hook("Stop", {"session_id": "s1"}), "")
        self.assertFalse(self.paths.data_dir.exists())

    def test_malformed_calls_get_a_failing_rewrite(self):
        cases = {
            "cd src && nsit list": ON_ITS_OWN,
            "ls; nsit list": ON_ITS_OWN,
            "NSIT=1 nsit list": ON_ITS_OWN,
            "time nsit list": ON_ITS_OWN,
            "nsit list | head -5": ON_ITS_OWN[:-1] + "; quote any reason that contains ( ) ; < > | or &\n",
            "nsit remember <<'EOF'\nwhy: nobody said what\nEOF": "nsit: rule: missing; give one imperative sentence\n",
            "nsit remember <<'EOF'\nrule: a\nwhy: b": "nsit: the heredoc is never closed; end it with a line that is just EOF\n",
            "nsit remember": "nsit: remember reads its fields from a heredoc:\nnsit remember <<'EOF'\nrule: <one",
            "nsit end R1": "nsit: give the reason it stops applying: nsit end R1 <reason>\n",
            "nsit forget R1": "nsit: unknown command 'forget'\n",
            "nsit gh" + "p_" + "A1b2C3d4" * 5: "nsit: unknown command '{}'\n".format(REDACTED),
        }
        for command, message in cases.items():
            code, out, err = self.bash(command)
            self.assertEqual((code, out), (1, ""), command)
            self.assertTrue(err.startswith(message), err)
        self.assertFalse(self.paths.memory_file.exists())

    def test_stderr_sent_to_stdout_is_accepted(self):
        self.assertEqual(self.bash("nsit list 2>&1"), (0, "No active rules or lessons.\n", ""))
        code, out, _ = self.bash("nsit remember <<'EOF' 2>&1\n" + PNPM + "\nEOF")
        self.assertEqual((code, out.split("\n")[0]), (0, "Saved R1: Use pnpm, not npm."))
        code, out, _ = self.bash("nsit end R1 we moved to bun 2>&1")
        self.assertEqual((code, out.split("\n")[1]), (0, "  why: we moved to bun."))

    def test_printf_prints_awkward_text_exactly(self):
        rule = "Don't run \"rm -rf $HOME\" or `date`; 100% sure \\n stays \\\\ and %s too, café ✓ & <b>"
        code, out, _ = self.remember("rule: " + rule + "\nwhy: it's dangerous")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("Saved R1: " + rule + ".\n  why: it's dangerous.\n"))
        self.assertEqual(self.memory()["items"][0]["rule"], rule)
        code, out, _ = self.bash("nsit list")
        self.assertTrue(out.startswith("Active (1):\nR1  " + rule + ".  (applies to: whole project"))

    def test_help_and_list(self):
        code, out, _ = self.bash("nsit help")
        self.assertEqual(code, 0)
        self.assertIn("nsit end <id> <reason>", out)
        self.assertIn("\n" + "\n".join(PROTOCOL.split("\n")[1:13]) + "\n", out)
        self.assertEqual(self.bash("nsit list"), (0, "No active rules or lessons.\n", ""))


class LeadingSlashTest(HookFlowTestCase):
    def test_a_path_with_a_leading_slash_is_kept_and_enforced_from_the_project_root(self):
        (self.root / "src" / "gen").mkdir(parents=True)
        body = "rule: Never edit the generated client.\nwhy: Codegen overwrites it.\npaths: /src/gen/\nforbid: edit /src/gen/**"
        code, out, _ = self.remember(body)
        self.assertEqual((code, "note:" in out), (0, False), out)
        self.assertIn("\n  applies to: src/gen/**\n  kept in: .claude/rules/never-say-it-twice/src-gen.md\n", out)
        self.assertIn('paths:\n  - "src/gen/**"\n', read_text(self.paths.rules_dir / "src-gen.md"))
        for file_path in (str(self.root / "src" / "gen" / "client.ts"), "src/gen/client.ts"):
            edit = {"session_id": "s2", "tool_name": "Edit", "tool_input": {"file_path": file_path}}
            answer = json.loads(self.hook("PreToolUse", edit))["hookSpecificOutput"]
            self.assertEqual(answer["permissionDecision"], "deny", file_path)
        other = {"session_id": "s2", "tool_name": "Edit", "tool_input": {"file_path": "src/app.ts"}}
        self.assertEqual(self.hook("PreToolUse", other), "")


if __name__ == "__main__":
    unittest.main()
