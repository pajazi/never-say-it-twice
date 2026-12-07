from __future__ import annotations

import unittest

from nsit.blocks import fence_after, find_blocks, marked_text, marker_lines, merge_section
from nsit.render import SECTION_END, SECTION_START, claude_section
from tests.support import make_item

BLOCK = SECTION_START + "\n- a rule [R1]\n" + SECTION_END


def fenced(body: str, fence: str = "```", close: str = "") -> str:
    return fence + "markdown\n" + body + "\n" + (close or fence) + "\n"


class MarkerLinesTest(unittest.TestCase):
    def test_a_marker_fills_its_own_line(self):
        text = "# Notes\n\n" + BLOCK + "\n"
        self.assertEqual(marker_lines(text), [(9, SECTION_START), (text.index(SECTION_END), SECTION_END)])
        self.assertEqual(find_blocks(text), [(9, len(text) - 1)])

    def test_spaces_tabs_and_crlf_around_a_marker_are_allowed(self):
        text = "  " + SECTION_START + " \t\r\n- a rule [R1]\r\n\t" + SECTION_END + "\r\n"
        self.assertEqual([marker for _, marker in marker_lines(text)], [SECTION_START, SECTION_END])
        start, end = find_blocks(text)[0]
        self.assertEqual((text[:start], text[end:]), ("  ", "\r\n"))

    def test_a_marker_inside_a_line_does_not_count(self):
        for text in ("The block ends with `" + SECTION_END + "`; leave it alone.\n",
                     "The block starts with `" + SECTION_START + "`.\n",
                     "> " + SECTION_START + "\n", SECTION_END + " <- the end\n"):
            self.assertEqual(marker_lines(text), [], text)
            self.assertEqual(find_blocks(text), [])

    def test_markers_inside_fenced_code_do_not_count(self):
        for example in (fenced(BLOCK), fenced(BLOCK, "~~~"), fenced(BLOCK, "````", "`````"), "   " + fenced(BLOCK),
                        fenced("```\n" + BLOCK + "\n```", "~~~"), fenced("```js\n" + BLOCK, "````")):
            self.assertEqual(marker_lines("# Notes\n\n" + example + "\nMore.\n"), [], example)

    def test_a_fence_closes_only_with_its_own_kind_and_length(self):
        text = "````\n```\n~~~\n" + BLOCK + "\n````\n" + BLOCK + "\n"
        self.assertEqual(len(marker_lines(text)), 2)
        self.assertEqual(find_blocks(text), [(text.rindex(SECTION_START), len(text) - 1)])

    def test_a_fence_that_is_never_closed_hides_nothing(self):
        for opener in ("```\nsome code\n", "~~~text\n", "```` \n```\n"):
            text = "# Notes\n\n" + opener + BLOCK + "\n"
            self.assertEqual(find_blocks(text), [(text.index(SECTION_START), len(text) - 1)], opener)

    def test_inline_code_at_the_start_of_a_line_opens_no_fence(self):
        text = "```not a fence``` but inline code\n" + BLOCK + "\n```\ncode\n```\n"
        self.assertEqual(find_blocks(text), [(text.index(SECTION_START), text.index(SECTION_END) + len(SECTION_END))])

    def test_the_fence_that_is_open_after_a_line(self):
        for fence, line, after in (
            ("", "```", "```"), ("", "~~~~sh", "~~~~"), ("", "   ````` md", "`````"), ("", "plain text", ""),
            ("", "``", ""), ("", "    ```", ""), ("", "```not a fence``` but inline code", ""),
            ("```", "```", ""), ("```", "`````", ""), ("```", "```\r", ""), ("```", "~~~", "```"),
            ("```", "```sh", "```"), ("````", "```", "````"), ("~~~", "~~~~ ", ""), ("~~~", "plain text", "~~~"),
        ):
            self.assertEqual(fence_after(fence, line), after, (fence, line))

    def test_unpaired_markers_are_reported(self):
        cases = {
            SECTION_END + "\n": "end marker without a start marker",
            SECTION_START + "\n- line\n": "start marker without an end marker",
            SECTION_START + "\n" + SECTION_START + "\n" + SECTION_END + "\n": "two never-say-it-twice start markers in a row",
            BLOCK + "\n" + SECTION_END + "\n": "end marker without a start marker",
        }
        for text, problem in cases.items():
            with self.assertRaises(ValueError) as caught:
                find_blocks(text)
            self.assertIn(problem, str(caught.exception))
            self.assertEqual(marked_text(text), "")


class MergeSectionTest(unittest.TestCase):
    def setUp(self):
        self.section = claude_section([make_item("R1")])

    def test_round_trip_keeps_every_byte(self):
        for original in ("", "a", "a\n", "a\n\n", "\n", "x\r\ny\r\n", "  trailing spaces  ", "x\r\n\r\ny", "a\n "):
            merged = merge_section(original, self.section)
            self.assertTrue(merged.startswith(original))
            self.assertEqual(merged.count(SECTION_START), 1)
            self.assertEqual(merged.endswith(SECTION_END + "\n"), original.endswith("\n") or not original, original)
            self.assertTrue(merged.rstrip("\n").endswith("\n" + SECTION_END), original)
            self.assertEqual(merge_section(merged, ""), original)
            self.assertEqual(merge_section(merge_section(merged, BLOCK), ""), original)

    def test_a_block_that_ends_the_text_takes_its_blank_line_along(self):
        self.assertEqual(merge_section("a\n\n" + BLOCK, ""), "a")
        self.assertEqual(merge_section("a\r\n\r\n" + BLOCK, ""), "a")
        self.assertEqual(merge_section("a\n" + BLOCK, ""), "a\n")
        self.assertEqual(merge_section("a\n\n" + BLOCK + "\n", ""), "a\n")
        self.assertEqual(merge_section("a\n\n" + BLOCK + "\nb", ""), "a\nb")
        self.assertEqual(merge_section(BLOCK, ""), "")

    def test_a_fenced_example_is_left_alone(self):
        example = "# Notes\n\nThe plugin keeps its rules between two markers:\n\n" + fenced(BLOCK) + "\nDo not edit them.\n"
        merged = merge_section(example, self.section)
        self.assertEqual(merged, example + "\n" + self.section + "\n")
        self.assertEqual(marked_text(merged), self.section)
        self.assertEqual(merge_section(merged, ""), example)

    def test_the_block_is_found_again_below_an_unclosed_fence(self):
        original = "# Notes\n\n```\nnever closed\n"
        merged = merge_section(original, self.section)
        again = merge_section(merged, claude_section([make_item("R1"), make_item("R2", rule="Use tabs.")]))
        self.assertEqual(again.count(SECTION_START), 1)
        self.assertIn("[R2]", again)
        self.assertEqual(merge_section(again, ""), original)

    def test_a_second_block_is_dropped(self):
        text = "# Team\n\n" + self.section + "\n\n## Notes\n\n" + BLOCK + "\n"
        self.assertEqual(merge_section(text, self.section), "# Team\n\n" + self.section + "\n\n## Notes\n")


if __name__ == "__main__":
    unittest.main()
