"""What is left of the avatar's buttons and panels (their icons, vine and quick panels went with the avatar, never
shown since 2026-11-23): what a Mac starts, the Dock's menu, the keyboard on a window under the pointer, and a to-do
added or moved as a lesson. Everything here is made up."""

from __future__ import annotations

import gc
import queue
import sys
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

try:
    import tkinter as tk
    _root = tk.Tk()
    _root.destroy()
    del _root
    gc.collect()
    HAVE_TK = True
except Exception:                            # pragma: no cover - no display
    HAVE_TK = False


class WhatAMacStartsTests(unittest.TestCase):

    def _started(self):
        from personalized_agent.ui import desktop as dm
        said = []
        desk = SimpleNamespace(_start_shortcuts=lambda: said.append("shortcuts"),
                               queue=queue.Queue(), config=None)
        dm.DesktopAgent._start_shortcuts_and_panels(desk)
        return said

    def test_the_shortcuts_and_panels_without_the_button_beside_selected_text(self) -> None:
        """No button beside selected text anywhere any more (the user, 2026-11-23: "Remove them all")."""
        self.assertEqual(self._started(), ["shortcuts"])

    def test_the_docks_menu_is_main_panel_the_systems_quit_under_it(self) -> None:
        """The user, 2026-11-23: "右键只有退出按钮和Main panel 按钮, 其它都取消" - the system adds its own Quit, which is the
        app's normal quit (`::tk::mac::Quit`)."""
        from personalized_agent.ui import desktop as dm, macos_dock
        shown, ran = [], []
        desk = SimpleNamespace(_words=str, queue=queue.Queue(), open_main_panel=lambda: ran.append("main panel"))
        with mock.patch.object(dm.sys, "platform", "darwin"), \
                mock.patch.object(macos_dock, "show", shown.append):
            dm.DesktopAgent._dock_menu(desk)
        self.assertEqual([words for words, _act in shown[0]], ["Main panel"])
        shown[0][0][1]()
        self.assertEqual(ran, [], "on the window's thread")
        kind, work = desk.queue.get_nowait()
        work()
        self.assertEqual((kind, ran), ("call", ["main panel"]))
        import inspect
        source = inspect.getsource(dm.DesktopAgent._be_in_the_dock)
        self.assertIn('createcommand("::tk::mac::Quit", lambda *_args: self.queue.put(("call", self.quit)))', source)


@unittest.skipUnless(HAVE_TK and sys.platform.startswith("win"), "where Ctrl can be asked of the system")
class TheKeysOnHoverTests(unittest.TestCase):

    def setUp(self) -> None:
        from personalized_agent.ui.on_top import keys_on_hover
        self.root = tk.Tk()
        self.root.withdraw()
        self.window = tk.Toplevel(self.root)
        self.window.overrideredirect(True)
        self.window.geometry("100x100+300+300")
        self.root.update()
        self.window.winfo_pointerxy = lambda: (350, 350)
        self.window.focus_force = mock.Mock()
        self.window.focus_get = lambda: None
        keys_on_hover(self.window)

    def tearDown(self) -> None:
        self.root.destroy()
        del self.window, self.root
        gc.collect()

    def _settle(self, seconds=0.2):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.01)

    def test_the_pointer_passing_takes_no_keyboard(self) -> None:
        with mock.patch("personalized_agent.ui.on_top.ctrl_down", return_value=False):
            self.window.event_generate("<Enter>")
            self._settle()
        self.window.focus_force.assert_not_called()

    def test_ctrl_down_on_it_takes_the_keyboard(self) -> None:
        with mock.patch("personalized_agent.ui.on_top.ctrl_down", return_value=True):
            self.window.event_generate("<Enter>")
            self._settle()
        self.window.focus_force.assert_called()

    def test_a_box_in_it_keeps_the_keyboard(self) -> None:
        self.window.focus_get = lambda: f"{self.window}.box"
        with mock.patch("personalized_agent.ui.on_top.ctrl_down", return_value=True):
            self.window.event_generate("<Enter>")
            self._settle()
        self.window.focus_force.assert_not_called()

    def test_off_it_it_stops_looking(self) -> None:
        with mock.patch("personalized_agent.ui.on_top.ctrl_down", return_value=False) as asked:
            self.window.event_generate("<Enter>")
            self._settle(0.1)
            self.window.winfo_pointerxy = lambda: (10, 10)
            self._settle(0.15)
            seen = asked.call_count
            self._settle(0.15)
        self.assertEqual(asked.call_count, seen)


class WhatTheListsOffer(unittest.TestCase):
    """The lists' own routes, from the application."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def _lessons(self, action):
        return self.app.db.query("SELECT summary FROM lesson_evidence WHERE action = ?", (action,))

    def test_a_to_do_added_and_a_move_are_lessons(self) -> None:
        from personalized_agent.api.routes import build_routes

        class Ask(dict):
            def require(self, key):
                return self[key]
        routes = build_routes(self.app)
        said = routes[("POST", "/api/todos/add")](Ask(text="Check the gauge", detail=""))
        self.assertIn("Check the gauge", self._lessons("added_todo")[0]["summary"])
        routes[("POST", "/api/lists/groups/move")](Ask(list="todo", item=said["todo"]["id"], to="Coast"))
        self.assertIn("Coast", self._lessons("moved_list_groups")[-1]["summary"])


if __name__ == "__main__":
    unittest.main()
