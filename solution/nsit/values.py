"""Where a secret value is expected (after a key, a flag, a command option or a cue word) and what counts as one."""
from __future__ import annotations

import re
from typing import Any, Callable, Tuple

REDACTED = "[redacted]"

SECRET_NAME = (
    r"(?:pass(?:word|wd|phrase)|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|auth(?!or)"
    r"|credential|session[_-]?key|signing[_-]?key|encryption[_-]?key|salt|dsn|connection[_-]?string)"
)
KEY = r"(?P<key>(?<![\w.-])[\w.-]*?" + SECRET_NAME + r"[\w.-]*)"
ENV_KEY = (
    r"(?P<key>(?<![\w.-])(?:[A-Z0-9]+_)*(?:(?:[A-Z0-9]*(?<!BY)PASS(?:CODE)?|PW|PIN)(?:_[A-Z0-9]+)*|KEY))(?![\w.-])"
)
QUOTED = r"\"(?:[^\"\\\n]|\\.)*\"|'[^'\n]*'"
BARE = r"[^\s\"'`,;&|<>(){}\[\]]+"
VALUE = r"(?P<value>" + QUOTED + r"|" + BARE + ")"
GLUED = r"(?P<value>" + QUOTED + r"|[^\s\"'`;&|<>()]+)"
# What follows a flag or a cue word is no value when it is an option (-n) or a name=value spec (id=npmrc).
OPTION = r"(?!-)(?![\"']?(?-i:[a-z][a-z_.-]*)=[^\s=])"

AUTH_HEADER = re.compile(
    r"(?<![A-Za-z])(?:proxy-)?authorization[ \t]*[:=][ \t]*[\"']?"
    r"(?:(?P<scheme>basic|bearer|token|digest|negotiate)[ \t]+)?(?P<value>[^\s\"']+)",
    re.I,
)
ASSIGNMENT = re.compile(KEY + r"[ \t]*(?:=>|:=|={1,3})[ \t]*" + VALUE, re.I)
ENV_ASSIGNMENT = re.compile(ENV_KEY + r"[ \t]*[=:][ \t]*" + VALUE)
QUOTED_VALUE_PAIR = re.compile(r"[\"']?" + KEY + r"[\"']?[ \t]*:[ \t]*(?P<value>" + QUOTED + ")", re.I)
QUOTED_KEY_PAIR = re.compile(r"[\"']" + KEY + r"[\"'][ \t]*:[ \t]*(?P<value>" + BARE + ")", re.I)
YAML_LINE = re.compile(
    r"^[ \t]*(?:[-*][ \t]+)?" + KEY + r"[ \t]*:[ \t]+(?P<value>[^\s\"'#]\S*)(?=[ \t]+#|[ \t]*$)", re.I | re.M
)
NAMED_PAIR = re.compile(KEY + r"[ \t]*:[ \t]+(?P<value>" + BARE + ")", re.I)
FLAG = re.compile(r"(?<![\w-])--?[\w-]*?" + SECRET_NAME + r"(?![\w-])[ \t]+" + OPTION + VALUE, re.I)
COMMAND_PASSWORDS = tuple(re.compile(r"(?<![\w-])" + pattern) for pattern in (
    r"(?:mysql|mysqldump|mysqladmin|mariadb|7z[a-z]?)\b[^\n;&|]*?[ \t]-p" + GLUED,
    r"(?:(?:docker|podman|nerdctl|az)[ \t]+login|sshpass|mongo(?:sh|dump)?)\b[^\n;&|]*?[ \t]-p[ \t]*" + VALUE,
    r"(?:sqlcmd|zip|unzip)\b[^\n;&|]*?[ \t]-P[ \t]*" + VALUE,
    r"ldap(?:search|add|modify)\b[^\n;&|]*?[ \t]-w[ \t]*" + VALUE,
    r"redis-cli\b[^\n;&|]*?[ \t](?:-a|--pass)[ \t=]+" + VALUE,
    r"openssl\b[^\n;&|]*?[ \t]-k[ \t]+" + VALUE,
    r"curl\b[^\n;&|]*?[ \t](?:-u|--user)[ \t=]*[\"']?[^\s:\"']*:(?P<value>[^\s\"']+)",
    r"smbclient\b[^\n;&|]*?[ \t](?:-U|--user)[ \t=]*[\"']?[^\s%\"']*%(?P<value>[^\s\"']+)",
    r"-pass(?:in|out)?[ \t]+[\"']?pass:(?P<value>[^\s\"']+)",
    r"-(?:store|key)pass[ \t]+" + VALUE,
))

# Said in prose: "the password [for staging] is [still] VALUE", "VALUE is the [staging DB] password", "password VALUE".
# A VALUE is a quoted string or the words up to the end of the clause.
SAID_NAME = (
    r"pass(?:word|wd|phrase|code)|pw|secret(?:[ _-]?key)?|token|api[ _-]?key|access[ _-]?key|private[ _-]?key"
    r"|credentials|creds"
)
CUE = r"(?<![A-Za-z0-9])(?:" + SAID_NAME + r"|pwd|pin)(?![A-Za-z])"
CONJUNCTIONS = "and but so or because when while".split()
STOP = r"(?:" + "|".join(CONJUNCTIONS) + r"|which|that)\b"
ENDS = r",.;:!?)\]}\"'"
LAST_WORD = r"\S{0,99}[^\s" + ENDS + "]"
NEXT_WORD = r"[ \t]+(?!" + STOP + r"|[(\[{#])"
WORDS = r"(?:" + LAST_WORD + NEXT_WORD + ")"
# A clause starts at the start of a line, after punctuation or an opening bracket, or after a conjunction.
CLAUSE_START = (
    r"(?:^|(?<=[" + ENDS + r"][ \t])|(?<=[(\[{\"'])|(?<=\bthat[ \t])|(?<=\bwhich[ \t])|"
    + "|".join(r"(?<=\b%s[ \t])" % word for word in CONJUNCTIONS) + r")(?!(?:" + "|".join(CONJUNCTIONS) + r")\b)"
)
SPOKEN = QUOTED + r"|`[^`\n]*`|"
QUALIFIER = r"(?:[ \t]+(?:for|on|of|to)(?:[ \t]+[^\s,;:!?=]+){1,4}?)?"
STATEMENT = (
    QUALIFIER + r"(?:[ \t]+(?:is|was|are|were)(?:[ \t]*[:=])?[ \t]+|[ \t]*:[ \t]+)"
    r"(?:(?:still|now|currently|just|simply|actually|always|called|(?:set|changed|reset|updated)[ \t]+to)[ \t]+)?"
    r"(?P<value>" + SPOKEN + "(?:" + re.escape(REDACTED) + NEXT_WORD + ")?" + WORDS + r"*\S+)"
)
CUE_ASSIGNMENT = re.compile(CUE + QUALIFIER + r"[ \t]*=[ \t]*" + VALUE, re.I)
STATED = re.compile(CUE + STATEMENT, re.I)
STATED_PLURAL = re.compile(r"(?<![A-Za-z0-9])(?:" + SAID_NAME + r")s(?![A-Za-z])" + STATEMENT, re.I)
# Not when the cue word only names what comes next, as in "1Password is our password manager".
REVERSED = re.compile(
    CLAUSE_START + r"(?P<value>" + SPOKEN + WORDS + r"{0,7}" + LAST_WORD + ")"
    r"[ \t]+(?:is|was)[ \t]+(?:the|our|my)[ \t]+(?:[^\s,;:!?=]+[ \t]+){0,3}?" + CUE
    + r"(?![ \t-]+(?:manager|store|storage|vault|database|scanner|rotation|policy|provider|issuer|service|server|field"
    r"|file|limit|type|format|name|header|length|weapon|sauce)\b)",
    re.I | re.M,
)
ADJACENT = re.compile(
    r"(?:(?<![A-Za-z0-9])(?:" + SAID_NAME + r")s?(?![A-Za-z])|(?<![\w-])vault[ \t]+login)[ \t]+" + OPTION
    + r"(?P<value>" + SPOKEN + r"\S+)",
    re.I,
)

TRIVIAL = frozenset(
    "true false yes no on off null none development production staging test testing local debug info warn"
    " warning error".split()
)
DEFAULT_WORDS = frozenset(
    "password passwd pass secret key token changeme change me example sample test dummy default placeholder todo xxx"
    " admin root user guest postgres mysql mariadb redis mongo mongodb rabbitmq minio minioadmin elastic docker app"
    " web api my your here".split()
)
NOT_VALUES = frozenset(
    "the a an it its this that them they there here not no never only now also still always usually often in on at"
    " by for from to of with without under over per via and or but if same set unset empty blank null none nil"
    " wrong invalid valid missing optional required mandatory needed secret private public unique random static"
    " dynamic opaque short long strong weak new old different incorrect enough ready gone safe unsafe sensitive"
    " confidential temporary permanent global local httponly too very so all any each every what which who where"
    " why how as our my your their his her one some both many several most fine good bad easy hard plain being used"
    " based saved added typed named sent kept held shown given taken known written found made built read reset use"
    " see ask get visible active live lived out back down done case rate she you".split()
)
DESCRIPTIVE = re.compile(r"[a-z]{4,}(?:ed|ing|ly|able|ible|ive|ous|ful|less|ary|ory)")
SETTING_KEY = re.compile(
    r"(?:^|[_.-])(?:min|max)?(?:length|len|ttl|expiry|expires?(?:[_.-]?in)?|timeout|lifetime|rounds|cost|days|limit"
    r"|header|name|type|mode|guard|driver|broker|provider|url|uri|namespace|(?<!key[_.-])id)$"
)
CAMEL_HUMP = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
NAME = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+")
VARIABLE = re.compile(r"\$(?:\{\{[^}]*\}\}|\{[^}]*\}+|\([^)]*\)|[A-Z_][A-Z0-9_]*|[a-z_][a-z0-9_]*)")
NUMBERISH = re.compile(r"v?[\d.:-]+")
WORD = re.compile(r"[A-Z]?[a-z]+|[A-Z]+|[0-9]+")
PART = re.compile(r"[^a-z0-9]+")
SYMBOLS = frozenset("!@#$%^&*+=")
OPENERS, CLOSERS = "\"'`([{", "\"'`.,;:!?)]}"


def is_placeholder(value: str) -> bool:
    return (
        value.lower() in TRIVIAL
        or value.lower().startswith(REDACTED)
        or VARIABLE.fullmatch(value) is not None
        or (value.startswith("<") and value.endswith(">"))
    )


def is_default(value: str, key: str = "") -> bool:
    """A dev default such as DB_PASSWORD=password or JWT_SECRET=your-secret-key-here: stock words, words of its key."""
    words = DEFAULT_WORDS.union(PART.split(key.lower()))
    return all(part in words for part in PART.split(value.lower()) if part)


def wordish(part: str) -> bool:
    return all(WORD.fullmatch(piece) for piece in re.split(r"[-_.+=]+", part) if piece)


def _looks_like_path(value: str) -> bool:
    return "/" in value and (value.startswith(("/", "./", "../", "~/")) or all(map(wordish, value.split("/"))))


def _looks_secret(value: str) -> bool:
    """A word said next to 'password' or 'token' counts as the secret itself only if it has a digit or symbol."""
    if len(value) < 6 or is_placeholder(value) or _looks_like_path(value):
        return False
    if NUMBERISH.fullmatch(value) and not value.isdigit():
        return False
    return any(char.isdigit() or char in SYMBOLS for char in value)


def _is_value(word: str) -> bool:
    """A word stated as the secret itself ('the password is swordfish'), not one that describes or names it."""
    pieces = word.lower().split("-")
    if len(word) < 3 or word.startswith("<") or is_placeholder(word) or _looks_like_path(word):
        return False
    if NAME.fullmatch(word):
        return False
    if NUMBERISH.fullmatch(word.rstrip("+%")):
        return word.isdigit() and len(word) >= 4
    described = pieces[-1] in NOT_VALUES and all(piece.isalpha() for piece in pieces)
    return not described and not DESCRIPTIVE.fullmatch(pieces[-1])


def is_setting(key: str) -> bool:
    """PASSWORD_MIN_LENGTH, tokenTtl and --secret-id hold a setting about a secret, not the secret."""
    return SETTING_KEY.search(CAMEL_HUMP.sub("_", key).lower()) is not None


def _is_reference(text: str, start: int, end: int) -> bool:
    """A shell or CI variable (${VAR}, ${{ secrets.X }}, $(command), $VAR) covers text[start:end]."""
    found = VARIABLE.match(text, start)
    return found is not None and found.end() >= end


def _is_quoted(raw: str) -> bool:
    return len(raw) >= 2 and raw[0] in "\"'`" and raw[-1] == raw[0]


def _swap(match: re.Match, group: str, new: str) -> str:
    whole, offset = match.group(0), match.start()
    return whole[: match.start(group) - offset] + new + whole[match.end(group) - offset :]


def _hide(match: re.Match) -> str:
    raw = match.group("value")
    return _swap(match, "value", raw[0] + REDACTED + raw[-1] if _is_quoted(raw) else REDACTED)


def _value(match: re.Match) -> str:
    raw = match.group("value")
    inner = raw[1:-1] if _is_quoted(raw) else raw
    key = match.groupdict().get("key") or ""
    if not inner or is_placeholder(inner) or is_default(inner, key) or is_setting(key):
        return match.group(0)
    return match.group(0) if _is_reference(match.string, match.start("value"), match.end("value")) else _hide(match)


def auth_header(match: re.Match) -> str:
    value = match.group("value")
    if is_placeholder(value) or not (match.group("scheme") or _looks_secret(value)):
        return match.group(0)
    return match.group(0) if _is_reference(match.string, match.start("value"), match.end("value")) else _hide(match)


def _named_pair(match: re.Match) -> str:
    key, value = match.group("key"), match.group("value")
    named_in_code = re.search(r"[_.-]|[a-z][A-Z]", key) or key.isupper()
    return _value(match) if named_in_code and value.lower() not in NOT_VALUES else match.group(0)


def _said(is_value: Callable[[str], bool]) -> Callable[[re.Match], str]:
    """Redacts what a cue word states: a quoted string, or from the first word, if it is a value, to the clause end.

    A first word that an earlier redaction already hid is a value too, so the rest of a passphrase goes with it.
    """
    def replace(match: re.Match) -> str:
        raw = match.group("value")
        if _is_quoted(raw):
            inner = raw[1:-1]
            return match.group(0) if not inner or is_placeholder(inner) or NAME.fullmatch(inner) else _hide(match)
        hidden = raw.lower().startswith(REDACTED)
        cut = len(REDACTED) if hidden else len(raw) - len(raw.lstrip(OPENERS))
        words = raw[cut:].rstrip(CLOSERS)
        if not hidden:
            first = (words.split(None, 1) or [""])[0]
            start = match.start("value") + cut
            if not is_value(first) or _is_reference(match.string, start, start + len(first)):
                return match.group(0)
        return _swap(match, "value", raw[:cut] + ("" if hidden else REDACTED) + raw[cut + len(words):])

    return replace


VALUE_FORMS: Tuple[Tuple[re.Pattern, Any], ...] = (
    (ASSIGNMENT, _value),
    (ENV_ASSIGNMENT, _value),
    (QUOTED_VALUE_PAIR, _value),
    (QUOTED_KEY_PAIR, _value),
    (YAML_LINE, _value),
    (NAMED_PAIR, _named_pair),
    (FLAG, _value),
    *((pattern, _value) for pattern in COMMAND_PASSWORDS),
    (CUE_ASSIGNMENT, _value),
    (STATED, _said(_is_value)),
    (STATED_PLURAL, _said(_looks_secret)),
    (REVERSED, _said(_is_value)),
    (ADJACENT, _said(_looks_secret)),
)
