from __future__ import annotations

import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

TIMEOUT = 3


class GitInfo:
    """Read-only questions to git about the project; when git cannot answer, the result is None or False."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._usable: Optional[bool] = None

    def resolve(self, ref: str) -> Optional[str]:
        """The full hash of the commit ref names."""
        return self._output("rev-parse", "--verify", "--quiet", ref + "^{commit}") if _plain(ref) else None

    def is_ancestor(self, older: str, newer: str) -> Optional[bool]:
        """Whether newer contains older; None when git could not say."""
        if not (_plain(older) and _plain(newer)):
            return None
        done = self._run("merge-base", "--is-ancestor", older, newer)
        return {0: True, 1: False}.get(done.returncode) if done else None

    def commit_time(self, ref: str) -> Optional[datetime]:
        stamp = self._output("show", "-s", "--format=%ct", ref + "^{commit}") if _plain(ref) else None
        try:
            return datetime.fromtimestamp(int(stamp or ""), timezone.utc)
        except (ValueError, OverflowError, OSError):
            return None

    def current_branch(self) -> Optional[str]:
        return self._output("symbolic-ref", "--quiet", "--short", "HEAD") or None

    def tag_exists(self, name: str) -> bool:
        done = self._run("show-ref", "--verify", "--quiet", "refs/tags/" + name) if _plain(name) else None
        return done is not None and done.returncode == 0

    def _output(self, *args: str) -> Optional[str]:
        done = self._run(*args)
        return done.stdout.decode("utf-8", "replace").strip() if done and done.returncode == 0 else None

    def _run(self, *args: str) -> Optional[subprocess.CompletedProcess]:
        """One finished git call. Without a repository or git, or after a timeout, no further call is made."""
        if self._usable is None:
            probe = self._call("rev-parse", "--git-dir")
            self._usable = probe is not None and probe.returncode == 0
        return self._call(*args) if self._usable else None

    def _call(self, *args: str) -> Optional[subprocess.CompletedProcess]:
        try:
            return subprocess.run(
                ["git", "-C", str(self.root), *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=TIMEOUT,
                env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"),
            )
        except ValueError:
            return None
        except (OSError, subprocess.SubprocessError):
            self._usable = False
            return None


def _plain(ref: object) -> bool:
    """A name git cannot take for an option."""
    return isinstance(ref, str) and bool(ref) and not ref.startswith("-")
