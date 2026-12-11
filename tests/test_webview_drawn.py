"""THE SIDE PANEL BLACK (the user, 2026-12-03, twice): its page drew, but WebView2's own child window it draws into stood
32000 px right of the panel - made at x=-32000 and brought in. Moved back once by hand, the panel showed ("有"). Now the
windows are made hidden on the screen, and a child out of its place is put back ("改"). No real window is touched here."""

from __future__ import annotations

import sys
import unittest
from unittest import mock

import support  # noqa: F401

from personalized_agent.platform_layer import app_window

DESKTOP = (support.ROOT / "personalized_agent" / "ui" / "desktop.py").read_text(encoding="utf-8")


class FakeUser32:
    """What mend_webview_drawn asks of Windows: the panel shown at 1600, 320 x 1032; each SetWindowPos noted."""

    def __init__(self) -> None:
        self.moves = []

    def IsWindowVisible(self, _handle):
        return True

    def IsIconic(self, _handle):
        return False

    def GetWindowRect(self, _handle, rect):
        box = rect._obj
        box.left, box.top, box.right, box.bottom = 1600, 0, 1920, 1032
        return True

    def SetWindowPos(self, handle, _after, x, y, w, h, flags):
        self.moves.append((getattr(handle, "value", handle), x, y, w, h, flags))
        return True


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class TheDrawingIsPutBackTests(unittest.TestCase):
    def setUp(self) -> None:
        app_window._WEBVIEW_RESIZED.clear()
        self.user32 = FakeUser32()
        windll = mock.MagicMock()
        windll.user32 = self.user32
        for patch in (mock.patch("ctypes.windll", windll), mock.patch.object(app_window, "_no_windows_here", return_value=False),
                      mock.patch.object(app_window, "_windows_page", return_value=0x100)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_first_resized_then_moved_back_by_hand_then_forgotten(self) -> None:
        apart = [(0x200, 0x150, 32000, 0)]
        with mock.patch.object(app_window, "_webview_drawn_apart", side_effect=lambda _h: list(apart)):
            first = app_window.mend_webview_drawn({"Panel"})
            self.assertIn("resized a pixel and back", first[0])
            self.assertEqual([(one[0], one[3]) for one in self.user32.moves], [(0x100, 321), (0x100, 320)],
                             "the window a pixel wider, and back")
            self.assertEqual(app_window.mend_webview_drawn({"Panel"}), [], "given its moment first")
            app_window._WEBVIEW_RESIZED[0x200] -= app_window.WEBVIEW_MEND_WAIT
            second = app_window.mend_webview_drawn({"Panel"})
            self.assertIn("moved back over its window", second[0])
            self.assertEqual(self.user32.moves[-1][:3], (0x200, 0, 0), "the child at its parent's corner")
            apart.clear()
            self.assertEqual(app_window.mend_webview_drawn({"Panel"}), [])
        self.assertEqual(app_window._WEBVIEW_RESIZED, {})

    def test_nothing_done_when_it_is_in_its_place(self) -> None:
        with mock.patch.object(app_window, "_webview_drawn_apart", return_value=[]):
            self.assertEqual(app_window.mend_webview_drawn({"Panel"}), [])
        self.assertEqual(self.user32.moves, [])


class TheWindowsAreMadeOnTheScreenTests(unittest.TestCase):
    def test_hidden_windows_are_made_at_the_spot_not_off_every_screen(self) -> None:
        self.assertEqual(app_window.HIDDEN_SPOT, (0, 0))
        self.assertEqual(DESKTOP.count("app_window.HIDDEN_SPOT[0]"), 3, "the panel, its drawer, the project's window")
        for made in DESKTOP.split("hidden=True")[:-1]:
            self.assertNotIn("OFF_SCREEN", made[-200:])

    def test_one_never_brought_in_is_slid_in_as_one_made_off_the_screens(self) -> None:
        source = (support.ROOT / "personalized_agent" / "platform_layer" / "app_window.py").read_text(encoding="utf-8")
        self.assertIn("off = _off_every_screen(handle) or _never_brought_in(handle)\n        _BROUGHT_IN.add(handle)", source)

    def test_the_loop_mends_in_every_build_and_tells_only_with_the_debugger(self) -> None:
        at = DESKTOP.index("for done in app_window.mend_webview_drawn(titles):")
        self.assertIn("if app_window.drawer_trail_on():", DESKTOP[at:at + 200])
        self.assertNotIn("drawer_trail_on", DESKTOP[at - 300:at])


if __name__ == "__main__":
    unittest.main()
