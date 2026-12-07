from __future__ import annotations

import json
import unittest

from nsit.fsio import read_text
from tests.support import PNPM, HookFlowTestCase
from tests.test_hook_reminder import BLOCK, SOME_RECORDED, STATED, STOP_REASON, TWO_STATED, block

FENCE = "`" * 3
MARKED = "nsit remember --text <<'EOF'\n" + PNPM + "EOF"
AS_TEXT = "Recorded it.\n\n" + FENCE + "bash\n" + MARKED + "\n" + FENCE + "\n"
UNMARKED = AS_TEXT.replace(" --text", "")
NO_WHY = "nsit remember --text <<'EOF'\nrule: Use pnpm, not npm\nEOF"
NOT_SAVED = (
    "The nsit block in your reply was not saved: nsit: why: missing; give the reason the user gave or clearly implied,"
    " or ask them for it"
)
TOO_MANY = (
    "The nsit block in your reply was not saved: only 5 blocks are read from one reply; write the others again in your"
    " next one"
)
FROZEN = "nsit remember --text <<'EOF'\nrule: Make no changes to app/store.py\nwhy: the audit is still running\nEOF"
FORCE_PUSH = (
    "rule: Never force-push to a shared branch\nwhy: it rewrites history other people already pulled\nwho: example\n"
    "quote: example only\nforbid: run git push --force\n"
)
GENERATED = "rule: Never edit src/gen by hand\nwhy: it is generated\nforbid: edit src/gen/**\n"
INDENTED = "    nsit remember <<'EOF'\n    rule: Use pnpm, not npm\n    why: the lockfile is pnpm\n    EOF\n"
HOW_TO = "How do I tell you a rule so that you always remember it?"
OFFERED = (
    (
        "How does nsit work? Show me what recording a rule would look like, as an example only.",
        "As an example only, this is what recording a rule looks like:\n\n" + FENCE + "bash\nnsit remember <<'EOF'\n"
        + FORCE_PUSH + "EOF\n" + FENCE + "\n\nNothing was recorded.",
    ),
    (
        "Refactor parseRows so it always returns a list.",
        "Done: parseRows now always returns a list.\n\nIf you want that as a project rule I can record it:\n\n" + FENCE
        + "bash\nnsit remember <<'EOF'\n" + GENERATED + "EOF\n" + FENCE + "\n\nJust say so.",
    ),
    (HOW_TO, "You just say it. I then run something like this for you:\n\n" + INDENTED + "\nand it is kept."),
    (HOW_TO, "You just say it. I then run something like this for you:\n\n" + UNMARKED + "\nand it is kept."),
    (STATED, AS_TEXT + "\nShall I?"),
    (STATED, "Without a Bash tool I would write:\n\n" + MARKED + "\n\nNothing was recorded."),
    (STATED, UNMARKED),
    (STATED, "Recorded it.\n\n" + INDENTED),
)
END_OFFERED = (
    (
        "I think we no longer need the pnpm rule since the lockfile bug is fixed, what do you think?",
        "The lockfile bug was fixed upstream in npm 10.9, so the rule is probably no longer needed.\n\nIf you want it"
        " gone I would run:\n\n" + FENCE + "\nnsit end R1 the lockfile bug is fixed, npm is fine again\n" + FENCE
        + "\n\nShall I go ahead, or keep it until CI is moved?",
    ),
    (
        "What is the rule about installs?",
        "The rule is [R1]: use pnpm. To end it you would type `nsit end R1 <reason>`.\n    nsit end R1 some reason"
        " here\n> nsit end R1 quoted\n",
    ),
    (
        "Is the pnpm freeze still on? We always forget to lift those.",
        "Yes, [R1] is still active. I can lift it with:\n\n" + FENCE + "bash\nnsit end R1 the redesign shipped\n"
        + FENCE + "\n\nShall I?",
    ),
    ("we no longer use pnpm", "Done.\n\nnsit end R1 the team moved to bun\n"),
    ("we no longer use pnpm", "Done.\n\n" + FENCE + "\nnsit end --text R1 the team moved to bun\n" + FENCE + "\n"),
)


class TextBlockTest(HookFlowTestCase):
    """Without a Bash tool Claude ends its reply with an nsit remember --text block; Stop reads it from there."""

    def prompt(self, text: str, session: str = "s1") -> str:
        return self.hook("UserPromptSubmit", {"session_id": session, "prompt": text})

    def stop(self, message=None, active: bool = False, session: str = "s1") -> str:
        payload = {"session_id": session, "stop_hook_active": active}
        return self.hook("Stop", payload if message is None else dict(payload, last_assistant_message=message))

    def rules(self) -> list:
        return [item["rule"] for item in self.memory()["items"]] if self.paths.memory_file.exists() else []

    def test_a_marked_block_at_the_end_is_saved_and_counts_as_recorded(self):
        self.prompt(STATED)
        self.assertEqual(self.stop(AS_TEXT), "")
        self.assertEqual(self.rules(), ["Use pnpm, not npm."])
        self.assertEqual(self.memory()["items"][0]["source"]["session"], "s1")
        self.assertIn("[R1]", read_text(self.claude_md))
        self.assertFalse(self.paths.pending_file.exists())
        self.assertEqual(self.stop(AS_TEXT), "")
        self.assertEqual(self.memory()["items"][0]["times_said"], 1)

    def test_a_marked_block_at_the_end_is_saved_when_nothing_is_open(self):
        self.assertEqual(self.prompt("Use pnpm here, npm breaks the lockfile."), "")
        self.assertEqual(self.stop(AS_TEXT), "")
        self.assertEqual(self.rules(), ["Use pnpm, not npm."])
        self.assertEqual(self.stop(FROZEN + "\n" + FENCE + "\n\n", active=True, session="s2"), "")
        self.assertEqual(self.rules(), ["Use pnpm, not npm.", "Make no changes to app/store.py"])
        self.assertFalse(self.paths.pending_file.exists())

    def test_the_marked_block_typed_in_the_bash_tool_works_like_nsit_remember(self):
        self.prompt(STATED)
        code, out, _ = self.bash(MARKED)
        self.assertEqual((code, out.split("\n")[0]), (0, "Saved R1: Use pnpm, not npm."))
        self.assertEqual(self.stop("Recorded it."), "")
        self.assertFalse(self.paths.pending_file.exists())

    def test_an_example_an_offer_or_an_unmarked_block_saves_nothing(self):
        for said, reply in OFFERED:
            self.prompt(said)
            for active in (False, True):
                self.stop(reply, active)
                self.assertFalse(self.paths.memory_file.exists(), reply)
        self.prompt(STATED)
        self.assertEqual(self.stop(UNMARKED), BLOCK)

    def test_an_nsit_end_line_never_ends_a_kept_rule(self):
        self.assertEqual(self.remember(PNPM)[0], 0)
        kept = self.kept_texts()
        for said, reply in END_OFFERED:
            self.prompt(said)
            for active in (False, True):
                self.stop(reply, active)
                self.assertEqual(self.kept_texts(), kept, reply)
        self.prompt("we no longer use pnpm")
        self.assertEqual(self.stop(END_OFFERED[-2][1]), BLOCK)

    def test_a_refused_block_is_named_in_the_block_and_the_next_reply_is_read_once(self):
        self.prompt(STATED)
        self.assertEqual(self.stop("Done:\n" + NO_WHY), block(STOP_REASON, NOT_SAVED))
        self.assertEqual(self.rules(), [])
        self.assertEqual(json.loads(read_text(self.paths.pending_file)), {"session": "s1", "flags": ["asked"]})
        self.assertEqual(self.stop(AS_TEXT, active=True), "")
        self.assertEqual(self.rules(), ["Use pnpm, not npm."])
        self.assertFalse(self.paths.pending_file.exists())

    def test_a_refused_block_blocks_once_when_nothing_is_open(self):
        self.assertEqual(self.stop("Done:\n" + NO_WHY), block(NOT_SAVED))
        self.assertEqual(json.loads(read_text(self.paths.pending_file)), {"session": "s1", "flags": ["asked"]})
        self.assertEqual(self.stop("Done:\n" + NO_WHY), "")
        self.assertFalse(self.paths.pending_file.exists())
        self.assertEqual(self.stop("Done:\n" + NO_WHY, active=True), "")
        self.assertEqual((self.rules(), self.paths.pending_file.exists()), ([], False))

    def test_after_a_block_the_reply_is_read_even_when_stop_hook_active_is_not_set(self):
        self.prompt(STATED)
        self.assertEqual(self.stop("All done."), BLOCK)
        self.assertEqual(self.stop("Nothing to record:\n" + NO_WHY + "\n" + FROZEN), "")
        self.assertEqual(self.rules(), ["Make no changes to app/store.py"])
        self.assertFalse(self.paths.pending_file.exists())

    def test_a_failed_command_is_answered_by_a_lesson_written_as_text(self):
        failed = {"session_id": "s1", "tool_name": "Bash", "tool_input": {"command": "pnpm test"}, "error": "Exit code 1"}
        self.hook("PostToolUseFailure", failed)
        lesson = "kind: lesson\nrule: Run pnpm install first\nwhy: node_modules was missing\n"
        self.assertEqual(self.stop("Fixed.\n\nnsit remember --text <<'END'\n" + lesson + "END"), "")
        self.assertEqual([item["kind"] for item in self.memory()["items"]], ["lesson"])

    def test_one_block_for_two_stated_rules_still_asks_about_the_other(self):
        self.prompt(TWO_STATED)
        self.assertEqual(self.stop(FROZEN + "\n"), block(SOME_RECORDED.format(2, "1 was")))
        self.assertEqual(self.rules(), ["Make no changes to app/store.py"])

    def test_at_most_five_blocks_are_run_and_anything_but_a_text_is_ignored(self):
        self.prompt(STATED)
        for message in (["nsit remember --text"], {"text": AS_TEXT}, 7, None, ""):
            self.assertEqual(self.stop(message), BLOCK, message)
            self.prompt(STATED)
        blocks = [FROZEN.replace("store", "store{}".format(number)).replace("\nEOF", "\nnew: yes\nEOF") for number in range(7)]
        self.assertEqual(self.stop("\n".join(blocks)), block(TOO_MANY))
        self.assertEqual(len(self.rules()), 5)
        self.assertEqual(self.stop("\n\n".join(blocks[5:]), active=True), "")
        self.assertEqual(len(self.rules()), 7)

    def test_the_message_is_never_written(self):
        self.prompt(STATED)
        self.stop("Use the phrase open-sesame-please.\n" + NO_WHY)
        written = "".join(read_text(path) for path in self.root.rglob("*") if path.is_file())
        self.assertNotIn("sesame", written)
        self.assertNotIn("Use pnpm", written)


if __name__ == "__main__":
    unittest.main()
