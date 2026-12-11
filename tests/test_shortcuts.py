"""Settings > Shortcuts: keys that work in every program - the chat bubble,
Ctrl+Alt+C unless the user sets others - held with the system, refused and
said so when another program holds them. NO DELEGATE WORK SHORTCUT ANY MORE (the
user, 2026-11-23: "全部在chat里说就行", then "Remove them all")."""

from __future__ import annotations

import sys
import threading
import unittest
from pathlib import Path

from support import TemporaryAgent

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)

    def set(self, key, value, **_kw):
        self[key] = value


class ParseTests(unittest.TestCase):

    def test_written_one_way(self) -> None:
        from personalized_agent.platform_layer.hotkeys import parse
        self.assertEqual(parse("ctrl + alt + d")[0], "Ctrl+Alt+D")
        self.assertEqual(parse("Alt+Ctrl+d")[0], "Ctrl+Alt+D")
        self.assertEqual(parse("Ctrl+Shift+F5")[0], "Ctrl+Shift+F5")
        self.assertEqual(parse("Win+Space")[0], "Win+Space")
        self.assertEqual(parse("Ctrl+Alt+D")[1:], (0x0002 | 0x0001, ord("D")))

    def test_what_cannot_be_a_shortcut(self) -> None:
        from personalized_agent.platform_layer.hotkeys import ShortcutError, parse
        for bad in ("", "D", "Shift+D", "Ctrl+Alt", "Ctrl+D+E", "Ctrl+Tab", "Ctrl+F25"):
            with self.subTest(bad=bad), self.assertRaises(ShortcutError):
                parse(bad)


class HeldTests(unittest.TestCase):
    """Held, changed, refused - with the system's own registration, where
    this is Windows."""

    COMBO = "Ctrl+Alt+Shift+F24"          # held by nothing anyone uses

    def test_a_mac_calls_them_its_own_names(self) -> None:
        from unittest import mock
        from personalized_agent.platform_layer import hotkeys
        with mock.patch.object(hotkeys.sys, "platform", "darwin"):
            self.assertEqual(hotkeys.names()["Win"], "\u2318 Command")
            self.assertEqual(hotkeys.names()["Alt"], "\u2325 Option")
            with self.assertRaises(hotkeys.ShortcutError) as said:
                hotkeys.parse("Shift+D")
            self.assertIn("Command", str(said.exception))
            self.assertNotIn("Win", str(said.exception))
            self.assertEqual(hotkeys.parse("command+option+d")[0], "Alt+Win+D")
        with mock.patch.object(hotkeys.sys, "platform", "win32"):
            self.assertEqual(hotkeys.names(), {})

    def test_a_press_on_a_mac_is_read_by_the_name_the_system_gives_it(self) -> None:
        """Asked as "hkid" the system answered -9870, and every press did nothing."""
        import ctypes
        from unittest import mock
        from personalized_agent.platform_layer import hotkeys
        done = []

        class Carbon:
            @staticmethod
            def GetEventParameter(_event, name, kind, _got, _size, _used, said):
                if name != hotkeys._four("----") or kind != hotkeys._four("hkid"):
                    return -9870
                ctypes.cast(said, ctypes.POINTER(hotkeys._MacHotkeyId)).contents.id = 7
                return 0
        with mock.patch.dict(hotkeys._MAC, {"carbon": Carbon, "pressed": {7: lambda: done.append(1)}}):
            hotkeys._mac_pressed(None, None, None)
        self.assertEqual(done, [1])

    def test_every_key_a_shortcut_ends_in_has_its_code_on_a_mac(self) -> None:
        from personalized_agent.platform_layer import hotkeys
        for key in [*"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", "Space", "Delete", "Home", "End",
                    "PageUp", "PageDown", "Left", "Up", "Right", "Down",
                    *[f"F{n}" for n in range(1, 21)]]:
            self.assertIn(hotkeys.parse(f"Ctrl+{key}")[2], hotkeys.MAC_KEYS, key)
        self.assertEqual(len(set(hotkeys.MAC_KEYS.values())), len(hotkeys.MAC_KEYS), "one code each")
        self.assertEqual(hotkeys.MAC_KEYS[ord("D")], 2)
        self.assertEqual(hotkeys.MAC_KEYS[ord("C")], 8)
        self.assertEqual(hotkeys.MAC_KEYS[ord("0")], 29)

    @unittest.skipUnless(sys.platform == "win32", "Windows holds these with the system")
    def test_held_and_a_second_holder_refused(self) -> None:
        from personalized_agent.platform_layer.hotkeys import Shortcuts, ShortcutError
        pressed = threading.Event()
        first = Shortcuts(_Config(shortcut_open_chat=self.COMBO),
                          {"open_chat": pressed.set})
        first.start()
        self.addCleanup(first.stop)
        said = first.describe()["shortcuts"][0]
        self.assertTrue(said["held"], said)
        self.assertEqual(said["combo"], self.COMBO)
        # Another holder of the same keys - another program, as far as the
        # system is concerned - is refused, and keeps what it had.
        config = _Config(shortcut_open_chat="")
        second = Shortcuts(config, {"open_chat": lambda: None})
        second.start()
        self.addCleanup(second.stop)
        with self.assertRaises(ShortcutError) as refused:
            second.change("open_chat", self.COMBO)
        self.assertIn("another program already uses these keys", str(refused.exception))
        self.assertEqual(config.get("shortcut_open_chat"), "")
        # Let go, and then they can be taken.
        first.stop()
        import time
        time.sleep(0.3)
        second.change("open_chat", self.COMBO)
        self.assertEqual(config.get("shortcut_open_chat"), self.COMBO)
        self.assertTrue(second.describe()["shortcuts"][0]["held"])

    def test_keys_another_program_held_are_taken_back_when_it_lets_go(self) -> None:
        # The user, 2026-12-02: "快捷键登记失败时写进日志，并在几分钟后自动重试，抢回来".
        from unittest import mock
        from personalized_agent.platform_layer import hotkeys
        if sys.platform != "win32":
            self.skipTest("held with the system on Windows here")
        first = hotkeys.Shortcuts(_Config(shortcut_open_chat=self.COMBO, **self.NONE_ELSE), {"open_chat": lambda: None})
        first.start()
        self.addCleanup(first.stop)
        pressed = threading.Event()
        second = hotkeys.Shortcuts(_Config(shortcut_open_chat=self.COMBO, **self.NONE_ELSE), {"open_chat": pressed.set})
        with mock.patch.object(hotkeys, "RETRY_SECONDS", 0.2), \
                self.assertLogs("personalized_agent.platform_layer.hotkeys", "INFO") as said:
            second.start()
            self.addCleanup(second.stop)
            self.assertFalse(second.describe()["shortcuts"][0]["held"])
            first.stop()
            import time
            for _ in range(50):
                if second.describe()["shortcuts"][0]["held"]:
                    break
                time.sleep(0.1)
        self.assertTrue(second.describe()["shortcuts"][0]["held"], "taken back once let go")
        text = "\n".join(said.output)
        self.assertIn("could not be held", text)
        self.assertIn("is held now", text)
        self.assertEqual(text.count("could not be held"), 1, "said once, not at every try")

    NONE_ELSE = {"shortcut_side_panel": "", "shortcut_board_snip": "", "shortcut_screenshot": ""}

    def test_turned_off(self) -> None:
        from personalized_agent.platform_layer.hotkeys import Shortcuts
        config = _Config()
        shortcuts = Shortcuts(config, {"open_chat": lambda: None})
        shortcuts.change("open_chat", "")
        self.assertEqual(config["shortcut_open_chat"], "")
        said = shortcuts.describe()["shortcuts"][0]
        self.assertFalse(said["held"])
        self.assertEqual(said["combo"], "")


class RouteTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_set_where_no_desktop_holds_them(self) -> None:
        from personalized_agent.api.routes import ApiError, build_routes

        class _Req:
            def __init__(self, body):
                self.body = body

            def get(self, key, default=None):
                return self.body.get(key, default)
        routes = build_routes(self.app)
        said = routes[("GET", "/api/shortcuts")](_Req({}))
        self.assertEqual(said["shortcuts"][0]["combo"], "Ctrl+Alt+C")
        self.assertNotIn("selection_button", said)
        self.assertNotIn("delegate_work", [one["key"] for one in said["shortcuts"]])
        said = routes[("POST", "/api/shortcuts")](_Req({"key": "open_chat",
                                                        "combo": "alt+ctrl+k"}))
        self.assertEqual(said["shortcuts"][0]["combo"], "Ctrl+Alt+K")
        with self.assertRaises(ApiError):
            routes[("POST", "/api/shortcuts")](_Req({"key": "open_chat", "combo": "K"}))
        with self.assertRaises(ApiError):
            routes[("POST", "/api/shortcuts")](_Req({"key": "delegate_work", "combo": "alt+ctrl+d"}))


class PageTests(unittest.TestCase):

    def test_a_view_of_its_own(self) -> None:
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-settings-view="shortcuts"', html)
        self.assertIn('data-settings-pane="shortcuts"', html)
        js = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIn('"privacy", "shortcuts", "accounts", "usage"', js)
        self.assertIn('api.post("/api/shortcuts"', js)
        # No quick Delegate work box, nor its shortcut (2026-11-23).
        desktop = (WEB.parents[1] / "ui" / "desktop.py").read_text(encoding="utf-8")
        self.assertNotIn("quick_delegate", desktop)
        self.assertNotIn('"delegate_work"', desktop)
        self.assertNotIn("read_now", desktop)
        self.assertNotIn("shortcut-selection-button", js)

    def test_its_old_settings_dropped_as_they_are_read(self) -> None:
        from personalized_agent.common.config.schema import SCHEMA_BY_KEY
        from personalized_agent.common.config.store import ConfigStore
        for gone in ("shortcut_delegate_work", "delegate_selection_button"):
            self.assertNotIn(gone, SCHEMA_BY_KEY)
            self.assertIn(gone, ConfigStore.RETIRED)


if __name__ == "__main__":
    unittest.main()
