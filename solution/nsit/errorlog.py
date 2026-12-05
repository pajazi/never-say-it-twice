from __future__ import annotations

import traceback
from pathlib import Path

from .context import Context
from .fsio import atomic_write_text, read_text
from .paths import Paths, ensure_gitignore
from .secrets import Redactor

LOG_LIMIT = 100 * 1024
LINE_LIMIT = 2000


def log_error(ctx: Context, event: str, error: BaseException) -> None:
    """Appends one redacted line about error to errors.log, keeping the newest half past LOG_LIMIT; never raises."""
    try:
        paths = Paths(ctx.root)
        text = read_text(paths.errors_log) + _line(ctx, event, error) + "\n"
        if len(text) > LOG_LIMIT:
            text = _newest_half(text)
        atomic_write_text(paths.errors_log, text)
        ensure_gitignore(paths)
    except Exception:
        pass


def _line(ctx: Context, event: str, error: BaseException) -> str:
    frames = traceback.extract_tb(error.__traceback__)
    where = " (at {}:{})".format(Path(frames[-1].filename).name, frames[-1].lineno) if frames else ""
    line = " ".join("{} {} {}: {}{}".format(ctx.timestamp, event, type(error).__name__, error, where).split())
    return _redactor(ctx.root).redact(line)[:LINE_LIMIT]


def _redactor(root: Path) -> Redactor:
    try:
        return Redactor.for_project(root)
    except Exception:
        return Redactor()


def _newest_half(text: str) -> str:
    tail = text[-(LOG_LIMIT // 2):]
    return tail[tail.find("\n") + 1:]
