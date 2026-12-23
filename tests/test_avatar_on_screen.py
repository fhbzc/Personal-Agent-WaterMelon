"""THE AVATAR IS NEVER SHOWN, ON EVERY PLATFORM (the user, 2026-11-23: "之后avatar一直都是hide, 不会显示了"): nothing
that used to bring it back does (NeverShownTests); the tray's, the Dock's and its own menus are Main panel and Quit."""

from __future__ import annotations

import gc
import sys
import unittest
from unittest import mock

import support  # noqa: F401

try:
    import tkinter as tk
    tk.Tk().destroy()
    HAVE_TK = True
except Exception:                                    # pragma: no cover - no display
    tk = None
    HAVE_TK = False

from personalized_agent.ui import desktop as desktop_module


class _Window:
    def __init__(self, x, y):
        self.x, self.y = x, y
        self.placed = []
        self.shown = 0

    def update_idletasks(self):
        pass

    def winfo_x(self):
        return self.x

    def winfo_y(self):
        return self.y

    def deiconify(self):
        self.shown += 1

    def withdraw(self):
        pass

    def lift(self):
        pass

    def attributes(self, *a):
        pass


def _desktop(window):
    agent = desktop_module.DesktopAgent.__new__(desktop_module.DesktopAgent)
    agent.agent_window = window
    agent.character_hidden = False
    return agent


class PutBackOnAScreenTests(unittest.TestCase):

    def test_on_a_mac_withdrawn_too_never_made_clear_and_moved_off(self) -> None:
        # Once hidden there by being made clear and moved off every screen (a borderless window withdrawn on a Mac did
        # not come back on Show) - and it came back. Nothing shows it now: withdrawn, as everywhere.
        class _MacWindow(_Window):
            def __init__(self):
                super().__init__(300, 300)
                self.alpha, self.at, self.withdrawn = 1.0, "120x120+300+300", 0

            def withdraw(self):
                self.withdrawn += 1

            def attributes(self, *a):
                if a == ("-alpha",):
                    return self.alpha
                if a[0] == "-alpha":
                    self.alpha = a[1]

            def geometry(self, *a):
                if a:
                    self.at = a[0]
                return self.at

        window = _MacWindow()
        agent = _desktop(window)
        with mock.patch.object(desktop_module.sys, "platform", "darwin"):
            agent.avatar_in_play(True)
            agent.avatar_in_play(False)
        self.assertEqual((window.alpha, window.at, window.shown), (1.0, "120x120+300+300", 0))
        self.assertGreaterEqual(window.withdrawn, 2)
        self.assertTrue(agent.character_hidden)

    def test_the_dock_and_the_tray_bring_the_side_panel_in_never_the_avatar(self) -> None:
        """The user, 2026-11-23: the tray's icon clicked - the side panel in; the main panel where there is none. The
        Dock's press once brought a hidden avatar back, every time: why it did not stay hidden on a Mac."""
        for here, wanted in ((True, ["side panel"]), (False, ["/#overview"])):
            with self.subTest(side_panel=here):
                window = _Window(300, 300)
                agent = _desktop(window)
                agent.character_hidden = True
                opened = []
                agent.open_url = opened.append
                agent.open_side_chat = lambda: opened.append("side panel")
                with mock.patch.object(desktop_module.DesktopAgent, "_side_panel_here", return_value=here), \
                        mock.patch.object(desktop_module.sys, "platform", "darwin"):
                    agent._dock_pressed()
                    agent.open_from_the_tray()
                self.assertEqual(opened, wanted * 2)
                self.assertEqual((window.shown, window.placed), (0, []), "the avatar not brought back")
                self.assertTrue(agent.character_hidden)

    def test_the_main_panel_is_the_overview(self) -> None:
        agent = _desktop(_Window(300, 300))
        opened = []
        agent.open_url = opened.append
        agent.open_main_panel()
        self.assertEqual(opened, ["/#overview"])


class NotOnTheScreenByDefaultTests(unittest.TestCase):
    """2026-11-17: "已经不需要logo在屏幕上了"; 2026-11-23: never shown, on every platform."""

    def test_never_shown_at_the_start_nothing_kept_nothing_offered(self) -> None:
        import inspect
        from personalized_agent.ui.desktop import DesktopAgent
        run = inspect.getsource(DesktopAgent.run)
        self.assertNotIn('self.config.get("avatar_on_screen"', run, "whatever was kept before")
        self.assertIn("DesktopAgent._never_shown(self)", run)
        self.assertNotIn("toggle_character", run)
        for name in ("avatar_in_play", "_dock_pressed", "_dock_menu"):
            said = inspect.getsource(getattr(DesktopAgent, name))
            self.assertNotIn("deiconify", said, name)
            self.assertNotIn("_toggle_on_a_mac", said, name)
            self.assertNotIn("Show avatar", said, name)
            self.assertNotIn("Hide avatar", said, name)


class _Characters:
    def get(self, _name):
        return None                                  # no package: nothing drawn, nothing worn


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)

    def set(self, key, value, **_kw):
        self[key] = value


@unittest.skipUnless(HAVE_TK, "no display for Tk here")
class NeverShownTests(unittest.TestCase):
    """THE AVATAR'S WINDOW IS NEVER ON THE SCREEN (the user, 2026-11-23: "之后avatar一直都是hide, 不会显示了"): made, with
    a real Tk and the rest faked, and asked of the system after the start and after everything that once brought it
    back - Play shut, the Dock pressed, a new character, the side panel put away."""

    def setUp(self) -> None:
        from types import SimpleNamespace
        from personalized_agent.ui import tk_finalizers, tray
        self.app = SimpleNamespace(config=_Config(character="watermelon"), characters=_Characters(),
                                   avatar_name=lambda: "Test melon",
                                   bus=SimpleNamespace(subscribe=lambda *_a: None),
                                   tell_work_waiting=lambda: None, activity=None,
                                   notifications=SimpleNamespace(waiting_by_category=lambda: {},
                                                                 waiting_count=lambda: 0))
        self.trays = []
        fake_tray = type("Tray", (), {"__init__": lambda one, desk: self.trays.append(one),
                                      "start": lambda one: True, "refresh": lambda one: None,
                                      "stop": lambda one: None,
                                      "icon": None})
        for patch in (mock.patch.object(tray, "Tray", fake_tray),
                      mock.patch.object(tk_finalizers, "install", lambda _root: False),
                      mock.patch.object(desktop_module.chooser, "dialogs_on", lambda *_a: None),
                      mock.patch.object(desktop_module, "_watch_the_window_at_start", lambda _ui: None),
                      mock.patch.object(desktop_module.DesktopAgent, "_start_shortcuts_and_panels", lambda _self: None),
                      mock.patch.dict(desktop_module.os.environ, {"PA_NO_DIALOGS": "1"})):
            patch.start()
            self.addCleanup(patch.stop)
        self.agent = desktop_module.DesktopAgent(self.app)
        self.addCleanup(self._gone)

    def _gone(self) -> None:
        root = self.agent.root
        for job in root.tk.splitlist(root.tk.call("after", "info")):
            root.after_cancel(job)                   # its loops not run into a destroyed window
        root.destroy()
        # Let go of here, on this thread: a Tk collected on another one ends the process (Tcl_AsyncDelete).
        del root, self.agent, self.trays, self.app   # the app holds the desktop's own (hide_notes_panel ...)
        gc.collect()

    def _never_on_the_screen(self, after: str) -> None:
        window = self.agent.agent_window
        self.agent.root.update()
        self.assertEqual(window.state(), "withdrawn", after)
        self.assertFalse(window.winfo_ismapped(), after)
        self.assertFalse(window.winfo_viewable(), after)
        self.assertTrue(self.agent.character_hidden, after)
        if sys.platform.startswith("win"):
            import ctypes
            self.assertFalse(ctypes.windll.user32.IsWindowVisible(int(window.wm_frame(), 16)), after)

    def test_not_at_the_start_nor_after_anything_that_brought_it_back(self) -> None:
        agent = self.agent
        self._never_on_the_screen("the start")
        self.assertEqual(len(self.trays), 1, "the tray made all the same")
        DesktopAgent = desktop_module.DesktopAgent
        DesktopAgent._never_shown(agent)                 # as run() does before the window's loop
        self._never_on_the_screen("run")
        agent.avatar_in_play(True)
        agent.avatar_in_play(False)
        self._never_on_the_screen("Play opened and shut")
        opened = []
        agent.open_url = opened.append
        agent._dock_pressed()
        self._never_on_the_screen("the Dock pressed")
        agent._handle("character", None)
        self._never_on_the_screen("another character")
        agent._waiting_list_open(False)
        self._never_on_the_screen("the side panel put away")
        self.assertEqual(opened, ["/#overview"], "no side panel here: the Dock's press opened the main panel")


@unittest.skipUnless(HAVE_TK, "no display for Tk here")
class TheBubbleInTheCornerTests(unittest.TestCase):
    """NO SIDE PANEL AND NO AVATAR (some Linux; the user, 2026-11-23): a bubble in a corner of the screen's room for
    windows, not beside an avatar that is not there - its top right (2026-12-03)."""

    def setUp(self) -> None:
        import collections
        from types import SimpleNamespace
        here = mock.patch.object(desktop_module.DesktopAgent, "_side_panel_here", return_value=False)
        here.start()
        self.addCleanup(here.stop)
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self._gone)
        root = self.root

        class Harness(desktop_module.DesktopAgent):
            def __init__(self) -> None:              # no super().__init__: no avatar window at all
                self.root = root
                self.character_hidden = True
                self._bubble_queue = collections.deque()
                self._bubble, self._bubble_count, self._showing = None, None, None
                self._bubbles_opened = False
                self.app = SimpleNamespace(REMIND_LATER_MINUTES=30)

            def _popup_font(self):
                return ("Segoe UI", 12)

            def _words(self, text):
                return text

            def _options_for(self, _question):
                return [{"key": "", "label": "Got it", "primary": True}]
        self.agent = Harness()

    def _gone(self) -> None:
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        self.root.destroy()
        del self.root, self.agent                    # let go of on this thread (Tcl_AsyncDelete otherwise)
        gc.collect()

    def test_the_corner_of_the_room_for_windows(self) -> None:
        area = (0, 0, 1920, 1000)
        # No side panel of this computer's own read: the corner of the room given alone.
        with mock.patch("personalized_agent.ui.window_parts.work_area", return_value=area), \
                mock.patch("personalized_agent.ui.popups._panel_left_windows", return_value=None), \
                mock.patch("personalized_agent.ui.popups._panel_left_mac", return_value=None):
            self.assertEqual(self.agent._avatar_box(), (1919, 999, 0, 0))
            self.agent.notify_bubble("The gauge reads 3.2 metres at noon.", notification_id="n1",
                                     template="passive")
            bubble = self.agent._bubble
            self.root.update()
        # AT THE TOP RIGHT, ALWAYS (the user, 2026-12-03: "弹框从屏幕右上角弹出").
        from personalized_agent.ui.popups import EDGE
        self.assertLessEqual(abs(bubble.winfo_x() + bubble.winfo_width() - (area[2] - EDGE)), 2, "at the right")
        self.assertLessEqual(abs(bubble.winfo_y() - (area[1] + EDGE)), 2, "at the top")

    def test_no_room_said_the_screen_less_a_taskbar(self) -> None:
        with mock.patch("personalized_agent.ui.window_parts.work_area", return_value=None):
            box = self.agent._avatar_box()
        self.assertEqual(box, (self.root.winfo_screenwidth() - 1, self.root.winfo_screenheight() - 41, 0, 0))


if __name__ == "__main__":
    unittest.main()

