"""A to-do handed over again is a TRY of the same work (the user,
2026-10-31): another run of the first try's project, with a tree and a
folder of its own; the Work page folds every run, says which try each is,
and shows the tree of the try chosen."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from support import TemporaryAgent

from personalized_agent.agent.work import runner as rn


def _row(app, run_id, unit_id, folder, when, plan=None, status="done"):
    app.db.execute(
        "INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, "
        "log, final, started_at, ended_at, updated_at) VALUES (?, ?, 'x', ?, ?, 'do it', ?, "
        "'[]', '{}', ?, ?, ?)",
        (run_id, unit_id, str(folder), status, json.dumps(plan or {}), when, when, when))


class EachTryItsOwnTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.folder = Path(self.agent.dir) / "fern"
        (self.folder / "v2").mkdir(parents=True)

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_a_tries_tree_is_kept_beside_the_works(self) -> None:
        self.assertEqual(rn.work_scope("work_1"), "work:work_1")
        self.assertEqual(rn.work_scope("work_1", "v2"), "work:work_1:v2")
        self.assertEqual(rn.tree_of({"plan": {"tree": "v2"}}), "v2")
        self.assertEqual(rn.tree_of({"plan": {}}), "")

    def test_each_run_says_its_try(self) -> None:
        # (Each the latest of its own tree, for the contract in force, went with the thorough way, 2026-12-16:
        # "thorough 可以都删掉".)
        _row(self.app, "run_v1", "work_1", self.folder, "2026-10-31T10:00:00+00:00",
             {"attempt": 1})
        _row(self.app, "run_v2", "work_1", self.folder / "v2", "2026-10-31T11:00:00+00:00",
             {"attempt": 2, "tree": "v2"})
        runs = self.app.work.runs("work_1")
        self.assertEqual([(one["id"], one["attempt"], one["tree"]) for one in runs],
                         [("run_v2", 2, "v2"), ("run_v1", 1, "")])

    def test_a_try_removed_is_not_listed_and_not_while_it_goes(self) -> None:
        _row(self.app, "run_v1", "work_1", self.folder, "2026-10-31T10:00:00+00:00")
        _row(self.app, "run_v2", "work_1", self.folder, "2026-10-31T11:00:00+00:00")

        class _Alive:
            def alive(self):
                return True
        self.app.work._running["run_v2"] = _Alive()
        try:
            self.assertFalse(self.app.work.hide_run("run_v2"), "not while it goes")
        finally:
            self.app.work._running.clear()
        self.assertTrue(self.app.work.hide_run("run_v1"))
        self.assertEqual([one["id"] for one in self.app.work.runs("work_1")], ["run_v2"])

    def test_a_later_tries_result_is_its_own_folder(self) -> None:
        made = self.folder / "v2" / "plan.md"
        made.write_text("x", encoding="utf-8")
        row = {"id": "run_v2", "unit_id": "work_1", "folder": str(self.folder / "v2"),
               "plan": {"attempt": 2, "tree": "v2"}}
        with mock.patch.object(self.app.work, "readable_by",
                               side_effect=lambda run, place: Path(place)):
            said = self.app.work.results_of(row)
        self.assertEqual([one["path"] for one in said], [str(self.folder / "v2")])

    # (Carried on thoroughly, a try staying that try, went with the thorough way, 2026-12-16: "thorough 可以都删掉".)


if __name__ == "__main__":
    unittest.main()
