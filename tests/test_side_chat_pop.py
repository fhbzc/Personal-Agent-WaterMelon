"""A CHAT IN A WINDOW OF ITS OWN (the user, 2026-12-06: "这个地方加一个按钮，点击后展开chat" - "在+那个上面的位置，加一个
按钮打开chat" - "在screen上打开chat ... 就是单独的chat panel" - "一个新的、分开的对话"). No window is made here: the window
functions are stood in for."""

from __future__ import annotations

import re
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import ROOT

WEB = support.ROOT / "personalized_agent" / "api" / "web"


class TheButtonAndThePageTests(unittest.TestCase):
    def test_the_button_above_the_plus_asks_for_the_window(self) -> None:
        html = (WEB / "notes.html").read_text(encoding="utf-8")
        self.assertLess(html.index('id="side-attach"'), html.index('id="side-chat-pop"'), "beside the + in the box's form")
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('api.post("/api/side/chat_pop", { show: true })', notes)
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        # A TAB ABOVE THE BOX AT THE PANEL'S RIGHT, LEFT OF THE CHAT'S SCROLLBAR (the user, 2026-12-08: "这个框能不能放在
        # side panel的右边" - "还在输入框上面，只是不要像之前一样挡住右侧的拉动条").
        self.assertIn("#side-compose .side-chat-pop { position: absolute; right: var(--side-bar-w, 12px); "
                      "bottom: calc(100% + 8px);", css)
        self.assertIn("border-radius: 12px 0 0 12px;", css)
        # the bar's width measured on a scroller of the chat's own class, always scrolling, in the drawn page
        measure = notes.split("function sideBarWidth() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('probe.className = "notes-scroll";', measure)
        self.assertIn("overflow-y:scroll", measure)
        self.assertIn('document.getElementById("notes-page")', measure)
        self.assertIn('setProperty("--side-bar-w"', measure)
        self.assertIn("sideBarWidth();", notes.split('$("#side-chat-pop")?.addEventListener', 1)[1][:300])

    def test_its_page_a_new_conversation_its_sessions_beside_it_found_by_its_title(self) -> None:
        from personalized_agent.ui.desktop import DesktopAgent
        page = (WEB / "chat_pop.html").read_text(encoding="utf-8")
        self.assertEqual(re.search(r"<title>(.*?)</title>", page).group(1), DesktopAgent.CHAT_POP_TITLE)
        self.assertEqual(DesktopAgent.CHAT_POP_PATH, "/chat_pop.html")
        self.assertIn('<script src="/chat.js"></script>', page)
        # ITS SESSIONS ON THE RIGHT (the user, 2026-12-06: "我的意思是不同的session").
        self.assertLess(page.index('<script src="/chat-navigation.js"></script>'), page.index('<script src="/chat.js"></script>'))
        # ON THE LEFT, AS THE CHAT TAB'S ("conversations 在左边").
        self.assertNotIn("grid-column: 2", page)
        self.assertLess(page.index("data-chat-sidebar-open"), page.index("<span data-chat-title>"))
        # ONLY THE CHATS ("不要topics 和chat, 就只有chat"): every conversation in one list.
        self.assertIn('<body class="chat-pop" data-chat-list="flat">', page)
        nav = (WEB / "chat-navigation.js").read_text(encoding="utf-8")
        self.assertIn("historyRows(list, pinnedFirst(chatSearched(state.conversations))", nav)
        # A HAND OVER ITS HEAD, THE CROSS ONLY WHILE IT MOVES.
        self.assertIn("cursor: pointer;", page.split(".chat-pop-head {", 1)[1].split("}", 1)[0])
        self.assertIn("body.chat-pop-moving, body.chat-pop-moving * { cursor: move !important; }", page)
        script = (WEB / "chat_pop.js").read_text(encoding="utf-8")
        self.assertIn("window.createChat({ api, toast });", script)
        self.assertIn('api.post("/api/side/chat_pop", { show: false })', script, "hidden, its conversation kept")
        self.assertIn('{ which: "chat", sides }', script, "moved and sized as the project's window")
        self.assertIn("if (chat) chat.activate();", script, "its list of sessions")
        # ITS HEAD PRESSED: AS LARGE AS THE SCREEN, AND BACK ("这个chat 的header点击可以最大化/最小化") - a press, not a drag.
        self.assertIn('api.post("/api/side/chat_pop_max", {})', script)
        self.assertIn("Math.abs(event.screenX - was.x) > 4", script)
        # THE + AND SEND AS TALL AS THE BOX (the user, 2026-12-06: "你这个+ 和输入框的高度也不一致").
        self.assertIn('form.style.setProperty("--chat-row"', (WEB / "chat.js").read_text(encoding="utf-8"))
        self.assertIn("#chat-form > button { box-sizing: border-box; height: var(--chat-row, auto);",
                      (WEB / "styles.css").read_text(encoding="utf-8"))


class TheRouteTests(unittest.TestCase):
    def test_shown_and_hidden_through_the_desktop(self) -> None:
        from support import TemporaryAgent
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        from personalized_agent.api.routes import build_routes
        asked = []
        agent.app.chat_pop = lambda show: asked.append(show) or True
        routes = build_routes(agent.app)

        class _Request(dict):
            headers: dict = {}
        self.assertEqual(routes[("POST", "/api/side/chat_pop")](_Request(show=True)), {"shown": True})
        self.assertEqual(routes[("POST", "/api/side/chat_pop")](_Request(show=False)), {"hidden": True})
        self.assertEqual(asked, [True, False])


class AWindowOfItsOwnTests(unittest.TestCase):

    def _desk(self, kept=None, host=True):
        from personalized_agent.ui.desktop import DesktopAgent
        settings = {} if kept is None else {DesktopAgent.CHAT_POP_AT: kept}
        opened, made = [], []
        desk = SimpleNamespace(
            config=SimpleNamespace(get=lambda key, default=None: settings.get(key, default),
                                   set=lambda key, value, internal=False: settings.__setitem__(key, value)),
            _notes_on_a_mac=lambda: False, _notes_titles=lambda: {"panel"},
            CHAT_POP_TITLE="chat", CHAT_POP_PATH="/chat_pop.html", CHAT_POP_SIZE=(440, 600),
            CHAT_POP_AT=DesktopAgent.CHAT_POP_AT, CHAT_POP_MAKING=0.5,
            panel_host=object() if host else None, open_url=opened.append,
            CHAT_POP_OS_PATH=DesktopAgent.CHAT_POP_OS_PATH)
        return desk, settings, opened, made

    def test_shown_where_it_was_last_else_at_the_panels_left_and_its_place_kept(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        if sys.platform != "win32":
            self.skipTest("its own window only on Windows")
        shown, owned = [], []
        with mock.patch.object(app_window, "_windows_page", lambda titles, hidden=False: 7), \
                mock.patch.object(app_window, "on_a_screen", lambda box: box[0] >= 0), \
                mock.patch.object(app_window, "rect_titled",
                                  lambda titles: (1500, 40, 460, 1000) if "panel" in titles else (-1900, 300, 440, 600)), \
                mock.patch.object(app_window, "dpi_titled", lambda titles: 96), \
                mock.patch.object(app_window, "show_titled_at",
                                  lambda titles, owners, box: owned.append(owners) or shown.append(box) or True), \
                mock.patch.object(app_window, "show_titled", lambda titles, on: True), \
                mock.patch.object(app_window, "shown_titled", lambda titles: False):
            desk, settings, _opened, _made = self._desk()
            self.assertTrue(DesktopAgent.chat_pop(desk, True))
            self.assertEqual(shown[-1], (1500 - 440 - 8, 40 + 1000 - 600 - 64, 440, 600), "left of the panel, near its foot")
            desk, settings, _opened, _made = self._desk([200, 300, 400, 500])
            self.assertTrue(DesktopAgent.chat_pop(desk, True))
            self.assertEqual(shown[-1], (200, 300, 400, 500), "where it was last")
            DesktopAgent.chat_pop(desk, False)
            self.assertEqual(settings[DesktopAgent.CHAT_POP_AT], [200, 300, 400, 500], "a place off every screen is not kept")
            # NEVER OVER EVERYTHING (the user, 2026-12-06: "这个chat好像是固定置顶的一样"): owned by none, not the side panel
            self.assertEqual(owned, [set(), set()])
            # ON THE TASKBAR (the user, 2026-12-06: "任务栏有自己的图标"): a window owned by none an application's window
            shown_at = (ROOT / "personalized_agent" / "platform_layer" / "app_window.py").read_text(encoding="utf-8")
            self.assertIn("wanted = (style | 0x00040000) & ~0x00000080", shown_at)
        with mock.patch.object(app_window, "shown_titled", lambda titles: True), \
                mock.patch.object(app_window, "rect_titled", lambda titles: (50, 60, 760, 620)), \
                mock.patch.object(app_window, "show_titled_at",
                                  lambda titles, owners, box: owned.append(owners) or shown.append(box) or True):
            desk, _settings, _opened, _made = self._desk()
            self.assertTrue(DesktopAgent.chat_pop(desk, True))
            self.assertEqual((owned[-1], shown[-1]), (set(), (50, 60, 760, 620)), "shown already: to the front where it is")

    def test_made_the_first_time_then_shown(self) -> None:
        import time
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        if sys.platform != "win32":
            self.skipTest("its own window only on Windows")
        made, shown = [], []
        with mock.patch.object(app_window, "_windows_page", lambda titles, hidden=False: 7 if made else None), \
                mock.patch.object(app_window, "shown_titled", lambda titles: False), \
                mock.patch.object(app_window, "on_a_screen", lambda box: True), \
                mock.patch.object(app_window, "show_titled_at", lambda titles, owners, box: shown.append(box) or True), \
                mock.patch.object(DesktopAgent, "_prepare_window", lambda self, title, path, w, h: made.append((title, path))):
            desk, _settings, _opened, _made = self._desk([10, 20, 440, 600])
            self.assertTrue(DesktopAgent.chat_pop(desk, True), "on its way")
            self.assertEqual(made, [("chat", "/chat_pop.html")])
            for _ in range(40):
                if shown:
                    break
                time.sleep(0.05)
            self.assertEqual(shown, [(10, 20, 440, 600)])

    def test_with_no_window_of_its_own_the_page_in_the_browser(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        with mock.patch.object(app_window, "shown_titled", lambda titles: False):
            desk, _settings, opened, _made = self._desk(host=False)
            self.assertTrue(DesktopAgent.chat_pop(desk, True))
            self.assertEqual(opened, ["/chat_pop.html?frame=os"], "a browser's tab: no head of its own")

    def test_its_head_pressed_as_large_as_the_screen_and_back(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        at = {"box": (100, 200, 760, 620)}
        desk = SimpleNamespace(CHAT_POP_TITLE="chat")
        with mock.patch.object(app_window, "rect_titled", lambda titles: at["box"]), \
                mock.patch.object(app_window, "work_area_titled", lambda titles: (0, 0, 1920, 1040)), \
                mock.patch.object(app_window, "move_titled", lambda titles, x, y, w=None, h=None: at.update(box=(x, y, w, h)) or True), \
                mock.patch.object(DesktopAgent, "_strips_now", lambda self: None):
            self.assertTrue(DesktopAgent.chat_pop_max(desk))
            self.assertEqual(at["box"], (0, 0, 1920, 1040))
            self.assertFalse(DesktopAgent.chat_pop_max(desk))
            self.assertEqual(at["box"], (100, 200, 760, 620), "back where and as large as it was")

    def test_on_a_mac_a_window_of_its_own_put_away_and_brought_back(self) -> None:
        from personalized_agent.ui import desktop as desktop_module, mac_panel
        from personalized_agent.ui.desktop import DesktopAgent
        calls, queued = [], []
        desk = SimpleNamespace(CHAT_POP_TITLE="chat", CHAT_POP_SIZE=(760, 620), CHAT_POP_OS_PATH="/chat_pop.html?frame=os",
                               _notes_on_a_mac=lambda: True, queue=SimpleNamespace(put=queued.append),
                               app=SimpleNamespace(sign_in_url=lambda path: "http://127.0.0.1:1" + path),
                               open_url=lambda path: calls.append(("browser", path)))
        shown = {"made": False}
        with mock.patch.object(desktop_module.sys, "platform", "darwin"), \
                mock.patch.object(mac_panel, "show_panel", lambda title: shown["made"]), \
                mock.patch.object(mac_panel, "hide_panel", lambda title: calls.append(("hide", title)) or True), \
                mock.patch.object(mac_panel, "open_panel",
                                  lambda url, size, title, keeps=False: calls.append(("open", url, size, title, keeps))
                                  or shown.update(made=True) or True):
            self.assertTrue(DesktopAgent.chat_pop(desk, True))
            queued.pop()[1]()
            self.assertTrue(DesktopAgent.chat_pop(desk, True))
            queued.pop()[1]()
            self.assertTrue(DesktopAgent.chat_pop(desk, False))
            queued.pop()[1]()
        self.assertEqual(calls, [("open", "http://127.0.0.1:1/chat_pop.html?frame=os", (760, 620), "chat", True),
                                 ("hide", "chat")], "made once, then brought back; put away, not shut")
        page = (WEB / "chat_pop.html").read_text(encoding="utf-8")
        self.assertIn("body.chat-pop-os .chat-pop-head, body.chat-pop-os .pop-edge { display: none; }", page)

    def test_moved_and_sized_as_the_projects(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        asked = []
        desk = SimpleNamespace(PROJECT_POP_TITLE="pop", PROJECT_POP_LEAST=(240, 160), CHAT_POP_TITLE="chat",
                               CHAT_POP_LEAST=(280, 240))
        with mock.patch.object(app_window, "drag_edges_titled",
                               lambda titles, sides, least, *rest, **kw: asked.append((titles, sides, least)) or True), \
                mock.patch.object(DesktopAgent, "_strip_handles", lambda self, which: {}):
            self.assertTrue(DesktopAgent.window_drag(desk, "chat", "move"))
            self.assertTrue(DesktopAgent.window_drag(desk, "chat", "se"))
            self.assertFalse(DesktopAgent.window_drag(desk, "chat", "x"))
        self.assertEqual(asked, [({"chat"}, "move", (280, 240)), ({"chat"}, "se", (280, 240))])


if __name__ == "__main__":
    unittest.main()
