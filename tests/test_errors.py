from __future__ import annotations

import ast
import unittest
from pathlib import Path

from nsit.errors import InputError, SecretBlocked, StoreError

PACKAGE = Path(__file__).resolve().parents[1] / "solution" / "nsit"
ERROR_NAMES = {"InputError", "StoreError", "SecretBlocked"}


class ErrorsTest(unittest.TestCase):
    def test_input_error_messages(self):
        self.assertEqual(InputError("one").messages, ["one"])
        error = InputError(["one", "two"])
        self.assertEqual(error.messages, ["one", "two"])
        self.assertEqual(str(error), "one; two")

    def test_secret_blocked_names_the_kind_only(self):
        error = SecretBlocked("API key")
        self.assertEqual(error.what, "API key")
        self.assertEqual(str(error), "it still looks like it contains a secret (API key)")

    def test_store_error_carries_its_message(self):
        self.assertEqual(str(StoreError("memory.json is not valid JSON")), "memory.json is not valid JSON")

    def test_every_module_takes_the_errors_from_errors(self):
        for path in sorted(PACKAGE.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            defined = {node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)} & ERROR_NAMES
            self.assertEqual(defined, ERROR_NAMES if path.name == "errors.py" else set(), path.name)
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module != "errors":
                    imported = {alias.name for alias in node.names} & ERROR_NAMES
                    self.assertEqual(imported, set(), path.name)

    def test_instructions_does_not_import_the_store(self):
        tree = ast.parse((PACKAGE / "instructions.py").read_text(encoding="utf-8"))
        modules = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        self.assertNotIn("store", modules)


if __name__ == "__main__":
    unittest.main()
