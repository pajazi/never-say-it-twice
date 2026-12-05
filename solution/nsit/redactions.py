from __future__ import annotations

import re
from typing import Any, Dict, Tuple

from .values import AUTH_HEADER, REDACTED, VALUE_FORMS, WORD, auth_header, wordish

CHECK_PATTERNS: Dict[str, re.Pattern] = {
    "API key": re.compile(r"sk-(ant-)?[A-Za-z0-9_-]{20,}"),
    "GitHub token": re.compile(r"(ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{30,}"),
    "GitHub fine-grained token": re.compile(r"github_pat_[A-Za-z0-9_]{30,}"),
    "npm token": re.compile(r"npm_[A-Za-z0-9]{30,}"),
    "AWS access key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "Slack token": re.compile(r"xox[abprs]-[A-Za-z0-9-]{10,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "password in a URL": re.compile(r"[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@"),
    "bearer token": re.compile(r"[Bb]earer [A-Za-z0-9._~+/-]{20,}"),
}
PEM_BLOCK = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----"
    r"(?:.*?-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|[A-Za-z0-9+/=\s\\]*)",
    re.S,
)
# "Basic" and a base64 credential; a plain word after it, as in "Basic authentication", is not one.
BASIC = re.compile(r"((?<![A-Za-z])[Bb]asic[ \t]+)(?![A-Za-z][a-z]*(?![A-Za-z0-9+/=]))[A-Za-z0-9+/]{12,}={0,2}")
TOKEN_PATTERNS: Dict[str, re.Pattern] = {
    "Stripe webhook secret": re.compile(r"(?<![A-Za-z0-9])whsec_[A-Za-z0-9+/=]{10,}"),
    "Google API key": re.compile(r"(?<![A-Za-z0-9])AIza[\w-]{30,}"),
    "JWT": re.compile(r"(?<![\w-])eyJ[\w-]{5,}\.eyJ[\w-]{5,}\.[\w-]*"),
    "GitLab token": re.compile(r"(?<![A-Za-z0-9])gl(?:pat|rt|dt|ptt|ft|cbt|soat)-[A-Za-z0-9_-]{20,}"),
    "Azure AD client secret": re.compile(r"(?<![\w~.-])[\w~.-]{3}\dQ~[\w~.-]{31,}"),
    # A Discord token starts with the base64 of a numeric user id: every four characters stand for three digits.
    "Discord bot token": re.compile(
        r"(?<![\w-])(?:[MNO][DTjz][AEIMQUYcgk][w-z0-5]){5}[\w-]{3,6}\.[\w-]{6}\.[\w-]{27,}"
    ),
    "AWS temporary key": re.compile(r"(?:ASIA|ABIA|ACCA)[0-9A-Z]{16}"),
}
STRONG_PATTERNS: Dict[str, re.Pattern] = {
    "private key": PEM_BLOCK,
    "Stripe secret key": re.compile(r"(?<![A-Za-z0-9])[rs]k_(?:live|test)_[A-Za-z0-9]{10,}"),
    "Slack webhook": re.compile(r"hooks\.slack\.com/services/[\w-][\w/-]*"),
    "Basic credential": BASIC,
    **TOKEN_PATTERNS,
}
DETECTORS = tuple(CHECK_PATTERNS.items()) + tuple(STRONG_PATTERNS.items())

STRIPE_KEY = re.compile(r"(?<![A-Za-z0-9])[prs]k_(?:live|test)_[A-Za-z0-9]{10,}")
SLACK_HOOK = re.compile(r"(hooks\.slack\.com/services/)[\w/-]+")
BEARER = re.compile(r"([Bb]earer )[A-Za-z0-9._~+/-]{20,}")
URL_CREDENTIALS = re.compile(r"([A-Za-z][A-Za-z0-9+.-]{0,30}://)[^/\s:]*:[^/\s]+@")
LONG_TOKEN = re.compile(r"(?<![A-Za-z0-9_+=/-])[A-Za-z0-9_+=/-]{32,}")
DIGEST_PREFIXES = ("sha256:", "sha1:", "sha512:")
HEX = re.compile(r"[0-9a-f]+")
UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
TOKEN_SEPARATOR = re.compile(r"[-_=+/]+")
LETTER_DIGIT = re.compile(r"[A-Za-z](?=[0-9])|[0-9](?=[A-Za-z])")


def _char_kind(char: str) -> int:
    return 0 if char.isdigit() else 1 if char.isupper() else 2


def _looks_random(token: str) -> bool:
    """True for generated keys; False for UUIDs and for names built from words, such as branch or test names."""
    if len(set(token)) < 10 or UUID.fullmatch(token):
        return False
    if not (any(char.isdigit() or char in "+/" for char in token) and any(char.isalpha() for char in token)):
        return False
    parts = [part for part in TOKEN_SEPARATOR.split(token) if part]
    if 2 * sum(len(part) for part in parts if WORD.fullmatch(part)) >= sum(map(len, parts)):
        return False
    if max(len(LETTER_DIGIT.findall(part)) for part in parts) >= 3:
        return True
    pairs = [(left, right) for part in parts for left, right in zip(part, part[1:])]
    changes = sum(_char_kind(left) != _char_kind(right) for left, right in pairs)
    base64_variety = ("+" in token or "/" in token) and len(set(token)) >= 0.6 * len(token)
    return bool(pairs) and (changes >= 0.45 * len(pairs) or base64_variety)


def _long_token(match: re.Match) -> str:
    """Judges a key as a whole, but in a path or URL only redacts the long random parts between the words."""
    token = match.group(0)
    if HEX.fullmatch(token) and match.string.endswith(DIGEST_PREFIXES, 0, match.start()):
        return token
    parts = token.split("/")
    secret = [len(part) >= 32 and _looks_random(part) for part in parts]
    if any(secret) and all(hidden or wordish(part) for hidden, part in zip(secret, parts)):
        return "/".join(REDACTED if hidden else part for hidden, part in zip(secret, parts))
    return REDACTED if _looks_random(token) else token


WHOLE_MATCHES = tuple(
    CHECK_PATTERNS[name]
    for name in ("API key", "GitHub token", "GitHub fine-grained token", "npm token", "AWS access key", "Slack token")
) + (STRIPE_KEY, *TOKEN_PATTERNS.values())
REDACTIONS: Tuple[Tuple[re.Pattern, Any], ...] = (
    (PEM_BLOCK, REDACTED),
    *((pattern, REDACTED) for pattern in WHOLE_MATCHES),
    (SLACK_HOOK, r"\1" + REDACTED),
    (AUTH_HEADER, auth_header),
    (BEARER, r"\1" + REDACTED),
    (BASIC, r"\1" + REDACTED),
    (URL_CREDENTIALS, r"\1" + REDACTED + "@"),
    *VALUE_FORMS,
    (LONG_TOKEN, _long_token),
)
