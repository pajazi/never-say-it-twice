from __future__ import annotations

import unittest

from nsit.errors import InputError
from nsit.memory import ABOUT, ARCHIVE_PLACE, Memory
from tests.support import make_item


class MemoryTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(Memory.empty().to_dict(), {
            "about": ABOUT, "schema": 1, "next_ids": {"R": 1, "L": 1}, "items": [], "archive": [],
        })

    def test_loaded_data_keeps_its_ids_and_unknown_keys(self):
        memory = Memory({"next_ids": {"R": 4}, "items": [make_item("R3")], "archive": [], "extra": True})
        self.assertEqual(list(memory.to_dict()), ["about", "schema", "next_ids", "items", "archive", "extra"])
        self.assertEqual(memory.to_dict()["next_ids"], {"R": 4, "L": 1})
        self.assertEqual([item["id"] for item in memory.items], ["R3"])

    def test_allocate_id_keeps_separate_counters(self):
        memory = Memory.empty()
        ids = [memory.allocate_id(kind) for kind in ("rule", "rule", "lesson", "rule", "lesson")]
        self.assertEqual(ids, ["R1", "R2", "L1", "R3", "L2"])
        self.assertEqual(memory.to_dict()["next_ids"], {"R": 4, "L": 3})

    def test_allocate_id_never_reuses_an_id(self):
        archived = make_item("R7")
        memory = Memory({"next_ids": {"R": 2, "L": 1}, "items": [make_item("R5")], "archive": [archived]})
        self.assertEqual(memory.allocate_id("rule"), "R8")
        self.assertEqual(memory.allocate_id("lesson"), "L1")

    def test_allocate_id_starts_above_the_ids_the_files_show(self):
        memory = Memory.empty()
        self.assertEqual(memory.allocate_id("rule", ["R1", "R3", "L2", "x"]), "R4")
        self.assertEqual(memory.allocate_id("lesson", ["R1", "R3", "L2"]), "L3")
        self.assertEqual(memory.to_dict()["next_ids"], {"R": 5, "L": 4})

    def test_items_stay_in_id_order(self):
        memory = Memory({"items": [make_item("L2"), make_item("R10"), make_item("R2")]})
        memory.add(make_item("R9"))
        memory.add(make_item("L1"))
        self.assertEqual([item["id"] for item in memory.items], ["R2", "R9", "R10", "L1", "L2"])

    def test_get_finds_active_items_only(self):
        memory = Memory.empty()
        item = make_item("R1")
        memory.add(item)
        for written in ("R1", " r1 ", "[R1]", "R1.", "R1 (Use pnpm, not npm)"):
            self.assertIs(memory.get(written), item, written)
        for written in ("R2", "", None, "the pnpm rule", "R11"):
            self.assertIsNone(memory.get(written), written)
        memory.archive_item("R1", "ended", "done", "2026-12-05T10:15:00Z", "the user")
        self.assertIsNone(memory.get("R1"))

    def test_find_same_ignores_wording_details_and_scope(self):
        memory = Memory.empty()
        memory.add(make_item("R1", rule="Don't push straight to main.", paths="src/**"))
        for rule in ("do not push straight to main", "Please don't push straight to main!", "Never push to main"):
            found = memory.find_same(make_item("", rule=rule, commands="git push"))
            self.assertEqual(found and found["id"], "R1" if "straight" in rule else None, rule)

    def test_find_changed_needs_the_same_scope(self):
        memory = Memory.empty()
        memory.add(make_item("R1", rule="Use tabs, not spaces.", paths="a/**, b/**"))
        opposite = make_item("", rule="Use spaces, not tabs.", paths="b/**, a/**")
        self.assertIsNone(memory.find_same(opposite))
        self.assertEqual(memory.find_changed(opposite)["id"], "R1")
        self.assertIsNone(memory.find_changed(make_item("", rule="Use spaces, not tabs.", paths="c/**")))
        self.assertIsNone(memory.find_changed(make_item("", rule="Use spaces, not tabs.")))

    def test_a_dropped_negation_is_a_changed_rule(self):
        memory = Memory.empty()
        memory.add(make_item("R1", rule="Don't deploy on Fridays."))
        self.assertEqual(memory.find_changed(make_item("", rule="Deploy on Fridays."))["id"], "R1")
        self.assertIsNone(memory.find_changed(make_item("", rule="Do not deploy on Fridays.")))

    def test_another_rule_is_neither_same_nor_changed(self):
        memory = Memory.empty()
        memory.add(make_item("R1", rule="Run the unit test suite and the linter before pushing"))
        other = make_item("", rule="Run the unit test suite and the formatter before pushing")
        self.assertIsNone(memory.find_same(other))
        self.assertIsNone(memory.find_changed(other))

    def test_finding_skips_the_item_itself_and_the_archive(self):
        memory = Memory.empty()
        item = make_item("R1")
        memory.add(item)
        self.assertIsNone(memory.find_same(item))
        memory.archive_item("R1", "ended", "done", "2026-12-05T10:15:00Z", "the user")
        self.assertIsNone(memory.find_same(make_item("")))
        self.assertIsNone(memory.find_changed(make_item("", rule="Use npm, not pnpm.")))

    def test_archive_item(self):
        memory = Memory.empty()
        memory.add(make_item("R1"))
        memory.add(make_item("R2", rule="Leave src/legacy/ alone."))
        archived = memory.archive_item("r1", "replaced", "replaced by R3: Use bun.", "2026-12-06T09:00:00Z", "Mia")
        self.assertEqual([item["id"] for item in memory.items], ["R2"])
        self.assertEqual(memory.archive, [archived])
        self.assertEqual(archived["status"], "replaced")
        self.assertEqual(archived["ended"], {"when": "2026-12-06T09:00:00Z", "why": "replaced by R3: Use bun.", "by": "Mia"})
        self.assertEqual(archived["lives_in"], ARCHIVE_PLACE)
        self.assertEqual(archived["rule"], "Use pnpm, not npm.")
        self.assertEqual(archived["source"]["session"], "s1")

    def test_archive_item_rejects_unknown_ids_and_statuses(self):
        memory = Memory.empty()
        memory.add(make_item("R1"))
        with self.assertRaises(InputError):
            memory.archive_item("R9", "ended", "x", "now", "me")
        with self.assertRaises(ValueError):
            memory.archive_item("R1", "deleted", "x", "now", "me")
        self.assertEqual(len(memory.items), 1)


if __name__ == "__main__":
    unittest.main()
