from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Optional, Union


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class Context:
    root: Path
    session_id: str = ""
    now: datetime = field(default_factory=_utc_now)
    session_over: bool = False

    @classmethod
    def from_hook(cls, payload: dict, env: Mapping[str, str]) -> Context:
        root = Path(env.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd())
        return cls.create(root, session_id=str(payload.get("session_id") or ""))

    @classmethod
    def create(cls, root: Union[str, Path], session_id: str = "", now: Optional[datetime] = None) -> Context:
        moment = now or _utc_now()
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return cls(root=Path(root), session_id=session_id, now=moment.astimezone(timezone.utc))

    @property
    def today(self) -> str:
        """The day on this machine, as the user and Claude Code name it; timestamps stay in UTC."""
        return self.now.astimezone().strftime("%Y-%m-%d")

    @property
    def timestamp(self) -> str:
        return self.now.strftime("%Y-%m-%dT%H:%M:%SZ")
