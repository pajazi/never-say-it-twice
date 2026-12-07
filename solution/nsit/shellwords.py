"""Reads a Bash command line as its commands and their words, and names the files a command changes.

It is no shell parser: it knows quotes, operators, comments, $( ) and what usually stands before a command.
"""
from __future__ import annotations

import itertools
import os
import re
import shlex
from typing import Container, List, Optional

OPERATOR_CHARS = "();<>|&\n"
WRAPPERS = frozenset({"sudo", "env", "time", "command", "builtin", "exec", "nohup", "nice"})
PREFIXES = WRAPPERS | {"if", "then", "elif", "else", "while", "until", "do", "{", "!"}
RUNNERS = frozenset({"npx", "bunx", "pnpm", "yarn", "timeout", "xargs"})
SHELLS = frozenset({"bash", "sh", "zsh"})
MOVES = frozenset({"cd", "pushd"})
FILE_COMMANDS = frozenset({"rm", "mv", "cp", "tee", "touch", "truncate"})
IN_PLACE_COMMANDS = frozenset({"sed", "perl"})
GIT_FILE_COMMANDS = frozenset({"rm", "mv", "restore", "checkout"})
NEW_BRANCH = frozenset({"-b", "-B"})
STAGED, WORKTREE = frozenset({"--staged", "-S"}), frozenset({"--worktree", "-W"})
QUOTED_OPERATOR = "quoted-operator"
PWD_COMMAND = ("$(pwd)", "$PWD")
NESTED = 3
_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=.*", re.S)
_CONTINUATION = re.compile(r"(?<!\\)((?:\\\\)*)\\\r?\n")
_QUOTED_COMMENT_OR_BACKTICK = re.compile(
    r"""('[^']*(?:'|\Z)|"(?:\\.|[^"\\])*(?:"|\Z)|\\.)|(?<![^\s;&|()<>])#[^\n]*|(`)""", re.S
)
_IN_PLACE = re.compile(r"-[A-Za-z]*i|--in-place")
_RUNNER_WORD = re.compile(r"-.*|exec|dlx|run|\{\}|\d+(?:\.\d+)?[smhd]?")
_SCRIPT_FLAG = re.compile(r"-[A-Za-z]*c")
_SEPARATOR = re.compile(r"&&|\|\||[;|\n]")


def segments(command: str, nested: int = NESTED) -> List[List[str]]:
    """The commands of a Bash command line, each as its words from the command name on.

    A line continued with a backslash is one line and a # comment is left out. A redirect stays in its command as a
    word of its own; a line shlex cannot read is split on blanks. What a runner (npx, timeout, xargs) or a shell runs
    (bash -c, eval, bash x.sh) is a command too, next to the one that runs it; so is what stands in $( ) or
    backticks, and a command once more from sudo, time, nohup ... on. $(pwd) is read as $PWD.
    """
    return [found for words in _split(command) for found in _with_what_it_runs(words, nested)]


def named_command(line: str) -> List[str]:
    """The one command a line was written for, as a rule or a lesson names it: npm test in cd web && npm test | tail.

    It is the first command that is no cd, without where it is piped or redirected to, the 2 of 2>&1 included; a
    script handed to a shell is that script.
    """
    found = segments(line, 0)
    words = next((words for words in found if words[0] not in MOVES), found[0] if found else [])
    own = words[:next((at for at, word in enumerate(words) if is_operator(word)), len(words))]
    if len(own) < len(words) and own[-1:] and own[-1].isdigit():
        own = own[:-1]
    return script_command(own) or own


def command_words(words: List[str]) -> List[str]:
    """The words from the command name on, the name without its folder; sudo, VAR=value, then, time ... are dropped."""
    start = 0
    while start < len(words) and (words[start] in PREFIXES or _ASSIGNMENT.fullmatch(words[start])):
        start += 1
    return [os.path.basename(words[start])] + words[start + 1:] if start < len(words) else []


def script_command(words: List[str]) -> List[str]:
    """The script file a shell is given, as the command it is: bash -x ci/deploy.sh prod runs deploy.sh prod."""
    if not words or words[0] not in SHELLS:
        return []
    options = list(itertools.takewhile(lambda word: word.startswith("-"), words[1:]))
    rest = words[1 + len(options):]
    if any(map(_SCRIPT_FLAG.fullmatch, options)) or not rest or is_operator(rest[0]):
        return []
    return command_words(rest)


def subcommand_at(words: List[str], names: Container[str]) -> Optional[int]:
    """Where the subcommand of a command stands when it is one of names: its first word that is no option.

    A word right after an option may be that option's value (git -C app push), so it is passed over.
    """
    after_option = False
    for index, word in enumerate(words[1:], 1):
        if word.startswith("-"):
            after_option = True
        elif word in names:
            return index
        elif not after_option:
            return None
        else:
            after_option = False
    return None


def changed(words: List[str], base: str) -> List[str]:
    """The words that name a file a command changes: where > sends its output, and what a writing command gets.

    cp changes only where it copies to. git checkout changes what stands after -- or is a file in base, and nothing
    when it makes a branch; git restore --staged and git rm --cached change the index, not a file.
    """
    targets = [after for word, after in zip(words, words[1:]) if is_operator(word) and ">" in word]
    name = words[0]
    if name == "git":
        return targets + _git_changed(words, base)
    if name in IN_PLACE_COMMANDS:
        writes = any(_IN_PLACE.match(word) for word in words[1:])
    else:
        writes = name in FILE_COMMANDS
    given = _arguments(words) if writes else []
    return targets + (given[-1:] if name == "cp" else given)


def is_operator(word: str) -> bool:
    return bool(word) and set(word) <= set(OPERATOR_CHARS)


def _split(command: str) -> List[List[str]]:
    command = _unquoted(_CONTINUATION.sub(r"\1", command)).replace(*PWD_COMMAND)
    lexer = shlex.shlex(command, posix=True, punctuation_chars=OPERATOR_CHARS)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        words = list(lexer)
    except ValueError:
        words = _SEPARATOR.sub(" ; ", command.replace(">", " > ")).split()
    return [typed for found in _commands(words) for typed in _as_typed(found)]


def _unquoted(command: str) -> str:
    """The line without its comments, with a quoted operator as a plain word and `x` written as $(x).

    Backticks after a heredoc starts are left alone: there they are text far more often than a command.
    """
    heredoc = command.find("<<")
    turns = itertools.cycle(("$(", ")"))

    def piece(found: re.Match) -> str:
        quoted = found.group(1)
        if found.group(2):
            return next(turns) if heredoc < 0 or found.start() < heredoc else found.group(2)
        if quoted is None:
            return ""
        return QUOTED_OPERATOR if is_operator(quoted.strip(quoted[0])) else quoted

    return _QUOTED_COMMENT_OR_BACKTICK.sub(piece, command)


def _commands(words: List[str]) -> List[List[str]]:
    """The words cut where one command ends; what stands in $( ) is a command of its own and the outer one goes on."""
    found: List[List[str]] = [[]]
    current, outer = found[0], []
    for word in words:
        if word == "(" and current and current[-1].endswith("$"):
            outer.append(current)
            word = ";"
        typed = word
        while outer and word.startswith(")"):
            current, word = outer.pop(), word[1:]
        if is_operator(word) and not set(word) & set("<>"):
            current = []
            found.append(current)
        elif word or not typed:
            current.append(word)
    return found


def _as_typed(words: List[str]) -> List[List[str]]:
    """The command without what stands before it, and once more from each wrapper program on: sudo rm x runs sudo.

    env is such a command only when it runs nothing: env FOO=1 npm test is an npm command.
    """
    own = command_words(words)
    lead = len(words) - len(own)
    runs_nothing = not own or is_operator(own[0])
    wrapped = [words[at:] for at in range(lead) if words[at] in WRAPPERS and (runs_nothing or words[at] != "env")]
    return ([own] if own else []) + wrapped


def _with_what_it_runs(words: List[str], nested: int) -> List[List[str]]:
    if not words:
        return []
    return [words] + (_run_by(words, nested - 1) if nested else [])


def _run_by(words: List[str], nested: int) -> List[List[str]]:
    """What a runner runs, read past its own options, numbers and exec, dlx or run, or a shell reads from a string."""
    name, rest = words[0], words[1:]
    if name in RUNNERS:
        while rest and _RUNNER_WORD.fullmatch(rest[0]):
            rest = rest[1:]
        return _with_what_it_runs(command_words(rest), nested)
    if name == "eval":
        return segments(" ".join(rest), nested)
    if name in SHELLS:
        scripts = (script for flag, script in zip(rest, rest[1:]) if _SCRIPT_FLAG.fullmatch(flag))
        from_strings = [found for script in scripts for found in segments(script, nested)]
        return from_strings + _with_what_it_runs(script_command(words), nested)
    return []


def _arguments(words: List[str]) -> List[str]:
    """The words after the first that are no option, no redirect and not the file a redirect reads or writes."""
    return [
        word for before, word in zip(words, words[1:])
        if not word.startswith("-") and not is_operator(word) and not is_operator(before)
    ]


def _git_changed(words: List[str], base: str) -> List[str]:
    at = subcommand_at(words, GIT_FILE_COMMANDS)
    if at is None:
        return []
    rest = words[at:]
    if rest[0] != "checkout":
        return [] if _only_the_index(rest) else _arguments(rest)
    if NEW_BRANCH & set(rest):
        return []
    if "--" in rest:
        return _arguments(rest[rest.index("--"):])
    return [word for word in _arguments(rest) if os.path.lexists(os.path.join(base, word))]


def _only_the_index(rest: List[str]) -> bool:
    given = set(rest)
    if rest[0] == "restore":
        return bool(STAGED & given) and not WORKTREE & given
    return rest[0] == "rm" and "--cached" in given
