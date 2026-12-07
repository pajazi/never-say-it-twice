"""Lines the plugin did not write that may say what a new rule says, or its opposite.

The plugin only points at them: it never edits text outside its own block, and keeps no record of these lines.
"""
from __future__ import annotations

import re
from typing import Callable, Iterator, List, Tuple

from .blocks import find_blocks
from .fsio import read_text
from .paths import Paths
from .similar import close

MAX_NOTES = 3
QUOTE_LIMIT = 160
NOT_AN_INSTRUCTION = ("#", "<!--", "```", "~~~", "@")
_TAG = re.compile(r"</?[\w:.-]+>")
NOTE = (
    "note: {} line {} may say the same or the opposite: `{}`. If it does, remove that line with the Edit tool so this"
    " is written once; leave it if it is about something else."
)


def outside_notes(paths: Paths, rule: str, redact: Callable[[str], str]) -> List[str]:
    """A note for each of the first MAX_NOTES lines close to rule; none when a file cannot be read."""
    notes: List[str] = []
    seen = set()
    for path in paths.claude_mds + (paths.agents_md,):
        try:
            real = path.resolve()
            lines = [] if real in seen or not path.is_file() else list(outside_lines(read_text(path)))
        except OSError:
            continue
        seen.add(real)
        for number, line in lines:
            if may_instruct(line) and close(line, rule):
                notes.append(NOTE.format(paths.rel(path), number, quoted(line, redact)))
    return notes[:MAX_NOTES]


def may_instruct(line: str) -> bool:
    """False for a heading, a comment, a code fence, an import and a line that is only a tag, such as <notes>."""
    return not line.startswith(NOT_AN_INSTRUCTION) and not _TAG.fullmatch(line)


def quoted(line: str, redact: Callable[[str], str]) -> str:
    return redact(line).replace("`", "'")[:QUOTE_LIMIT]


def outside_lines(text: str) -> Iterator[Tuple[int, str]]:
    """(line number, stripped line) of each line that does not start inside a marked block."""
    try:
        blocks = find_blocks(text)
    except ValueError:
        blocks = []
    offset = 0
    for number, line in enumerate(text.split("\n"), start=1):
        if not any(start <= offset < end for start, end in blocks):
            yield number, line.strip()
        offset += len(line) + 1
