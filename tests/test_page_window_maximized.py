"""THE MAIN PANEL OPENED MAXIMIZED (the user, 2026-12-15: "打开的时候默认全屏" - "我说的就是最大化"): asked of the browser and
made so once its window is there; brought back, left as the user left it. No window is opened here: the browser and the
system's calls are fakes."""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.platform_layer import app_window
from personalized_agent.ui import desktop


def fake_agent():
    app = SimpleNamespace(page_wants=None, paths=SimpleNamespace(data_dir=Path("nowhere")),
                          sign_in_url=lambda fragment: f"http://127.0.0.1:1/sign-in{fragment}")
    return SimpleNamespace(app=app, queue=None)


class MaximizedTests(unittest.TestCase):
    def open(self, open_already: bool):
        calls = []
        with mock.patch.object(desktop.sys, "platform", "win32"), \
                mock.patch.object(app_window, "bring_back_the_page", lambda: open_already), \
                mock.patch.object(app_window, "open_the_page", lambda url, profile: calls.append("opened") or True), \
                mock.patch.object(app_window, "wait_for_the_page", lambda: calls.append("waited")), \
                mock.patch.object(app_window, "maximize_the_page", lambda: calls.append("maximized") or True):
            desktop.DesktopAgent._open_the_page(fake_agent(), "/#overview")
        return calls

    def test_opened_maximized_once_it_is_there(self) -> None:
        self.assertEqual(self.open(open_already=False), ["opened", "waited", "maximized"])

    def test_brought_back_as_it_was_left(self) -> None:
        self.assertEqual(self.open(open_already=True), [])

    def test_the_browser_asked_for_it_too(self) -> None:
        asked = []
        with mock.patch.object(app_window, "_no_windows_here", lambda: False), \
                mock.patch.object(app_window, "browser", lambda: "edge.exe"), \
                mock.patch.object(app_window, "_room_in_dips", lambda: (0, 0, 1448, 1032)), \
                mock.patch.object(app_window, "kept_maximized", lambda profile, room=None: False), \
                mock.patch.object(app_window.subprocess, "Popen", lambda args, **kw: asked.append(args)), \
                mock.patch.object(Path, "mkdir", lambda *a, **k: None):
            self.assertTrue(app_window.open_the_page("http://127.0.0.1:1/", Path("nowhere")))
        self.assertIn("--start-maximized", asked[0])
        self.assertTrue(any(one.startswith("--app=") for one in asked[0]))
        self.assertIn("--window-size=1448,1032", asked[0], "first shown as large as the room: nothing to see grow")
        self.assertIn("--window-position=0,0", asked[0])

    def test_the_kept_place_says_maximized_before_it_opens(self) -> None:
        """The user, 2026-12-15: "好像是先打开，然后变得最大化的" - the browser opens it as its kept place says."""
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Default" / "Preferences"
            path.parent.mkdir(parents=True)
            kept = {"browser": {
                "app_window_placement": {"127": {"0": {"1_/api/access/sign-in": {
                    "left": 10, "top": 10, "right": 900, "bottom": 600, "maximized": False}}},
                    "DevToolsApp": {"left": 1, "top": 1, "right": 2, "bottom": 2, "maximized": False}},
                "window_placement": {"left": 0, "top": 0, "right": 9, "bottom": 9, "maximized": False}},
                "other": {"kept": "as it was"}}
            path.write_text(json.dumps(kept), encoding="utf-8")
            self.assertTrue(app_window.kept_maximized(Path(folder), (0, 0, 1448, 1032)))
            after = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(after["browser"]["app_window_placement"]["127"]["0"]["1_/api/access/sign-in"]["maximized"])
            self.assertTrue(after["browser"]["window_placement"]["maximized"])
            self.assertFalse(after["browser"]["app_window_placement"]["DevToolsApp"]["maximized"], "not the tools'")
            self.assertEqual(after["other"], {"kept": "as it was"})
            place = after["browser"]["app_window_placement"]["127"]["0"]["1_/api/access/sign-in"]
            self.assertEqual((place["left"], place["top"], place["right"], place["bottom"]), (0, 0, 1448, 1032),
                             "first shown as large as the room it is maximized in")
            self.assertEqual(place["work_area_right"], 1448)
            self.assertFalse(app_window.kept_maximized(Path(folder), (0, 0, 1448, 1032)), "already so: not written again")
        self.assertFalse(app_window.kept_maximized(Path("no-such-profile"), (0, 0, 1448, 1032)), "none kept: nothing")

    def test_maximized_by_the_system_where_there_is_its_window(self) -> None:
        shown = []
        fake_user32 = SimpleNamespace(ShowWindow=lambda handle, how: shown.append((handle, how)))
        with mock.patch.object(app_window.sys, "platform", "win32"), \
                mock.patch.object(app_window, "_no_windows_here", lambda: False), \
                mock.patch.object(app_window, "_windows_page", lambda: 77), \
                mock.patch("ctypes.windll", SimpleNamespace(user32=fake_user32), create=True):
            self.assertTrue(app_window.maximize_the_page())
        self.assertEqual(shown, [(77, 3)], "SW_MAXIMIZE")
        with mock.patch.object(app_window.sys, "platform", "win32"), \
                mock.patch.object(app_window, "_no_windows_here", lambda: False), \
                mock.patch.object(app_window, "_windows_page", lambda: None):
            self.assertFalse(app_window.maximize_the_page(), "no window: nothing")


if __name__ == "__main__":
    unittest.main()
