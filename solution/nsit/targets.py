"""What a tool call runs and which files it changes, as they read from the project folder."""
from __future__ import annotations

import os
import re
import sys
from typing import Iterable, List, Tuple

from .fields import normalize_glob
from .shellwords import changed, segments

EDIT_TOOLS = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
CASE_BLIND = sys.platform == "darwin"
_SHELL_FOLDER = re.compile(r"(?:~|\$HOME|\$\{HOME\}|\$PWD|\$\{PWD\})(?=/|$)")


def tool_call(payload: dict, root: str) -> Tuple[List[List[str]], List[str]]:
    """The commands a tool call runs, and the paths it changes as they read from the project folder."""
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return [], []
    cwd = payload.get("cwd")
    base = cwd if isinstance(cwd, str) and cwd else root
    if payload.get("tool_name") == "Bash":
        command = tool_input.get("command")
        commands = segments(command) if isinstance(command, str) else []
        return commands, _inside((word for words in commands for word in changed(words, base)), base, root)
    path = tool_input.get(EDIT_TOOLS.get(str(payload.get("tool_name")), ""))
    return [], _inside([path] if isinstance(path, str) else [], base, root)


def project_folders(root: str) -> Tuple[str, str]:
    """The project folder as given and with links followed: on macOS /tmp/app is /private/tmp/app."""
    return _fold(os.path.normpath(root)), _fold(_real(root))


def glob_from(pattern: str, folders: Tuple[str, str]) -> str:
    """A glob as it reads from the project folder, also when it was typed with that folder."""
    glob = _fold(pattern)
    for folder in folders:
        glob = normalize_glob(glob, folder)
    return glob


def _inside(paths: Iterable[str], base: str, root: str) -> List[str]:
    """Each path as it reads from the project folder, as typed and with links followed; one outside it is left out."""
    found = []
    folders = project_folders(root)
    for path in paths:
        joined = os.path.join(base, _as_the_shell_reads(path, base))
        for target, folder in zip((os.path.normpath(joined), _real(joined)), folders):
            relative = os.path.relpath(_fold(target), folder)
            if relative != os.pardir and not relative.startswith(os.pardir + os.sep):
                found.append(relative.replace(os.sep, "/"))
    return found


def _as_the_shell_reads(path: str, base: str) -> str:
    """A path that starts with ~, $HOME or $PWD, with the folder that stands for."""
    found = _SHELL_FOLDER.match(path)
    if found is None:
        return path
    return (base if "PWD" in found.group() else os.path.expanduser("~")) + path[found.end():]


def _real(path: str) -> str:
    try:
        return os.path.realpath(path)
    except (OSError, ValueError):
        return os.path.normpath(path)


def _fold(path: str) -> str:
    """The path as the file system compares it: macOS takes SRC/Gen for src/gen."""
    return path.lower() if CASE_BLIND else path
