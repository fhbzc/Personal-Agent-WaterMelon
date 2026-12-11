"""A THING'S FOLDER AND ITS LOG (heartbeat/pictures/store.py): the change log appended, searched and folded - only what
is new merged, a failed merge keeping the old summary. (The project pictures' own tests went with them - the user,
2026-11-28: "那你删掉".) Everything here is made up."""
from __future__ import annotations

import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import support  # noqa: F401

from personalized_agent.heartbeat.pictures import store as st


class TheContextTests(unittest.TestCase):

    def setUp(self) -> None:
        import tempfile
        self.dir = Path(tempfile.mkdtemp(prefix="pa-pictures-"))
        self.context = st.ProjectFolders(self.dir).context("proj_orchard")

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def fill(self, how_many, start=0):
        for n in range(start, start + how_many):
            self.context.append("work", f"Round {n}: the soil model was fitted again " + "x" * 900,
                                ref=f"D:/orchard/run_{n}.log",
                                at=(datetime(2026, 11, 1, tzinfo=timezone.utc) + timedelta(hours=n)).isoformat())

    def test_appended_never_rewritten_and_searched_by_words_and_time(self) -> None:
        self.context.append("user's word", "The user set the deadline", words="下周五之前交给合作者")
        self.fill(5)
        self.assertEqual(self.context.count(), 6)
        self.assertEqual([one["n"] for one in self.context.entries()], [1, 2, 3, 4, 5, 6])
        self.assertEqual(self.context.search("合作者")[0]["words"], "下周五之前交给合作者", "the user's words as given")
        found = self.context.search("round fitted", since="2026-11-01T01:30:00+00:00",
                                    until="2026-11-01T03:30:00+00:00")
        self.assertEqual([one["n"] for one in found], [5, 4], "newest first, within the span")
        with self.assertRaises(ValueError):
            self.context.append("gossip", "not a source")

    def test_only_the_entries_pushed_out_are_merged_and_a_failed_merge_keeps_the_old(self) -> None:
        asked = []

        def merge(prior, older):
            asked.append((prior, [one["n"] for one in older]))
            return f"## Goal\n- summary through {older[-1]['n']}", ""

        self.fill(30)
        self.assertTrue(self.context.fold_due())
        self.assertEqual(self.context.fold(merge)["failed"], "")
        first_through = self.context.summary()["through"]
        self.assertEqual(asked[0][0], "", "nothing to build on the first time")
        self.assertEqual(asked[0][1][0], 1)
        view = self.context.view()
        self.assertEqual(view["recent"][0]["n"], first_through + 1, "word for word after the summary")
        self.assertLessEqual(st._chars(view["recent"]), st.WINDOW_CHARS)

        self.fill(40, start=30)
        self.context.fold(merge)
        prior, merged = asked[1]
        self.assertIn(f"through {first_through}", prior, "built on the summary so far")
        self.assertEqual(merged[0], first_through + 1, "only what is new since it - never from the start")

        kept = self.context.summary()
        self.fill(40, start=70)
        said = self.context.fold(lambda prior, older: ("", "the answer was cut off at the output limit"))
        self.assertEqual(said["failed"], "the answer was cut off at the output limit")
        self.assertEqual(self.context.summary()["summary"], kept["summary"], "the old summary kept")
        self.assertEqual(self.context.summary()["through"], kept["through"])
        self.assertEqual(self.context.count(), 110, "nothing of the log dropped")


if __name__ == "__main__":
    unittest.main()
