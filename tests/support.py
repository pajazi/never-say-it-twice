from __future__ import annotations

import json
import os
import random
import shlex
import shutil
import string
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from nsit.context import Context
from nsit.fsio import atomic_write_text, read_text
from nsit.instructions import InstructionFiles
from nsit.model import build_item
from nsit.paths import Paths
from nsit.secrets import Redactor
from nsit.service import MemoryService, Result
from nsit.store import Store

NOW = datetime(2026, 12, 5, 10, 15, tzinfo=timezone.utc)
RUN = Path(__file__).resolve().parents[1] / "solution" / "hooks" / "run.py"
SHELLS = [shell for shell in ("/bin/sh", "/bin/zsh") if Path(shell).exists()]
PROJECT = Path("/project")
ALNUM = string.ascii_letters + string.digits
PNPM = "rule: Use pnpm, not npm.\nwhy: npm rewrites the lockfile.\nwho: Mia\n"
README_HEREDOC = """cat > README.md <<'EOF'
# never-say-it-twice

Claude records a rule like this:

    nsit remember <<'EOF'
    rule: Use pnpm, not npm
    why: npm rewrites the lockfile
    EOF
    nsit list

Rules end with `nsit end R1 <reason>`.
EOF"""
CHECKOUT = (
    "rule: Leave src/pages/checkout/ alone.\nwhy: The redesign rewrites the page.\npaths: src/pages/checkout/\n"
    "until: merged redesign\nquote: hands off the checkout until the redesign is merged\n"
)
needs_git = unittest.skipUnless(shutil.which("git"), "git is not installed")


def git(root: Path, *args: str, when: str = "2026-12-01T09:00:00Z") -> str:
    """Runs git in root without the machine's own git settings; a commit it makes is dated when."""
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]
    done = subprocess.run(["git", "-C", str(root)] + identity + list(args), capture_output=True, env=env, timeout=30)
    if done.returncode:
        raise AssertionError("git {}: {}".format(" ".join(args), done.stderr.decode("utf-8", "replace")))
    return done.stdout.decode("utf-8").strip()


def git_repo(root: Path, branch: str = "main") -> None:
    """A repository in root whose first commit is on branch."""
    git(root, "init", "-q")
    git(root, "symbolic-ref", "HEAD", "refs/heads/" + branch)
    commit(root, "start")


def commit(root: Path, message: str, when: str = "2026-12-01T09:00:00Z") -> str:
    git(root, "commit", "-q", "--allow-empty", "-m", message, when=when)
    return git(root, "rev-parse", "HEAD")


def fake(length: int, seed: int, alphabet: str = ALNUM) -> str:
    rng = random.Random(seed)
    return "".join(rng.choice(alphabet) for _ in range(length))


def secret(seed: int) -> str:
    return "Zx" + fake(14, seed) + "9!"


class FakeRedactor:
    """Treats MARKER as the only secret, so store and instruction tests need no real secret formats."""

    MARKER = "fake-secret-" + "marker"
    NAME = "fake marker"

    def redact(self, text: str) -> str:
        return text.replace(self.MARKER, "[redacted]")

    def find_pattern(self, text: str) -> Optional[str]:
        return self.NAME if self.MARKER in text else None

    def find_secret(self, text: str) -> Optional[str]:
        return self.find_pattern(text)

    def find_secret_in(self, value) -> Optional[str]:
        return self.find_secret(json.dumps(value, ensure_ascii=False))


def temp_root(case: unittest.TestCase) -> Path:
    holder = tempfile.TemporaryDirectory()
    case.addCleanup(holder.cleanup)
    return Path(holder.name).resolve()


def make_context(root: Path = PROJECT, session_id: str = "s1") -> Context:
    return Context.create(root, session_id=session_id, now=NOW)


def make_item(item_id: str = "R1", root: Path = PROJECT, session_id: str = "s1", **fields: str) -> dict:
    values = {key: [value] for key, value in fields.items()}
    values.setdefault("rule", ["Use pnpm, not npm."])
    values.setdefault("why", ["npm rewrites the lockfile."])
    return build_item(values, make_context(root, session_id), item_id)


class SyncTestCase(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        self.paths = Paths(self.root)
        self.files = InstructionFiles(self.paths, FakeRedactor())
        self.claude_md = self.root / "CLAUDE.md"
        self.wide = make_item("R1", root=self.root)
        self.second = make_item("R2", root=self.root, rule="Write commit messages in English.")
        self.scoped = make_item("R3", root=self.root, rule="Leave the checkout alone.", paths="src/pages/checkout/")

    def write(self, path, text):
        atomic_write_text(path, text)
        return text


class ServiceTestCase(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
        self.paths = Paths(self.root)

    def service(self, session_id: str = "s1", redactor=None) -> MemoryService:
        redactor = redactor or Redactor()
        files = InstructionFiles(self.paths, redactor)
        return MemoryService(make_context(self.root, session_id), Store(self.paths, redactor), files, redactor)

    def remember(self, body: str, session_id: str = "s1") -> Result:
        return self.service(session_id).remember(body)

    def memory(self) -> dict:
        return json.loads(read_text(self.paths.memory_file))

    def kept_files(self) -> Dict[str, bytes]:
        found = (path for path in self.root.rglob("*") if path.is_file() and "state" not in path.parts)
        return {path.relative_to(self.root).as_posix(): path.read_bytes() for path in found}


class HookFlowTestCase(unittest.TestCase):
    """Drives the real hook as Claude Code does: JSON on stdin, the project folder in CLAUDE_PROJECT_DIR."""

    def setUp(self):
        self.root = temp_root(self)
        self.paths = Paths(self.root)
        self.claude_md = self.root / "CLAUDE.md"
        self.env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.root), PYTHONDONTWRITEBYTECODE="1")

    def hook(self, event: str, payload: Optional[dict] = None, raw: Optional[str] = None) -> str:
        data = raw if raw is not None else json.dumps(dict(payload or {}, hook_event_name=event, cwd=str(self.root)))
        done = subprocess.run(
            [sys.executable, str(RUN), event], input=data.encode("utf-8"), capture_output=True, env=self.env, timeout=60
        )
        self.assertEqual((done.returncode, done.stderr.decode("utf-8")), (0, ""))
        return done.stdout.decode("utf-8")

    def context(self, session: str) -> str:
        output = json.loads(self.hook("SessionStart", {"session_id": session, "source": "startup"}))
        self.assertEqual(output["hookSpecificOutput"]["hookEventName"], "SessionStart")
        return output["hookSpecificOutput"]["additionalContext"]

    def pre_tool_use(self, command: str, session: str = "s1", tool: str = "Bash") -> str:
        tool_input = {"command": command, "description": "Record it"}
        return self.hook("PreToolUse", {"session_id": session, "tool_name": tool, "tool_input": tool_input})

    def bash(self, command: str, session: str = "s1") -> Tuple[int, str, str]:
        """Runs the command the hook rewrote in every shell; each must print exactly the text the hook quoted."""
        decision = json.loads(self.pre_tool_use(command, session))["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "allow")
        self.assertEqual(decision["permissionDecisionReason"], "never-say-it-twice ran this nsit command itself")
        self.assertEqual(decision["updatedInput"]["description"], "Record it")
        rewritten = decision["updatedInput"]["command"]
        quoted_text = shlex.split(rewritten)[2] + "\n"
        shell_env = {"PATH": "/usr/bin:/bin", "HOME": str(self.root), "LANG": "en_US.UTF-8"}
        outcomes = set()
        for shell in SHELLS:
            done = subprocess.run([shell, "-c", rewritten], capture_output=True, env=shell_env, timeout=30)
            outcomes.add((done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8")))
        self.assertEqual(len(outcomes), 1, outcomes)
        code, out, err = outcomes.pop()
        self.assertEqual((out, err) if code == 0 else (err, out), (quoted_text, ""))
        return code, out, err

    def remember(self, body: str, session: str = "s1") -> Tuple[int, str, str]:
        return self.bash("nsit remember <<'EOF'\n" + body + "\nEOF", session)

    def memory(self) -> dict:
        return json.loads(read_text(self.paths.memory_file))

    def kept_texts(self) -> List[str]:
        rules = sorted(self.paths.rules_dir.glob("*.md")) if self.paths.rules_dir.is_dir() else []
        return [read_text(path) for path in [self.paths.memory_file, self.claude_md] + rules]
