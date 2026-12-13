"""THE SCREENSHOT'S LOUPE (the user, 2026-12-06: "截图的时候，也要和微信一样，截图鼠标位置显示位置坐标和rgb颜色"): where it
goes, what it shows and says - worked out without a window (ui/snip.py's Tk overlay itself is never opened here)."""

from __future__ import annotations

import unittest

import support  # noqa: F401
from personalized_agent.ui import snip


class TheLoupeTests(unittest.TestCase):
    def test_the_pixels_round_the_pointer_it_in_the_middle(self) -> None:
        self.assertEqual(snip.loupe_crop(100, 50), (93, 45, 108, 56))
        left, top, right, bottom = snip.loupe_crop(100, 50)
        self.assertEqual((right - left, bottom - top), snip.LOUPE_CELLS)
        self.assertEqual((snip.LOUPE_W, snip.LOUPE_H), (120, 88))

    def test_below_and_right_of_the_pointer_else_where_there_is_room(self) -> None:
        size, room, gap = (1920, 1080), (snip.LOUPE_W, snip.LOUPE_H + snip.LOUPE_TEXT), snip.LOUPE_GAP
        self.assertEqual(snip.loupe_place(100, 100, size), (100 + gap, 100 + gap))
        self.assertEqual(snip.loupe_place(1900, 100, size), (1900 - gap - room[0], 100 + gap), "no room on its right")
        self.assertEqual(snip.loupe_place(100, 1070, size), (100 + gap, 1070 - gap - room[1]), "no room below")
        self.assertEqual(snip.loupe_place(5, 5, (60, 60)), (0, 0), "on the picture always")

    def test_where_on_the_screen_and_its_colour(self) -> None:
        self.assertEqual(snip.loupe_words(-1280, 300, (255, 128, 0, 255)),
                         ("POS: (-1280, 300)", "RGB: (255, 128, 0)", "#ff8000"))

    def test_shown_where_a_part_is_marked_hidden_over_the_part_and_its_buttons(self) -> None:
        source = (support.ROOT / "personalized_agent" / "ui" / "snip.py").read_text(encoding="utf-8")
        self.assertIn("if grip is None or (grip and state.get(\"moving\")):", source)
        self.assertIn("pad.bind(\"<Enter>\", lambda _event: self.lens_hide())", source)
        self.assertIn("self.loupe = window(0.99)", source, "layered: every press through it")
        self.assertIn("_pressed_through(self.loupe)", source)


class TheKeysGivenBackTests(unittest.TestCase):
    """The user, 2026-12-12: a screenshot taken in a side drawer, and the keys went to the terminal behind it - given back to
    the window that had them before. Windows' own calls stood in for: no real window is looked at or moved."""

    def user32(self, pid=4242, shown=True, refused=False):
        import ctypes
        asked = []

        class _User32:
            def IsWindow(self, h): return h in (11, 12)
            def IsWindowVisible(self, h): return shown
            def IsIconic(self, h): return False

            def GetWindowThreadProcessId(self, h, out):
                ctypes.cast(out, ctypes.POINTER(ctypes.c_ulong)).contents.value = pid
                return 1

            def SetForegroundWindow(self, h):
                asked.append(h.value)
                return 0 if refused else 1
        return _User32(), asked

    def given(self, handle, **how):
        from unittest import mock
        user32, asked = self.user32(**how)
        with mock.patch.object(snip.ctypes, "windll", create=True, new=type("W", (), {"user32": user32})()):
            return snip._give_back(handle), asked

    def test_the_window_in_front_before_has_them_again(self) -> None:
        self.assertEqual(self.given(11), ("given back", [11]))

    def test_not_for_none_one_gone_one_hidden_or_its_own(self) -> None:
        import os
        self.assertEqual(self.given(0), ("none was in front", []))
        self.assertEqual(self.given(99), ("gone or put away meanwhile", []))
        self.assertEqual(self.given(11, shown=False), ("gone or put away meanwhile", []))
        self.assertEqual(self.given(11, pid=os.getpid()), ("it was this helper's own", []))
        self.assertEqual(self.given(12, refused=True), ("Windows refused", [12]))

    def test_asked_before_its_windows_are_hidden(self) -> None:
        import inspect
        run, finish = inspect.getsource(snip._Layers.run), inspect.getsource(snip._Layers.finish)
        self.assertLess(run.index("self.was_in_front = _in_front_now()"), run.index("self.mask.after(1, self.to_the_front"))
        self.assertLess(finish.index("_give_back("), finish.index("one.withdraw()"),
                        "while the shot's window still has the keys - Windows lets only the one in front give them")


if __name__ == "__main__":
    unittest.main()
