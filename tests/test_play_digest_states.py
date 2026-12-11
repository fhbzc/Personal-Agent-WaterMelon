"""PLAY'S DAY READ NAMES THE STATES EACH THREAD HOLDS (the user, 2026-12-03, for the activity path: "可以的" - in the same
call, no call more): each state labelled [s1], [s2] ... and the thread's labels kept as the states' own ids."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent import playdigest


class _Db:
    def query(self, _sql, _args=()):
        return [{"id": "st_a", "title": "Writing the garden notes", "detail": "notes", "starts_at": "2026-11-20T09:00:00",
                 "metadata": json.dumps({"minutes": 40})},
                {"id": "st_b", "title": "A chess video", "detail": "video", "starts_at": "2026-11-20T20:00:00",
                 "metadata": json.dumps({"minutes": 30})}]


class ThreadsNameTheirStatesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)

    def test_the_labels_asked_for_and_kept_as_ids(self) -> None:
        asked = []

        def answer(system, text, task, keys):
            asked.append((system, text))
            if "threads" in keys:
                return {"summary": "A day.", "threads": [
                    {"id": "new", "name": "Garden notes", "what": "notes", "minutes": 40, "kind": "work",
                     "states": ["s1", "[s9]"]},
                    {"id": "new", "name": "Chess", "what": "video", "minutes": 30, "kind": "leisure",
                     "states": ["[s2]"]}]}
            return {"milestones": []}

        digest = playdigest.PlayDigest(_Db(), None, self.folder)
        with mock.patch.object(digest, "_ask", side_effect=answer):
            said = digest.digest("2026-11-20")
        self.assertIn('"states": the labels', asked[0][0])
        self.assertIn("- [s1] ", asked[0][1])
        self.assertIn("- [s2] ", asked[0][1])
        held = said["thread_states"]
        self.assertEqual(sorted(sum(held.values(), [])), ["st_a", "st_b"], "an unknown label dropped")
        self.assertEqual(len(held), 2)


if __name__ == "__main__":
    unittest.main()
