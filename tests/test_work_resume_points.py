"""THE VERSIONS' STORE KEEPS ONLY WHAT IS HELD (the user, 2026-10-24): what nothing holds any more is removed
from the store, never the work's own files; a file unchanged is kept without reading it again. (The resume points
a thorough run kept went with it, 2026-12-16: "thorough 可以都删掉".)"""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from personalized_agent.agent.work import versions as versions_module
from personalized_agent.agent.work.versions import VersionStore


# (Resume points - kept after each round and every ten minutes of a thorough run, the run gone on from them - went with
# the thorough way, 2026-12-16: "thorough 可以都删掉". A point kept by a run of before is still read, continued.)


class TheStoreKeepsOnlyWhatIsHeldTests(unittest.TestCase):

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="resume-points-"))
        self.store = VersionStore(self.dir)

    def _files(self, **contents):
        return {name: {"sha": self.store.put(text.encode("utf-8")), "size": len(text)}
                for name, text in contents.items()}

    def test_a_file_unchanged_is_kept_without_reading_it_or_the_store(self) -> None:
        folder = self.dir / "work"
        folder.mkdir()
        (folder / "a.txt").write_text("one", encoding="utf-8")
        files, _ = versions_module.keep_files(self.store, folder, "run_x")
        with mock.patch.object(Path, "read_bytes", side_effect=AssertionError("read")),                 mock.patch.object(Path, "is_file", side_effect=AssertionError("looked")):
            again, _ = versions_module.keep_files(self.store, folder, "run_x")
        self.assertEqual(again, files)

    def test_nothing_new_and_nothing_with_an_unreadable_version_removed(self) -> None:
        state = self.store.put_json({"plan": {}, "tree": {}})
        self.store.save("contract", "The contract", {}, {}, [], state, {})
        loose = self.store.put(b"just written for slides")
        self.assertEqual(self.store.collect(), 0, "within its grace")
        self.assertTrue(self.store._object(loose).is_file())
        old = time.time() - 4000
        os.utime(self.store._object(loose), (old, old))
        (self.store.root / "versions" / "v1.json").write_text("{damaged", encoding="utf-8")
        self.assertEqual(self.store.collect(), 0, "a version that cannot be read: nothing removed")
        (self.store.root / "versions" / "v1.json").unlink()
        self.assertEqual(self.store.collect(), 1)

if __name__ == "__main__":
    unittest.main()
