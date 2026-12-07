from __future__ import annotations

from typing import Optional

from nsit.fsio import atomic_write_text, read_text
from nsit.secrets import REDACTED, Redactor
from nsit.service import SECRET_MESSAGE, MemoryService, Result, failure
from tests.support import PNPM, FakeRedactor, ServiceTestCase, make_context

GITIGNORE = ".claude/never-say-it-twice/.gitignore"
MARKER = FakeRedactor.MARKER
IN_FIELD = "{}: `{}` holds something that looks like a secret; give it without that part"
NOW_A_SECRET = "its {} now matches a secret; record it again without that part"
COMMITS = "rule: Write commit messages in English.\nwhy: The team is international."
BILLING = (
    "rule: Keep the billing area tidy.\nwhy: Customers see it until the rewrite is merged.\npaths: src/billing/\n"
    "until: merged billing-rewrite"
)
COMPOSE = "rule: Start the stack first.\nwhy: The tests need it.\ncommands: docker compose up billing"


class LeakyRedactor(FakeRedactor):
    def redact(self, text: str) -> str:
        return text


class SectionFinder(FakeRedactor):
    def find_pattern(self, text: str) -> Optional[str]:
        return "section" if "## Agreed rules" in text else None


class GuardTest(ServiceTestCase):
    def real(self) -> MemoryService:
        return MemoryService.for_context(make_context(self.root))

    def test_a_secret_left_in_memory_json_blocks_everything(self):
        service = self.service(redactor=LeakyRedactor())
        result = service.remember(PNPM + "quote: the key is " + MARKER)
        self.assertEqual(result, failure(SECRET_MESSAGE.format(FakeRedactor.NAME)))
        self.assertEqual(list(self.kept_files()), [GITIGNORE])

    def test_a_secret_in_the_instruction_files_blocks_memory_json_too(self):
        result = self.service(redactor=SectionFinder()).remember(PNPM)
        self.assertEqual(result, failure(SECRET_MESSAGE.format("section")))
        self.assertEqual(list(self.kept_files()), [GITIGNORE])

    def test_a_corrupt_memory_file_is_reported_and_left_alone(self):
        atomic_write_text(self.paths.memory_file, "{")
        for result in (self.remember(PNPM), self.service().list(), self.service().end("R1", "done")):
            self.assertEqual(result.code, 1)
            self.assertIn(".claude/never-say-it-twice/memory.json is not valid JSON", result.text)
        self.assertEqual(read_text(self.paths.memory_file), "{")
        self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_real_redactor_keeps_env_values_and_keys_out(self):
        value, key = "Qv7" + "x9Lm2" + "Rt8!", "sk-" + "ant-" + "a1B2" * 8
        atomic_write_text(self.root / ".env", "PAYMENT_SIGNING=" + value + "\n")
        body = "rule: Never paste {} into logs.\nwhy: it unlocks {}.\nquote: {}".format(value, key, value)
        result = self.real().remember(body)
        self.assertEqual(result.code, 0)
        kept = read_text(self.paths.memory_file) + read_text(self.root / "CLAUDE.md") + result.text
        for secret in (value, key):
            self.assertNotIn(secret, kept)
        self.assertIn(REDACTED, read_text(self.root / "CLAUDE.md"))

    def test_a_value_added_to_env_later_is_taken_out_of_old_items(self):
        name = "checkout" + "-service"
        self.real().remember("rule: Deploy {} only from main.\nwhy: Releases are cut from main.".format(name))
        atomic_write_text(self.root / ".env", "SERVICE_SECRET=" + name + "\n")
        self.assertEqual(self.real().remember(PNPM).code, 0)
        self.assertEqual(self.real().end("R1", "the service was renamed").code, 0)
        self.assertNotIn(name, read_text(self.paths.memory_file) + read_text(self.root / "CLAUDE.md"))

    def test_a_failed_first_call_leaves_git_nothing_new_but_the_ignore_file(self):
        self.assertEqual(self.service().end("R1", "done").code, 1)
        self.assertEqual(read_text(self.paths.gitignore), "state/\n")
        self.assertTrue(self.paths.lock_file.exists())

    def test_messages_never_show_a_token_that_was_typed(self):
        token = "gh" + "p_" + "A1b2C3d4" * 5
        hidden = failure("there is no active item {}; nsit list shows the ids".format(REDACTED))
        self.assertEqual(self.service(redactor=Redactor()).end(token, "done"), hidden)
        result = self.service(redactor=Redactor()).remember(PNPM + token + ": is the deploy key")
        self.assertEqual(result.code, 1)
        self.assertTrue(result.text.startswith("nsit: line 4: '{}' is not a field;".format(REDACTED)), result.text)


class WrittenOnlyTest(ServiceTestCase):
    """Values the plugin writes itself are never redacted or checked, whatever a .env holds."""

    PLUGIN_WORDS = ["session", "active", "created", "said again", "rule", "block", "s1", "2026-12-05", "CLAUDE"]
    BODY = PNPM + "quote: just for now\nuntil: session\nforbid: run npm install\nenforce: block\n"

    def test_plugin_values_stay_as_written(self):
        redactor = Redactor(self.PLUGIN_WORDS)
        self.assertEqual(redactor.redact("this session is active"), "this {0} is {0}".format(REDACTED))
        self.assertEqual(self.service(redactor=redactor).remember(self.BODY).code, 0)
        item = self.memory()["items"][0]
        self.assertEqual((item["id"], item["kind"], item["status"], item["lives_in"]), ("R1", "rule", "active", "CLAUDE.md"))
        self.assertEqual(item["until"], {"type": "session", "value": "session", "text": "until the end of this session"})
        self.assertEqual((item["source"]["session"], item["source"]["when"]), ("s1", "2026-12-05"))
        self.assertEqual(item["source"]["recorded"], "2026-12-05T10:15:00Z")
        self.assertEqual(item["history"], [{"when": "2026-12-05T10:15:00Z", "event": "created", "session": "s1"}])
        self.assertEqual(item["enforce"]["mode"], "block")
        listed = self.service(redactor=redactor).list().text
        self.assertIn("until the end of the session of 2026-12-05; enforced: the plugin blocks `npm install`; kept in: ", listed)

    def test_a_repeat_still_finds_its_session(self):
        redactor = Redactor(self.PLUGIN_WORDS)
        self.service(redactor=redactor).remember(self.BODY)
        again = self.service(redactor=redactor).remember(self.BODY)
        self.assertTrue(again.text.startswith("Already kept as R1: "), again.text)
        later = self.service("s2", redactor=redactor).remember(self.BODY)
        self.assertTrue(later.text.startswith("Updated R1 (said again, 2 times now): "), later.text)
        events = [(entry["event"], entry["session"]) for entry in self.memory()["items"][0]["history"]]
        self.assertEqual(events, [("created", "s1"), ("said again", "s2")])

    def test_what_people_wrote_is_still_redacted_in_every_free_field(self):
        body = "".join("{}: about {} here\n".format(key, MARKER) for key in ("rule", "why", "who", "when", "how", "quote", "topic"))
        self.assertEqual(self.service(redactor=FakeRedactor()).remember(body).code, 0)
        item = self.memory()["items"][0]
        written = [item["rule"], item["why"]] + [item["source"][key] for key in ("who", "when", "how", "quote")]
        self.assertEqual(written, ["about {} here".format(REDACTED)] * 6)
        self.assertEqual(item["topic"], "about-redacted-here")
        self.assertNotIn(MARKER, "".join(text.decode("utf-8") for text in self.kept_files().values()))

    def test_a_secret_split_over_two_lines_of_a_field_is_still_caught(self):
        half = len(MARKER) // 2
        body = "rule: Rotate it.\nwhy: the value is {}\nwhy: {}\n".format(MARKER[:half], MARKER[half:])
        redactor = FakeRedactor()
        redactor.redact = lambda text: text.replace(MARKER[:half] + " " + MARKER[half:], REDACTED)
        self.assertEqual(self.service(redactor=redactor).remember(body).code, 0)
        self.assertEqual(self.memory()["items"][0]["why"], "the value is " + REDACTED)


class MatchTextTest(ServiceTestCase):
    """Redaction must never change a glob, a command or a branch name: a changed one matches nothing."""

    def test_new_match_text_that_holds_a_secret_is_refused(self):
        cases = {
            "paths": ("src/{}/, lib/".format(MARKER), "src/{}/, lib/".format(REDACTED)),
            "commands": ("deploy {} now".format(MARKER), "deploy {} now".format(REDACTED)),
            "tasks": ("{} work".format(MARKER), "{} work".format(REDACTED)),
            "until": ("merged {}-rewrite".format(MARKER), "{}-rewrite".format(REDACTED)),
            "forbid": ("run deploy {}".format(MARKER), "run deploy {}".format(REDACTED)),
            "same": (MARKER, REDACTED),
            "replaces": ("R1 " + MARKER, "R1 " + REDACTED),
        }
        for field, (value, shown) in cases.items():
            result = self.service(redactor=FakeRedactor()).remember(PNPM + "{}: {}".format(field, value))
            self.assertEqual(result, failure(IN_FIELD.format(field, shown)), field)
        both = self.service(redactor=FakeRedactor()).remember(PNPM + "commands: x {0}\nreplaces: {0}".format(MARKER))
        self.assertEqual(both, failure(IN_FIELD.format("commands", "x " + REDACTED), IN_FIELD.format("replaces", REDACTED)))
        self.assertEqual(self.kept_files(), {})

    def test_a_keyword_is_not_match_text(self):
        redactor = Redactor(["session", "never"])
        self.assertEqual(self.service(redactor=redactor).remember(PNPM + "quote: just for now\nuntil: session").code, 0)
        self.assertEqual(self.service(redactor=redactor).remember(COMMITS + "\nuntil: never").code, 0)
        self.assertEqual([item["until"] and item["until"]["type"] for item in self.memory()["items"]], ["session", None])

    def test_a_stored_item_whose_match_text_now_holds_a_secret_is_ended(self):
        (self.root / "src" / "billing").mkdir(parents=True)
        for body in (BILLING, COMPOSE):
            self.assertEqual(self.remember(body).code, 0)
        result = self.service(redactor=Redactor(["billing"])).remember(COMMITS)
        self.assertEqual(result.code, 0)
        self.assertTrue(result.text.startswith("Saved R3: Write commit messages in English.\n"))
        self.assertTrue(result.text.endswith(
            "\nnote: R1 was ended: " + NOW_A_SECRET.format("paths, until") +
            "\nnote: R2 was ended: " + NOW_A_SECRET.format("commands")
        ), result.text)
        memory = self.memory()
        self.assertEqual([item["id"] for item in memory["items"]], ["R3"])
        first, second = memory["archive"]
        self.assertEqual((first["status"], first["lives_in"]), ("ended", "archive (no longer loaded)"))
        self.assertEqual(first["ended"], {
            "when": "2026-12-05T10:15:00Z", "why": NOW_A_SECRET.format("paths, until"), "by": "never-say-it-twice",
        })
        self.assertEqual(first["applies_to"]["paths"], ["src/{}/**".format(REDACTED)])
        self.assertEqual(first["until"]["value"], REDACTED + "-rewrite")
        self.assertEqual(first["rule"], "Keep the {} area tidy.".format(REDACTED))
        self.assertEqual(second["applies_to"]["commands"], ["docker compose up " + REDACTED])
        self.assertFalse(self.paths.rules_dir.exists())
        kept = "".join(text.decode("utf-8") for text in self.kept_files().values())
        self.assertNotIn("billing", kept)
        self.assertEqual(kept.count("[R3]"), 1)

    def test_the_note_also_follows_a_refusal_and_the_item_stays_ended(self):
        self.remember(BILLING)
        result = self.service(redactor=Redactor(["billing"])).end("R1", "the rewrite was merged")
        self.assertEqual(result, Result(1, (
            "nsit: there is no active item R1; nsit list shows the ids\n"
            "note: R1 was ended: " + NOW_A_SECRET.format("paths, until")
        )))
        self.assertEqual(self.memory()["items"], [])
        self.assertEqual(self.service(redactor=Redactor(["billing"])).remember(COMMITS).text.count("note:"), 0)

    def test_an_archived_item_is_only_redacted(self):
        self.remember(BILLING)
        self.service().end("R1", "the rewrite was merged")
        result = self.service(redactor=Redactor(["billing"])).remember(COMMITS)
        self.assertNotIn("note:", result.text)
        archived = self.memory()["archive"][0]
        self.assertEqual(archived["applies_to"]["paths"], ["src/{}/**".format(REDACTED)])
        self.assertEqual(archived["ended"]["why"], "the rewrite was merged")

    def test_list_shows_it_redacted_and_writes_nothing(self):
        self.remember(BILLING)
        before = self.kept_files()
        text = self.service(redactor=Redactor(["billing"])).list().text
        self.assertIn("R1  Keep the {0} area tidy.  (applies to: src/{0}/**; until branch {0}-rewrite is merged".format(REDACTED), text)
        self.assertEqual(self.kept_files(), before)
