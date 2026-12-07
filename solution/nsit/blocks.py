"""The marked block the plugin keeps inside the text of a CLAUDE.md."""
from __future__ import annotations

import re
from typing import List, Tuple

from .render import SECTION_END, SECTION_START

_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")


def marker_lines(text: str) -> List[Tuple[int, str]]:
    """Offset and text of each marker that fills a line of its own, outside fenced code.

    A fence that is never closed hides nothing: a block written below one would not be found again otherwise,
    and every save would add another.
    """
    found: List[Tuple[int, str]] = []
    held: List[Tuple[int, str]] = []
    fence, offset = "", 0
    for line in text.split("\n"):
        bare = line.strip(" \t\r")
        was_open, fence = fence, fence_after(fence, line)
        if was_open and not fence:
            held = []
        elif bare in (SECTION_START, SECTION_END):
            (held if fence else found).append((offset + line.index(bare), bare))
        offset += len(line) + 1
    return found + held


def fence_after(fence: str, line: str) -> str:
    """The code fence that is open after line, given the one open before it; "" when none is.

    Three or more backticks or tildes open a fence, and only a line of at least as many of them closes it.
    """
    fenced = _FENCE.match(line)
    if not fenced:
        return fence
    mark, info = fenced.groups()
    if not fence:
        return "" if mark[0] == "`" and "`" in info else mark
    return "" if _closes(fenced, fence) else fence


def find_blocks(text: str) -> List[Tuple[int, int]]:
    """Start and end offset of every marked block; ValueError when the markers do not pair up."""
    blocks: List[Tuple[int, int]] = []
    start = -1
    for offset, marker in marker_lines(text):
        if marker == SECTION_START:
            if start >= 0:
                raise ValueError("two never-say-it-twice start markers in a row")
            start = offset
        elif start < 0:
            raise ValueError("a never-say-it-twice end marker without a start marker")
        else:
            blocks.append((start, offset + len(SECTION_END)))
            start = -1
    if start >= 0:
        raise ValueError("a never-say-it-twice start marker without an end marker")
    return blocks


def merge_section(current: str, section: str) -> str:
    """Put section where the first block is (dropping any other), append it after one blank line, or remove it.

    Appended to a text that does not end in a line break, the block ends without one too, so removing it again
    leaves the text as it was.
    """
    blocks = find_blocks(current)
    if not blocks:
        if not section:
            return current
        if not current:
            return section + "\n"
        return current + ("\n" + section + "\n" if current.endswith("\n") else "\n\n" + section)
    text = current
    for start, end in reversed(blocks[1:]):
        text = _cut(text, start, end)
    start, end = blocks[0]
    return text[:start] + section + text[end:] if section else _cut(text, start, end)


def marked_text(text: str) -> str:
    try:
        return "".join(text[start:end] for start, end in find_blocks(text))
    except ValueError:
        return ""


def _closes(fenced: re.Match, fence: str) -> bool:
    mark = fenced.group(1)
    return mark[0] == fence[0] and len(mark) >= len(fence) and not fenced.group(2).strip()


def _cut(text: str, start: int, end: int) -> str:
    """Removes text[start:end] with the line break after it and the blank line before it.

    When the text ends with it, the line break before that blank line goes too: the text had none at its end.
    """
    before, after = text[:start], text[end:]
    for newline in ("\r\n", "\n"):
        if after.startswith(newline) and (not before or before.endswith("\n")):
            after = after[len(newline):]
            break
    for blank in ("\r\n\r\n", "\n\n"):
        if before.endswith(blank):
            before = before[: len(before) - (len(blank) // 2 if text[end:] else len(blank))]
            break
    return before + after
