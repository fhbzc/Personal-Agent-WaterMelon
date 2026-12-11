"""A FOLDER OR A FILE OPENED IN FRONT (the user, 2026-11-08: "folder都不是直接跳出来的而是打开，你可以让他直接
跳出来"). Everything here is made up; nothing on the screen is moved."""

from __future__ import annotations

import time
import unittest
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.platform_layer import front_folder as ff


class InFrontTests(unittest.TestCase):

    def test_its_window_found_by_its_name(self) -> None:
        windows = [(1, "Tides - Firefox"), (2, "Report.docx - Word"), (3, "harbour"), (4, "harbour notes")]
        self.assertEqual(ff.window_named("harbour", windows), 3, "the folder's own, not one like it")
        self.assertEqual(ff.window_named("Report.docx", windows), 2)
        self.assertIsNone(ff.window_named("nowhere", windows))
        self.assertIsNone(ff.window_named("", windows))

    def test_looked_for_until_it_is_there_and_brought_forward(self) -> None:
        shown = iter([[], [], [(9, "harbour")]])
        brought = []
        with mock.patch.object(ff, "LOOK_EVERY", 0), \
                mock.patch("personalized_agent.platform_layer.wechat_open._front", brought.append):
            self.assertTrue(ff._bring_forward("harbour", time.monotonic(), find=lambda: next(shown)))
        self.assertEqual(brought, [9])

    def test_not_there_in_time_nothing_is_moved(self) -> None:
        brought = []
        with mock.patch.object(ff, "LOOK_SECONDS", 0.05), mock.patch.object(ff, "LOOK_EVERY", 0.01), \
                mock.patch("personalized_agent.platform_layer.wechat_open._front", brought.append):
            self.assertFalse(ff._bring_forward("harbour", time.monotonic(), find=lambda: []))
        self.assertEqual(brought, [])

    def test_a_program_started_in_its_own_folder_its_window_looked_for_longer(self) -> None:
        """The user, 2026-12-10: "点击gephi之后，不是弹出应用程序，而是那个应用程序的directory， 这是错误的". Nothing started here."""
        started, looked = [], []
        thread = lambda target, args, kwargs, name, daemon: SimpleNamespace(start=lambda: looked.append((args[0], kwargs)))
        with mock.patch.object(ff.sys, "platform", "win32"), mock.patch.dict(ff.os.environ, clear=True), \
                mock.patch.object(ff.os, "startfile", lambda path, **more: started.append((path, more)), create=True), \
                mock.patch.object(ff.subprocess, "Popen", lambda *a, **k: self.fail("no folder shown")), \
                mock.patch.object(ff.threading, "Thread", thread):
            ff.opened_in_front(ff.Path("harbour") / "Map.lnk", program=True)
        self.assertEqual(started, [(str(ff.Path("harbour") / "Map.lnk"), {"cwd": "harbour"})])
        self.assertEqual(looked, [("Map", {"seconds": ff.PROGRAM_LOOK_SECONDS})], "by its name, without .lnk")


class AWorksFolderTests(unittest.TestCase):
    """The user, 2026-11-08: "所有的work status的细节都会有open folder的选项"."""

    def test_its_own_folder_opened_in_front_and_said_when_it_is_gone(self) -> None:
        import tempfile
        from support import TemporaryAgent
        from personalized_agent.api.errors import ApiError
        from personalized_agent.api.routes import build_routes
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        folder = tempfile.mkdtemp(prefix="work-folder-")
        app.db.execute("INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, "
                       "log, final, started_at, updated_at) VALUES ('r1', 'u1', 'Tides', ?, 'done', '', "
                       "'{}', '[]', '{}', '2026-11-01', '2026-11-01')", (folder,))
        routes = build_routes(app)
        opened = []
        with mock.patch.object(ff, "opened_in_front", opened.append):
            said = routes[("POST", "/api/work/folder")](SimpleNamespace(require=lambda key: "r1",
                                                                        get=lambda key, d=None: d))
        self.assertEqual([str(one) for one in opened], [folder])
        self.assertEqual(said["opened"], folder)
        import shutil
        shutil.rmtree(folder, ignore_errors=True)
        with self.assertRaises(ApiError):
            app.open_run_folder("r1")

    def test_the_deliverables_folder_beside_open(self) -> None:
        """2026-12-08: "固定给一个打开deliverable文件夹的选项(in addition to open file)"."""
        import json
        import shutil
        import tempfile
        from pathlib import Path
        from support import TemporaryAgent
        from personalized_agent.api.routes import build_routes
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        folder = Path(tempfile.mkdtemp(prefix="work-folder-"))
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / "deliverables" / "tables").mkdir(parents=True)
        (folder / "deliverables" / "tables" / "tides.xlsx").write_bytes(b"x")
        plan = {"handed": [{"kind": "file", "title": "Tides", "path": str(folder / "deliverables" / "tables" / "tides.xlsx")},
                           {"kind": "message", "title": "To the harbour master", "text": "Hello"}]}
        app.db.execute("INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, "
                       "log, final, started_at, updated_at) VALUES ('r2', 'u1', 'Tides', ?, 'done', '', "
                       "?, '[]', '{}', '2026-11-01', '2026-11-01')", (str(folder), json.dumps(plan)))
        routes = build_routes(app)
        opened = []
        for n in (0, 1):
            with mock.patch.object(ff, "opened_in_front", opened.append):
                routes[("POST", "/api/work/handed/folder")](SimpleNamespace(
                    require=lambda key: "r2", get=lambda key, d=None: d, int_param=lambda key, d=0, n=n: n))
        want = str((folder / "deliverables").resolve())
        self.assertEqual([str(Path(one).resolve()) for one in opened], [want, want],
                         "its deliverables/, not the subfolder - and for a message too")
        notes = (Path(support.ROOT) / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('await api.post("/api/work/handed/folder", { run: note.run, n: note.n || 0 });', notes)
        self.assertIn('sideWords("Open the deliverables folder")', notes)


if __name__ == "__main__":
    unittest.main()
