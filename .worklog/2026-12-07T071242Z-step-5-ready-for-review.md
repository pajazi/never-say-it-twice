**Their words:**

(none since the last entry; this reply follows my builder agent reporting back)

**What I did:**

- The builder agent finished step 5 in about 12 minutes and reported 635 passing tests. It added:
  - a refusal to save a rule that is close to one already kept, until Claude says whether it repeats it, changes it or is a different rule;
  - a note, when a new rule is saved, that points Claude at hand-written lines in `CLAUDE.md` or `AGENTS.md` that may say the same or the opposite;
  - a line at the start of a session naming the lines of `CLAUDE.md` that mention a path no longer in the project;
  - a check at the start of a session that writes the kept rules back when their files no longer match the plugin's record.
- The builder told me it ran `git stash` and `git stash pop` once while comparing line lengths. I checked: the stash list is empty and the changed files are the expected ones.
- I ran the tests, the plugin validation and `./check` myself, and read the new code.
- I ran one round of three real Haiku sessions (45 seconds):
  - Session 1: the person said the project switched to pnpm. The rule was saved, and Claude removed the outdated hand-written npm line from `CLAUDE.md`.
  - Session 2: the person repeated the rule in other words. No second line was added. Claude did not call the plugin at all, so the refusal of a near-duplicate was not seen in a real session; it is covered by unit tests only.
  - Session 3, after I renamed a folder: asked whether anything was out of date, Claude corrected the hand-written line that named the old folder.
- I changed one wording myself, with its test: when the line that names a missing path is one the plugin keeps, Claude is told to change it through the plugin and not by editing the line.
- All 635 tests pass on Python 3.9 and 3.14.

**Files changed:**

- By the builder agent: `solution/nsit/similar.py`, `solution/nsit/intake.py`, `solution/nsit/outside.py`, `solution/nsit/stale.py`, `solution/nsit/memory.py`, `solution/nsit/service.py`, `solution/nsit/fields.py`, `solution/nsit/cli.py`, `solution/nsit/handlers/ended.py`, `solution/nsit/handlers/session_start.py`, and in `tests/`: `test_similar.py`, `test_service_close.py`, `test_outside_lines.py`, `test_stale.py`, `test_hook_sync.py`, `test_cli.py`, `test_fields.py`, `test_repeat.py`.
- By me afterwards: `solution/nsit/handlers/session_start.py`, `tests/test_stale.py`.

**Where it stands:** step 5 is done in about 20 minutes and waiting for them to review and commit. Known limits: the plugin only points at hand-written lines, Claude decides and makes the edit; "close" is a word-overlap guess, so it can ask about two rules that are in fact different; a line removed by hand from the plugin's block comes back at the next session start.
