"""THE DRAWER'S TRAIL (the user, 2026-11-29, the sixth empty drawer at the side panel's left: "这个你好好记（上次你和我说你每
个都记了，怎么没用）"): the log was told only when a page found itself empty, and that never came. Now each step of both
pages and each change of the drawer's own window goes to the log as it happens."""

from __future__ import annotations

import re
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.ui.desktop import DesktopAgent

WEB = support.ROOT / "personalized_agent" / "api" / "web"


class ThePagesTellEachStepTests(unittest.TestCase):
    def test_each_path_of_both_pages_is_on_the_trail(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        for said in ('if (sideTrailWorth(said)) sideTrail("told the other page", { said });',
                     'if (sideTrailWorth(said)) sideTrail("heard from the other page", { said });',
                     'sideTrail("open a drawer at the panel\'s left", extra || null);',
                     'sideTrail(`its own window asked of the desktop: ${said && said.apart ? "shown" : "NOT shown"}`',
                     'sideTrail("hide the drawer");',
                     'sideTrail(`a task\'s button pressed: ${shut ? "shut it" : "open it"}`, { id });',
                     'sideTrail(`a drawer asked: ${which}`);',
                     'sideTrail(`the drawer page opens: ${which}`, { said });',
                     'sideTrail("the drawer page is told to shut", { by });',
                     'sideTrail("the drawer page stands so");',
                     'sideTrail(`shown and empty, look ${emptyLooks}`);',
                     'new MutationObserver(() => sideTrail(`its column now ${column.hidden ? "hidden" : "shown"}`))',
                     'sideTrail(`the page now ${document.visibilityState}`);',
                     'sideTrailWatch();'):
            self.assertIn(said, notes)
        # THE PANEL ALL BLACK (2026-12-03, "加记录"): its script errors, a frame drawn once shown, a word while seen.
        for said in ('sideErrorSaid(`a script error: ', 'sideErrorSaid(`a promise refused: ',
                     'sideTrail(`a frame drawn (${why}), ', 'sideTrail(`still here, seen: ${drawn}; ',
                     'if (!document.hidden) sidePaintPing("shown");'):
            self.assertIn(said, notes)
        # ONLY IN A BUILD WITH THE DEBUGGER ("安装版没有log, 也不会运行代码"): asked first, nothing set up or sent before.
        watch = notes[notes.index("async function sideTrailWatch() {"):]
        self.assertLess(watch.index("/api/side/trail_on"), watch.index("addEventListener"))
        self.assertIn("if (!SIDE_TRAIL_ON) { sideTrailQueue.length = 0; clearTimeout(sideTrailTimer); return; }", watch)
        self.assertIn("if (SIDE_TRAIL_ON === false) return;", notes)
        self.assertIn("if (SIDE_TRAIL_ON !== true) return;", notes)
        # Sent as it happens - not kept for a moment that may never come.
        self.assertIn("sideTrailTimer = setTimeout(sideTrailSend, 250);", notes)
        self.assertIn('api.post("/api/side/drawer_trail", { lines })', notes)
        # The names are notes.js's own: the scripts of the page share one scope.
        for other in WEB.glob("*.js"):
            if other.name != "notes.js":
                self.assertNotRegex(other.read_text(encoding="utf-8"), r"\bsideTrail\w*\b", other.name)


class TheRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        from support import TemporaryAgent
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_the_route_writes_each_line_and_keeps_the_drawer_pages_last(self) -> None:
        line = {"at": "22:27:50.471", "what": "a task's button pressed: open it", "by": "sideTaskOpen < HTMLDocument",
                "state": {"page": "panel", "apart": False, "now": "", "task": "", "column": "hidden",
                          "filled": False, "seen": "visible"}, "extra": {"id": "cw_1"}}
        drawer = {"at": "22:27:51.002", "what": "the drawer page stands so", "by": "?",
                  "state": {"page": "drawer", "apart": False, "now": "task", "task": "cw_1", "column": "hidden",
                            "filled": False, "seen": "visible"}}
        with self.assertLogs("personalized_agent.api.routes", "INFO") as said:
            from personalized_agent.api.routes import build_routes
            asked = {"lines": [line, drawer]}
            build_routes(self.app)[("POST", "/api/side/drawer_trail")](
                SimpleNamespace(get=lambda name, default=None: asked.get(name, default), body=asked, query={}))
        text = "\n".join(said.output)
        self.assertIn("drawer trail [panel 22:27:50.471] a task's button pressed: open it (by sideTaskOpen", text)
        self.assertIn("column=hidden", text)
        self.assertIn('{"id": "cw_1"}', text)
        kept = self.app.drawer_page_said
        self.assertEqual((kept["column"], kept["filled"]), ("hidden", False))
        self.assertIn("the drawer page stands so", kept["line"])

    def test_a_build_without_the_debugger_keeps_no_trail(self) -> None:
        from personalized_agent.api import routes
        asked = {"lines": [{"at": "10:00:00.000", "what": "still here", "state": {"page": "panel"}}]}
        request = SimpleNamespace(get=lambda name, default=None: asked.get(name, default), body=asked, query={})
        self.assertEqual(routes.build_routes(self.app)[("GET", "/api/side/trail_on")](request), {"on": True})
        with mock.patch.object(routes, "debugger_available", return_value=False):
            built = routes.build_routes(self.app)
        self.assertEqual(built[("GET", "/api/side/trail_on")](request), {"on": False})
        self.assertNotIn(("POST", "/api/side/drawer_trail"), built, "not served at all")
        # The desktop's watch of the drawer's window and its lines in the log: none.
        from personalized_agent.platform_layer import app_window
        with mock.patch.object(app_window, "drawer_trail_on", return_value=False):
            self.assertEqual(app_window._callers(), "")
        desktop = (support.ROOT / "personalized_agent" / "ui" / "desktop.py").read_text(encoding="utf-8")
        self.assertIn("if app_window.drawer_trail_on():\n                DesktopAgent._drawer_watch(self, app_window)", desktop)
        source = (support.ROOT / "personalized_agent" / "platform_layer" / "app_window.py").read_text(encoding="utf-8")
        self.assertEqual(source.count('log.info("drawer window: '),
                         source.count('if drawer_trail_on():\n') , "each of its lines only with the Debugger")


class TheWindowIsWatchedTests(unittest.TestCase):
    def _desk(self, page=None):
        return SimpleNamespace(DRAWER_TITLE="drawer", _notes_drawer="apart",
                               app=SimpleNamespace(drawer_page_said=page))

    def test_each_change_said_with_who_made_it_and_shown_empty_said_once(self) -> None:
        shown = {"now": False}
        moved = {"by": ""}
        windows = SimpleNamespace(drawer_window_visible=lambda titles: shown["now"],
                                  drawer_window_moved_here=lambda: moved["by"])
        page = {"line": "[drawer] the drawer page stands so | column=hidden", "column": "hidden", "filled": False,
                "at": time.monotonic()}
        desk = self._desk(page)
        logs = "personalized_agent.ui.desktop"
        with self.assertLogs(logs, "INFO") as said:
            DesktopAgent._drawer_watch(desk, windows)         # first look: nothing to compare with
            shown["now"] = True
            DesktopAgent._drawer_watch(desk, windows)         # shown, by nothing of ours
            moved["by"] = "hidden"
            shown["now"] = False
            DesktopAgent._drawer_watch(desk, windows)         # hidden, by our own code
        text = "\n".join(said.output)
        self.assertIn("drawer window: now SHOWN (NOT by this program's code just now", text)
        self.assertIn("its page last said, 0 s ago: [drawer] the drawer page stands so | column=hidden", text)
        self.assertIn("drawer window: now hidden (by this program's code, just now (hidden))", text)
        # Shown while its page says it is empty: said once after a few seconds, loud.
        moved["by"] = ""
        shown["now"] = True
        with self.assertLogs(logs, "INFO") as said:
            DesktopAgent._drawer_watch(desk, windows)
            desk._drawer_empty_since = time.monotonic() - DesktopAgent.DRAWER_EMPTY_SHOWN_SECONDS - 1
            DesktopAgent._drawer_watch(desk, windows)
            DesktopAgent._drawer_watch(desk, windows)
        empty = [one for one in said.output if "SHOWN EMPTY" in one]
        self.assertEqual(len(empty), 1, said.output)
        self.assertTrue(empty[0].startswith("WARNING"))

    def test_every_window_of_the_host_shown_is_said_as_it_changes(self) -> None:
        """The user, 2026-11-30: a blank box at the panel's left after a message, the drawer's own window hidden."""
        listed = {"now": ["Waiting notifications - Personal Agent WaterMelon @ 1272,0 625x1360"]}
        windows = SimpleNamespace(drawer_window_visible=lambda titles: False, drawer_window_moved_here=lambda: "",
                                  own_windows_shown=lambda titles: list(listed["now"]))
        desk = self._desk(None)
        with self.assertLogs("personalized_agent.ui.desktop", "INFO") as said:
            for _ in range(DesktopAgent.DRAWER_CHECK_EVERY):          # first list: kept, not said
                DesktopAgent._drawer_watch(desk, windows)
            listed["now"] = listed["now"] + ["[WebView2 Window] @ 0,0 1270x1360"]
            for _ in range(DesktopAgent.DRAWER_CHECK_EVERY):
                DesktopAgent._drawer_watch(desk, windows)
            for _ in range(DesktopAgent.DRAWER_CHECK_EVERY):          # unchanged: said no more
                DesktopAgent._drawer_watch(desk, windows)
            import logging
            logging.getLogger("personalized_agent.ui.desktop").info("end")
        shown = [one for one in said.output if "host windows shown now" in one]
        self.assertEqual(len(shown), 1, said.output)
        self.assertIn("[WebView2 Window] @ 0,0 1270x1360", shown[0])

    def test_nothing_is_changed_by_the_watch(self) -> None:
        windows = SimpleNamespace(drawer_window_visible=lambda titles: True, drawer_window_moved_here=lambda: "")
        desk = self._desk({"column": "hidden", "filled": False, "line": "x", "at": time.monotonic()})
        desk._drawer_seen = True
        hide = mock.Mock()
        windows.drawer_apart_hide_titled = hide
        DesktopAgent._drawer_watch(desk, windows)
        hide.assert_not_called()
        self.assertEqual(desk._notes_drawer, "apart")

    def test_the_windows_own_paths_tell_the_log(self) -> None:
        source = (support.ROOT / "personalized_agent" / "platform_layer" / "app_window.py").read_text(encoding="utf-8")
        for said in ('log.info("drawer window: shown (%s before), %s x %s px at x=%s, y=%s, %s (whole: %s high) - by %s"',
                     'log.info("drawer window: hidden - by %s", _callers())',
                     'log.info("drawer window: hidden with the panel (%s) - by %s"'):
            self.assertIn(said, source)
        desktop = (support.ROOT / "personalized_agent" / "ui" / "desktop.py").read_text(encoding="utf-8")
        self.assertIn("DesktopAgent._drawer_watch(self, app_window)", desktop, "on the panel's own beat")
        self.assertTrue(re.search(r'log\.info\("drawer window: shut asked by the page', desktop))


if __name__ == "__main__":
    unittest.main()
