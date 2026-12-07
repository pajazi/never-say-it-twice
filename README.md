# never-say-it-twice

A Claude Code plugin that gives a project a memory. It keeps what was agreed, why, who said it and where it
applies, brings it back in later sessions, retires it when it stops applying, and blocks the action when a rule
keeps getting broken.

It makes **no model calls and no network calls**. It is plain Python 3.9+ (standard library only) run by Claude
Code hooks; the Claude session that is already open does the thinking. The plugin is in [solution/](solution/).

## What it does

| Job | What the plugin does |
|---|---|
| Remember what was agreed, and why | When a message states a rule, decision or convention, even in passing, a hook quotes those sentences back to Claude and asks it to record each one: the rule, the reason, who said it, their words and the date. If Claude ends its reply without recording, the plugin holds the reply once and asks again. The rule is written where every later session loads it. |
| Know when a rule stops applying | A rule can carry an end: a date, the end of the session, a branch being merged, a tag, a file appearing or disappearing. The plugin checks these at session start, on every message and at session end. An ended rule leaves the instruction files and is archived with the reason. Instruction lines that name a path the project no longer has are brought up for a fix. |
| Apply a rule only where it belongs | A rule about certain files goes to `.claude/rules/never-say-it-twice/<name>.md` with a `paths:` header, which Claude Code loads only when Claude works on matching files. The rules of a folder are also handed to Claude with its first edit there in a session, so a new file written without reading its neighbours still gets them. A lesson about a command is shown right before that command runs. Everything else goes to one short block in `CLAUDE.md`. |
| Learn from what went wrong | After a failed command, also one hidden behind a pipe, Claude is asked to record the cause as a lesson: what to do, what failed and why, and the error line. In a later session the lesson is brought up before the same command runs. |
| Keep the instructions clean | A rule said again is counted, not written twice. A changed rule replaces the old line. A rule close to a kept one is not saved until Claude says whether it repeats it, changes it or is new. Hand-written lines that say the same or the opposite, repeat each other or name a moved path are handed to Claude to tidy at the end of the reply. A rule that has not come up for 30 days is raised once, so Claude asks whether it still applies. |
| Stop a rule being broken again | A rule that bans a command or editing some files is enforced: the plugin denies that command or edit before it runs and tells Claude which rule stopped it, why, and who set it. A ban on a folder recorded without an explicit block warns once per session. After a complaint that a rule was broken again, the plugin holds the reply until that rule has a block. |

## Install

Needs macOS or Linux with `python3` (3.9 or newer) on the `PATH`. `git` is used for end conditions on branches
and tags and to tell that a path once existed; it is optional.

From this repository's marketplace, inside Claude Code:

```
/plugin marketplace add pajazi/never-say-it-twice
/plugin install never-say-it-twice@never-say-it-twice
```

Or without installing, for one session:

```
claude --plugin-dir /full/path/to/never-say-it-twice/solution
```

There is nothing to configure. The first rule you state in a project creates the files below.

## What it writes, and where

Everything is inside the project. Nothing is written to your home folder or sent anywhere.

| Path | What it holds | Commit it? |
|---|---|---|
| `CLAUDE.md` | One block between `<!-- never-say-it-twice:start -->` and `<!-- never-say-it-twice:end -->`, headed "Agreed rules and lessons", with one line per project-wide rule or lesson. The plugin never edits text outside this block. | yes |
| `.claude/rules/never-say-it-twice/*.md` | Rules that apply to certain files, one file per set of paths, with a `paths:` header. | yes |
| `.claude/never-say-it-twice/memory.json` | The full record of every rule and lesson: rule, why, source (who, when, how, their words), where it applies, end condition, enforcement and history. Ended and replaced items stay here in an archive. | yes |
| `.claude/never-say-it-twice/state/` | Working files for the current machine: a lock, flags for the open session, and an error log. Ignored by git through the plugin's own `.gitignore`. | no |

A kept line reads like this:

```
- Never run `make deploy` from a laptop. Why: Production deploys go through CI. Applies to: before `make deploy`.
  Enforced: the plugin blocks `make deploy`. Source: Sam, said in chat, 2026-12-07. [R4]
```

If your project has an `AGENTS.md` and no `CLAUDE.md`, the plugin creates `CLAUDE.md` with an `@AGENTS.md`
import, so `AGENTS.md` keeps loading.

## Secrets

Nothing the plugin keeps may hold a secret. Before anything is written, every text is checked against the
values in the project's `.env` files (read in memory, never stored) and against known key and token shapes,
passwords in URLs and `KEY=value` pairs. A match is cut out as `[redacted]`, or the save is refused with a
message that says which field to change. The check runs again at every session start, so a value that enters
`.env` later is removed from what was kept earlier. The state files hold session ids and flags only, never a
prompt or a command line.

## How it works

Claude records with a small command, `nsit`, typed in its Bash tool. `nsit` is not a program on the `PATH`:
a hook sees the command, runs it inside the plugin and hands the result back, so no permission prompt is needed.

```
nsit remember <<'EOF'
rule: Do not edit files in src/checkout/
why: Mia is rewriting the checkout on the redesign branch
who: Sam
quote: leave src/checkout/ alone until the redesign branch is merged
paths: src/checkout/
until: merged redesign
EOF

nsit list [--all]         the rules kept now (--all adds the ended and replaced ones)
nsit end R2 <reason>      end a rule that stopped applying
```

Fields: `rule`, `why` (required), `who`, `quote`, `paths`, `commands`, `until`, `forbid`, `same`, `replaces`,
and also `when`, `how`, `tasks`, `topic`, `kind` (rule or lesson), `enforce` (block or remind) and `new`.
An end condition is one of: a date (`2026-12-21`), `session`, `merged <branch>`, `tag <name>`, `exists <path>`,
`gone <path>`, or a few words that only a person can check.

| Hook | What the plugin does there |
|---|---|
| SessionStart | Ends rules whose condition is met, repairs its files if they no longer match its record, and tells Claude how many rules are kept and how to record one. |
| UserPromptSubmit | Ends rules whose condition is met. If the message reads like it states a rule, quotes those sentences and asks Claude to record each. |
| PreToolUse (Bash, Edit, Write, MultiEdit, NotebookEdit) | Runs `nsit` commands. Denies a command or edit that a kept rule forbids. Brings up a lesson once before its command runs, and the rules of a folder with the first edit there. |
| PostToolUse and PostToolUseFailure (Bash) | After a failed command, also one whose failure a pipe hid, asks once for a lesson. |
| Stop | Holds the reply once if a stated rule or a lesson was not recorded, if a rule that was broken again has no block, or if the instruction files need tidying. Claude then gives its full answer again, so the answer is never replaced by a note. |
| SessionEnd | Ends the rules that were only for this session. |

Every hook that reads the kept rules also checks them against today's `.env` values, so a value that becomes a
secret later is removed on the next message.

## Beyond the six jobs

- **Rules that never matter are retired.** A rule that nobody said, changed or ran into for 30 days is raised
  once, so Claude asks whether it still applies.
- **An instruction backed by a check.** A ban is not only a line of text: a hook denies the command or the edit.
- **A command that keeps failing becomes an instruction.** A failed command, also one hidden behind a pipe,
  becomes a lesson that is shown before the same command runs again.
- **Hand-written instructions are looked after too.** Lines outside the plugin's block that are stale, repeated
  or contradicted by a new rule are handed to Claude to fix, once each.
- **It works without the Bash tool.** In a run where Claude has no Bash tool, a record written as text is
  picked up from the reply.

## Limits

- A branch merged by squash or rebase is not seen as merged; that rule stays until someone ends it.
- The check before a command reads it as words, not as a full shell. It can miss an indirect route to a
  forbidden action and can stop a harmless command that only quotes one.
- A rule that holds only for a session ends when Claude exits; resuming that session does not bring it back.
- Two sessions open in the same project at once share the session flags.
- Kept lines are changed with `nsit`. A hand edit inside the plugin's block is undone at the next session start.
- Recording needs Claude's Bash tool. Without it, Claude writes the block as text at the very end of its reply,
  starting `nsit remember --text`, and the plugin reads it from there.
- A line that names a moved path is only reported in a git repository: the plugin asks git whether the path
  once existed, so it never calls an example path or a folder still to be created stale.

## Development

```
python3 -m unittest discover -s tests -t .     # the test suite; passes on Python 3.9 to 3.14, macOS and Linux
claude plugin validate solution                # the plugin manifest and hooks
./try-plugin ~/some-project                    # try it on another project with nothing else loaded
```

The code is in `solution/nsit/`; `solution/hooks/hooks.json` registers the hooks and `solution/hooks/run.py`
is their entry point.
