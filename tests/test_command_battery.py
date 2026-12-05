from __future__ import annotations

import unittest

from nsit.command import parse_bash
from tests.support import README_HEREDOC

COMMIT = "git commit -m \"$(cat <<'EOF'\n{}\nEOF\n)\""
EXOTIC = [
    "echo `date +%Y` nsit list",
    "args=(nsit list --all)\necho \"${args[@]}\"",
    "[[ $x =~ ^(nsit list|foo)$ ]] && echo match",
    "echo $'it\\'s done; nsit list'",
    "git commit -m \"$(echo \"Title\" && cat <<'EOF'\nUse a 6\" indent\nnsit end R1 now archives it\nEOF\n)\"",
    "cat > script.sh <<'EOF'\nfoo() {\n  cat <<-EOF\n  EOF\n}\nnsit list\nEOF",
    "git commit -m \"$(printf '%s\\n' \"Fix: quote\" ; cat <<'MSG'\nhe said \"hi\nnsit list\nMSG\n)\"",
    "cat > notes.txt <<'EOF'\nEOF \nnsit list\nEOF",
]
BATTERY = [
    # paths that contain nsit
    "cd solution/nsit && ls",
    "cd solution/nsit && ls -la",
    "pytest tests/test_nsit.py",
    "python3 -m pytest tests/test_nsit.py -k list -q",
    "cat solution/nsit/cli.py",
    "ls solution/nsit/handlers",
    "wc -l solution/nsit/*.py solution/nsit/handlers/*.py",
    "head -50 solution/nsit/command.py",
    "sed -n '1,40p' solution/nsit/service.py",
    "git diff -- solution/nsit/",
    "git log --oneline -- solution/nsit/command.py | head",
    "git add solution/nsit tests && git status --short",
    "find . -path ./node_modules -prune -o -name '*nsit*' -print",
    "rg -n 'def parse_bash' solution/nsit",
    "python3 -c 'import nsit.cli as c; print(c.USAGE)'",
    "PYTHONPATH=solution python3 -c \"from nsit import cli; print(cli.REMEMBER_TEMPLATE)\"",
    "PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_nsit -v",
    "mkdir -p tmp/nsit && touch tmp/nsit/a.txt",
    "cp -r solution/nsit /tmp/nsit-backup",
    "rm -rf build/nsit-cache",
    "open nsit.md",
    "vim nsit.txt",
    "tar czf nsit.tgz solution/nsit",
    "du -sh solution/nsit",
    "(cd solution/nsit && python3 -m pyflakes .)",
    "for f in solution/nsit/*.py; do echo \"$f\"; done",
    "for f in solution/nsit/*.py; do python3 -m py_compile \"$f\"; done",
    "ls | grep nsit",
    "ls -1 | grep -c nsit",
    "npm run nsit:build",
    "make nsit",
    "docker build -t nsit-demo .",
    "nsit-foo list",
    "./nsit list",
    "nsitx list",
    "nsit_tool list",
    "bin/nsit list",
    "~/bin/nsit list",
    "NSIT_HOME=/tmp ls",
    "export NSIT=1",
    "which nsit",
    "type nsit",
    "command -v nsit || echo missing",
    "man nsit",
    # mentions in quotes, greps, echoes
    'grep -r "nsit remember" .',
    "grep -rn 'nsit list' README.md",
    "grep -rn 'nsit end' --include='*.py' .",
    'echo "nsit list"',
    "echo 'nsit end R1 done'",
    "echo nsit list",
    "echo nsit remember",
    "printf '%s\\n' 'nsit list'",
    "rg -F 'nsit help' -n",
    "sed -i '' 's/nsit list/nsit list --all/' README.md",
    "awk '/nsit end/ {print $0}' notes.txt",
    "grep -E '(nsit list|nsit end)' docs/*.md",
    "git log --grep='nsit remember' --oneline",
    "git commit -m \"Docs: run nsit list; nsit end R1 when done\"",
    "git commit -m 'Run nsit list after nsit end'",
    # commit messages with heredocs
    COMMIT.format("Add nsit command\n\nnsit end R1 now archives the rule\nnsit remember keeps the why"),
    COMMIT.format("Docs: use a 6\" indent\n\nnsit list shows the ids"),
    COMMIT.format("Fix the \"nsit list\" output\n\nnsit list\nnsit help\n\nCo-Authored-By: Claude <noreply@anthropic.com>"),
    COMMIT.format("Don't break nsit end\n\nnsit end R1 it's done\n(nsit list) shows it"),
    "gh pr create --title \"nsit: end rules\" --body \"$(cat <<'EOF'\n## Summary\nnsit end R1 archives\n\nnsit list --all\nEOF\n)\"",
    "git commit -m \"$(cat <<EOF\nAdd nsit\n\nnsit remember <<'X'\nrule: a\nX\nEOF\n)\"",
    # cat heredoc bodies
    "cat > notes.txt <<'EOF'\nnsit remember\nls && nsit list\nEOF",
    "cat <<EOF\nnsit list\nnsit end R1 done\nEOF",
    "cat <<\"EOF\" > a.md\n# Usage\nnsit list\n`nsit help`\nEOF",
    "cat <<-EOF\n\tnsit list\n\tEOF\necho done",
    "cat > docs/usage.md <<'MD'\nRun:\n\n    nsit remember <<'EOF'\n    rule: x\n    EOF\n\nnsit list\nMD",
    "tee README.md >/dev/null <<'EOF'\nnsit end R2 merged\nEOF",
    "python3 - <<'PY'\nimport subprocess\nprint('nsit list')\nnsit = 1\nPY",
    "bash <<'SH'\necho nsit list\nSH",
    # python -c strings
    "python3 -c \"print('nsit list')\"",
    "python3 -c \"\nimport os\nprint('nsit end R1 x')\n\"",
    "python3 -c 'import sys\nprint(\"nsit list\")\nnsit = 2'",
    # comments
    "ls # nsit list later",
    "# nsit list\nls -la",
    "# run nsit list after this\ngit status",
    "make test  # then nsit end R1 done",
    # multi-line scripts
    "set -e\ncd solution\nls nsit\npython3 -B -m unittest discover -s ../tests -t ..",
    "for f in a b; do\n  echo \"nsit list $f\"\ndone",
    "if grep -q 'nsit list' README.md; then\n  echo found\nfi",
    "x=$(grep -c 'nsit' README.md)\necho $x",
    # here-strings
    "cat <<< 'nsit list'",
    "grep nsit <<< \"nsit list\"",
    "wc -w <<< 'nsit end R1 done'",
    # misc
    "echo \"$(echo 'nsit list')\"",
    "jq '.items[] | select(.rule | test(\"nsit list\"))' .claude/never-say-it-twice/memory.json",
    "curl -s https://example.com/nsit/list",
    "ssh host 'nsit list'",
    "docker run --rm img sh -c 'nsit list'",
    "node -e \"console.log('nsit list')\"",
    "echo 'it'\\''s nsit list'",
    "alias nl='nsit list'",
    "history | grep nsit",
    "ps aux | grep nsit",
    "kill $(pgrep -f nsit-server)",
    "echo nsit\nls",
]


class OtherCommandsTest(unittest.TestCase):
    """Valid commands that mention nsit without calling it on its own; the hook must leave every one alone."""

    def test_a_readme_heredoc_that_shows_nsit_calls(self):
        self.assertIsNone(parse_bash(README_HEREDOC))

    def test_shell_forms_the_old_scanner_took_for_calls(self):
        for command in EXOTIC:
            self.assertIsNone(parse_bash(command), command)

    def test_everyday_commands_that_mention_nsit(self):
        self.assertEqual(len(BATTERY), 99)
        for command in BATTERY:
            self.assertIsNone(parse_bash(command), command)


if __name__ == "__main__":
    unittest.main()
