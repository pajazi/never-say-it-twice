**Their words:**

Please finish this in the next 15-20min that is the time limit I am giving you for this
After this we can publish this package correct?

**What I did:**

- I stopped the third audit workflow unfinished, because its findings could not be handled inside their time limit. Its results were not read.
- I read the six rehearsals that ran on the final code (Haiku and Sonnet on both made-up projects, the account's default model on the first, Opus on the second):
  - Sonnet and the default model passed all 35 checks on the first project; Haiku passed 34 of 35, and the one miss is a rule saved without its folder but with the block on that folder, which worked.
  - On the second project Sonnet and Opus passed 25 of 26; the one red check is my checker tripping over the word "FileNotFoundError" inside the lesson text, and the sessions themselves ran the fixture step first and passed.
  - Haiku on the second project passed 22 of 26. Two of the misses are real: a rule stated without any cue word ("every exporter function starts with a docstring ...") was not recorded by Haiku, so the new file did not follow it. I left the rule detector as it is and report this as a known limit.
- The Linux run finished: 933 tests pass on Python 3.9 and 3.13 in Docker.
- I updated `README.md` for what was added today (rules handed over at the first edit in a folder, rules that never come up, the text form without the Bash tool, the complaint flow, the git note) and added a section on what goes beyond the six jobs.
- I recorded the final video on the final code with real Claude Code sessions (Sonnet) on the made-up tiny-shop project, added the caption bar, a title card and a closing card, and joined it: `demo.mp4` in the submission folder on the Desktop, 2 minutes 49 seconds, 1920x1080. I found that captions ended before the thing they describe was on screen, changed the tool so a caption stays until the next one, and rebuilt the video from the same recordings.
- I rewrote the form answers in the submission folder: the short summary, the full description, the check answer, the status file and the description of the video.
- I ran `./check` one last time: no FAIL; the one WARN is about work log entries that are not committed yet.
- I committed nothing and pushed nothing.

**Files changed:**

- `README.md`
- Outside the repo, in the submission folder on the Desktop: `demo.mp4`, `00-status.txt`, `02-short-summary.txt`, `03-full-description.txt`, `07-does-check-pass.txt`, `10-demo-video-plan.txt`, and in `video/`: `build_video.py`, `scenes.py`, `demo-env.sh`, `pretrust.tape`.

**Where it stands:** done from my side inside their time limit, and waiting for them. Not committed: the whole of step 6 (about 100 files under `solution/` and `tests/`, the README, the marketplace file and the work log entries). To publish they still have to commit, push `main`, upload the video and submit the form. Not done: the third audit was stopped; a rule stated without a cue word can be missed by a small model.
