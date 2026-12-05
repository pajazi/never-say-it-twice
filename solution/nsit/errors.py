from __future__ import annotations

from typing import Iterable


class InputError(Exception):
    def __init__(self, messages: Iterable[str]) -> None:
        self.messages = [messages] if isinstance(messages, str) else list(messages)
        super().__init__("; ".join(self.messages))


class StoreError(Exception):
    pass


class SecretBlocked(Exception):
    def __init__(self, what: str) -> None:
        self.what = what
        super().__init__("it still looks like it contains a secret ({})".format(what))
