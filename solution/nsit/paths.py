from __future__ import annotations

from pathlib import Path
from typing import Union

from .fsio import atomic_write_text

DATA_DIR = ".claude/never-say-it-twice"
MEMORY_FILE = DATA_DIR + "/memory.json"
RULES_DIR = ".claude/rules/never-say-it-twice"
GITIGNORE_TEXT = "state/\n"


class Paths:
    def __init__(self, root: Union[str, Path]) -> None:
        self.root = Path(root)
        self.data_dir = self.root / DATA_DIR
        self.memory_file = self.root / MEMORY_FILE
        self.state_dir = self.data_dir / "state"
        self.errors_log = self.state_dir / "errors.log"
        self.lock_file = self.state_dir / "lock"
        self.pending_file = self.state_dir / "pending.json"
        self.reminded_file = self.state_dir / "reminded.json"
        self.tidy_file = self.state_dir / "tidy.json"
        self.gitignore = self.data_dir / ".gitignore"
        self.rules_dir = self.root / RULES_DIR
        self.claude_mds = (self.root / "CLAUDE.md", self.root / ".claude" / "CLAUDE.md")
        self.agents_md = self.root / "AGENTS.md"

    def claude_md(self) -> Path:
        for candidate in self.claude_mds:
            if candidate.exists():
                return candidate
        return self.claude_mds[0]

    def rel(self, path: Union[str, Path]) -> str:
        return Path(path).relative_to(self.root).as_posix()


def ensure_gitignore(paths: Paths) -> None:
    if not paths.gitignore.exists():
        atomic_write_text(paths.gitignore, GITIGNORE_TEXT)
