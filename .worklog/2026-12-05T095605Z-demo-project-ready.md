**Their words:**

(none since the last entry; this reply follows a background workflow finishing)

**What I did:**

- The demo workflow finished.
  - A helper agent wrote a generator script into the Desktop submission folder (`video/make-demo-project.sh`) and used it to build the small made-up demo app, tiny-shop, in a folder next to this repo.
  - A second helper checked it against the video spec, found that a lone `--force` argument was taken as the folder name, fixed that and rebuilt the demo.
  - A third wrote the video plan, `10-demo-video-plan.txt`, into the Desktop folder.
- The builder told me running `npm test` let npm tidy up its own debug logs in their home folder (`~/.npm/_logs`), and older npm debug logs may have been deleted.
- The checker told me it couldn't delete its temporary test folders in the session's scratch folder.
- I checked the demo myself. It has three commits by made-up people with example.com addresses, plus the stale line, the outdated line and the duplicate line planted for the demo. `make test` passes, `npm test` fails with "Missing script", and there is no personal data in the files or commits.
- I made a short test recording with VHS. It produced a clean MP4, so the recording tool works on this Mac.
- The video plan writer noted that the step-1 brief I wrote would print "Until: until …" in rule lines. I'll check that in the step-1 build.
- I updated the status file in the Desktop folder.

**Files changed:** none in the repo from me this time apart from this entry (the step-1 workflow is still writing its files). Outside the repo:
- the new demo project folder;
- the Desktop submission folder: `video/make-demo-project.sh` and `10-demo-video-plan.txt` are new, and `00-status.txt` was updated.

**Where it stands:** not finished. The step-1 build workflow is still running. After it finishes, I'll run my own checks and real Claude sessions, then report step 1 for their review.
