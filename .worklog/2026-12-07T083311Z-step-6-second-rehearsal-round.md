**Their words:**

(none since the last entry; this reply follows the four rehearsals finishing)

**What I did:**

- I read the results of the four rehearsals run against the code with the first round of fixes.
  - Sonnet on the first project passed all 35 checks: every rule was kept with its reason and source, the checkout rule ended on the merge, a failing test hidden behind a pipe now produced a lesson, the outdated lines were replaced, and the stale path and the repeated line in `CLAUDE.md` were tidied at the end of a reply.
  - With Haiku, lessons are now recorded, and the lesson was brought up before the test command in the next session.
- Two faults remain, both seen with Haiku:
  - The plugin threw away a correct block. Haiku recorded "Leave src/checkout/ alone ..." with a line asking to block edits there, and the plugin dropped that line because it did not read "leave alone" as a ban. A later session then edited the folder.
  - After a complaint that a rule was broken again ("You pushed straight to main again. I told you ..."), Haiku recorded the rule without a block, so nothing enforced it.
- I sent both to the fixer agent that owns that part of the code: accept "leave alone" and similar wordings as a ban, never drop a block on a command, and after a complaint hold the reply once until the rule has a block.
- I corrected three checks in my own rehearsal script that wrongly required one specific test command.
- One remaining red check is a model decision, not a plugin fault: Sonnet saw a test fail on a missing fixture, did not find the script that builds it, and chose not to record a lesson.

**Files changed:** none by me in the repo. The two fixer agents are still changing files in `solution/` and `tests/`.

**Where it stands:** not finished. Waiting for the two fixers. Then I run all tests and all four rehearsals on the final code, have the fixes audited once more, and continue with the README check, the video and the form answers.
