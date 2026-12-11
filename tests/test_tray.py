"""The agent's icon beside the clock: its face, its menu, and that nothing
in it touches a window from the tray's own thread."""

from __future__ import annotations

import glob
import queue
import unittest
import unittest.mock
from pathlib import Path

from support import ROOT

from personalized_agent.ui import tray as tray_module
from personalized_agent.ui.tray import Tray, icon_image

DEFAULT = Path(ROOT) / "personalized_agent" / "resources" / "characters" / "watermelon"


class _Characters:
    def get(self, name):
        if name != "watermelon":
            return None
        return {"frames": {"idle": sorted(glob.glob(str(DEFAULT / "idle" / "*.png")))}}


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


class _Desktop:
    def __init__(self, **config):
        self.queue = queue.Queue()
        self.config = _Config(config)
        self.app = type("App", (), {"characters": _Characters()})()
        self.ran = []
        self.agent_window = type("W", (), {"state": lambda s: "normal"})()

    def open_main_panel(self):
        self.ran.append(("main panel",))

    def open_from_the_tray(self):
        self.ran.append(("side panel",))

    def quit(self):
        self.ran.append(("quit",))


@unittest.skipUnless(tray_module.TRAY_AVAILABLE, "pystray is not installed")
class TheTrayIconTests(unittest.TestCase):

    def test_its_face_is_the_characters(self) -> None:
        from PIL import Image

        # A character that has gone falls back to the default one's face.
        image = icon_image(_Characters(), "someone-gone")
        self.assertEqual(image.size, (64, 64))
        face = Image.open(sorted(glob.glob(str(DEFAULT / "idle" / "*.png")))[0])
        # Cut to the figure, as large as other programs' icons.
        from personalized_agent.ui.tray import fitted
        expected = fitted(face.convert("RGBA"), 64)
        self.assertEqual(image.tobytes(), expected.tobytes())
        self.assertGreater(image.getbbox()[2] - image.getbbox()[0], 60,
                           "the figure fills the icon")

    def test_with_no_character_it_is_a_disc(self) -> None:
        class Nothing:
            def get(self, name):
                return None
        image = icon_image(Nothing(), "default")
        self.assertEqual(image.getpixel((32, 32)), (61, 107, 229, 255))
        self.assertEqual(image.getpixel((1, 1))[3], 0)

    def test_main_panel_and_quit_only_each_handed_to_the_window_thread(self) -> None:
        """The user, 2026-11-23: "右键只有退出按钮和Main panel 按钮(进入那个overview), 其它都取消"."""
        desktop = _Desktop()
        menu = Tray(desktop)._menu()
        self.assertEqual([item.text for item in menu], ["Main panel", "Quit"], "what the menu shows")
        for item in menu:
            item(None)
        # Nothing ran on the tray's thread: all of it is queued.
        self.assertEqual(desktop.ran, [])
        while not desktop.queue.empty():
            kind, work = desktop.queue.get()
            self.assertEqual(kind, "call")
            work()
        self.assertEqual(desktop.ran, [("main panel",), ("quit",)])

    def test_a_click_on_the_icon_brings_the_side_panel_in(self) -> None:
        desktop = _Desktop()
        menu = Tray(desktop)._menu()
        default = [item for item in menu.items if item.default]
        self.assertEqual(len(default), 1)
        self.assertFalse(default[0].visible, "not one of the menu's items")
        menu(None)                              # what pystray does on a click
        self.assertEqual(desktop.ran, [], "on the window's thread, not the tray's")
        kind, work = desktop.queue.get_nowait()
        work()
        self.assertEqual(desktop.ran, [("side panel",)])

    def test_turned_off_it_is_not_shown(self) -> None:
        self.assertFalse(Tray(_Desktop(tray_icon_enabled=False)).start())


class WithoutPystrayTests(unittest.TestCase):

    def test_the_agent_runs_on_without_it(self) -> None:
        with unittest.mock.patch.object(tray_module, "TRAY_AVAILABLE", False):
            tray = Tray(_Desktop())
            self.assertFalse(tray.start())
            tray.refresh()
            tray.stop()
        self.assertIsNone(tray.icon)
