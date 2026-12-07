from __future__ import annotations

import unittest

from nsit.command import ON_ITS_OWN, OPERATORS, CommandError, NsitCall, parse_bash, text_blocks

HEREDOC = "nsit remember <<'EOF'\nrule: Use pnpm: npm breaks the lockfile\nwhy: $HOME and `date` stay as typed\nEOF"
BODY = "rule: Use pnpm: npm breaks the lockfile\nwhy: $HOME and `date` stay as typed\n"


def parses(command: str, *argv: str, stdin: str = ""):
    return lambda self: self.assertEqual(parse_bash(command), NsitCall(argv=argv, stdin=stdin))


def ignores(*commands: str):
    def check(self):
        for command in commands:
            self.assertIsNone(parse_bash(command), command)
    return check


def refuses(command: str, message: str):
    def check(self):
        with self.assertRaises(CommandError) as caught:
            parse_bash(command)
        self.assertIn(message, str(caught.exception))
    return check


class ParseBashTest(unittest.TestCase):
    test_plain_list = parses("nsit list", "list")
    test_flag = parses("  nsit list --all", "list", "--all")
    test_no_arguments = parses("nsit")
    test_trailing_newline = parses("nsit list\n", "list")
    test_end_reason_words = parses("nsit end R2 the redesign was merged", "end", "R2", "the", "redesign", "was", "merged")
    test_quoted_reason = parses("nsit end R2 \"it's merged (PR 12)\"", "end", "R2", "it's merged (PR 12)")
    test_comment_is_dropped = parses("nsit list # show them", "list")
    test_quoted_heredoc = parses(HEREDOC, "remember", stdin=BODY)
    test_bare_heredoc = parses(HEREDOC.replace("<<'EOF'", "<<EOF"), "remember", stdin=BODY)
    test_double_quoted_heredoc = parses(HEREDOC.replace("<<'EOF'", '<< "EOF"'), "remember", stdin=BODY)
    test_other_terminator = parses("nsit remember <<'END'\nrule: a\nEND\n\n", "remember", stdin="rule: a\n")
    test_tab_stripping_heredoc = parses("nsit remember <<-EOF\n\trule: a\n\t\twhy: b\n\tEOF", "remember", stdin="rule: a\nwhy: b\n")
    test_empty_heredoc = parses("nsit remember <<'EOF'\nEOF", "remember")
    test_end_with_heredoc = parses("nsit end R1 <<'EOF'\nwhy: done\nEOF", "end", "R1", stdin="why: done\n")
    test_hash_inside_a_word_is_kept = parses("nsit end R1 fixed PR#12", "end", "R1", "fixed", "PR#12")
    test_crlf_heredoc = parses(HEREDOC.replace("\n", "\r\n") + "\r\n", "remember", stdin=BODY)
    test_comment_lines_before_the_call = parses("# record the rule\n\nnsit list", "list")
    test_comment_after_the_heredoc_word = parses(HEREDOC.replace("<<'EOF'", "<<'EOF' # the rule"), "remember", stdin=BODY)
    test_stderr_to_stdout_is_ignored = parses("nsit list 2>&1", "list")
    test_stderr_to_stdout_after_a_reason = parses("nsit end R1 \"it's merged\" 2>&1  # done", "end", "R1", "it's merged")
    test_stderr_to_stdout_after_a_heredoc = parses(HEREDOC.replace("<<'EOF'", "<<'EOF' 2>&1"), "remember", stdin=BODY)
    test_stderr_to_stdout_before_a_heredoc = parses(HEREDOC.replace("<<'EOF'", "2>&1 <<'EOF'"), "remember", stdin=BODY)

    test_other_commands = ignores("ls -la", "git status", "", "npm test -- --watch", "nsitx list", "./nsit list")
    test_mentions = ignores(
        'echo "nsit remember"',
        "echo 'cd x && nsit list'",
        "echo nsit list",
        "# nsit list",
        "grep -r 'nsit end' .",
        "git commit -m \"Docs: run nsit list; nsit end R1 when done\"",
        "ls # && nsit list",
        "command -v nsit || echo missing",
        "ls | grep nsit",
        "echo \"unclosed && nsit list",
    )
    test_what_the_shell_would_not_run_as_a_chain_is_left_alone = ignores(
        "(nsit list)",
        "echo $(nsit list)",
        "echo `nsit help`",
        "env NSIT=1 nsit list",
        "if true; then nsit list; fi",
    )
    test_commands_of_several_lines_are_never_touched = ignores(
        "echo hi\nnsit list",
        "ls; nsit remember <<'EOF'\nrule: a\nEOF",
        "cat <<'EOF'\nhi\nEOF\nnsit list",
        "cd src && \\\nnsit list",
    )
    test_heredoc_bodies_of_other_commands = ignores(
        "cat > notes.txt <<'EOF'\nnsit remember\nls && nsit list\nEOF",
        "git commit -m \"$(cat <<'EOF'\nSay \"nsit remember\" first.\nEOF\n)\"",
        "cat <<-EOF\n\tnsit list\n\tEOF\necho done",
        "git commit -m \"$(cat <<'EOF'\nDocs: use a 6\" indent\nnsit end R1 <reason> now archives it\nEOF\n)\"",
    )

    test_chained_after_and = refuses("cd src && nsit list", ON_ITS_OWN)
    test_chained_after_or = refuses("false || nsit end R1 done", ON_ITS_OWN)
    test_chained_after_semicolon = refuses("ls; nsit list", ON_ITS_OWN)
    test_chained_after_semicolon_without_space = refuses("ls;nsit list", ON_ITS_OWN)
    test_piped_into = refuses("cat notes | nsit remember", ON_ITS_OWN)
    test_after_a_background_job = refuses("sleep 1 & nsit list", ON_ITS_OWN)
    test_after_a_here_string = refuses("cat <<< 'x'; nsit list", ON_ITS_OWN)
    test_after_an_assignment = refuses("NSIT=1 nsit list", ON_ITS_OWN)
    test_after_assignments_and_time = refuses("A=1 B='x y' time nsit list", ON_ITS_OWN)
    test_after_time = refuses("time nsit list", ON_ITS_OWN)
    test_quoted_as_the_command_word = refuses("'nsit' list", ON_ITS_OWN)
    test_chained_with_a_trailing_newline = refuses("cd src && nsit list\n", ON_ITS_OWN)
    test_pipe_after_nsit = refuses("nsit list | head", OPERATORS)
    test_redirect = refuses("nsit list > rules.txt", OPERATORS)
    test_redirect_stderr_to_a_file = refuses("nsit list 2> errors.txt", OPERATORS)
    test_chained_after_nsit = refuses("nsit list && ls", OPERATORS)
    test_semicolon_without_space = refuses("nsit list;ls", OPERATORS)
    test_unquoted_parentheses = refuses("nsit end R1 merged (PR 12)", OPERATORS)
    test_here_string = refuses("nsit remember <<< 'rule: a'", OPERATORS)
    test_text_after_terminator = refuses(HEREDOC + "\ngit push", ON_ITS_OWN)
    test_unbalanced_quotes = refuses("nsit end R1 it's done", "quotes")
    test_missing_terminator = refuses("nsit remember <<'EOF'\nrule: a\nwhy: b", "end it with a line that is just EOF")
    test_multi_line_without_heredoc = refuses("nsit end R1\nthe redesign was merged", "heredoc")
    test_pipe_after_a_heredoc = refuses(HEREDOC.replace("<<'EOF'", "<<'EOF' | cat"), OPERATORS)

    def test_body_ends_at_the_first_terminator_line(self):
        call = parse_bash("nsit remember <<'EOF'\nrule: a\n  EOF  \n\n")
        self.assertEqual(call.stdin, "rule: a\n")

    def test_messages_never_include_the_command(self):
        with self.assertRaises(CommandError) as caught:
            parse_bash("cd private-folder && nsit list")
        self.assertNotIn("private-folder", str(caught.exception))


class TextBlocksTest(unittest.TestCase):
    FENCE = "`" * 3
    MARKED = HEREDOC.replace("nsit remember", "nsit remember --text")
    OTHER = "nsit remember --text <<'END'\nrule: Tag every release\nwhy: the changelog needs it\nEND"

    def test_a_marked_block_that_ends_the_text_is_found_plain_or_fenced(self):
        fenced = "\n".join(["I recorded it:", "", self.FENCE + "bash", self.MARKED, self.FENCE, "", ""])
        for text in ("Noted.\n\n" + self.MARKED, fenced, fenced.replace("\n", "\r\n"), self.MARKED + "\n~~~\n  \n"):
            self.assertEqual(text_blocks(text), [self.MARKED], text)
        self.assertEqual(parse_bash(self.MARKED), NsitCall(argv=("remember", "--text"), stdin=BODY))

    def test_several_blocks_at_the_end_are_all_found_in_their_order(self):
        between = "\n" + self.FENCE + "\n\n" + self.FENCE + "sh\n"
        text = "Both recorded.\n" + self.FENCE + "\n" + self.MARKED + between + self.OTHER + "\n" + self.FENCE
        self.assertEqual(text_blocks(text), [self.MARKED, self.OTHER])
        self.assertEqual(text_blocks(self.MARKED + "\nand\n" + self.OTHER), [self.OTHER])

    def test_a_block_that_does_not_end_the_text_is_an_example_or_an_offer(self):
        for after in ("Shall I?", "Nothing was recorded.", "nsit list", self.FENCE + "\nJust say so.", HEREDOC):
            self.assertEqual(text_blocks(self.MARKED + "\n" + after), [], after)

    def test_only_the_marked_form_counts(self):
        not_marked = (
            HEREDOC, "nsit end R1 it shipped", "nsit remember --text", "$ " + self.MARKED, "- " + self.MARKED,
            self.MARKED.replace("<<'EOF'", "<<EOF"), self.MARKED.replace("--text", "--text --now"),
            self.MARKED.replace("nsit remember", "nsit  remember"), self.MARKED.replace("--text ", ""), "",
            "Write it as `nsit remember --text <<'EOF' ... EOF`.", self.MARKED.replace("<<'EOF'", "<<'EOF' 2>&1"),
        )
        for text in not_marked:
            self.assertEqual(text_blocks(text), [], text)
        indented = "\n".join("    " + line for line in self.MARKED.split("\n"))
        self.assertEqual(text_blocks(indented), [indented])
        self.assertEqual(parse_bash(indented).stdin, "    " + BODY.replace("\n", "\n    ", 1))

    def test_what_stands_in_the_body_is_not_read_as_a_block_or_as_other_text(self):
        body = self.MARKED.replace("why:", "nsit remember --text <<'X'\nShall I?\nwhy:")
        self.assertEqual(text_blocks("Noted.\n" + body), [body])

    def test_a_heredoc_that_is_never_closed_runs_to_the_end_and_fails_as_one(self):
        text = "nsit remember --text <<'EOF'\nrule: Use pnpm\n" + self.FENCE + "\nDone."
        self.assertEqual(text_blocks("Noted.\n" + text), [text])
        with self.assertRaises(CommandError):
            parse_bash(text)
