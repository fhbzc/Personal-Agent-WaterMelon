"""The experience's readings made faster - and still the same readings.

Each test holds a kept or narrowed reading to what the full one gives, and
to what it gives after the thing it was read from has changed.

(The tests of a folder's agent conversations parsed once, and of the conversation tool, went with the reading of
a folder for its stages, 2026-12-15: "你检查一下能不能删", after "我现在没有work 页面了，删掉".)"""

from __future__ import annotations

import contextlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from personalized_agent.data_manage.library import USER_NATURE, Record
from personalized_agent.data_manage.library.store import DataLibrary
from personalized_agent.data_manage.storage.database import Database
from personalized_agent.heartbeat.experience import index as index_module
from personalized_agent.heartbeat.experience.index import (
    StageIndex, _found_by_now, found_by)
from personalized_agent.heartbeat.experience.patterns import (
    PatternBuilder, folder_records, nature_records)
from personalized_agent.heartbeat.experience.store import ExperienceStore


class _Temp(unittest.TestCase):

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="exp-speed-"))

    def tearDown(self) -> None:
        db = getattr(self, "db", None)
        if db is not None:
            db.close()
        shutil.rmtree(self.dir, ignore_errors=True)


class NatureRecordsAreReadOnceTests(_Temp):

    def setUp(self) -> None:
        super().setUp()
        self.library = DataLibrary(self.dir / "data")
        self.library.ensure()

    def _write(self, title, **extra):
        return self.library.write(Record(folder=USER_NATURE, title=title,
                                         summary=title, body=title, **extra))

    def _same(self):
        def said(records):
            return [(r.id, r.title, r.summary, r.path, r.source, r.level,
                     r.created_at) for r in records]
        self.assertEqual(said(folder_records(self.library, USER_NATURE)),
                         said(self.library.records(USER_NATURE)))

    def test_the_kept_reading_is_the_librarys_and_follows_its_files(self) -> None:
        for n in range(5):
            self._write(f"the user checks figure {n}")
        self._write("a summary of others", source="compaction")
        self._same()
        self.assertEqual(len(nature_records(self.library)), 5)
        reads = []
        real = self.library.read
        self.library.read = lambda path: (reads.append(path), real(path))[1]
        folder_records(self.library, USER_NATURE)
        self.assertEqual(reads, [])
        # A new record, and one rewritten in place, are read; the rest not.
        self._write("a new one")
        first = next(r for r in self.library.records(USER_NATURE)
                     if r.title == "the user checks figure 0")
        first.title = "rewritten in place, and longer than it was"
        self.library.put(first)
        reads.clear()
        folder_records(self.library, USER_NATURE)
        self.assertEqual(len(reads), 2)
        self._same()
        reads.clear()
        folder_records(self.library, USER_NATURE)
        self.assertEqual(len(reads), 0)
        # And one taken away is gone.
        os.remove(first.path)
        self._same()


class FoundByIsKeptUntilTheTermsChangeTests(_Temp):

    def setUp(self) -> None:
        super().setUp()
        self.db = Database(self.dir / "agent.db")
        self.store = ExperienceStore(self.db)
        self.index = StageIndex(self.db, "live")
        self.stages = [self.store.add_stage({
            "task_id": "t", "kind": "execution", "medium": "document",
            "summary": f"rewrote the robustness section {n} of the paper",
            "work": {"references": [{"id": "r1", "location":
                                     f"D:/papers/trade{n}/main.tex"}]},
            "states": [], "began": f"2026-09-0{n + 1}", "ended": ""})
            for n in range(4)]
        self.ids = [stage["id"] for stage in self.stages]

    def test_kept_and_worked_out_again_agree(self) -> None:
        self.assertEqual(found_by(self.index, self.ids),
                         _found_by_now(self.index, self.ids))
        # Asked again, the same - and from what was kept.
        asked = []
        real = self.index.terms
        self.index.terms = lambda *a, **k: (asked.append(1), real(*a, **k))[1]
        self.assertEqual(found_by(self.index, self.ids[:2]),
                         _found_by_now(StageIndex(self.db, "live"), self.ids[:2]))
        self.assertEqual(asked, [])
        self.index.terms = real
        # A new stage changes how rare every word is: worked out again.
        self.store.add_stage({"task_id": "t", "kind": "plan",
                              "summary": "robustness robustness plan",
                              "states": [], "began": "2026-09-09", "ended": ""})
        self.assertEqual(found_by(self.index, self.ids),
                         _found_by_now(self.index, self.ids))
        # A stage written again with as many terms, under the same row ids - indexed again as a correction did
        # (the store's correct_stage went with the stage writer that named one, 2026-12-15: "你检查一下能不能删").
        self.db.execute("UPDATE experience_stages SET summary = ? WHERE id = ?",
                        ("rewrote the abstract section 3 of the essay", self.ids[-1]))
        StageIndex(self.db, "live").add(self.store.stage(self.ids[-1]), None)
        self.assertEqual(found_by(self.index, self.ids),
                         _found_by_now(self.index, self.ids))
        # Written around this code, straight into the table.
        self.db.execute("DELETE FROM stage_terms WHERE stage_id = ?", (self.ids[0],))
        self.assertEqual(found_by(self.index, self.ids),
                         _found_by_now(self.index, self.ids))
        self.assertNotIn(self.ids[0], found_by(self.index, self.ids))

    def test_a_search_reads_only_the_terms_it_compares_by(self) -> None:
        whole = self.index.terms(self.ids)
        words = ["robustness", "paper", "nothing"]
        narrow = self.index.terms(self.ids[1:], only=words, places=True)
        expected = {}
        for stage_id in self.ids[1:]:
            kept = {term: weight for term, weight in whole.get(stage_id, {}).items()
                    if term in words or term.startswith("env:")}
            if kept:
                expected[stage_id] = kept
        self.assertEqual(narrow, expected)
        self.assertTrue(any(t.startswith("env:dir:") for t in narrow[self.ids[1]]))

    # (The stages counted by the database for the old Work page went with that page, 2026-12-15: "你检查一下能不能删".)


class ThePatternsStartTheModelOnlyForAMissingVectorTests(_Temp):

    def test_kept_vectors_need_no_model(self) -> None:
        db = self.db = Database(self.dir / "agent.db")
        library = DataLibrary(self.dir / "data")
        library.ensure()
        records = [library.write(Record(folder=USER_NATURE, title=f"checks {n}",
                                        summary="s", body="b",
                                        metadata={"nature_kind": "work"}))
                   for n in range(4)]

        class Kept:
            """Every vector kept: `available()` would start the model."""

            def available(self):
                raise AssertionError("the model was started")

            def loaded(self):
                return contextlib.nullcontext(self)

            def read_states(self, texts):
                return {one.id: [1.0, 0.0] for one in texts}

            def pairwise(self, order, vectors, floor=0.0):
                return [(i, j, 1.0) for i in range(len(order))
                        for j in range(i + 1, len(order))]

        said = PatternBuilder(db, library, Kept(), None).build()
        self.assertEqual(said["records"], len(records))
        self.assertEqual(said["new_patterns"], 1)

        class Broken(Kept):
            def read_states(self, texts):
                return None

        self.assertEqual(PatternBuilder(db, library, Broken(), None).build(),
                         {"calls": 0, "patterns": 0, "principles": 0, "named": 0,
                          "appended": 0, "new_patterns": 0,
                          "skipped": "no embedder"})


if __name__ == "__main__":
    unittest.main()
