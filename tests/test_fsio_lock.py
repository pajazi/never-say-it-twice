from __future__ import annotations

import json
import threading
import time
import unittest
from unittest import mock

from nsit import fsio
from nsit.fsio import atomic_write_text, locked, read_text
from nsit.guard import decide
from nsit.paths import Paths
from tests.support import make_context, make_item, temp_root

needs_flock = unittest.skipUnless(fsio.fcntl, "this system has no flock")


def hold(case: unittest.TestCase, lock_file):
    """Takes the lock the way another process does: flock belongs to the open file, so a second open has to wait."""
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_file, "a")
    case.addCleanup(handle.close)
    fsio.fcntl.flock(handle.fileno(), fsio.fcntl.LOCK_EX)
    return handle


@needs_flock
class LockedTest(unittest.TestCase):
    def setUp(self):
        self.lock = temp_root(self) / "state" / "lock"

    def test_a_lock_that_stays_taken_raises_an_os_error_after_the_wait(self):
        hold(self, self.lock)
        started = time.monotonic()
        with mock.patch.object(fsio, "LOCK_WAIT", 0.2):
            with self.assertRaises(TimeoutError) as raised:
                with locked(self.lock):
                    self.fail("the lock was taken twice")
        self.assertIsInstance(raised.exception, OSError)
        self.assertEqual(str(raised.exception), "another process held the lock for 0.2 seconds")
        self.assertTrue(0.2 <= time.monotonic() - started < 2, time.monotonic() - started)

    def test_a_lock_that_is_let_go_in_time_is_taken(self):
        handle = hold(self, self.lock)
        timer = threading.Timer(0.1, fsio.fcntl.flock, (handle.fileno(), fsio.fcntl.LOCK_UN))
        self.addCleanup(timer.cancel)
        timer.start()
        with locked(self.lock):
            taken = True
        self.assertTrue(taken)

    def test_the_lock_is_free_again_after_the_block_and_after_an_error_in_it(self):
        with self.assertRaises(KeyError):
            with locked(self.lock):
                raise KeyError("x")
        with mock.patch.object(fsio, "LOCK_WAIT", 0.0):
            with locked(self.lock):
                pass
            with locked(self.lock):
                pass

    def test_the_wait_is_short_enough_for_a_hook(self):
        self.assertLessEqual(fsio.LOCK_WAIT, 2.0)


@needs_flock
class DenyWhileLockedTest(unittest.TestCase):
    def test_a_forbidden_call_is_denied_although_the_block_cannot_be_noted(self):
        root = temp_root(self)
        paths = Paths(root)
        item = make_item("R1", root=root, rule="Never force-push.", forbid="run git push --force")
        atomic_write_text(paths.memory_file, json.dumps({"items": [item]}))
        payload = {"tool_name": "Bash", "tool_input": {"command": "git push --force"}, "cwd": str(root)}
        hold(self, paths.lock_file)
        before = read_text(paths.memory_file)
        with mock.patch.object(fsio, "LOCK_WAIT", 0.2):
            answer = decide(payload, make_context(root))
        self.assertEqual(answer["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("it breaks [R1] Never force-push.", answer["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertEqual(read_text(paths.memory_file), before)
        self.assertFalse(paths.errors_log.exists())


if __name__ == "__main__":
    unittest.main()
