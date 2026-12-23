"""A TASK'S BUTTON PRESSED WHILE ITS DRAWER'S WINDOW IS BEHIND ANOTHER (the user, 2026-12-12: "为什么很多时候我点了work
progress panel, 他没有直接弹出来，而是我要再点击一下"): brought to the front, not shut. Windows here are made up - no real
window is looked at or moved."""

from __future__ import annotations

import ctypes
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from personalized_agent.platform_layer import app_window

ROOT = Path(__file__).resolve().parents[1]
ME = 1
OWN = os.getpid()


class _Screen:
    """Windows in the order the screen draws them, the last on top: (handle, its own)."""

    def __init__(self, windows):
        self.windows = windows
        self.order = [one["handle"] for one in windows]
        self.of = {one["handle"]: one for one in windows}

    def user32(self):
        screen = self

        def fn(body):
            return body

        def get_window(handle, how):
            at = screen.order.index(handle)
            return screen.order[at + 1] if how == 3 and at + 1 < len(screen.order) else None

        def rect(handle, out):
            box = out._obj
            box.left, box.top, box.right, box.bottom = screen.of[handle]["rect"]
            return 1

        def pid(handle, out):
            out._obj.value = screen.of[handle].get("pid", 4242)
            return 1

        def text(handle, buffer, most):
            buffer.value = screen.of[handle].get("title", "")
            return len(buffer.value)
        return SimpleNamespace(
            GetWindow=fn(get_window), GetWindowLongW=fn(lambda handle, which: screen.of[handle].get("ex", 0)),
            IsWindowVisible=fn(lambda handle: screen.of[handle].get("visible", True)),
            IsIconic=fn(lambda handle: screen.of[handle].get("iconic", False)),
            GetWindowRect=fn(rect), GetWindowThreadProcessId=fn(pid), GetWindowTextW=fn(text))

    def dwm(self):
        screen = self

        def attribute(handle, which, out, size):
            out._obj.value = 1 if screen.of[handle].get("cloaked") else 0
            return 0
        return SimpleNamespace(DwmGetWindowAttribute=attribute)

    def seen(self):
        def dll(name, *a, **k):
            return self.user32() if name == "user32" else self.dwm()
        with mock.patch.object(app_window, "_no_windows_here", lambda: False), \
                mock.patch.object(app_window.sys, "platform", "win32"), \
                mock.patch.object(app_window, "_windows_page", lambda titles, hidden=False: ME), \
                mock.patch.object(ctypes, "WinDLL", dll, create=True):
            return app_window.in_sight_titled({"Side drawer"})


def _mine(**kw):
    return dict(handle=ME, rect=(100, 50, 1700, 1450), pid=OWN, **kw)


class WhetherItCanBeSeenTests(unittest.TestCase):

    def test_under_another_programs_window(self) -> None:
        screen = _Screen([_mine(), dict(handle=2, rect=(0, 0, 1200, 900), title="A made-up terminal")])
        self.assertEqual(screen.seen(), "under A made-up terminal")

    def test_seen_with_only_ours_kept_on_top_and_shadows_over_it(self) -> None:
        screen = _Screen([_mine(),
                          dict(handle=2, rect=(1693, 50, 2500, 1450), title="beside it, its shadow over"),
                          dict(handle=3, rect=(1800, 0, 2560, 1440), pid=OWN, title="the side panel"),
                          dict(handle=4, rect=(0, 1392, 2560, 1440), ex=0x8, title="the taskbar"),
                          dict(handle=5, rect=(0, 0, 2560, 1440), cloaked=True, title="kept, not drawn"),
                          dict(handle=6, rect=(0, 0, 2560, 1440), visible=False, title="hidden"),
                          dict(handle=7, rect=(0, 0, 2560, 1440), iconic=True, title="minimized")])
        self.assertEqual(screen.seen(), "")

    def test_minimized_or_not_shown(self) -> None:
        self.assertEqual(_Screen([_mine(iconic=True)]).seen(), "minimized")
        self.assertEqual(_Screen([_mine(visible=False)]).seen(), "not shown")


class ThePressTests(unittest.TestCase):

    def _front(self, sights, brought=True):
        from personalized_agent.ui.desktop import DesktopAgent
        asked = iter(sights)
        moved = []
        desk = SimpleNamespace(DRAWER_TITLE="drawer")
        with mock.patch.object(app_window, "in_sight_titled", lambda titles: next(asked)), \
                mock.patch.object(app_window, "bring_back_titled", lambda titles: moved.append(titles) or brought):
            return DesktopAgent.drawer_front(desk), moved

    def test_under_another_brought_to_the_front(self) -> None:
        said, moved = self._front(["under A made-up terminal", ""])
        self.assertEqual(said, {"in_sight": False, "brought": True, "why": "under A made-up terminal"})
        self.assertEqual(moved, [{"drawer"}])

    def test_seen_shut_as_before(self) -> None:
        said, moved = self._front([""])
        self.assertEqual(said["in_sight"], True)
        self.assertEqual(moved, [])

    def test_not_shown_opened_again(self) -> None:
        said, moved = self._front(["not shown"])
        self.assertEqual(said, {"in_sight": False, "brought": False, "why": "not shown"})
        self.assertEqual(moved, [], "nothing to bring: the page opens it")

    def test_still_behind_said_so(self) -> None:
        said, _moved = self._front(["under A made-up terminal", "under A made-up terminal"])
        self.assertFalse(said["brought"])

    def test_the_page_asks_before_it_shuts(self) -> None:
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        body = notes[notes.index("async function sideTaskOpen("):notes.index("function sideTaskShow(")]
        asked = body.index('api.post("/api/side/drawer_front", {})')
        self.assertLess(asked, body.index("sideHideView();"), "asked before it shuts")
        self.assertIn("if (said.brought) return;", body)
        self.assertIn("shut = false;", body)
        routes = (ROOT / "personalized_agent" / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('@route("POST", "/api/side/drawer_front")', routes)

    def test_the_rails_button_asks_before_it_shuts(self) -> None:
        # Work's and Calendar's own buttons too (the user, 2026-12-16: behind the browser, pressed, it was shut).
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        start = notes.index("async function sideDrawer(which)")
        body = notes[start:notes.index("\n}\n", start)]
        asked = body.index('api.post("/api/side/drawer_front", {})')
        self.assertLess(asked, body.index("if (shut) { sideHideView(); return; }"), "asked before it shuts")
        self.assertIn("if (said.brought) return;", body)
        self.assertIn("shut = false;", body)


if __name__ == "__main__":
    unittest.main()
