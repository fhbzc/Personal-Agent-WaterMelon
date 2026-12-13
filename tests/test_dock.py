"""The side panel docked: the other windows make room (the user, 2026-11-16: "其它控件能自动左缩放 ... 这个缩放要快";
of the windows placed by hand, "只有重叠才缩")."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT  # noqa: F401 - puts the repository on the path

from personalized_agent.platform_layer import dock as dk

SCREEN = (0, 0, 1920, 1040)               # a work area above the taskbar
STRIP = (1460, 0, 1920, 1040)              # the panel's, 460 wide


class WhereTheyGoTests(unittest.TestCase):
    def test_one_clear_of_the_strip_is_left_as_it_is(self) -> None:
        self.assertIsNone(dk.room_for((100, 100, 1400, 900), STRIP, (0, 0, 1460, 1040)))
        self.assertIsNone(dk.room_for((100, 100, 1460, 900), STRIP, (0, 0, 1460, 1040)), "touching is not over")

    def test_one_it_would_cover_is_made_narrower_to_stand_beside_it(self) -> None:
        self.assertEqual(dk.room_for((200, 100, 1700, 900), STRIP, (0, 0, 1460, 1040)), (200, 100, 1460, 900))

    def test_one_that_would_be_too_narrow_is_moved_left_as_wide_as_it_was(self) -> None:
        self.assertEqual(dk.room_for((1300, 100, 1900, 900), STRIP, (0, 0, 1460, 1040)), (860, 100, 1460, 900))

    def test_one_wider_than_the_room_left_takes_all_of_it(self) -> None:
        self.assertEqual(dk.room_for((1200, 0, 1900 + 1500, 600), STRIP, (0, 0, 1460, 1040)), (0, 0, 1460, 600))

    def test_nothing_above_or_below_the_strip_is_moved(self) -> None:
        self.assertIsNone(dk.room_for((1500, 1100, 1800, 1300), STRIP, (0, 0, 1460, 1040)))

    def test_full_screen_is_left_alone(self) -> None:
        monitor = (0, 0, 1920, 1080)
        self.assertTrue(dk.full_screen((0, 0, 1920, 1080), monitor))
        self.assertTrue(dk.full_screen((-8, -8, 1928, 1088), monitor), "its border off the screen")
        self.assertFalse(dk.full_screen((0, 0, 1920, 1040), monitor), "maximized above the taskbar")


class PictureBesideTheStripTests(unittest.TestCase):
    def test_pinned_the_picture_is_of_the_screen_left_of_its_strip(self) -> None:
        """2026-11-17: "pin的时候，左边就是整个屏幕，如果是unpin的，那就是完整屏幕截屏"."""
        from personalized_agent.platform_layer import windows as wl
        monitor = (0, 0, 1920, 1080)
        strip = [None]
        with mock.patch.object(wl, "SIDE_STRIP", [lambda: strip[0]]):
            self.assertEqual(wl.without_the_strip(monitor), monitor, "not pinned: the whole screen")
            strip[0] = (1286, 0, 1920, 1032)
            self.assertEqual(wl.without_the_strip(monitor), (0, 0, 1286, 1080))
            self.assertEqual(wl.without_the_strip((-1920, 0, 0, 1080)), (-1920, 0, 0, 1080), "another screen: whole")


class PointerElsewhereTests(unittest.TestCase):
    def test_on_the_agents_own_windows_the_last_place_off_them(self) -> None:
        """2026-11-17: "你之前的鼠标位置现在chat里没有了" - sent from the panel, the pointer was on the panel."""
        from collections import deque

        from personalized_agent.platform_layer import windows as wl
        panel = (1286, 0, 1920, 1032)
        with mock.patch.object(wl, "POINTER_TRAIL", deque([(300, 400), (900, 500), (1500, 600)], maxlen=10)):
            self.assertEqual(wl.pointer_elsewhere((700, 200), [panel]), (700, 200), "off them: where it is")
            self.assertEqual(wl.pointer_elsewhere((1600, 900), [panel]), (900, 500), "on the panel: where it was")
            self.assertIsNone(wl.pointer_elsewhere((1600, 900), [panel, (0, 0, 1286, 1032)]), "never off them")
            self.assertEqual(wl.pointer_elsewhere(None, [panel]), (900, 500))


class PutBackTests(unittest.TestCase):
    def test_put_back_only_where_it_still_stands_where_it_was_put(self) -> None:
        moved = {1: ((200, 100, 1700, 900), (200, 100, 1460, 900)),
                 2: ((1300, 100, 1900, 900), (860, 100, 1460, 900)),
                 3: ((10, 10, 1600, 500), (10, 10, 1460, 500))}
        now = {1: (200, 100, 1460, 900), 2: (50, 50, 650, 850)}      # 2 moved by the user since; 3 closed
        self.assertEqual(dk.put_back(moved, now), {1: (200, 100, 1700, 900)})


class OnlyOnWindowsTests(unittest.TestCase):
    def test_elsewhere_nothing_is_taken_and_nothing_breaks(self) -> None:
        with mock.patch.object(dk.Dock, "usable", staticmethod(lambda: False)):
            dock = dk.Dock()
            self.assertIsNone(dock.dock(123, 460))
            dock.undock()
            self.assertFalse(dock.docked)

    def test_a_strip_left_taken_is_given_back_and_forgotten(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            kept = Path(folder) / "side_panel_dock.json"
            kept.write_text(json.dumps({"handle": 4242, "strip": list(STRIP),
                                        "moved": {"7": [[200, 100, 1700, 900], [200, 100, 1460, 900]]}}),
                            encoding="utf-8")
            removed, put = [], []
            with mock.patch.object(dk.Dock, "usable", staticmethod(lambda: True)), \
                    mock.patch.object(dk.Dock, "_remove", staticmethod(removed.append)), \
                    mock.patch.object(dk.Dock, "_put_back", lambda self, moved: put.append(moved)):
                dk.Dock(kept).give_back_left_over()
            self.assertEqual(removed, [4242])
            self.assertEqual(put, [{7: ((200, 100, 1700, 900), (200, 100, 1460, 900))}])
            self.assertFalse(kept.exists())


@unittest.skipUnless(sys.platform == "win32", "Windows' own")
class TheDesktopUsesItTests(unittest.TestCase):
    def test_the_panel_takes_its_room_and_gives_it_back(self) -> None:
        import inspect

        from personalized_agent.ui.desktop import DesktopAgent
        opened = inspect.getsource(DesktopAgent.open_notifications)
        self.assertIn("dock=dock", opened)
        hidden = inspect.getsource(DesktopAgent.hide_notes_panel)
        self.assertIn('dock = getattr(self, "_dock", None)', hidden)
        self.assertIn("slide_out_titled(self._notes_titles(), dock=dock)", hidden, "hidden, its room given back")
        self.assertIn("_show_side_tab", hidden, "and its tab alone left at the screen's edge")
        self.assertIn("dock.undock", inspect.getsource(DesktopAgent._watch_notes))
        self.assertIn("_give_the_room_back", inspect.getsource(DesktopAgent.quit))
        self.assertIn("give_back_left_over", inspect.getsource(DesktopAgent.run))

    def test_pinned_and_shown_without_its_strip_it_is_taken_again(self) -> None:
        """2026-11-17: "他是pined, 但是莫名其妙又不是置顶的了" - shown, pinned, its strip given back unseen."""
        from types import SimpleNamespace

        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        dock = SimpleNamespace(docked=False, stepped_aside=False)
        ran = []
        desk = SimpleNamespace(REDOCK_SECONDS=DesktopAgent.REDOCK_SECONDS, _quiet_opened_at=None, _over_film=False,
                               _notes_titles=lambda: {"Side"}, _off_this_thread=lambda what, name: ran.append(what))
        with mock.patch.object(DesktopAgent, "_side_dock", lambda self: dock), \
                mock.patch.object(DesktopAgent, "_film_in_front", lambda self: False), \
                mock.patch.object(DesktopAgent, "_notes_width", lambda self: 400), \
                mock.patch.object(app_window, "dock_titled", return_value=True) as docked:
            DesktopAgent._keep_docked(desk)
            self.assertEqual(len(ran), 1)
            ran[0]()
            docked.assert_called_once_with({"Side"}, 400, dock)
            DesktopAgent._keep_docked(desk)
            self.assertEqual(len(ran), 1, "not tried again at once")
            desk._redocked_at = 0.0
            desk._quiet_opened_at = 123.0
            DesktopAgent._keep_docked(desk)
            self.assertEqual(len(ran), 1, "a notification's opening stays over the windows")
            desk._quiet_opened_at = None
            dock.docked = True
            DesktopAgent._keep_docked(desk)
            self.assertEqual(len(ran), 1, "in its strip already")

    def test_a_notifications_panel_pressed_on_is_pinned_in_its_strip(self) -> None:
        """2026-11-17: "在Pin的情况下，居然进入了pin的位置" - opened by a notification over the windows, it stayed so for
        good once pressed on, and the windows came over its strip."""
        from types import SimpleNamespace

        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        dock = SimpleNamespace(docked=False, stepped_aside=False)
        ran = []
        desk = SimpleNamespace(REDOCK_SECONDS=DesktopAgent.REDOCK_SECONDS, _quiet_opened_at=100.0, _over_film=False,
                               app=SimpleNamespace(side_touched_at=50.0),
                               _notes_titles=lambda: {"Side"}, _off_this_thread=lambda what, name: ran.append(what))
        with mock.patch.object(DesktopAgent, "_side_dock", lambda self: dock),                 mock.patch.object(DesktopAgent, "_film_in_front", lambda self: False),                 mock.patch.object(DesktopAgent, "_notes_width", lambda self: 400),                 mock.patch.object(app_window, "dock_titled", return_value=True):
            DesktopAgent._keep_docked(desk)
            self.assertEqual(ran, [], "untouched since: over the windows still")
            desk.app.side_touched_at = 150.0
            DesktopAgent._keep_docked(desk)
            self.assertEqual(len(ran), 1, "pressed on: in its strip")
            self.assertIsNone(desk._quiet_opened_at)

    def test_not_pinned_its_tab_while_a_window_is_over_it(self) -> None:
        """2026-11-17: "取消pin之后，expand按钮缩放后也消失了，这个按钮不应该消失"."""
        from types import SimpleNamespace

        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        said = []
        pinned = {"side_panel_pinned": False}
        desk = SimpleNamespace(config=SimpleNamespace(get=lambda key, default=None: pinned.get(key, default)),
                               _notes_titles=lambda: {"Side"}, _side_tab_on=False)
        with mock.patch.object(DesktopAgent, "_show_side_tab", lambda self: said.append("shown")),                 mock.patch.object(DesktopAgent, "_hide_side_tab", lambda self: said.append("away")),                 mock.patch.object(app_window, "covered_titled", return_value=True) as covered:
            DesktopAgent._tab_when_covered(desk)
            DesktopAgent._tab_when_covered(desk)
            self.assertEqual(said, ["shown"], "covered: its tab, once")
            covered.return_value = False
            DesktopAgent._tab_when_covered(desk)
            self.assertEqual(said, ["shown", "away"], "in front again: the tab away")
            pinned["side_panel_pinned"] = True
            covered.return_value = True
            DesktopAgent._tab_when_covered(desk)
            self.assertEqual(said, ["shown", "away"], "pinned: above them all, no tab")

    def test_its_tab_put_on_top_again_when_pushed_under_and_said_in_a_debugger_build(self) -> None:
        """2026-12-06: the tab, its topmost mark still set, stood under Firefox in full screen and other ordinary windows -
        "两个都做": looked at while it is shown, put on top again, and in a Debugger build when and what was in front."""
        from types import SimpleNamespace

        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        later, viewable = [], [True]
        tab = SimpleNamespace(winfo_viewable=lambda: viewable[0], winfo_id=lambda: 0)
        desk = SimpleNamespace(_side_tab=tab, _side_tab_watching=True, SIDE_TAB_ON_TOP_MS=1500,
                               SIDE_TAB_PUSHED_SAID_EVERY=60.0, root=SimpleNamespace(after=lambda ms, f: later.append(ms)))
        pushed = {"over": 5, "front": "browser.exe", "front_class": "SomeWindowClass", "full_screen": True}
        for built in (True, False):
            desk._side_tab_pushed_said = 0.0
            with mock.patch.object(app_window, "kept_on_top", return_value=pushed) as kept, \
                    mock.patch("personalized_agent.build_flags.debugger_available", return_value=built), \
                    mock.patch("personalized_agent.ui.desktop.log") as log:
                DesktopAgent._side_tab_on_top(desk)
                DesktopAgent._side_tab_on_top(desk)
            self.assertEqual(kept.call_count, 2, "looked at each time")
            said = [call.args[0] % call.args[1:] for call in log.info.call_args_list
                    if "the side panel's tab was under" in call.args[0]]
            if built:
                self.assertEqual(len(said), 1, "said once a minute at most")
                self.assertIn("under 5 other window(s) - put on top again; in front: browser.exe SomeWindowClass, "
                              "full screen", said[0])
            else:
                self.assertEqual(said, [], "an installed build: not said")
        self.assertEqual(later, [1500] * 4, "looked at again every 1.5 s")
        viewable[0] = False
        with mock.patch.object(app_window, "kept_on_top") as kept:
            DesktopAgent._side_tab_on_top(desk)
        kept.assert_not_called()
        self.assertFalse(desk._side_tab_watching, "not shown: it stops, started again as it is shown")
        self.assertEqual(len(later), 4)

    def test_pushed_under_means_an_ordinary_window_of_another_program_above_it(self) -> None:
        """app_window.kept_on_top: walks up the z-order from the window; another program's shown ordinary window over it -
        made topmost again; topmost ones, hidden ones and the agent's own passed over."""
        import ctypes
        import os
        from types import SimpleNamespace

        from personalized_agent.platform_layer import app_window
        if sys.platform != "win32":
            self.skipTest("Windows only")
        # z-order top down: a topmost one, ours, a hidden one, an ordinary one of another program, then the tab (9)
        above = {9: 4, 4: 3, 3: 2, 2: 1, 1: 0}
        windows = {1: (True, 0x8, 501), 2: (True, 0, os.getpid()), 3: (False, 0, 502), 4: (True, 0, 503)}
        set_on_top = []

        def value(one):
            return int(getattr(one, "value", one) or 0)

        def pid_of(window, ref):
            ref._obj.value = windows[value(window)][2]
            return 1

        def class_of(window, buffer, size):
            buffer.value = "SomeWindowClass"
            return 1
        user32 = SimpleNamespace(
            GetWindow=lambda window, how: above.get(value(window), 0) or None,
            IsWindowVisible=lambda window: windows[value(window)][0],
            GetWindowLongPtrW=lambda window, index: windows[value(window)][1],
            GetWindowThreadProcessId=pid_of, GetClassNameW=class_of, GetForegroundWindow=lambda: 4,
            SetWindowPos=lambda handle, after, *rest: set_on_top.append((value(handle), value(after))))
        with mock.patch.dict(os.environ, {"PA_NO_DIALOGS": ""}), \
                mock.patch.object(ctypes, "windll", SimpleNamespace(user32=user32)), \
                mock.patch("psutil.Process", return_value=SimpleNamespace(name=lambda: "other.exe")), \
                mock.patch.object(dk, "full_screen_now", return_value=False):
            found = app_window.kept_on_top(9)
            self.assertEqual(found, {"over": 1, "front": "other.exe", "front_class": "SomeWindowClass", "full_screen": False})
            self.assertEqual(set_on_top, [(9, ctypes.c_void_p(-1).value)], "made topmost again (HWND_TOPMOST)")
            windows[4] = (True, 0x8, 503)                # that one topmost too: nothing over it
            self.assertIsNone(app_window.kept_on_top(9))
            self.assertEqual(len(set_on_top), 1, "where it belongs: left alone")
        with mock.patch.dict(os.environ, {"PA_NO_DIALOGS": "1"}):
            self.assertIsNone(app_window.kept_on_top(9), "under the tests nothing touched")

    def test_untouched_it_is_put_away_again_pinned_too(self) -> None:
        from types import SimpleNamespace

        from personalized_agent.ui.desktop import DesktopAgent
        hidden = []
        desk = SimpleNamespace(_quiet_opened_at=100.0, app=SimpleNamespace(side_touched_at=0.0),
                               config=SimpleNamespace(get=lambda key, default=None: True if key == "side_panel_pinned" else default),
                               hide_notes_panel=lambda: hidden.append(1))
        DesktopAgent._put_away_untouched(desk, 100.0)
        self.assertEqual(hidden, [1], "pinned or not - nothing took its strip for it")
        desk._quiet_opened_at, desk.app.side_touched_at = 200.0, 250.0
        DesktopAgent._put_away_untouched(desk, 200.0)
        self.assertEqual(hidden, [1], "pressed on: the user's, left")

    def test_shown_already_when_brought_in_quietly_it_is_the_users_and_never_put_away(self) -> None:
        """The user, 2026-12-09: "刚刚又多次自己collapose了" - the agent took the screen with the panel open, gave it back
        within 45 s, and the panel was put away: the quiet bringing-in had marked the user's own panel as its."""
        from types import SimpleNamespace

        from personalized_agent.ui.desktop import DesktopAgent
        later = []
        desk = SimpleNamespace(_quiet_opened_at=None, UNTOUCHED_MS=DesktopAgent.UNTOUCHED_MS,
                               root=SimpleNamespace(after=lambda ms, call: later.append((ms, call))))
        DesktopAgent._quiet_mark(desk, True)
        self.assertIsNone(desk._quiet_opened_at)
        self.assertEqual(later, [], "shown already: nothing to put it away later")
        DesktopAgent._quiet_mark(desk, False)                 # not shown: brought in, put away untouched as before
        first = desk._quiet_opened_at
        self.assertIsNotNone(first)
        self.assertEqual([ms for ms, _call in later], [DesktopAgent.UNTOUCHED_MS])
        DesktopAgent._quiet_mark(desk, True)                  # brought in again while shown: its first time kept
        self.assertEqual(desk._quiet_opened_at, first)
        self.assertEqual(len(later), 1)
        # Taking the screen opens nothing that would mark it: the hold's own bringing-in is not put away (it clears
        # the mark), and the opener after it finds the panel shown.
        import inspect
        source = inspect.getsource(DesktopAgent.open_notifications)
        self.assertIn("DesktopAgent._quiet_mark(self, DesktopAgent._notes_open_now(self))", source)
        self.assertNotIn("self._quiet_opened_at = time.monotonic()", source)

    def test_its_tab_as_large_as_the_panels_own(self) -> None:
        """2026-11-17: "collapse和expand还是不一样大小" - WebView2 drawn by Windows' text size too."""
        import winreg
        from types import SimpleNamespace

        from personalized_agent.ui.desktop import DesktopAgent

        class Key:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False
        for said, scale in ((179, 1.79), (100, 1.0), (500, 2.25)):
            with mock.patch.object(winreg, "OpenKey", lambda *a: Key()), \
                    mock.patch.object(winreg, "QueryValueEx", lambda key, name: (said, 4)):
                self.assertAlmostEqual(DesktopAgent._text_scale(), scale)
        with mock.patch.object(winreg, "OpenKey", side_effect=OSError):
            self.assertEqual(DesktopAgent._text_scale(), 1.0, "not set")
        desk = SimpleNamespace()
        with mock.patch.object(DesktopAgent, "_screen_scale", lambda self: 1.5), \
                mock.patch.object(DesktopAgent, "_text_scale", staticmethod(lambda: 1.2)):
            self.assertAlmostEqual(DesktopAgent._side_tab_scale(desk), 1.8)

    def test_pinned_its_keys_go_to_its_chat(self) -> None:
        """2026-11-17: "当我sidebar pin的时候，打开sidebar的快捷键的功能变成焦点切换到sidebar的chat上" - "包括chat的快捷键也是"."""
        from types import SimpleNamespace

        from personalized_agent.ui.desktop import DesktopAgent
        did, told = [], []
        config = {"side_panel_pinned": True}
        shown = [True]
        desk = SimpleNamespace(config=SimpleNamespace(get=lambda key, default=None: config.get(key, default)),
                               _notes_open_now=lambda: shown[0], hide_notes_panel=lambda: did.append("hidden"),
                               open_notifications=lambda: did.append("opened"),
                               _off_this_thread=lambda what, name="": what(), KEYS_AFTER_OPEN_MS=0,
                               root=SimpleNamespace(after=lambda ms, what: what()))
        with mock.patch.object(DesktopAgent, "_keys_to_the_side_chat", lambda self: did.append("keys")), \
                mock.patch.object(DesktopAgent, "_tell_the_panel",
                                  lambda self, peeking, by_user=False, focus=False: told.append(focus)):
            DesktopAgent._side_panel_in_or_out(desk)
            self.assertEqual(did, ["keys"], "pinned and shown: the keys to its chat, not put away")
            shown[0] = False
            DesktopAgent._side_panel_in_or_out(desk)
            self.assertEqual(did[-2:], ["opened", "keys"], "put away: back, the keys in its box")
            config["side_panel_pinned"], shown[0] = False, True
            DesktopAgent._side_panel_in_or_out(desk)
            self.assertEqual(did[-1], "hidden", "not pinned: put away, as before")

    def test_no_line_beside_the_avatar_where_the_panel_is(self) -> None:
        """2026-11-17: "logo旁边的1 recommendation这种提示直接取消"."""
        from types import SimpleNamespace

        from personalized_agent.ui.desktop import DesktopAgent
        hidden = []
        desk = SimpleNamespace(
            _answering={}, _blocked=lambda: False, _bubble_queue=[], _quick_panels={}, _waiting_line=None,
            app=SimpleNamespace(notifications=SimpleNamespace(waiting_by_category=lambda: {"Recommended content": 1})),
            _hide_waiting=lambda: hidden.append(True))
        with mock.patch.object(DesktopAgent, "_side_panel_here", lambda self: True):
            DesktopAgent._show_waiting(desk)
        self.assertEqual(hidden, [True])
        self.assertIsNone(desk._waiting_line, "nothing drawn")

    def test_its_tab_is_there_from_the_start(self) -> None:
        """2026-11-17: "agent启动之后就要有凸起的按钮让我可以expand, 而不是我第一次展开之后才有"."""
        import inspect
        import os
        from types import SimpleNamespace

        from personalized_agent.ui.desktop import DesktopAgent
        self.assertIn("_side_tab_at_start", inspect.getsource(DesktopAgent.run))
        shown = []
        desk = SimpleNamespace(_notes_open_now=lambda: False, _notes_on_a_mac=lambda: True)   # (a Mac's panel too)
        with mock.patch.dict(os.environ, {"PA_NO_DIALOGS": ""}), \
                mock.patch.object(DesktopAgent, "_show_side_tab", lambda self: shown.append(self._side_tab_on)):
            DesktopAgent._side_tab_at_start(desk)
            self.assertEqual(shown, [True])
            desk._notes_open_now = lambda: True
            DesktopAgent._side_tab_at_start(desk)
            self.assertEqual(shown, [True], "the panel open already: no tab")

    def test_no_tab_while_the_panel_is_on_its_way_in_at_the_start(self) -> None:
        """2026-12-11: "现在屏幕右边这个蓝色的按钮" - the panel brought in at the start shows once its host is up; the tab
        put out meanwhile stayed beside it."""
        import os
        import time
        from types import SimpleNamespace

        from personalized_agent.ui.desktop import DesktopAgent
        shown, later = [], []
        desk = SimpleNamespace(_notes_open_now=lambda: False, _notes_on_a_mac=lambda: True,
                               _side_coming_at=time.monotonic(), NOTES_COMING_SECONDS=15.0, SIDE_TAB_AGAIN_MS=1000,
                               root=SimpleNamespace(after=lambda ms, then: later.append(then)))
        with mock.patch.dict(os.environ, {"PA_NO_DIALOGS": ""}), \
                mock.patch.object(DesktopAgent, "_show_side_tab", lambda self: shown.append(self._side_tab_on)):
            DesktopAgent._side_tab_at_start(desk)
            self.assertEqual((shown, len(later)), ([], 1), "on its way in: looked at again")
            desk._notes_open_now = lambda: True
            later.pop()()
            self.assertEqual((shown, later), ([], []), "in: no tab")
            desk._notes_open_now, desk._side_coming_at = (lambda: False), time.monotonic() - 20
            DesktopAgent._side_tab_at_start(desk)
            self.assertEqual(shown, [True], "never came in: its tab after all")

    def test_the_panel_shown_its_tab_beside_it_is_put_away(self) -> None:
        import inspect
        from types import SimpleNamespace

        from personalized_agent.ui.desktop import DesktopAgent
        self.assertIn("DesktopAgent._no_tab_beside_it(self)", inspect.getsource(DesktopAgent._watch_notes))
        hidden = []
        with mock.patch.object(DesktopAgent, "_hide_side_tab", lambda self: hidden.append(1)):
            out = SimpleNamespace(_side_tab_on=True, _tab_for_cover=False)
            DesktopAgent._no_tab_beside_it(out)
            self.assertEqual((out._side_tab_on, hidden), (False, [1]))
            covered = SimpleNamespace(_side_tab_on=True, _tab_for_cover=True)
            DesktopAgent._no_tab_beside_it(covered)
            self.assertEqual((covered._side_tab_on, hidden), (True, [1]), "covered by another window: kept")

    def test_it_comes_in_by_itself_once_the_application_is_up(self) -> None:
        """2026-12-10: "下次打开的时候的sidebar默认是打开的(expanded)"."""
        import inspect
        from types import SimpleNamespace

        from personalized_agent.ui.desktop import DesktopAgent
        self.assertIn("DesktopAgent._side_panel_at_start(self)", inspect.getsource(DesktopAgent.say_hello))
        for here, open_already, film, comes in ((True, False, False, True), (True, True, False, False),
                                                (True, False, True, False), (False, False, False, False)):
            opened = []
            desk = SimpleNamespace(_notes_open_now=lambda: open_already,
                                   open_notifications=lambda **how: opened.append(how))
            with self.subTest(here=here, open_already=open_already, film=film), \
                    mock.patch.object(DesktopAgent, "_side_panel_here", lambda self: here), \
                    mock.patch.object(DesktopAgent, "_film_in_front", lambda self: film):
                DesktopAgent._side_panel_at_start(desk)
                self.assertEqual(opened, [{"at_start": True}] if comes else [])

    def test_at_the_start_its_strip_is_taken_and_the_keys_are_left_where_the_user_types(self) -> None:
        import os
        import sys
        from types import SimpleNamespace

        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        told, dock = [], SimpleNamespace(docked=False)
        desk = SimpleNamespace(_notes_titles=lambda: {"T"}, _notes_on_a_mac=lambda: False, queue=None,
                               _off_this_thread=lambda work, name="": work())
        with mock.patch.dict(os.environ, {"PA_NO_DIALOGS": "1"}), mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(DesktopAgent, "_film_in_front", lambda self: False), \
                mock.patch.object(DesktopAgent, "_side_dock", lambda self: dock), \
                mock.patch.object(DesktopAgent, "_notes_width", lambda self: 460), \
                mock.patch.object(DesktopAgent, "_tell_the_panel", lambda self, **how: told.append(how)), \
                mock.patch.object(app_window, "slide_in_titled", return_value=True) as slid:
            DesktopAgent.open_notifications(desk, at_start=True)
        self.assertEqual(slid.call_args[1], {"width": 460, "dock": dock, "activate": False})
        self.assertEqual(told, [{"peeking": False, "by_user": False, "focus": False}])
        self.assertIsNone(desk._quiet_opened_at, "not one put away again untouched")

    def test_on_a_mac_too_its_tab_at_the_edge_and_back_when_put_away(self) -> None:
        """2026-11-21: "为什么还是跳出来一个西瓜，而不是侧边框" - "肯定要做啊"."""
        import inspect

        from personalized_agent.ui.desktop import DesktopAgent
        run = inspect.getsource(DesktopAgent.run)
        self.assertIn('elif sys.platform == "darwin":', run)
        self.assertGreater(run.count("DesktopAgent._side_tab_at_start(self)"), 1, "scheduled on a Mac as on Windows")
        shown = inspect.getsource(DesktopAgent._show_side_tab)
        self.assertIn('clear = "systemTransparent"', shown)
        self.assertIn("return DesktopAgent._side_tab_edge_on_a_mac(self)", inspect.getsource(DesktopAgent._side_tab_edge))
        opened = inspect.getsource(DesktopAgent._open_notes_on_a_mac)
        self.assertIn("DesktopAgent._hide_side_tab(self)", opened)
        put_away = inspect.getsource(DesktopAgent.hide_notes_panel)
        self.assertIn("self.queue.put((\"call\", lambda: DesktopAgent._show_side_tab(self)))", put_away)

    def test_on_a_mac_the_panel_fills_the_screen_and_comes_back(self) -> None:
        """2026-11-21: "你mac side panel怎么没有全屏这个"."""
        import inspect
        import queue
        from types import SimpleNamespace

        from personalized_agent.ui import mac_panel
        from personalized_agent.ui.desktop import DesktopAgent
        undocked, calls = [], queue.Queue()
        desk = SimpleNamespace(NOTES_TITLE="t", queue=calls, _mac_dock=SimpleNamespace(undock=lambda: undocked.append(1)),
                               _notes_on_a_mac=lambda: True, config={})
        frame = ((0.0, 0.0), (420.0, 900.0))
        with mock.patch.object(mac_panel, "fill_side_panel", return_value=frame) as filled, \
                mock.patch.object(mac_panel, "put_side_panel", return_value=True) as put:
            self.assertTrue(DesktopAgent.full_notes_panel(desk, True))
            self.assertEqual(undocked, [1], "the windows moved for it given back first")
            calls.get_nowait()[1]()
            filled.assert_called_once_with("t")
            self.assertEqual(desk._notes_full, frame)
            self.assertTrue(DesktopAgent.full_notes_panel(desk, None))
            self.assertFalse(DesktopAgent.full_notes_panel(desk, False))
            calls.get_nowait()[1]()
            put.assert_called_once_with("t", frame)
        routes = (Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('"can": sys.platform in ("win32", "darwin")', routes)
        self.assertIn("def fill_side_panel(title: str)", inspect.getsource(mac_panel))

    def test_pinned_on_a_mac_above_the_others_and_watched(self) -> None:
        """2026-11-21: "mac上的pin好像没用，其它页面还是会放到pin的上面（比如最大化之后）"."""
        import inspect
        import queue
        from types import SimpleNamespace

        from personalized_agent.ui import mac_panel
        from personalized_agent.ui.desktop import DesktopAgent
        self.assertIn("AppKit.NSFloatingWindowLevel if above else AppKit.NSNormalWindowLevel",
                      inspect.getsource(mac_panel.keep_side_panel_above))
        calls, later = queue.Queue(), []
        config = {"side_panel_pinned": True}
        desk = SimpleNamespace(NOTES_TITLE="t", queue=calls, config=SimpleNamespace(get=lambda k, d=None: config.get(k, d)),
                               _notes_on_a_mac=lambda: True, _mac_pin_watching=False,
                               root=SimpleNamespace(after=lambda ms, fn: later.append((ms, fn))))
        made_room, kept = [], []
        with mock.patch.object(mac_panel, "side_panel_shown", return_value=True), \
                mock.patch.object(mac_panel, "keep_side_panel_above", side_effect=lambda t, a: kept.append(a)), \
                mock.patch.object(DesktopAgent, "_make_room_on_a_mac", lambda self: made_room.append(1)):
            DesktopAgent._watch_mac_pin(desk)
            DesktopAgent._watch_mac_pin(desk)
            self.assertEqual(len(later), 1, "one watch")
            later.pop()[1]()
            self.assertEqual((made_room, kept), ([1], [True]), "a window come over its strip moved, the panel above")
            self.assertEqual(later[-1][0], DesktopAgent.MAC_PIN_EVERY_MS)
            config["side_panel_pinned"] = False
            later.pop()[1]()
            self.assertFalse(desk._mac_pin_watching, "unpinned: it stops")
            self.assertEqual(later, [])

    def test_on_a_mac_a_window_over_the_pinned_strip_is_fitted_at_once(self) -> None:
        """2026-11-21: "为什么mac不能像windows一样，想想办法？" - watched, fitted the moment it comes over."""
        from personalized_agent.platform_layer import dock_mac
        screen, strip = (0, 30, 1500, 995), (1500, 30, 1920, 995)
        self.assertEqual(dock_mac.fit_at_once((0, 30, 1920, 995), strip, screen), (0, 30, 1500, 995), "filled: beside it")
        self.assertIsNone(dock_mac.fit_at_once((100, 100, 900, 700), strip, screen), "not over it: left alone")
        self.assertIsNone(dock_mac.fit_at_once((-10, 0, 1930, 1090), strip, screen), "a film: covers it till it ends")
        self.assertIn("AXResized", dock_mac.MacDock.NOTICES)
        self.assertIn("AXWindowCreated", dock_mac.MacDock.NOTICES)

    def test_on_a_mac_the_screens_picture_leaves_the_pinned_strip_off(self) -> None:
        """2026-11-21: "你mac侧边screenshot of the whole screen 只是把sidebar抹去，那个空位还是在的"."""
        from personalized_agent.platform_layer import screen_picture as sp
        screen = (0, 0, 1920, 1080)
        self.assertEqual(sp.strip_left_off(screen, (1500, 30, 1920, 995)), (0, 0, 1500, 1080))
        self.assertEqual(sp.strip_left_off(screen, None), screen, "not pinned: the whole screen")
        self.assertEqual(sp.strip_left_off(screen, (2000, 0, 2400, 1080)), screen, "another screen's strip")
        saved = list(sp.MAC_SIDE_STRIP)
        try:
            sp.MAC_SIDE_STRIP[:] = [lambda: (1500, 30, 1920, 995)]
            self.assertEqual(sp.mac_strip_left_off(screen), (0, 0, 1500, 1080))
        finally:
            sp.MAC_SIDE_STRIP[:] = saved
        macos = (Path(__file__).resolve().parents[1] / "personalized_agent" / "platform_layer" / "macos.py").read_text(encoding="utf-8")
        self.assertIn("screen = mac_strip_left_off(tuple(screen))", macos)

    def test_the_panel_says_a_macs_missing_permission(self) -> None:
        """2026-11-21: "你现在mac setting没有让我打开权限的地方呀"."""
        web = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
        self.assertIn('<div id="side-macperm" class="side-macperm" hidden></div>', (web / "notes.html").read_text(encoding="utf-8"))
        notes = (web / "notes.js").read_text(encoding="utf-8")
        self.assertIn('said = await api.get("/api/permissions/macos")', notes)
        self.assertIn('await api.post("/api/permissions/macos/open", { key: button.dataset.macperm })', notes)
        self.assertIn('const key = missing.includes("accessibility") ? "accessibility" : missing[0];', notes)

    def test_on_a_mac_the_systems_own_pointers(self) -> None:
        """2026-11-21: "你在mac上，那个手型鼠标为什么这么奇怪"."""
        from personalized_agent.ui import mac_cursors
        self.assertEqual(mac_cursors.mac_pointer("hand2"), "pointinghand")
        self.assertEqual(mac_cursors.mac_pointer("fleur"), "openhand")
        self.assertEqual(mac_cursors.mac_pointer("xterm"), "xterm")
        self.assertFalse(mac_cursors.use_the_macs_pointers("win32"), "nothing changed elsewhere")
        import tkinter as tk
        original = tk.Misc._options
        try:
            self.assertTrue(mac_cursors.use_the_macs_pointers("darwin"))
            said = tk.Misc._options(object(), {"cursor": "hand2", "bg": "red"})
            self.assertIn("pointinghand", said)
            self.assertNotIn("hand2", said)
        finally:
            tk.Misc._options = original
            if hasattr(tk.Misc, "_mac_pointers"):
                del tk.Misc._mac_pointers

    def test_it_takes_room_only_when_the_user_pinned_it(self) -> None:
        """2026-11-16: "所有notification弹出现在都是不缩放，只有user主动选择固定在右边，才是缩放的view"."""
        from types import SimpleNamespace

        from personalized_agent.ui.desktop import DesktopAgent
        self.assertIsNone(DesktopAgent._side_dock(SimpleNamespace(config={})), "by default over the others")
        self.assertIsNone(DesktopAgent._side_dock(SimpleNamespace(config={"side_panel_pinned": False})))
        pinned = SimpleNamespace(config={"side_panel_pinned": True},
                                 app=SimpleNamespace(paths=SimpleNamespace(data_dir=Path("."))))
        self.assertIsNotNone(DesktopAgent._side_dock(pinned))


class AboveTheOthersWhilePinnedTests(unittest.TestCase):
    """The user, 2026-11-16: "windows上显示桌面，即使右边pin了也会被最小化，不应该这样" - above the others, as the
    taskbar is; and (2026-11-17: "pin的时候如果点了全屏，没有浏览器extension加持下，就自动覆盖Pin的内容，这样取消全屏后又能看到
    pin") covered by a window filling the screen till it is over."""

    def _watched(self, fronts, kept_over=0):
        import threading
        import time
        fronts = iter(list(fronts) + [0] * 400)
        said, done = [], threading.Event()

        def on_top(handle, on):
            said.append(("top", handle, on))
            if on:
                done.set()

        def behind(handle, front):
            said.append(("behind", handle, front))
        place = dk.Dock()
        place.kept_over = kept_over
        with mock.patch.object(dk, "FULL_SCREEN_LOOK", 0.01),                 mock.patch.object(dk, "_film_front", side_effect=lambda *_a, **_k: next(fronts)),                 mock.patch.object(dk, "_on_top", side_effect=on_top), mock.patch.object(dk, "_behind", side_effect=behind):
            place._watch(7, (0, 0, 1920, 1080))
            done.wait(1)
            time.sleep(0.1)
            place._watch_stop.set()
            time.sleep(0.05)
        return said, place

    def test_a_full_screen_covers_it_and_it_is_above_again_after(self) -> None:
        said, place = self._watched([0, 99, 99, 99, 0])
        self.assertEqual(said, [("top", 7, False), ("behind", 7, 99), ("top", 7, True)],
                         "behind the film once, nothing moved; above again when it is over")
        self.assertFalse(place.stepped_aside)

    def test_the_film_it_was_opened_over_by_the_user_has_it_stay_above(self) -> None:
        said, place = self._watched([99, 99, 0, 99, 0], kept_over=99)
        self.assertEqual(said[:2], [("top", 7, False), ("behind", 7, 99)],
                         "above that one till it is over - the next full screen covers it again")
        self.assertEqual(place.kept_over, 0)

    def test_nothing_is_pushed_to_make_room_any_more(self) -> None:
        self.assertFalse(hasattr(dk.Dock, "_squeeze"))


@unittest.skipUnless(sys.platform == "win32", "Windows' own")
class ItsStripKeptTests(unittest.TestCase):
    """The user, 2026-11-16: "sidebar没有出现在最右边，而是在偏左的位置" - a window taken for full screen kept it out of
    the strip it held, and it was placed by the work area the strip had narrowed."""

    def _docked(self, holds: bool):
        from personalized_agent.platform_layer import app_window
        place = dk.Dock()
        if holds:
            place.handle, place.strip = 7, (1600, 0, 1920, 1032)
        with mock.patch.object(app_window, "_per_monitor"),                 mock.patch.object(dk, "_pointer_screen", return_value=((0, 0, 1920, 1080), (0, 0, 1600, 1032))),                 mock.patch.object(dk, "_something_full_screen", return_value=True):
            return place._dock(7, 320)

    def test_held_it_goes_back_into_its_strip(self) -> None:
        self.assertEqual(self._docked(True), (1600, 0, 1920, 1032))

    def test_not_held_none_is_taken_while_a_film_plays(self) -> None:
        self.assertIsNone(self._docked(False))


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(sys.platform == "win32", "the strip is Windows'")
class AnotherScreenTests(unittest.TestCase):
    """2026-11-19: "如果换显示屏之后，他的sidebar的位置会变" - a small screen, then the large one again: the strip kept the
    small one's width and place."""

    def test_its_strip_is_taken_again_at_the_right_of_the_screen_it_is_on_now(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            dock = dk.Dock(Path(folder) / "dock.json")
            dock.handle, dock.width = 777, 600
            dock.strip, dock.monitor = (766, 0, 1366, 728), (0, 0, 1366, 768)
            big = ((0, 0, 2560, 1440), (0, 0, 1960, 1400))
            moved = []
            fake = mock.MagicMock()
            fake.shell32.SHAppBarMessage.return_value = 1
            fake.user32.SetWindowPos.side_effect = lambda *args: moved.append(args) or 1
            with mock.patch.object(dk, "_window_screen", return_value=big), \
                    mock.patch.object(dock, "_make_room") as room, mock.patch("ctypes.windll", fake):
                dock._again(777)
            self.assertEqual(dock.monitor, (0, 0, 2560, 1440))
            self.assertEqual(dock.strip[2] - dock.strip[0], 600, "as wide as it was")
            self.assertEqual(moved[0][0], 777, "the panel put into it")
            room.assert_called_once()
        self.assertEqual(dock.work, (0, 0, 1960, 1400), "its work area kept: a change of it seen (_fit)")

    def test_its_screen_is_looked_at_each_second(self) -> None:
        import threading
        place = dk.Dock()
        looked = threading.Event()
        with mock.patch.object(dk, "FULL_SCREEN_LOOK", 0.01), \
                mock.patch.object(dk, "_film_front", return_value=0), \
                mock.patch.object(place, "_fit", side_effect=lambda handle: looked.set() or "") as fit:
            place._watch(7, (0, 0, 1920, 1080))
            self.assertTrue(looked.wait(1), "each look of the watch fits it to its screen")
            place._watch_stop.set()
        self.assertEqual(fit.call_args[0][0], 7)


BIG, BIG_WORK = (0, 0, 2560, 1440), (0, 0, 2560, 1392)          # the big screen, its taskbar below
SMALL_WORK_BOTTOM = 1128                                         # where the small screen's work area ended


@unittest.skipUnless(sys.platform == "win32", "the strip is Windows'")
class AsTallAsItsScreenTests(unittest.TestCase):
    """The user, 2026-11-23: "我现在从大屏幕切到小屏幕，再到大屏幕上 ... agent高度没占满" - pinned, big screen, small one, big
    one again: the panel ended where the small screen's work area had, the desktop seen below it."""

    def _pinned(self, folder: str) -> dk.Dock:
        dock = dk.Dock(Path(folder) / "dock.json")
        dock.handle, dock.width = 777, 600
        return dock

    def _fake(self, moved: list):
        fake = mock.MagicMock()
        fake.shell32.SHAppBarMessage.return_value = 1
        fake.user32.SetWindowPos.side_effect = lambda *args: moved.append(args) or 1
        return fake

    def test_the_screen_back_before_its_work_area_the_strip_is_taken_again_once_that_comes(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            dock = self._pinned(folder)
            # On the small screen.
            dock.strip, dock.monitor, dock.work = (1320, 0, 1920, 1128), (0, 0, 1920, 1200), (0, 0, 1320, 1128)
            # The big screen back - its size given at once, its work area still the small one's for a moment.
            screens = iter([(BIG, (0, 0, 2560, SMALL_WORK_BOTTOM))] * 3 + [(BIG, BIG_WORK)] * 20)   # 3: _fit, _again
            moved = []
            with mock.patch.object(dk, "_window_screen", side_effect=lambda handle: next(screens)), \
                    mock.patch.object(dk, "_rect_of", side_effect=lambda handle: dock.strip), \
                    mock.patch.object(dock, "_make_room"), mock.patch("ctypes.windll", self._fake(moved)):
                self.assertEqual(dock._fit(777), "again", "another screen: its strip taken again")
                self.assertEqual(dock.strip, (1960, 0, 2560, SMALL_WORK_BOTTOM), "short: the work area not come yet")
                self.assertEqual(dock._fit(777), "again", "its work area come: taken again")
                self.assertEqual(dock.strip, (1960, 0, 2560, 1392), "as tall as the big screen's work area")
                self.assertEqual(moved[-1][1:6], (0, 1960, 0, 600, 1392), "the panel put into it, full height")
                self.assertEqual(dock._fit(777), "", "nothing changed since: left alone")
            self.assertEqual(len(moved), 2)

    def test_sized_by_windows_after_its_strip_it_is_put_back_into_it_once(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            dock = self._pinned(folder)
            dock.strip, dock.monitor, dock.work = (1960, 0, 2560, 1392), BIG, BIG_WORK
            where = {"rect": (1960, 0, 2560, SMALL_WORK_BOTTOM)}  # the size Windows gave it on the new screen
            moved = []
            with mock.patch.object(dk, "_window_screen", return_value=(BIG, BIG_WORK)), \
                    mock.patch.object(dk, "_rect_of", side_effect=lambda handle: where["rect"]), \
                    mock.patch.object(dock, "_again") as again, mock.patch("ctypes.windll", self._fake(moved)):
                self.assertEqual(dock._fit(777), "into")
                self.assertEqual(moved, [(777, 0, 1960, 0, 600, 1392, 0x0004 | 0x0010 | 0x4000)])
                self.assertEqual(dock._fit(777), "", "it would not go: not pushed every second")
                where["rect"] = (1960, 0, 2560, 1392)
                self.assertEqual(dock._fit(777), "", "in its strip")
                where["rect"] = (1960, 0, 2560, 1000)
                self.assertEqual(dock._fit(777), "into", "moved off it again: put back again")
                where["rect"] = (1700, 0, 2560, 1392)
                self.assertEqual(dock._fit(777), "", "its left edge dragged by the user: its width, left")
                again.assert_not_called()
            self.assertEqual(len(moved), 2)

    def test_no_screen_told_of_no_strip_is_taken_on_it(self) -> None:
        """Its log, 2026-11-23: "its screen changed ((0, 0, 0, 0))" - the screens off or changing."""
        dock = dk.Dock()
        dock.handle, dock.strip, dock.monitor, dock.work = 777, (1960, 0, 2560, 1392), BIG, BIG_WORK
        nothing = ((0, 0, 0, 0), (0, 0, 0, 0))
        with mock.patch.object(dk, "_window_screen", return_value=nothing), \
                mock.patch.object(dk, "_rect_of") as rect, mock.patch("ctypes.windll") as windll:
            self.assertEqual(dock._fit(777), "", "looked at again in a second")
            dock._again(777)
        rect.assert_not_called()
        windll.shell32.SHAppBarMessage.assert_not_called()
        self.assertEqual((dock.strip, dock.monitor), ((1960, 0, 2560, 1392), BIG), "its strip as it was")

    def test_not_holding_a_strip_nothing_is_done(self) -> None:
        dock = dk.Dock()
        with mock.patch.object(dk, "_window_screen") as screen:
            self.assertEqual(dock._fit(777), "")
            dock.handle, dock.strip = 778, (1960, 0, 2560, 1392)
            self.assertEqual(dock._fit(777), "", "another window's strip")
        screen.assert_not_called()

    def test_a_taskbar_change_takes_it_again_but_its_own_strip_does_not(self) -> None:
        dock = dk.Dock()
        dock.handle, dock.strip, dock.monitor, dock.work = 777, (1960, 0, 2560, 1392), BIG, (0, 0, 2560, 1392)
        with mock.patch.object(dk, "_rect_of", return_value=(1960, 0, 2560, 1392)), \
                mock.patch.object(dock, "_again") as again:
            with mock.patch.object(dk, "_window_screen", return_value=(BIG, (0, 0, 1960, 1392))):
                self.assertEqual(dock._fit(777), "", "the work area narrowed by its own strip: nothing")
            with mock.patch.object(dk, "_window_screen", return_value=(BIG, (0, 0, 1960, 1440))):
                self.assertEqual(dock._fit(777), "again", "the taskbar hidden: as tall as the screen now")
            again.assert_called_once_with(777)


@unittest.skipUnless(sys.platform == "win32", "Windows' own")
class NotPinnedAsTallAsItsScreenTests(unittest.TestCase):
    """2026-11-23, the same - the panel not pinned: fitted to the screen it is on once that screen changed."""

    def setUp(self) -> None:
        from personalized_agent.platform_layer import app_window
        self.aw = app_window
        app_window._SEEN_ON.clear()
        self.screen = [BIG, BIG_WORK]
        self.rect = (2100, 0, 2560, 1392)
        self.moved = []

        def get_rect(handle, ref):
            r = ref._obj
            r.left, r.top, r.right, r.bottom = self.rect
            return 1
        fake = mock.MagicMock()
        fake.user32.IsWindowVisible.return_value = 1
        fake.user32.IsIconic.return_value = 0
        fake.user32.SetThreadDpiAwarenessContext.return_value = 0
        fake.user32.GetWindowRect.side_effect = get_rect
        fake.user32.SetWindowPos.side_effect = lambda *args: self.moved.append(args) or 1
        patches = [mock.patch("ctypes.windll", fake),
                   mock.patch.object(app_window, "_no_windows_here", return_value=False),
                   mock.patch.object(app_window, "_windows_page", return_value=7),
                   mock.patch.object(app_window, "_off_every_screen", return_value=False),
                   mock.patch.object(app_window, "_peeking", return_value=False),
                   mock.patch.object(app_window, "_monitor_box", side_effect=lambda handle: self.screen[0]),
                   mock.patch.object(app_window, "_work_area", side_effect=lambda handle: self.screen[1])]
        for one in patches:
            one.start()
            self.addCleanup(one.stop)

    def test_big_small_big_it_is_as_tall_as_the_big_screen_again(self) -> None:
        fit = self.aw.fit_titled
        self.assertFalse(fit({"Side"}), "first seen: its screen kept, nothing moved")
        self.assertFalse(fit({"Side"}), "the same screen: nothing")
        self.screen = [(0, 0, 1920, 1200), (0, 0, 1920, 1128)]
        self.assertTrue(fit({"Side"}), "the small screen")
        self.assertEqual(self.moved[-1][1:6], (0, 1920 - 460, 0, 460, 1128), "as wide as it was, as tall as it")
        self.rect = (1460, 0, 1920, 1128)
        self.screen = [BIG, (0, 0, 2560, SMALL_WORK_BOTTOM)]     # back - its work area not come yet
        self.assertTrue(fit({"Side"}))
        self.rect = (2100, 0, 2560, SMALL_WORK_BOTTOM)
        self.screen = [BIG, BIG_WORK]                           # its work area come
        self.assertTrue(fit({"Side"}))
        self.assertEqual(self.moved[-1][1:6], (0, 2100, 0, 460, 1392), "the whole height of the big screen's work area")
        self.rect = (2100, 0, 2560, 1392)
        self.assertFalse(fit({"Side"}), "fitted: nothing more")
        self.assertEqual(len(self.moved), 3)

    def test_its_height_left_alone_while_its_screen_stays_the_same(self) -> None:
        self.rect = (2100, 100, 2560, 900)
        self.assertFalse(self.aw.fit_titled({"Side"}))
        self.assertFalse(self.aw.fit_titled({"Side"}))
        self.assertEqual(self.moved, [])

    def test_pinned_over_the_whole_screen_or_at_its_tab_it_is_not_fitted_here(self) -> None:
        from types import SimpleNamespace
        self.aw.fit_titled({"Side"})
        self.screen = [(0, 0, 1920, 1200), (0, 0, 1920, 1128)]
        self.assertFalse(self.aw.fit_titled({"Side"}, SimpleNamespace(docked=True)), "pinned: its strip's own watch")
        with mock.patch.object(self.aw, "_peeking", return_value=True):
            self.assertFalse(self.aw.fit_titled({"Side"}), "at its tab: fitted as it is slid in")
        self.rect = (0, 0, 1920, 1200)
        self.assertFalse(self.aw.fit_titled({"Side"}), "over the whole screen: left so")
        self.rect = (2100, 0, 2560, 1392)
        self.screen = [(0, 0, 0, 0), (0, 0, 0, 0)]
        self.assertFalse(self.aw.fit_titled({"Side"}), "no screen told of: nothing")
        self.assertEqual(self.aw._SEEN_ON[7][0], (0, 0, 1920, 1200), "and not taken for its screen")
        self.assertEqual(self.moved, [])

    def test_the_side_panels_watch_fits_it(self) -> None:
        import inspect

        from personalized_agent.ui.desktop import DesktopAgent
        source = inspect.getsource(DesktopAgent._watch_notes)
        self.assertIn("app_window.fit_titled(self._notes_titles(), dock)", source)
        self.assertIn('not getattr(self, "_notes_full", None)', source, "never over the whole screen")


@unittest.skipUnless(sys.platform == "win32", "Windows' own")
class TheDrawerAtItsLeftTests(unittest.TestCase):
    """The user, 2026-11-24: "我觉得所有这些弹出来的instruction什么的，不要弹在sidebar里，弹在sidebar左边" - "空间更大": a rail's
    drawer out to the left of the side panel, outside it - one move of the panel's own window, its left edge alone; the
    strip it is pinned in and every other window as they are (the old column's wait, 2026-11-23: "每次展开都很卡")."""

    PANEL = (1460, 0, 1920, 1040)                  # pinned in STRIP, 460 wide

    def setUp(self) -> None:
        from personalized_agent.platform_layer import app_window
        self.aw = app_window
        app_window._DRAWER_FROM.clear()
        self.addCleanup(app_window._DRAWER_FROM.clear)
        self.rect, self.dpi, self.moved = self.PANEL, 96, []
        self.screen = (0, 0, 1920, 1080)

        def get_rect(handle, ref):
            r = ref._obj
            r.left, r.top, r.right, r.bottom = self.rect
            return 1

        def set_pos(handle, _after, x, y, cx, cy, flags):
            self.moved.append((handle, x, y, cx, cy, flags))
            self.rect = (x, y, x + cx, y + cy)
            return 1
        self.fake = fake = mock.MagicMock()
        fake.user32.IsWindowVisible.return_value = 1
        fake.user32.IsIconic.return_value = 0
        fake.user32.GetDpiForWindow.side_effect = lambda handle: self.dpi
        fake.user32.GetWindowRect.side_effect = get_rect
        fake.user32.SetWindowPos.side_effect = set_pos
        patches = [mock.patch("ctypes.windll", fake),
                   mock.patch.object(app_window, "_no_windows_here", return_value=False),
                   mock.patch.object(app_window, "_per_monitor"),
                   mock.patch.object(app_window, "_windows_page", return_value=7),
                   mock.patch.object(app_window, "_peeking", return_value=False),
                   mock.patch.object(app_window, "_monitor_box", side_effect=lambda handle: self.screen)]
        for one in patches:
            one.start()
            self.addCleanup(one.stop)

    def test_out_its_left_edge_alone_moved_and_back_on_closing(self) -> None:
        self.assertTrue(self.aw.drawer_out_titled({"Side"}, 600))
        self.assertEqual(len(self.moved), 1, "one move")
        handle, x, y, cx, cy, flags = self.moved[0]
        self.assertEqual((handle, x, y, x + cx, y + cy), (7, 860, 0, 1920, 1040),
                         "its left edge 600 further left; its right edge, top and bottom where they were")
        self.assertEqual(flags & 0x4000, 0x4000, "not waited for (SWP_ASYNCWINDOWPOS)")
        self.assertEqual(flags & 0x0014, 0x0014, "never brought forward nor focused anew")
        self.assertTrue(self.aw.drawer_is_out_titled({"Side"}))
        # Another drawer in its place: as wide as asked from the panel's own width, never wider each time.
        self.assertTrue(self.aw.drawer_out_titled({"Side"}, 600))
        self.assertEqual(self.rect, (860, 0, 1920, 1040))
        self.fake.shell32.SHAppBarMessage.assert_not_called()      # no strip taken again, no work area changed
        self.assertTrue(self.aw.drawer_in_titled({"Side"}))
        self.assertEqual(self.rect, self.PANEL, "as narrow as before, at once")
        self.assertEqual({one[0] for one in self.moved}, {7}, "no other window moved")
        self.assertFalse(self.aw.drawer_is_out_titled({"Side"}))
        self.assertFalse(self.aw.drawer_in_titled({"Side"}), "none out: nothing done")
        self.assertEqual(len(self.moved), 3)

    def test_by_the_screens_scaling_and_its_left_edge_at_most(self) -> None:
        self.dpi = 144
        self.assertTrue(self.aw.drawer_out_titled({"Side"}, 600))
        self.assertEqual(self.rect[0], 1460 - 900, "600 at 150%")
        self.aw.drawer_in_titled({"Side"}, wait=True)
        self.assertEqual(self.moved[-1][5] & 0x4000, 0, "waited for when asked (put away or full screen after)")
        self.rect = (700, 0, 1160, 1040)
        self.assertTrue(self.aw.drawer_out_titled({"Side"}, 600))
        self.assertEqual(self.rect, (0, 0, 1160, 1040), "no further than its screen's left edge")

    def test_no_room_put_away_or_over_the_whole_screen_none_out(self) -> None:
        self.rect = (200, 0, 660, 1040)
        self.assertFalse(self.aw.drawer_out_titled({"Side"}, 600), "less than DRAWER_LEAST left of it")
        self.rect = self.screen
        self.assertFalse(self.aw.drawer_out_titled({"Side"}, 600), "over the whole screen")
        self.rect = self.PANEL
        with mock.patch.object(self.aw, "_peeking", return_value=True):
            self.assertFalse(self.aw.drawer_out_titled({"Side"}, 600), "put away to its tab")
        self.assertEqual(self.moved, [])

    def test_pinned_the_strips_watch_leaves_it_out(self) -> None:
        """dock.py `_fit` looks at the panel's top, right and bottom against its strip: out, it is not pushed back in."""
        with tempfile.TemporaryDirectory() as folder:
            dock = dk.Dock(Path(folder) / "dock.json")
            dock.handle, dock.width, dock.strip = 7, 460, self.PANEL
            dock.monitor, dock.work = self.screen, (0, 0, 1920, 1040)
            self.assertTrue(self.aw.drawer_out_titled({"Side"}, 600))
            with mock.patch.object(dk, "_window_screen", return_value=(self.screen, (0, 0, 1920, 1040))), \
                    mock.patch.object(dk, "_rect_of", side_effect=lambda handle: self.rect):
                self.assertEqual(dock._fit(7), "", "left out at its left")
            self.assertEqual(dock.strip, self.PANEL, "its strip as it was")
        self.assertEqual(len(self.moved), 1)


class TheDrawerOnTheDesktopTests(unittest.TestCase):
    """The desktop's side of it (ui/desktop.py drawer_notes_panel) - and elsewhere than Windows, the small panel over the
    chat as before."""

    def _desk(self, **more):
        from types import SimpleNamespace
        return SimpleNamespace(**{"_notes_titles": lambda: {"Side"}, "_notes_on_a_mac": lambda: False,
                                  "_notes_full": None, **more})

    def test_out_and_shut_by_the_panels_window_alone(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        desk = self._desk()
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(app_window, "drawer_out_titled", return_value=True) as out, \
                mock.patch.object(app_window, "drawer_in_titled", return_value=True) as shut, \
                mock.patch.object(app_window, "resize_titled") as widened, \
                mock.patch.object(app_window, "dock_titled") as docked:
            self.assertTrue(DesktopAgent.drawer_notes_panel(desk, 600))
            out.assert_called_once_with({"Side"}, 600)
            self.assertTrue(desk._notes_drawer, "its edge's strip outside hidden meanwhile")
            self.assertTrue(DesktopAgent.drawer_notes_panel(desk, None))
            shut.assert_called_once_with({"Side"}, wait=False)
            self.assertFalse(desk._notes_drawer)
            widened.assert_not_called()
            docked.assert_not_called()
            desk._notes_full = (0, 0, 460, 1040)
            self.assertFalse(DesktopAgent.drawer_notes_panel(desk, 600), "over the whole screen: over the chat")
        import inspect
        hidden = inspect.getsource(DesktopAgent.hide_notes_panel)
        self.assertLess(hidden.index("DesktopAgent.drawer_notes_panel(self, None, wait=True)"),
                        hidden.index("slide_out_titled("), "shut before it is put away")
        self.assertIn("DesktopAgent.drawer_notes_panel(self, None, wait=True)",
                      inspect.getsource(DesktopAgent.full_notes_panel))
        self.assertIn('not getattr(self, "_notes_drawer", False)', inspect.getsource(DesktopAgent._side_edge_follow))

    def test_elsewhere_none_out_the_page_opens_it_over_the_chat(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        for where in ("darwin", "linux"):
            with mock.patch.object(sys, "platform", where):
                self.assertFalse(app_window.drawer_out_titled({"Side"}, 600))
                self.assertFalse(app_window.drawer_in_titled({"Side"}))
                self.assertFalse(DesktopAgent.drawer_notes_panel(self._desk(), 600))
        with mock.patch.object(sys, "platform", "win32"):
            self.assertFalse(DesktopAgent.drawer_notes_panel(self._desk(_notes_on_a_mac=lambda: True), 600))

    def test_the_route_and_the_page(self) -> None:
        from types import SimpleNamespace

        from personalized_agent.api.routes import build_routes
        from support import TemporaryAgent
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        asked = []
        agent.app.drawer_notes_panel = lambda width, wait=False: asked.append(width) or width is not None
        route = build_routes(agent.app)[("POST", "/api/notifications/panel_drawer")]
        ask = lambda body: SimpleNamespace(get=lambda key, default=None: body.get(key, default))   # noqa: E731
        self.assertEqual(route(ask({"width": 600})), {"out": True})
        self.assertEqual(route(ask({"out": False})), {"in": False})
        self.assertEqual(asked, [600, None])
        del agent.app.drawer_notes_panel
        self.assertEqual(route(ask({"width": 600})), {"out": False}, "no desktop: over the chat")
        web = ROOT / "personalized_agent" / "api" / "web"
        notes = (web / "notes.js").read_text(encoding="utf-8")
        self.assertIn('api.post("/api/notifications/panel_drawer", { width })', notes)
        self.assertIn('api.post("/api/notifications/panel_drawer", { out: false })', notes)
        self.assertIn("if (sideDrawerNow) sideOpenPop(); else column.hidden = true;", notes, "cannot: over the chat")
        self.assertIn("if (left) await sideLeftShut();", notes, "closed: the window narrow again")
        css = (web / "styles.css").read_text(encoding="utf-8")
        self.assertIn("body.notes-solo.side-left { margin-left: auto; width: var(--side-chat-w, 100%); }", css)
        self.assertIn("body.side-left #side-visual { position: fixed; top: 0; bottom: 0; left: 0; "
                      "right: var(--side-chat-w, 100%);", css, "the drawer as tall as the panel, left of the chat")


@unittest.skipUnless(sys.platform == "win32", "Windows' own")
class TheDrawersOwnWindowTests(unittest.TestCase):
    """The user, 2026-11-24: "你这些按钮弹出左边的sidebar, 还是要先闪一下，似乎是把chat先放在左边再放在右边，能不能有不闪的方
    法" - the panel's window widened from its left showed its old picture at its new left edge a frame or two. The
    drawer is a window of its own now, shown against the panel's left edge: the panel's window is never moved."""

    PANEL = (1460, 0, 1920, 1040)
    PANEL_H, DRAWER_H = 7, 9

    def setUp(self) -> None:
        from personalized_agent.platform_layer import app_window
        self.aw = app_window
        app_window._DRAWER_APART.clear()
        self.addCleanup(app_window._DRAWER_APART.clear)
        sizes = dict(app_window._DRAWER_SIZE)
        self.addCleanup(lambda: app_window._DRAWER_SIZE.update(sizes))
        app_window._DRAWER_SIZE.update(mode="full", box=None, dragging=False)
        self.rects = {self.PANEL_H: self.PANEL, self.DRAWER_H: (-32000, 0, -31360, 900)}
        self.shown = {self.PANEL_H: True, self.DRAWER_H: False}
        self.moved, self.owner, self.topmost = [], {}, False

        def get_rect(handle, ref):
            r = ref._obj
            r.left, r.top, r.right, r.bottom = self.rects[int(getattr(handle, "value", handle))]
            return 1

        def set_pos(handle, after, x, y, cx, cy, flags):
            handle = int(getattr(handle, "value", handle))
            self.moved.append((handle, getattr(after, "value", after), x, y, cx, cy, flags))
            if not flags & 0x0002:
                self.rects[handle] = (x, y, x + cx, y + cy)
            if flags & 0x0040:
                self.shown[handle] = True
            return 1

        def show(handle, how):
            self.shown[int(handle)] = how != 0
            return 1
        fake = self.fake = mock.MagicMock()
        fake.user32.IsWindowVisible.side_effect = lambda handle: self.shown.get(int(handle), False)
        fake.user32.IsIconic.return_value = 0
        fake.user32.GetDpiForWindow.return_value = 96
        fake.user32.GetWindowRect.side_effect = get_rect
        fake.user32.SetWindowPos.side_effect = set_pos
        fake.user32.ShowWindow.side_effect = show
        fake.user32.GetWindowLongW.side_effect = lambda handle, which: 0x8 if self.topmost else 0
        fake.user32.SetWindowLongPtrW.side_effect = lambda handle, which, owner: self.owner.update(
            {int(handle.value): (which, int(owner.value or 0))}) or 1

        def page(titles, hidden=False):
            return self.DRAWER_H if "Drawer" in titles else self.PANEL_H
        patches = [mock.patch("ctypes.windll", fake),
                   mock.patch.object(app_window, "_no_windows_here", return_value=False),
                   mock.patch.object(app_window, "_per_monitor"),
                   mock.patch.object(app_window, "_windows_page", side_effect=page),
                   mock.patch.object(app_window, "_peeking", return_value=False),
                   mock.patch.object(app_window, "_monitor_box", return_value=(0, 0, 1920, 1080))]
        for one in patches:
            one.start()
            self.addCleanup(one.stop)

    def test_shown_at_the_panels_left_the_panel_never_moved(self) -> None:
        self.assertTrue(self.aw.drawer_apart_titled({"Side"}, {"Drawer"}, 600))
        self.assertEqual(self.rects[self.PANEL_H], self.PANEL, "the panel's window as it was: its chat cannot move")
        self.assertNotIn(self.PANEL_H, [one[0] for one in self.moved], "the panel's window never moved nor sized")
        self.assertEqual(self.rects[self.DRAWER_H], (860, 0, 1460, 1040),
                         "against its left edge, 600 wide, from its top to its bottom")
        self.assertTrue(self.shown[self.DRAWER_H])
        flags = self.moved[-1][6]
        self.assertEqual(flags & 0x0010, 0x0010, "never taking the keys")
        # Shown by ShowWindow, never SetWindowPos's SHOWWINDOW alone (2026-11-24: "白色空的" - no WM_SHOWWINDOW, its
        # WebView2 never drew).
        self.assertEqual(flags & 0x0040, 0, "not shown by SetWindowPos")
        self.fake.user32.ShowWindow.assert_called_with(self.DRAWER_H, 4)
        # FLOATING (the user, 2026-12-09: "sidebar是一直置顶的，但是sidebar弹出的东西不是" - "你可以把那些弹出框都变成浮动的，
        # 不一定和侧边栏在一起"): owned by none - an owned window stands over its owner, the pinned panel over them all.
        self.assertEqual(self.owner[self.DRAWER_H], (-8, 0), "owned by none")
        self.assertIsNone(self.moved[-1][1], "HWND_TOP: in front of the other windows, not above them all")
        self.fake.shell32.SHAppBarMessage.assert_not_called()
        # The panel's width dragged meanwhile: the drawer left where it stands.
        self.rects[self.PANEL_H] = (1400, 0, 1920, 1040)
        self.assertTrue(self.aw.drawer_apart_follow_titled({"Side"}, {"Drawer"}))
        self.assertEqual(self.rects[self.DRAWER_H], (860, 0, 1460, 1040))
        self.assertTrue(self.aw.drawer_apart_hide_titled({"Drawer"}))
        self.assertFalse(self.shown[self.DRAWER_H])
        self.assertEqual(self.rects[self.PANEL_H], (1400, 0, 1920, 1040), "the panel left alone throughout")
        self.assertFalse(self.aw.drawer_apart_hide_titled({"Drawer"}), "hidden already")

    def test_pinned_never_topmost_with_it_but_hidden_when_the_panel_is(self) -> None:
        self.topmost = True                                # the panel pinned - and the drawer marked so from before
        self.assertTrue(self.aw.drawer_apart_titled({"Side"}, {"Drawer"}, 600))
        import ctypes
        self.assertEqual([one[1] for one in self.moved], [ctypes.c_void_p(-2).value, ctypes.c_void_p(0).value],
                         "its topmost mark taken off, then in front of the others: any window brought up covers it")
        self.shown[self.PANEL_H] = False
        self.assertFalse(self.aw.drawer_apart_follow_titled({"Side"}, {"Drawer"}))
        self.assertFalse(self.shown[self.DRAWER_H], "the panel gone: the drawer with it")

    def test_none_where_it_cannot_be(self) -> None:
        self.rects[self.PANEL_H] = (200, 0, 660, 1040)
        self.assertFalse(self.aw.drawer_apart_titled({"Side"}, {"Drawer"}, 600), "no room left of it")
        self.rects[self.PANEL_H] = (0, 0, 1920, 1080)
        self.assertFalse(self.aw.drawer_apart_titled({"Side"}, {"Drawer"}, 600), "over the whole screen")
        self.rects[self.PANEL_H] = self.PANEL
        with mock.patch.object(self.aw, "_windows_page", side_effect=lambda titles, hidden=False:
                               None if "Drawer" in titles else self.PANEL_H):
            self.assertFalse(self.aw.drawer_apart_titled({"Side"}, {"Drawer"}, 600), "no drawer window made")
        self.assertEqual(self.moved, [])

    def test_where_the_user_left_it_shown_there_and_sized_there(self) -> None:
        """Moved by the user: there the next time, whatever the panel - over the whole screen too; its sizes from its
        own top."""
        self.rects[self.PANEL_H] = (0, 0, 1920, 1080)
        with mock.patch.object(self.aw, "on_a_screen", return_value=True):
            self.assertEqual(self.aw.drawer_let_go((300, 200, 500, 700)), (300, 200, 500, 700))
            self.assertTrue(self.aw.drawer_apart_titled({"Side"}, {"Drawer"}, 600))
        self.assertEqual(self.rects[self.DRAWER_H], (300, 200, 800, 900))
        self.assertEqual(self.rects[self.PANEL_H], (0, 0, 1920, 1080), "the panel never moved")
        self.assertTrue(self.aw.drawer_apart_size_titled({"Side"}, {"Drawer"}, "bar"))
        self.assertEqual(self.rects[self.DRAWER_H], (300, 200, 800, 200 + self.aw.DRAWER_BAR), "its head where it was")
        self.aw.drawer_let_go((350, 220, 500, self.aw.DRAWER_BAR))
        self.assertEqual(self.aw._DRAWER_SIZE["box"], (350, 220, 500, 700), "moved as a bar: as tall as before, whole")
        self.rects[self.DRAWER_H] = (350, 220, 850, 220 + self.aw.DRAWER_BAR)
        self.assertTrue(self.aw.drawer_apart_size_titled({"Side"}, {"Drawer"}, "full"))
        self.assertEqual(self.rects[self.DRAWER_H], (350, 220, 850, 920))

    def test_its_head_s_height_is_never_its_height_whole(self) -> None:
        """The user, 2026-12-11: "work panel经常性变成最小化的size" - its head pressed while it was its head alone: made
        whole by the press before the same press's hold was let go, and 38 kept as its height whole. Opened whole it was
        its head, and pressed, its head again."""
        bar = self.aw.DRAWER_BAR
        self.aw._DRAWER_SIZE.update(mode="full", box=(300, 200, 500, 700))      # whole already, by the press
        self.assertEqual(self.aw.drawer_let_go((300, 200, 500, bar)), (300, 200, 500, 700))
        self.assertEqual(self.aw.drawer_let_go((300, 200, 500, 600), sized=False), (300, 200, 500, 700), "only moved")
        self.assertEqual(self.aw.drawer_let_go((300, 200, 500, 600), sized=True), (300, 200, 500, 600))
        # One kept so before this: opened down to the foot of the screen, and whole again by its head.
        self.aw._DRAWER_SIZE.update(mode="full", box=(300, 200, 500, bar))
        with mock.patch.object(self.aw, "on_a_screen", return_value=True), \
                mock.patch.object(self.aw, "_work_area", return_value=(0, 0, 1920, 1040)):
            self.assertTrue(self.aw.drawer_apart_titled({"Side"}, {"Drawer"}, 600))
            self.assertEqual(self.rects[self.DRAWER_H], (300, 200, 800, 1040))
            self.assertTrue(self.aw.drawer_apart_size_titled({"Side"}, {"Drawer"}, "bar"))
            self.assertEqual(self.rects[self.DRAWER_H], (300, 200, 800, 200 + bar))
            self.assertTrue(self.aw.drawer_apart_size_titled({"Side"}, {"Drawer"}, "full"))
        self.assertEqual(self.rects[self.DRAWER_H], (300, 200, 800, 1040))

    def test_a_hold_let_go_unmoved_keeps_nothing(self) -> None:
        self.rects[self.DRAWER_H] = (300, 200, 800, 900)
        for pointer, kept in (((10, 10), None), ((40, 10), (330, 200, 500, 700))):
            keys, places, said = [0x8000, 0], [(10, 10), pointer], []
            self.fake.user32.GetSystemMetrics.return_value = 0
            self.fake.user32.GetAsyncKeyState.side_effect = lambda _key: keys.pop(0)

            def where(ref):
                ref._obj.x, ref._obj.y = places.pop(0)
                return 1
            self.fake.user32.GetCursorPos.side_effect = where
            with mock.patch.object(self.aw.threading, "Thread", side_effect=lambda target, **_more:
                                   mock.Mock(start=target)):
                self.assertTrue(self.aw.drag_edges_titled({"Drawer"}, "move", (320, 200), said.append))
            self.assertEqual(said, [kept])


class TheChatNeverMovesTests(unittest.TestCase):
    """The page's side (notes.js sideOpenAside): the drawer's own window asked for FIRST - this page's layout and its
    window untouched while it is there; widened only where there is none, the chat anchored to the right edge from
    before the window grows (no layout with the chat at the left at any step)."""

    def _run(self, answers: list) -> dict:
        import shutil
        import subprocess
        if not shutil.which("node"):
            self.skipTest("no node here")
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        part = notes[notes.index("const SIDE_LEFT = "):notes.index("/* The window narrow again")]
        script = """
const steps = [];
const classes = new Set();
const body = { classList: { contains: (c) => classes.has(c), add: (c) => { classes.add(c); steps.push("class+" + c); },
                            remove: (c) => { classes.delete(c); steps.push("class-" + c); } } };
const document = { body, documentElement: { style: { setProperty: (k, v) => steps.push("style " + k) } } };
const column = { hidden: true };
const $ = (sel) => (sel === "#side-visual" ? column : null);
const window = { innerWidth: 460 };
const SIDE_DRAWER_PAGE = false;
let sideDrawerNow = "calendar";
const SIDE_DRAWERS = { calendar: "Calendar" };
const sideZoomNow = () => 1;
const said = [];
class BroadcastChannel { constructor() {} postMessage(m) { said.push(m); steps.push("told " + JSON.stringify(m)); } }
const answers = %s;
const api = { post: async (path, body) => { steps.push("post " + JSON.stringify(body)); return answers.shift() || {}; } };
function sideOpenPop() { steps.push("pop"); }
function sideDrawerSizeKept() { return "full"; }
%s
sideOpenAside().then((apart) => process.stdout.write(JSON.stringify({ apart, steps, hidden: column.hidden })));
""" % (json.dumps(answers), part)
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return json.loads(ran.stdout)

    def test_in_its_own_window_this_page_and_its_window_untouched(self) -> None:
        out = self._run([{"out": True, "apart": True}])
        self.assertTrue(out["apart"])
        steps = out["steps"]
        self.assertEqual(steps[0], 'told {"open":"calendar"}', "its page told which before its window is shown")
        # Which, and what opened it, said for the log (2026-11-25: a black drawer seen while typing).
        self.assertTrue(steps[1].startswith('post {"width":600,"apart":true,"which":"calendar","by":'), steps[1])
        # Told which again once shown (2026-11-24: never shown empty - its page may have been loading at the first).
        self.assertEqual(steps[2], 'told {"open":"calendar"}')
        self.assertEqual(len(steps), 3, "no class, no width, nothing of this page's layout changed - the chat stays")
        self.assertTrue(out["hidden"], "nothing of the drawer drawn in this page")

    def test_where_there_is_none_the_chat_is_at_the_right_before_the_window_grows(self) -> None:
        out = self._run([{"out": False, "apart": False}, {"out": True}])
        self.assertFalse(out["apart"])
        steps = out["steps"]
        widen = steps.index('post {"width":600}')
        self.assertLess(steps.index("style --side-chat-w"), widen, "the chat's width kept before the window grows")
        self.assertLess(steps.index("class+side-left"), widen, "and anchored to the right edge before it grows")
        self.assertNotIn("class-side-left", steps)
        css = (ROOT / "personalized_agent" / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        rule = css[css.index("body.notes-solo.side-left {"):].split("}")[0]
        self.assertIn("margin-left: auto", rule, "the chat by the right edge: a wider window only adds room at its left")
        self.assertIn("width: var(--side-chat-w, 100%)", rule)

    def test_the_drawers_own_page(self) -> None:
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("const NOTES_SOLO = !SIDE_DRAWER_PAGE;", notes, "never the chat in the drawer's window")
        self.assertIn("if (SIDE_DRAWER_PAGE) sideDrawerPageBoot();", notes)
        self.assertIn('document.title = "Side drawer - Personal Agent WaterMelon";', notes)
        from personalized_agent.ui.desktop import DesktopAgent
        self.assertEqual(DesktopAgent.DRAWER_TITLE, "Side drawer - Personal Agent WaterMelon")
        self.assertIn("drawer=1", DesktopAgent.DRAWER_PATH)
        import inspect
        self.assertIn("DesktopAgent._prepare_drawer(self)", inspect.getsource(DesktopAgent._prepare_notes),
                      "made hidden with the panel")
        css = (ROOT / "personalized_agent" / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("html.side-drawer-page #side-visual { position: fixed; inset: 0;", css)

    def test_the_route_asks_for_its_own_window(self) -> None:
        from types import SimpleNamespace

        from personalized_agent.api.routes import build_routes
        from support import TemporaryAgent
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        asked = []
        agent.app.drawer_apart_notes_panel = lambda width, size="full", which="": asked.append(width) or True
        route = build_routes(agent.app)[("POST", "/api/notifications/panel_drawer")]
        ask = lambda body: SimpleNamespace(get=lambda key, default=None: body.get(key, default))   # noqa: E731
        self.assertEqual(route(ask({"width": 600, "apart": True})), {"out": True, "apart": True})
        self.assertEqual(asked, [600])
        agent.app.drawer_apart_notes_panel = lambda width, size="full", which="": False
        self.assertEqual(route(ask({"width": 600, "apart": True})), {"out": False, "apart": False})

    def test_the_desktop_shows_and_hides_it(self) -> None:
        from types import SimpleNamespace

        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        desk = SimpleNamespace(_notes_titles=lambda: {"Side"}, _notes_on_a_mac=lambda: False, _notes_full=None,
                               DRAWER_TITLE=DesktopAgent.DRAWER_TITLE)
        made = []
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(app_window, "_windows_page", return_value=9), \
                mock.patch.object(app_window, "drawer_apart_titled", return_value=True) as shown, \
                mock.patch.object(app_window, "drawer_apart_hide_titled", return_value=True) as hidden, \
                mock.patch.object(app_window, "drawer_in_titled", return_value=False), \
                mock.patch.object(app_window, "drawer_out_titled") as widened, \
                mock.patch.object(DesktopAgent, "_prepare_drawer", lambda self: made.append(1)):
            self.assertTrue(DesktopAgent.drawer_apart_notes_panel(desk, 600))
            shown.assert_called_once_with({"Side"}, {DesktopAgent.DRAWER_TITLE}, 600)
            self.assertEqual(desk._notes_drawer, "apart")
            widened.assert_not_called()
            self.assertTrue(DesktopAgent.drawer_notes_panel(desk, None))
            hidden.assert_called_once_with({DesktopAgent.DRAWER_TITLE})
            self.assertFalse(desk._notes_drawer)
            with mock.patch.object(app_window, "_windows_page", return_value=None):
                self.assertFalse(DesktopAgent.drawer_apart_notes_panel(desk, 600), "none made yet: widened this time")
            self.assertEqual(made, [1], "and made for the next time")
            desk._notes_full = (0, 0, 460, 1040)
            self.assertFalse(DesktopAgent.drawer_apart_notes_panel(desk, 600))
        self.assertIn('getattr(self, "_notes_drawer", False) == "apart"',
                      __import__("inspect").getsource(DesktopAgent._side_edge_follow), "kept at the panel's edge")
