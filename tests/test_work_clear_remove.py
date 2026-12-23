"""CLEAR AND REMOVE (the user, 2026-10-31). Clear: what a project's work made,
in its own work folders - and only those, inside agent_work - moved to the
Recycle Bin; the project and every record stay. Remove: a project hidden
from Work (asked whether to clear too), and one the activity makes again of
mostly its tasks hidden as well; a try removed from its project, and from its
to-do. Nothing in the user's own folders is touched."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from support import TemporaryAgent

from personalized_agent.agent.work import runner as rn
from personalized_agent.platform_layer import trash


def _row(app, run_id, unit_id, folder, when="2026-10-31T10:00:00+00:00"):
    app.db.execute(
        "INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, "
        "log, final, started_at, ended_at, updated_at) VALUES (?, ?, 'x', ?, 'done', 'do it', "
        "'{}', '[]', '{}', ?, ?, ?)", (run_id, unit_id, str(folder), when, when, when))


class ClearTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.unit = {"id": "work_fern", "name": "Repot the fern", "kind": "new project"}
        root = Path(self.app.work.app_policy.workspace_root) / rn.WORK_DIR
        self.own = self.app.work.folder_of(self.unit)
        self.v2 = root / "Repot the fern V2"
        self.mine = Path(self.agent.dir) / "my own folder"       # the user's, given it
        for folder in (self.own, self.v2, self.mine):
            (folder / "sub").mkdir(parents=True)
            (folder / "made.md").write_text("made", encoding="utf-8")
            (folder / "sub" / "more.txt").write_text("more", encoding="utf-8")
        _row(self.app, "run_v1", "work_fern", self.own)
        _row(self.app, "run_v2", "work_fern", self.v2, "2026-10-31T11:00:00+00:00")
        _row(self.app, "run_mine", "work_fern", self.mine, "2026-10-31T12:00:00+00:00")
        self.bin = Path(self.agent.dir) / "bin"
        self.bin.mkdir()

    def tearDown(self) -> None:
        self.app.work._running.clear()
        self.agent.cleanup()

    def _to_bin(self, path):
        shutil.move(str(path), str(self.bin / f"{len(list(self.bin.iterdir()))}-{path.name}"))

    def test_only_its_own_work_folders_inside_agent_work(self) -> None:
        folders = self.app.work.work_folders(self.unit)
        self.assertEqual(set(folders), {self.own.resolve(), self.v2.resolve()})
        self.assertNotIn(self.mine.resolve(), folders, "the user's own folder: never")
        said = self.app.work.clear_preview(self.unit)
        self.assertEqual(sorted((Path(one["path"]).name, one["files"]) for one in said["folders"]),
                         sorted([(self.own.name, 2), (self.v2.name, 2)]))
        self.assertEqual(said["busy"], "")

    def test_cleared_to_the_bin_and_every_record_kept(self) -> None:
        with mock.patch.object(trash, "move_to_trash", side_effect=self._to_bin):
            said = self.app.work.clear(self.unit)
        self.assertEqual(set(said["cleared"]), {str(self.own.resolve()), str(self.v2.resolve())})
        for folder in (self.own, self.v2):
            self.assertTrue(folder.is_dir(), "the folder stays, empty")
            self.assertEqual(list(folder.iterdir()), [])
        self.assertTrue((self.mine / "made.md").exists(), "the user's own folder untouched")
        self.assertEqual(len(list(self.bin.iterdir())), 4, "all of it in the bin")
        self.assertEqual({one["id"] for one in self.app.work.runs("work_fern")},
                         {"run_v1", "run_v2", "run_mine"}, "every record kept")

    def test_not_while_its_work_goes(self) -> None:
        self.app.work._running["run_v2"] = SimpleNamespace(alive=lambda: True)
        with mock.patch.object(trash, "move_to_trash", side_effect=AssertionError("moved")):
            self.assertIn("stop it first", self.app.work.clear(self.unit)["error"])
        self.assertTrue((self.v2 / "made.md").exists())

    def test_the_freedesktop_trash_keeps_where_it_was(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            gone = Path(home) / "gone.md"
            gone.write_text("x", encoding="utf-8")
            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": home}):
                trash._freedesktop(gone)
            self.assertFalse(gone.exists())
            self.assertTrue((Path(home) / "Trash" / "files" / "gone.md").exists())
            info = (Path(home) / "Trash" / "info" / "gone.md.trashinfo").read_text(encoding="utf-8")
            self.assertIn("[Trash Info]", info)
            self.assertIn("gone.md", info)
            self.assertIn("DeletionDate=", info)


class ATryRemovedTests(unittest.TestCase):

    def test_from_its_project_and_its_to_do_never_the_project(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        from test_delegate import PLAN, _Models
        app.models = _Models(PLAN)
        ids = iter(["run_v1", "run_v2"])
        app.work.start = lambda unit, instruction, **kw: {"run": next(ids)}
        for _ in range(2):
            draft = app.drafts.create(text="Repot the fern", source="todo",
                                      options={"todo": "todo_fern"}, collect=False)
            app.drafts.collect_and_plan(draft["id"])
            unit = app.drafts.start(draft["id"], folders=[])["unit"]
        _row(app, "run_v1", unit, Path(agent.dir) / "v1")
        _row(app, "run_v2", unit, Path(agent.dir) / "v2", "2026-10-31T11:00:00+00:00")
        self.assertTrue(app.work.hide_run("run_v2"))
        app.drafts.forget_run("run_v2")
        self.assertEqual([one["id"] for one in app.work.runs(unit)], ["run_v1"])
        self.assertEqual([one["version"] for one in app.drafts.of_todos()["todo_fern"]["versions"]],
                         [1])
        # Among the shown projects (Experience.units went with the old Work page, 2026-12-15: "你检查一下能不能删").
        self.assertIn(unit, [one["id"] for one in app.experience._shown_units()],
                      "the project stays")


if __name__ == "__main__":
    unittest.main()
