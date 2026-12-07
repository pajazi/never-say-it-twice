from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from typing import List, Optional, Tuple

ON_ITS_OWN = "run nsit as a command on its own (no pipes, redirects or chained commands)"
ONE_LINE = "nsit takes one line; give the fields of nsit remember in a heredoc: nsit remember <<'EOF' ... EOF"
OPERATORS = ON_ITS_OWN + "; quote any reason that contains ( ) ; < > | or &"
QUOTES = "the quotes in this nsit command do not match; quote the whole reason or give it in a heredoc"
UNCLOSED = "the heredoc is never closed; end it with a line that is just {}"
OPERATOR_CHARS = frozenset("();<>|&")
CHAINS = frozenset({"&&", "||", ";", "|", "&"})

_FIRST_WORD = re.compile(r"\s*nsit(?=$|[\s;&|()<>])")
_STDERR_TO_STDOUT = r"[ \t]+2>&1[ \t]*$"
_HEREDOC = r"(?<!<)<<(?!<)(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([A-Za-z_][\w.-]*))"
_HEREDOC_AT_END = re.compile(_HEREDOC + r"(?:" + _STDERR_TO_STDOUT + r"|[ \t]*$)")
_HEREDOC_ANYWHERE = re.compile(_HEREDOC)
_PREFIX = re.compile(r"time|[A-Za-z_]\w*=.*", re.S)
_TEXT_BLOCK = re.compile(r"\s*nsit remember --text <<'([^'\n]+)'\s*")
_FENCE = re.compile(r"\s*(?:`{3,}|~{3,})[\w+-]*\s*")


@dataclass(frozen=True)
class NsitCall:
    argv: Tuple[str, ...]
    stdin: str


class CommandError(Exception):
    """Its message is shown to Claude."""


def parse_bash(command: str) -> Optional[NsitCall]:
    """The nsit call a Bash command is, or None; CommandError when nsit is called but not on its own."""
    if "nsit" not in command:
        return None
    command = _without_leading_comments(command.replace("\r\n", "\n"))
    if not _FIRST_WORD.match(command):
        if _not_on_its_own(command):
            raise CommandError(ON_ITS_OWN)
        return None
    first, _, rest = command.lstrip().partition("\n")
    first = _without_comment(first)
    heredoc = _HEREDOC_AT_END.search(first)
    if heredoc:
        stdin = _heredoc_body(rest, _word(heredoc), strip_tabs=bool(heredoc.group(1)))
        first = first[: heredoc.start()]
    elif rest.strip():
        raise CommandError(OPERATORS if _HEREDOC_ANYWHERE.search(first) else ONE_LINE)
    else:
        stdin = ""
    return NsitCall(argv=tuple(_tokens(re.sub(_STDERR_TO_STDOUT, "", first))[1:]), stdin=stdin)


def text_blocks(text: str) -> List[str]:
    """The nsit remember --text blocks that end a text: after them come only blank lines and code fence lines.

    A block written anywhere else is an example or an offer and is never returned, and neither is any other nsit
    call. A heredoc that is never closed runs to the end of the text, so parse_bash says what is wrong with it.
    """
    lines = text.replace("\r\n", "\n").split("\n")
    blocks: List[str] = []
    index = 0
    while index < len(lines):
        first = _TEXT_BLOCK.fullmatch(lines[index])
        end = index + 1
        if first:
            closing = (at for at in range(end, len(lines)) if _matches_end(lines[at], first.group(1), False))
            end = next(closing, len(lines) - 1) + 1
            blocks.append("\n".join(lines[index:end]))
        elif lines[index].strip() and not _FENCE.fullmatch(lines[index]):
            blocks = []
        index = end
    return blocks


def _without_leading_comments(command: str) -> str:
    lines = command.split("\n")
    while lines and (not lines[0].strip() or lines[0].lstrip().startswith("#")):
        lines.pop(0)
    return "\n".join(lines)


def _without_comment(line: str) -> str:
    """The line up to a # that starts a word outside quotes, as in bash (PR#12 keeps its #)."""
    index, quote = 0, ""
    while index < len(line):
        char = line[index]
        if quote:
            if char == "\\" and quote == '"':
                index += 1
            elif char == quote:
                quote = ""
        elif char in "'\"":
            quote = char
        elif char == "\\":
            index += 1
        elif char == "#" and (index == 0 or line[index - 1] in " \t"):
            return line[:index]
        index += 1
    return line


def _word(heredoc: re.Match) -> str:
    return next(group for group in heredoc.groups()[1:] if group is not None)


def _matches_end(line: str, word: str, strip_tabs: bool) -> bool:
    return (line.lstrip("\t") if strip_tabs else line).strip() == word


def _heredoc_body(rest: str, word: str, strip_tabs: bool) -> str:
    lines = rest.split("\n")
    for index, line in enumerate(lines):
        if _matches_end(line, word, strip_tabs):
            if any(after.strip() for after in lines[index + 1:]):
                raise CommandError(ON_ITS_OWN)
            return "".join((body.lstrip("\t") if strip_tabs else body) + "\n" for body in lines[:index])
    raise CommandError(UNCLOSED.format(word))


def _tokens(line: str) -> List[str]:
    tokens = _words(line)
    if tokens is None:
        raise CommandError(QUOTES)
    if any(token and set(token) <= OPERATOR_CHARS for token in tokens):
        raise CommandError(OPERATORS)
    return tokens


def _words(line: str) -> Optional[List[str]]:
    lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        return list(lexer)
    except ValueError:
        return None


def _not_on_its_own(command: str) -> bool:
    """True when a one-line command runs nsit after &&, ||, ;, | or &, or after only VAR=value words or time.

    Nothing else is guessed at: a command of several lines, or one that shlex cannot read, is left alone.
    """
    if "\n" in command.strip():
        return False
    tokens = _words(_without_comment(command)) or []
    if "nsit" not in tokens:
        return False
    if all(_PREFIX.fullmatch(token) for token in tokens[: tokens.index("nsit")]):
        return True
    return any(token == "nsit" and before in CHAINS for before, token in zip(tokens, tokens[1:]))
