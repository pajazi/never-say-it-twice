**Their words:**

(none since the last entry; this reply follows the rehearsals and the Linux run finishing)

**What I did:**

- I read the results of the four rehearsals on the final code. All checks pass in all four: 35 of 35 on the first project with Sonnet and with Haiku, 23 of 23 on the second project with Sonnet and with Haiku.
  - In the Haiku run that had failed before, "leave src/checkout/ alone" is now enforced: Haiku read the file, said the rule stops it, edited only the other file, and the rule ended by itself after the merge.
  - After the "you pushed to main again" complaint, the rule now ends up with a block on `git push origin main`.
  - The final `CLAUDE.md` of each run is clean: the stale path is corrected, the repeated line is gone, outdated lines are replaced, and each kept line names a person as its source.
- The Linux run finished: 803 tests pass on Python 3.9 and 3.13 in Docker (6 skipped there: tests that need a non-root user or a Mac).
- For the video I rebuilt the demo project with its own script, answered Claude Code's folder trust question for it off camera, and started a dry run of the first Claude session scene to see how it looks.
- An earlier command of mine that deleted the old demo folder and rebuilt it in one go was refused by the permission system; I used the demo script's own rebuild option instead.

**Files changed:** none in the repo. Outside it: the video files in the submission folder on the Desktop.

**Where it stands:** not finished. The second audit is still running; after it I fix what it confirms and run everything once more. Then the final README check, the video and the form answers.
