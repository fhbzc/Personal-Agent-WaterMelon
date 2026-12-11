"""A work's folder deep enough that a container's temporary folder passes
Windows' old 260-character limit: whatever its code starts hung to the run's
timeout (2026-11-25, every run_command test under a long TEMP). Now the
folder is given by its short name, or the run is refused at once."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from personalized_agent.runtime import isolation as I

WINDOWS = os.name == "nt"


def _deep(top: Path, at_least: int = 230) -> Path:
    """A folder at least `at_least` characters long: by default its own
    container temp folder is surely past the limit. (A working folder past
    the limit itself is refused by Windows at once - error 267, no hang.)"""
    folder = top
    while len(str(folder)) < at_least:
        folder = folder / ("deep_" + "d" * 10)
    folder.mkdir(parents=True)
    return folder


class ShortEnoughTests(unittest.TestCase):

    def setUp(self) -> None:
        self.top = Path(tempfile.mkdtemp(prefix="pa-temp-"))
        self.addCleanup(shutil.rmtree, self.top, True)

    def test_a_short_folder_is_kept_as_it_is(self) -> None:
        local = str(self.top / "l")
        self.assertEqual(I._short_enough(local, I.APP_CONTAINER), local)

    def test_too_long_and_no_short_name_is_refused_at_once(self) -> None:
        local = str(_deep(self.top))
        with mock.patch.object(I, "_container_temp",
                               side_effect=lambda one, c: one + "x" * 300):
            with self.assertRaises(OSError) as said:
                I._short_enough(local, I.APP_CONTAINER)
        self.assertIn("too long", str(said.exception))

    @unittest.skipUnless(WINDOWS, "short names are Windows'")
    def test_too_long_is_given_by_its_short_name(self) -> None:
        local = _deep(self.top)
        try:
            got = I._short_enough(str(local), I.APP_CONTAINER)
        except OSError:
            self.skipTest("this drive keeps no short names")
        self.assertLessEqual(len(I._container_temp(got, I.APP_CONTAINER)), I.TEMP_PATH_MOST)
        self.assertEqual(os.path.realpath(got).lower(), os.path.realpath(local).lower())


@unittest.skipUnless(WINDOWS, "an AppContainer is Windows'")
class DeepFolderRunsTests(unittest.TestCase):

    def test_a_program_started_in_a_deep_folder_comes_back(self) -> None:
        if not I.isolation_status().get("isolated"):
            self.skipTest("no AppContainer here")
        top = Path(tempfile.mkdtemp(prefix="pa-temp-"))
        self.addCleanup(shutil.rmtree, top, True)
        work = _deep(top, 175)       # its temp folder 175 + 93 characters
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "SystemRoot", "COMSPEC",
                                          "PATHEXT", "WINDIR") if k in os.environ}
        env["PATH"] = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32")
        cmd = os.path.join(env["PATH"], "cmd.exe")
        code = ("import subprocess; print(subprocess.run([%r, '/d', '/c', 'echo hi'], "
                "input=b'', capture_output=True).stdout)" % cmd)     # (a pipe: GitHub's Windows opens no nul in there)
        began = time.time()
        try:
            done = I.run_isolated([sys.executable, "-I", "-c", code], cwd=work,
                                  writable=[work], readable=[], hidden=[],
                                  network=I.NETWORK_NONE, env=env, timeout=30)
        except OSError as exc:              # no short names: refused, and at once
            self.assertIn("too long", str(exc))
            self.assertLess(time.time() - began, 10)
            return
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("hi", done.stdout)


if __name__ == "__main__":
    unittest.main()
