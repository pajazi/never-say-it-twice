from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

from .envfiles import load_env_values
from .redactions import CHECK_PATTERNS, DETECTORS, REDACTED, REDACTIONS, STRONG_PATTERNS

__all__ = ["CHECK_PATTERNS", "ENV_VALUE", "REDACTED", "STRONG_PATTERNS", "Redactor", "load_env_values"]

ENV_VALUE = "value from a .env file"
PLAIN_WORD = re.compile(r"[A-Za-z]{1,12}")
MAX_PASSES = 4


def _env_pattern(value: str) -> str:
    """A short plain word counts only as a whole word ('dev' leaves 'development' alone), a number as a whole number.

    The marker next to it does not make it whole, so redacting twice changes nothing.
    """
    escaped = re.escape(value)
    if value.isdigit():
        return r"(?<![\d\]])" + escaped + r"(?![\d\[])"
    return r"(?<![A-Za-z0-9\]])" + escaped + r"(?![A-Za-z0-9\[])" if PLAIN_WORD.fullmatch(value) else escaped


def _hidden(match: re.Match) -> str:
    """The marker stays as it is written, in any letter case."""
    return match.group(0) if match.group(0).lower() == REDACTED else REDACTED


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for inner in value.values():
            yield from _strings(inner)
    elif isinstance(value, (list, tuple)):
        for inner in value:
            yield from _strings(inner)


class Redactor:
    def __init__(self, env_values: Iterable[str] = ()) -> None:
        values = {value for value in env_values if value and value.lower() != REDACTED}
        values |= {json.dumps(value, ensure_ascii=False)[1:-1] for value in values}
        ordered = sorted(values, key=lambda value: (-len(value), value))
        alternatives = "|".join(_env_pattern(value) for value in [REDACTED] + ordered)
        self._env_values = re.compile(alternatives, re.IGNORECASE) if ordered else None

    @classmethod
    def for_project(cls, root: Path) -> Redactor:
        return cls(load_env_values(root))

    def redact(self, text: str) -> str:
        """Redacts until nothing changes (one hidden value can uncover the next), so redacting twice changes nothing."""
        for _ in range(MAX_PASSES):
            before = text
            if self._env_values is not None:
                text = self._env_values.sub(_hidden, text)
            for pattern, replacement in REDACTIONS:
                text = pattern.sub(replacement, text)
            if text == before:
                break
        return text

    def find_pattern(self, text: str) -> Optional[str]:
        """Names the first known secret format in text (keys, tokens, private keys), not .env values."""
        for name, pattern in DETECTORS:
            if pattern.search(text):
                return name
        return None

    def find_secret(self, text: str) -> Optional[str]:
        """Names the first kind of secret still in text; never returns the secret itself."""
        found = self.find_pattern(text)
        if found is None and self._env_values is not None:
            if any(match.group(0).lower() != REDACTED for match in self._env_values.finditer(text)):
                return ENV_VALUE
        return found

    def find_secret_in(self, value: Any) -> Optional[str]:
        """find_secret over every string inside value; dict keys are field names, not kept text."""
        for text in _strings(value):
            found = self.find_secret(text)
            if found:
                return found
        return None

    def redact_data(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.redact(value)
        if isinstance(value, dict):
            return {key: self.redact_data(inner) for key, inner in value.items()}
        if isinstance(value, list):
            return [self.redact_data(inner) for inner in value]
        if isinstance(value, tuple):
            return tuple(self.redact_data(inner) for inner in value)
        return value
