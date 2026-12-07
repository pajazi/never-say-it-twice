from __future__ import annotations

import contextlib
import os
import stat
import time
from pathlib import Path
from typing import Iterator, Union

try:
    import fcntl
except ImportError:
    fcntl = None

PathLike = Union[str, Path]
LOCK_WAIT = 2.0
LOCK_RETRY = 0.02


def read_text(path: PathLike) -> str:
    """The file's exact text (line endings and undecodable bytes kept), or "" when it is missing."""
    try:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as handle:
            return handle.read()
    except FileNotFoundError:
        return ""


def atomic_write_text(path: PathLike, text: str) -> None:
    target = Path(path)
    if target.is_symlink():
        target = target.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(".{}.{}.tmp".format(target.name, os.getpid()))
    try:
        with open(temp, "w", encoding="utf-8", errors="surrogateescape", newline="") as handle:
            handle.write(text)
        if target.exists():
            os.chmod(temp, stat.S_IMODE(target.stat().st_mode))
        os.replace(temp, target)
    except BaseException:
        remove_file(temp)
        raise


def remove_file(path: PathLike) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


@contextlib.contextmanager
def locked(lock_path: PathLike) -> Iterator[None]:
    """Holds the lock file for the block; TimeoutError, an OSError, when another process keeps it for LOCK_WAIT seconds.

    A hook that waited longer would be cut off at its time limit, and a call it was about to deny would go through.
    """
    if fcntl is None:
        yield
        return
    Path(lock_path).parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a") as handle:
        _take(handle.fileno())
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _take(descriptor: int) -> None:
    deadline = time.monotonic() + LOCK_WAIT
    while True:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise TimeoutError("another process held the lock for {} seconds".format(LOCK_WAIT)) from None
            time.sleep(LOCK_RETRY)
