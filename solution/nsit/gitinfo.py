from __future__ import annotations

import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional, Sequence, Set, Tuple

TIMEOUT = 3
EVER_COMMITTED = (
    "--literal-pathspecs", "-c", "log.showSignature=false", "-c", "log.follow=false",
    "log", "--no-renames", "--relative", "--name-only", "--format=", "-z", "--",
)


class GitInfo:
    """Read-only questions to git about the project; when git cannot answer, the result is None or False.

    An answer is kept for the life of the object, so what many rules ask about, such as the trunk, costs one call.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self._usable: Optional[bool] = None
        self._answers: Dict[Tuple[str, ...], Optional[subprocess.CompletedProcess]] = {}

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

    def user_name(self) -> Optional[str]:
        """The name git puts on this project's commits."""
        return self._output("config", "user.name") or None

    def tag_exists(self, name: str) -> bool:
        done = self._run("show-ref", "--verify", "--quiet", "refs/tags/" + name) if _plain(name) else None
        return done is not None and done.returncode == 0

    def ignored(self, paths: Sequence[str]) -> Set[str]:
        """Those of the paths that a .gitignore rule covers, whether they exist or are tracked or not.

        No path when git cannot say.
        """
        asked = [path for path in paths if _plain(path)]
        done = self._run("-c", "core.quotePath=false", "check-ignore", "--no-index", "--", *asked) if asked else None
        if done is None or done.returncode not in (0, 1):
            return set()
        return set(done.stdout.decode("utf-8", "replace").splitlines())

    def once_committed(self, paths: Sequence[str]) -> Set[str]:
        """Those of the paths that a commit behind what is checked out held, as a file or as a folder of one.

        One call for them all. No path when git cannot say: without a repository, before its first commit, after
        a timeout. A path that leaves the project is never one of them, nor is one only another branch has.
        """
        asked = [path for path in paths if _inside(path)]
        done = self._run(*EVER_COMMITTED, *asked) if asked else None
        if done is None or done.returncode != 0:
            return set()
        held = set(done.stdout.decode("utf-8", "replace").split("\0"))
        held |= {name[:end] for name in held for end in range(len(name)) if name[end] == "/"}
        return {path for path in asked if path.rstrip("/") in held}

    def _output(self, *args: str) -> Optional[str]:
        done = self._run(*args)
        return done.stdout.decode("utf-8", "replace").strip() if done and done.returncode == 0 else None

    def _run(self, *args: str) -> Optional[subprocess.CompletedProcess]:
        """A finished git call, made once per question. Without a repository or git, or after a timeout, none is."""
        if self._usable is None:
            probe = self._call("rev-parse", "--git-dir")
            self._usable = probe is not None and probe.returncode == 0
        if not self._usable:
            return None
        if args not in self._answers:
            self._answers[args] = self._call(*args)
        return self._answers[args]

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


def _inside(path: object) -> bool:
    """A relative path that stays in the project: git refuses the whole question for one that does not."""
    if not _plain(path) or path.startswith("/") or "\0" in path:
        return False
    return bool(path.strip("/")) and ".." not in path.split("/")
