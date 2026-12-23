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
    def test_the_button_in_the_rail_above_the_main_panel_asks_for_the_window(self) -> None:
        # IN THE ROW OF BUTTONS ON THE LEFT, ABOVE MAIN PANEL (the user, 2026-12-13: "chat按钮放到左上一堆按钮的地位，放在
        # panel按钮的上面") - its place above the box is the notifications' watermelon's.
        html = (WEB / "notes.html").read_text(encoding="utf-8")
        self.assertNotIn('id="side-chat-pop"', html)
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        grip = notes[notes.index("function sideGrip() {"):notes.index('away.addEventListener("click", async () => {')]
        self.assertIn('chatPop.id = "side-chat-pop";', grip)
        self.assertLess(grip.index("rail.appendChild(chatPop);"), grip.index("rail.appendChild(main);"), "above Main panel")
        # PRESSED AGAIN WHILE IT IS SEEN, PUT AWAY ("和work/calender 按钮一样 ... 再点一下会把chat消失").
        self.assertIn('api.post("/api/side/chat_pop", { toggle: true })', grip)
        self.assertLess(html.index('id="side-attach"'), html.index('id="side-notes-logo"'), "the watermelon where it stood")
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        # ABOVE THE BOX AT THE PANEL'S RIGHT, LEFT OF THE CHAT'S SCROLLBAR (the user, 2026-12-08: "还在输入框上面，只是不要像
        # 之前一样挡住右侧的拉动条") - as that button stood.
        self.assertIn("#side-compose .side-notes-logo { position: absolute; right: var(--side-bar-w, 12px); "
                      "bottom: calc(100% + 8px);", css)
        # the bar's width measured on a scroller of the chat's own class, always scrolling, in the drawn page
        measure = notes.split("function sideBarWidth() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('probe.className = "notes-scroll";', measure)
        self.assertIn("overflow-y:scroll", measure)
        self.assertIn('document.getElementById("notes-page")', measure)
        self.assertIn('setProperty("--side-bar-w"', measure)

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
        # ITS HEAD PRESSED: FOLDED TO IT, AND BACK ("点击Header只切换最小化, 最大化有一个专门按钮") - a press, not a drag.
        self.assertIn('api.post("/api/side/chat_pop_fold", { head_px: (head.getBoundingClientRect().bottom + 1) * ratio,', script)
        self.assertIn(".chat-pop-head:hover:not(:has(button:hover))", page, "over a button, only the button lit")
        # ITS LIST KEPT BESIDE THE CONVERSATION HOWEVER NARROW ("expand 侧边栏是一个可以一直保留的状态呀"): never the narrow
        # screen's drawer over the window and its ✕.
        self.assertIn('document.body.classList.contains("chat-pop")\n    ? { matches: false, addEventListener() {} }', nav)
        self.assertIn("body.chat-pop .chat-sidebar-backdrop { display: none; }", page)
        self.assertIn("body.chat-pop .chat-sidebar { position: relative;", page)
        # A WHOLE CONVERSATION DRAWN, THEN LAID OUT ONCE ("我现在chat点击一个历史的聊天，直接卡死": 1703 messages, laid out
        # again for each, 45 s).
        chat = (WEB / "chat.js").read_text(encoding="utf-8")
        self.assertIn("  chatDrawingWhole = true;\n  try { showConversationWhole(conversation); } finally { chatDrawingWhole = false; }", chat)
        self.assertIn("  if (chatDrawingWhole) return el;", chat)
        self.assertIn("function layoutFollowUps() {\n  if (chatDrawingWhole) return;", chat)
        # AN ANSWER'S QUICK REPLIES AS BUTTONS ("chat里的quick reply加载有问题"): its last line taken off, each one pressed sent.
        self.assertIn("if (role === \"assistant\") ({ words: text, replies } = chatRepliesOf(text));", chat)
        self.assertIn('$("#chat-form").requestSubmit();', chat)
        # ASKED FOR AS THE SIDE PANEL'S ARE ("和侧栏一样").
        routes = (ROOT / "personalized_agent" / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn("mentions, front=front + _replies_note, seen=seen)", routes)
        self.assertIn(".chat-quick-replies { display: flex;", (WEB / "styles.css").read_text(encoding="utf-8"))
        self.assertIn("Math.abs(event.screenX - was.x) > 4", script)
        # AS LARGE AS THE SCREEN: ITS OWN BUTTON.
        self.assertIn('id="chat-pop-max"', page)
        self.assertLess(page.index('id="chat-pop-max"'), page.index('id="chat-pop-close"'))
        self.assertIn('max.addEventListener("click", () => {\n    api.post("/api/side/chat_pop_max", {})', script)
        self.assertIn("body.chat-pop-folded .pop-edge { display: none; }", page)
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

    def test_its_button_puts_it_away_when_seen_and_shows_it_when_not(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui import desktop as desktop_module
        from personalized_agent.ui.desktop import DesktopAgent
        desk, _settings, _opened, _made = self._desk()
        asked = []
        sight = {"why": ""}
        with mock.patch.object(desktop_module.sys, "platform", "win32"), \
                mock.patch.object(app_window, "in_sight_titled", lambda titles: sight["why"]), \
                mock.patch.object(DesktopAgent, "chat_pop", lambda self, show: asked.append(show) or True):
            self.assertEqual(DesktopAgent.chat_pop_toggle(desk), "hidden")
            for why in ("under Firefox", "minimized", "not shown"):
                sight["why"] = why
                self.assertEqual(DesktopAgent.chat_pop_toggle(desk), "shown", why)
        self.assertEqual(asked, [False, True, True, True])

    def test_its_head_pressed_folded_to_it_and_opened_where_it_is(self) -> None:
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        at = {"box": (100, 200, 760, 620)}
        desk = SimpleNamespace(CHAT_POP_TITLE="chat")
        with mock.patch.object(app_window, "rect_titled", lambda titles: at["box"]), \
                mock.patch.object(app_window, "work_area_titled", lambda titles: (0, 0, 1920, 1040)), \
                mock.patch.object(app_window, "dpi_titled", lambda titles: 144), \
                mock.patch.object(app_window, "move_titled", lambda titles, x, y, w=None, h=None: at.update(box=(x, y, w, h)) or True), \
                mock.patch.object(DesktopAgent, "_strips_now", lambda self: None):
            self.assertTrue(DesktopAgent.chat_pop_fold(desk, 54, 612))
            self.assertEqual(at["box"], (100, 200, 760, 62), "its head alone, as drawn, and the window's frame under it")
            self.assertFalse(DesktopAgent.window_drag(desk, "chat", "s"), "folded: not sized by its edges")
            at["box"] = (300, 900, 760, 62)                   # moved while folded
            self.assertFalse(DesktopAgent.chat_pop_fold(desk, 54, 37))
            self.assertEqual(at["box"], (300, 420, 760, 620), "opened where it was moved to, inside its screen")
            # Folded, then made as large as the screen by its button - and back as large as it was before it was folded.
            self.assertTrue(DesktopAgent.chat_pop_fold(desk, 54, 612))
            self.assertTrue(DesktopAgent.chat_pop_max(desk))
            self.assertEqual(at["box"], (0, 0, 1920, 1040))
            self.assertFalse(DesktopAgent.chat_pop_max(desk))
            self.assertEqual(at["box"], (300, 420, 760, 620))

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

    def test_on_a_mac_its_button_goes_by_whether_it_is_seen_not_by_the_keys(self) -> None:
        """The user, 2026-12-19: "mac上chat panel打开之后再点不会关闭" - the side panel's button pressed has the keys, so the
        chat's window was never "in front": seen is what counts - put away; hidden, in the Dock or covered, shown."""
        from personalized_agent.ui import desktop as desktop_module, mac_panel
        from personalized_agent.ui.desktop import DesktopAgent

        class Window:
            def __init__(self, visible=True, small=False, seen=2, key=False):
                self.visible, self.small, self.seen, self.key = visible, small, seen, key

            def title(self): return "chat"
            def isVisible(self): return self.visible
            def isMiniaturized(self): return self.small
            def occlusionState(self): return self.seen
            def isKeyWindow(self): return self.key
        for window, seen in ((Window(), True), (Window(visible=False), False), (Window(small=True), False),
                             (Window(seen=0), False)):
            with mock.patch.object(mac_panel, "_open", [(window,)]):
                self.assertEqual(mac_panel.panel_in_sight("chat"), seen)
        asked = []
        desk = SimpleNamespace(CHAT_POP_TITLE="chat", _notes_on_a_mac=lambda: True, _on_main=lambda what: what())
        for in_sight, said in ((True, "hidden"), (False, "shown")):
            with mock.patch.object(desktop_module.sys, "platform", "darwin"), \
                    mock.patch.object(mac_panel, "panel_in_sight", lambda title, s=in_sight: s), \
                    mock.patch.object(DesktopAgent, "_chat_pop_mac", lambda self, show: asked.append(show) or True):
                self.assertEqual(DesktopAgent.chat_pop_toggle(desk), said)
        self.assertEqual(asked, [False, True])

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
