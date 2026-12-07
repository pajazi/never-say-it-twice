from __future__ import annotations

from typing import List, Sequence

from .context import Context
from .fields import parse_fields
from .secrets import Redactor
from .service import MemoryService, Result, failure

HELP_WORDS = ("help", "--help", "-h")
TEXT_FLAG = "--text"
REMEMBER_TEMPLATE = "\n".join([
    "nsit remember <<'EOF'",
    "rule: <one imperative sentence>",
    "why: <the reason given or clearly implied; required>",
    "who: <who said or agreed it>",
    "quote: <their words, without any password, key or token value>",
    "paths: <only if it is limited to some files or folders, e.g. src/pages/checkout/>",
    "commands: <only if it is about running one command, e.g. git push>",
    "until: <only if it ends: YYYY-MM-DD, session, merged <branch>, tag <name>, exists <path>, gone <path>,"
    " or a few words>",
    "forbid: <only if it bans a command or editing files: run git push --force, or edit src/gen/**>",
    "same: <only if it repeats a kept rule: the id at the end of that rule's line, such as R2>",
    "replaces: <only if it changes a kept rule: that rule's id; never for a line without an id>",
    "EOF",
])
USAGE = "\n".join([
    "nsit keeps what this project agreed on: each rule with its reason, its source and where it applies.",
    "Run it on its own in the Bash tool; the plugin runs it, so nothing may be chained to it.",
    "",
    REMEMBER_TEMPLATE,
    "  Leave out every line that does not apply.",
    "  More fields: when, how, tasks, topic, kind (rule or lesson), enforce (block, the default, or remind),"
    " new (yes, when nsit took it for a kept rule and it is another one).",
    "nsit list [--all]        the rules kept now (--all adds the ended and replaced ones)",
    "nsit end <id> <reason>   end a rule that stopped applying",
])
REMEMBER_HINT = "remember reads its fields from a heredoc:\n" + REMEMBER_TEMPLATE


def run(argv: Sequence[str], stdin: str, ctx: Context) -> Result:
    args = list(argv)
    if not args or args[0] in HELP_WORDS:
        return Result(0, USAGE)
    command, rest = args[0], args[1:]
    if command == "remember":
        if rest not in ([], [TEXT_FLAG]) or not stdin.strip():
            return failure(REMEMBER_HINT)
        return MemoryService.for_context(ctx).remember(stdin)
    if command == "list":
        if rest not in ([], ["--all"]):
            return failure("list takes no arguments except --all")
        return MemoryService.for_context(ctx).list(show_all=bool(rest))
    if command == "end":
        return _end(rest, stdin, ctx)
    unknown = Redactor.for_project(ctx.root).redact(command)
    return Result(1, failure("unknown command '{}'".format(unknown)).text + "\n\n" + USAGE)


def _end(rest: List[str], stdin: str, ctx: Context) -> Result:
    if not rest:
        return failure("end needs the id and the reason: nsit end R2 <why it stops applying>")
    fields, errors = parse_fields(stdin)
    plain = " ".join(stdin.split()) if errors and not fields else ""
    reason = " ".join(rest[1:]) or " ".join(fields.get("why", [])) or plain
    return MemoryService.for_context(ctx).end(rest[0], reason, " ".join(fields.get("who", [])))
