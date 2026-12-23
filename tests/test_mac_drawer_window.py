"""THE SIDE PANEL'S DRAWERS IN A FLOATING WINDOW OF THEIR OWN ON A MAC TOO (the user, 2026-12-13: "在Mac上，好像
calender/work panel什么的都不能拖动呀" - "可以，给Mac做浮动面板"). No window is made here: the Mac's window functions
(ui/mac_panel.py) and AppKit are stood in for."""

from __future__ import annotations

import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401


def _desk(settings=None):
    """A desktop with nothing of its own made: the Mac's, its settings in a dict, its queue a list."""
    from personalized_agent.ui.desktop import DesktopAgent
    settings = {} if settings is None else settings
    desk = DesktopAgent.__new__(DesktopAgent)
    queued = []
    desk.config = SimpleNamespace(get=lambda key, default=None: settings.get(key, default),
                                  set=lambda key, value, internal=False: settings.__setitem__(key, value))
    desk.app = SimpleNamespace(sign_in_url=lambda path: "http://127.0.0.1:1" + path)
    desk.queue = SimpleNamespace(put=queued.append)
    desk._notes_on_a_mac = lambda: True
    return desk, settings, queued


class _Mac:
    """The Mac's windows, stood in for: the panel at the right of a 1440 x 875 room under a 25 pt menu bar."""

    def __init__(self, panel=(1000, 25, 440, 875), room=(0, 25, 1440, 875), made=True):
        self.panel, self.room, self.made = panel, room, made
        self.box = None
        self.shown = False
        self.calls = []

    def patches(self):
        from personalized_agent.ui import mac_panel
        return [
            mock.patch.object(mac_panel, "side_panel_shown", lambda title: self.panel is not None),
            mock.patch.object(mac_panel, "has_drawer", lambda title: self.made),
            mock.patch.object(mac_panel, "make_drawer", lambda url, title, panel: self.calls.append(("make", url)) or True),
            mock.patch.object(mac_panel, "drawer_shown", lambda title: self.shown),
            mock.patch.object(mac_panel, "drawer_seen", lambda title: self.shown),
            mock.patch.object(mac_panel, "panel_box", lambda title: (self.panel, self.room) if self.panel else None),
            mock.patch.object(mac_panel, "screens", lambda: [self.room]),
            mock.patch.object(mac_panel, "show_drawer", self._show),
            mock.patch.object(mac_panel, "place_drawer", self._place),
            mock.patch.object(mac_panel, "hide_drawer", self._hide),
            mock.patch.object(mac_panel, "drawer_box", lambda title: self.box if self.shown else None),
        ]

    def _show(self, title, box):
        self.calls.append(("show", tuple(box)))
        self.box, self.shown = tuple(box), True
        return True

    def _place(self, title, box):
        self.calls.append(("place", tuple(box)))
        self.box = tuple(box)
        return True

    def _hide(self, title):
        self.calls.append(("hide",))
        was, self.shown = self.shown, False
        return was


class _Patched(unittest.TestCase):
    def setUp(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui import desktop as desktop_module
        self.mac = _Mac()
        for one in self.mac.patches() + [
                mock.patch.dict(app_window._DRAWER_SIZE, {"mode": "full", "small_h": 0, "dragging": False, "box": None,
                                                          "which": ""}),
                mock.patch.object(desktop_module.sys, "platform", "darwin")]:
            one.start()
            self.addCleanup(one.stop)


class ShownTests(_Patched):
    def test_never_moved_against_the_panels_left_as_tall_as_it(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        desk, _settings, _queued = _desk()
        self.assertTrue(DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "ongoing"))
        self.assertEqual(self.mac.calls, [("show", (400, 25, 600, 875))])
        self.assertEqual(app_window._DRAWER_SIZE["box"], (400, 25, 600, 875))
        self.assertEqual(desk._notes_drawer, "apart")
        self.assertTrue(DesktopAgent.drawer_window_shown(desk))

    def test_each_where_it_was_itself_left(self) -> None:
        from personalized_agent.ui.desktop import DesktopAgent
        desk, _settings, _queued = _desk({DesktopAgent.DRAWER_PLACES: {"calendar": [100, 200, 500, 600]}})
        self.assertTrue(DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "calendar"))
        self.assertEqual(self.mac.calls[-1], ("show", (100, 200, 500, 600)))
        # another drawer, never moved: at the panel's left, not where the calendar was
        self.assertTrue(DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "ongoing"))
        self.assertEqual(self.mac.calls[-1], ("show", (400, 25, 600, 875)))

    def test_a_place_off_every_screen_not_used(self) -> None:
        from personalized_agent.ui.desktop import DesktopAgent
        desk, _settings, _queued = _desk({DesktopAgent.DRAWER_PLACES: {"calendar": [5000, 200, 500, 600]}})
        self.assertTrue(DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "calendar"))
        self.assertEqual(self.mac.calls[-1], ("show", (400, 25, 600, 875)))

    def test_small_and_its_head_alone_from_its_top(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        desk, _settings, _queued = _desk({DesktopAgent.DRAWER_PLACES: {"ongoing": [100, 200, 500, 600]}})
        self.assertTrue(DesktopAgent.drawer_apart_notes_panel(desk, 600, "bar", "ongoing"))
        self.assertEqual(self.mac.calls[-1], ("show", (100, 200, 500, app_window.DRAWER_BAR)))
        self.assertTrue(DesktopAgent.drawer_size_notes_panel(desk, "full", "ongoing"))
        self.assertEqual(self.mac.calls[-1], ("place", (100, 200, 500, 600)), "whole again, as tall as it was kept")
        self.assertTrue(DesktopAgent.drawer_size_notes_panel(desk, "small", "ongoing"))
        self.assertEqual(self.mac.calls[-1], ("place", (100, 200, 500, app_window.DRAWER_SMALL_LEAST)))

    def test_no_room_left_of_the_panel_or_no_panel_the_page_opens_it_otherwise(self) -> None:
        from personalized_agent.ui.desktop import DesktopAgent
        desk, _settings, _queued = _desk()
        self.mac.panel = (100, 25, 440, 875)
        self.assertFalse(DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "ongoing"), "less than its least left")
        self.mac.panel = (0, 25, 1440, 875)
        self.assertFalse(DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "ongoing"), "over the whole screen")
        self.mac.panel = None
        self.assertFalse(DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "ongoing"), "the panel not shown")
        self.assertEqual(self.mac.calls, [])

    def test_shut_and_hidden_with_the_panel(self) -> None:
        from personalized_agent.ui import mac_panel
        from personalized_agent.ui.desktop import DesktopAgent
        desk, _settings, queued = _desk()
        self.assertTrue(DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "ongoing"))
        self.assertTrue(DesktopAgent.drawer_notes_panel(desk, None))
        self.assertEqual(self.mac.calls[-1], ("hide",))
        self.assertFalse(DesktopAgent.drawer_window_shown(desk))
        # the panel put away: its drawer with it
        desk._mac_dock = None
        with mock.patch.object(mac_panel, "has_side_panel", lambda title: True), \
                mock.patch.object(mac_panel, "hide_side_panel", lambda title: True):
            self.assertTrue(DesktopAgent.hide_notes_panel(desk))
            self.mac.shown = True
            for _kind, call in [one for one in queued if one[0] == "call"]:
                try:
                    call()
                except Exception:
                    pass                                   # the tab: Tk's, not here
        self.assertEqual(self.mac.calls[-1], ("hide",))

    def test_made_with_the_side_panel(self) -> None:
        source = (support.ROOT / "personalized_agent" / "ui" / "desktop.py").read_text(encoding="utf-8")
        opened = source.split("def _open_notes_on_a_mac(", 1)[1].split("\n    def ", 1)[0]
        self.assertIn("mac_panel.make_drawer(self.app.sign_in_url(self.DRAWER_PATH), self.DRAWER_TITLE, self.NOTES_TITLE)",
                      opened)


class DraggedTests(_Patched):
    def _drag(self, desk, sides, path):
        """`sides` held while the pointer goes along `path` (points), then let go - each step at once."""
        from personalized_agent.ui import mac_panel
        steps = list(path)
        state = {"at": steps[0], "held": True}
        desk.root = SimpleNamespace(after=lambda ms, step: step())

        def pointer():
            return state["at"]

        def held():
            if steps:
                state["at"] = steps.pop(0)
                return True
            return False
        _desk_queue = []
        desk.queue = SimpleNamespace(put=_desk_queue.append)
        with mock.patch.object(mac_panel, "pointer", pointer), mock.patch.object(mac_panel, "button_held", held):
            from personalized_agent.ui.desktop import DesktopAgent
            self.assertTrue(DesktopAgent.window_drag(desk, "drawer", sides))
            for _kind, call in _desk_queue:
                call()

    def test_moved_by_its_head_and_its_place_kept_for_that_drawer(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        desk, settings, _queued = _desk()
        self.assertTrue(DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "ongoing"))
        self._drag(desk, "move", [(700, 40), (650, 60), (600, 100)])
        self.assertEqual(self.mac.box, (300, 85, 600, 875))
        self.assertEqual(settings[DesktopAgent.DRAWER_PLACES], {"ongoing": [300, 85, 600, 875]})
        self.assertFalse(app_window._DRAWER_SIZE["dragging"])

    def test_sized_by_its_edges_never_smaller_than_its_least(self) -> None:
        from personalized_agent.ui.desktop import DesktopAgent
        desk, settings, _queued = _desk()
        self.assertTrue(DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "calendar"))
        self._drag(desk, "e", [(1000, 300), (900, 300)])
        self.assertEqual(self.mac.box, (400, 25, 500, 875))
        self._drag(desk, "w", [(400, 300), (1000, 300)])
        self.assertEqual(self.mac.box[2], DesktopAgent.DRAWER_LEAST[0], "never narrower than its least")
        self._drag(desk, "s", [(600, 900), (600, 700)])
        self.assertEqual(self.mac.box[3], 675)
        self.assertEqual(settings[DesktopAgent.DRAWER_PLACES]["calendar"], list(self.mac.box))

    def test_only_pressed_nothing_kept(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        desk, settings, _queued = _desk()
        self.assertTrue(DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "ongoing"))
        self._drag(desk, "move", [(700, 40)])
        self.assertNotIn(DesktopAgent.DRAWER_PLACES, settings)
        self.assertFalse(app_window._DRAWER_SIZE["dragging"])

    def test_not_shown_nothing_followed(self) -> None:
        from personalized_agent.ui.desktop import DesktopAgent
        desk, _settings, queued = _desk()
        self.assertFalse(DesktopAgent.window_drag(desk, "drawer", "move"))
        self.assertEqual(queued, [])


class _Frame:
    def __init__(self, x, y, w, h):
        self.origin = SimpleNamespace(x=x, y=y)
        self.size = SimpleNamespace(width=w, height=h)


class TheWindowTests(unittest.TestCase):
    """mac_panel's own, AppKit stood in for: a main screen 1000 pt high."""

    def setUp(self) -> None:
        main = SimpleNamespace(frame=lambda: _Frame(0, 0, 1600, 1000), visibleFrame=lambda: _Frame(0, 0, 1600, 975))
        self.appkit = SimpleNamespace(NSScreen=SimpleNamespace(screens=lambda: [main], mainScreen=lambda: main),
                                      NSEvent=SimpleNamespace(mouseLocation=lambda: SimpleNamespace(x=300.0, y=900.0),
                                                              pressedMouseButtons=lambda: 1))
        patch = mock.patch.dict(sys.modules, {"AppKit": self.appkit})
        patch.start()
        self.addCleanup(patch.stop)

    def test_counted_from_the_top_left(self) -> None:
        from personalized_agent.ui import mac_panel
        self.assertEqual(mac_panel._flipped(_Frame(100, 300, 500, 600)), (100, 100, 500, 600))
        self.assertEqual(mac_panel._unflipped((100, 100, 500, 600)), ((100.0, 300.0), (500.0, 600.0)))
        self.assertEqual(mac_panel.pointer(), (300, 100))
        self.assertTrue(mac_panel.button_held())

    def test_made_once_sharing_the_panels_store_never_sized_by_the_system(self) -> None:
        from personalized_agent.ui import mac_panel
        asked, window = [], mock.MagicMock()
        window.title.return_value = "drawer"
        view = object()

        def opened(url, size, title, **kw):
            asked.append((url, title, kw))
            mac_panel._open.append((window, view, None, None))
            return True
        with mock.patch.dict(mac_panel._side, {"panel": (object(), "the panel's view")}), \
                mock.patch.dict(mac_panel._drawers, {}, clear=True), \
                mock.patch.object(mac_panel, "_open", []), \
                mock.patch.object(mac_panel, "open_panel", opened), \
                mock.patch.object(mac_panel, "_no_title_bar", lambda window, view: None):
            self.assertTrue(mac_panel.make_drawer("http://x/notes.html?drawer=1", "drawer", "panel"))
            self.assertTrue(mac_panel.make_drawer("http://x/notes.html?drawer=1", "drawer", "panel"))
            self.assertTrue(mac_panel.has_drawer("drawer"))
            self.assertFalse(mac_panel.drawer_seen("drawer"))
        self.assertEqual(len(asked), 1, "made once")
        self.assertEqual(asked[0][2]["like"], "the panel's view")
        self.assertFalse(asked[0][2]["resizable"])
        self.assertFalse(asked[0][2]["front"])
        window.setMovable_.assert_called_once_with(False)

    def test_no_panel_no_drawer(self) -> None:
        from personalized_agent.ui import mac_panel
        with mock.patch.dict(mac_panel._side, {}, clear=True), mock.patch.dict(mac_panel._drawers, {}, clear=True):
            self.assertFalse(mac_panel.make_drawer("http://x", "drawer", "panel"))


if __name__ == "__main__":
    unittest.main()
