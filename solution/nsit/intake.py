"""What a remember call is checked for before anything is saved: its fields, secrets, and made-up ends or bans."""
from __future__ import annotations

from typing import Dict, List, Tuple

from .conditions import NO_BAN, NO_END_CUE, edit_ban, says_it_bans, says_when_it_ends
from .context import Context
from .errors import InputError
from .fields import parse_fields
from .globs import folder_globs
from .model import FREE_FIELDS, MATCH_FIELDS, build_item, redact_written
from .secrets import Redactor

SECRET_IN_FIELD = "{}: `{}` holds something that looks like a secret; give it without that part"
END_CUE_FIELDS = ("rule", "why", "quote")


def read_item(body: str, ctx: Context, redactor: Redactor) -> Tuple[dict, Dict[str, List[str]], List[str]]:
    """The item and the fields of a remember body, and the notes about what was dropped from it."""
    fields, errors = parse_fields(body)
    if errors:
        raise InputError(errors)
    _clean(fields, redactor)
    item = build_item(fields, ctx, "")
    applies = item["applies_to"]
    applies["paths"] = folder_globs(applies["paths"], ctx.root)
    _refuse(redact_written(item, redactor.redact))
    said = [" ".join(fields.get(key, [])) for key in END_CUE_FIELDS]
    if item["until"] and not says_when_it_ends(said):
        raise InputError([NO_END_CUE])
    notes: List[str] = []
    if item["enforce"] and not says_it_bans(said):
        item["enforce"] = None
        del fields["forbid"]
        fields.pop("enforce", None)
        notes.append(NO_BAN)
    item["enforce"] = item["enforce"] or edit_ban(item["rule"], applies["paths"])
    return item, fields, notes


def _clean(fields: Dict[str, List[str]], redactor: Redactor) -> None:
    """Redacts the free text typed into fields; match text must not change, or it would match nothing.

    An until line is checked once it is parsed, with the item: only then is it known to be more than a keyword.
    """
    for key in FREE_FIELDS:
        if fields.get(key):
            fields[key] = [redactor.redact(" ".join(fields[key]))]
    changed: Dict[str, str] = {}
    for key in MATCH_FIELDS:
        for value in fields.get(key, []):
            redacted = redactor.redact(value)
            if redacted != value:
                changed.setdefault(key, redacted)
    _refuse(changed)


def _refuse(changed: Dict[str, str]) -> None:
    if changed:
        raise InputError([SECRET_IN_FIELD.format(field, redacted) for field, redacted in changed.items()])
