"""A CARD'S PROJECT IN A SMALL PANEL OF ITS OWN (the user, 2026-11-26: "这种里面的project, 点击之后能不能弹出一个小panel里面是
project的description, 这样不用原地展开")."""

from __future__ import annotations

import unittest

import support  # noqa: F401

WEB = support.ROOT / "personalized_agent" / "api" / "web"


class TheProjectPopTests(unittest.TestCase):
    def test_pressed_it_opens_over_the_card_and_shuts_every_way(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn("if (button) { sideProjectPop(button); return; }", notes)
        self.assertIn('pop.id = "side-project-pop";', notes)
        self.assertIn("document.body.appendChild(pop);", notes, "over the card, not in it")
        self.assertIn("if (pop && !pop.contains(event.target)) sideProjectPopShut();", notes, "a press outside")
        self.assertIn('if (event.key === "Escape" && document.querySelector("#side-project-pop"))', notes)
        self.assertIn("sideProjectRead.set(id, md);", notes, "each project read once")
        self.assertNotIn("box.hidden = false;\n  button.classList.add(\"open\");", notes, "no longer opened in place")
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-project-pop { position: fixed;", css)
        self.assertIn("background: var(--panel); color: var(--ink);", css, "the panel's own colours, light or dark")
        # NOT HIDDEN with what the side panel's page does not show (the user, 2026-11-26: "我现在点这个链接没有弹出来project
        # description的panel呀" - made, and hidden by the page's own rule for what is put straight in its body).
        self.assertIn("html.notes-solo body > :not(#notes-page):not(#side-project-pop)", css)
        self.assertIn("body.notes-solo > :not(#notes-page):not(#side-project-pop)", css)
        self.assertIn("const z = Number(getComputedStyle(document.documentElement).zoom) || 1;", notes, "placed by the zoom")
        # MOVED BY ITS HEAD, OPENED WHERE IT WAS LAST (the user, 2026-11-26: "这个panel要能移动，并且上次关闭的位置记录，下次
        # 直接在那里打开").
        self.assertIn("sideProjectPopDrag(pop);", notes)
        self.assertIn("sideProjectPopKeep(pop);                         // where it was shut: where it opens next", notes)
        self.assertIn("const kept = sideProjectPopKept();", notes)
        self.assertIn("cursor: pointer; user-select: none; touch-action: none;", css)

    def test_a_hand_on_every_head_the_cross_only_while_it_is_moved(self) -> None:
        """The user, 2026-12-09: "你那些header只有在拖动的时候才会是十字，不然是手形"."""
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        app = (WEB / "app.js").read_text(encoding="utf-8")
        page = (WEB / "project_pop.html").read_text(encoding="utf-8")
        script = (WEB / "project_pop.js").read_text(encoding="utf-8")
        # The drawer's window.
        self.assertIn("html.side-drawer-page #side-visual .side-visual-head, html.side-drawer-page .side-handed-head "
                      "{ cursor: pointer; }", css)
        self.assertIn("body.side-drawer-moving, body.side-drawer-moving * { cursor: move !important; }", css)
        self.assertIn('document.body.classList.add("side-drawer-moving");', notes)
        self.assertIn("if (sideDrawerHeadHeld) sideDrawerHeadHeld.up = true;", notes, "let go: no cross after")
        # The project's, in its window and in the panel.
        self.assertIn(".side-project-pop-head { cursor: pointer;", page)
        self.assertIn("body.pop-moving, body.pop-moving * { cursor: move !important; }", page)
        self.assertIn('document.body.classList.add("pop-moving");', script)
        self.assertIn(".side-project-pop-head.moving { cursor: move; }", css)
        self.assertIn('head.classList.add("moving");', notes)
        # The work dialog's title.
        self.assertIn(".delegate:not(:modal) #delegate-title { cursor: pointer;", css)
        self.assertIn('title.classList.add("moving");', app)
        self.assertNotIn("head { cursor: move", css + page)


class AWindowOfItsOwnTests(unittest.TestCase):
    """2026-11-26: "那个panel允许拖到左边屏幕上" - in the panel's page it could go no further than the panel's edge. No
    window is made here: the window functions are stood in for."""

    def _desk(self, kept=None):
        from types import SimpleNamespace
        from personalized_agent.ui.desktop import DesktopAgent
        settings = {} if kept is None else {DesktopAgent.PROJECT_POP_AT: kept}
        return SimpleNamespace(
            config=SimpleNamespace(get=lambda key, default=None: settings.get(key, default),
                                   set=lambda key, value, internal=False: settings.__setitem__(key, value)),
            _notes_on_a_mac=lambda: False, _notes_titles=lambda: {"panel"}, PROJECT_POP_TITLE="pop",
            PROJECT_POP_PATH="/project_pop.html", PROJECT_POP_SIZE=(380, 460),
            PROJECT_POP_AT=DesktopAgent.PROJECT_POP_AT), settings

    def test_shown_where_it_was_last_else_at_the_panels_left_and_its_place_kept(self) -> None:
        import sys
        from unittest import mock
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        if sys.platform != "win32":
            self.skipTest("its own window only on Windows")
        shown, already = [], []
        with mock.patch.object(app_window, "_windows_page", lambda titles, hidden=False: 7), \
                mock.patch.object(app_window, "on_a_screen", lambda box: box[0] >= 0), \
                mock.patch.object(app_window, "rect_titled",
                                  lambda titles: (1500, 40, 460, 1000) if "panel" in titles else (-1900, 300, 380, 460)), \
                mock.patch.object(app_window, "dpi_titled", lambda titles: 96), \
                mock.patch.object(app_window, "show_titled_at",
                                  lambda titles, owners, box: shown.append((box, set(owners))) or True), \
                mock.patch.object(app_window, "show_titled", lambda titles, on: True), \
                mock.patch.object(app_window, "shown_titled", lambda titles: bool(already)):
            desk, settings = self._desk()
            self.assertTrue(DesktopAgent.project_pop(desk, True, 120))
            self.assertEqual(shown[-1], ((1500 - 380 - 8, 40 + 120, 380, 460), set()),
                             "at the panel's left, by the name - owned by none: never over every window as the panel")
            desk, settings = self._desk([200, 300, 400, 500])
            self.assertTrue(DesktopAgent.project_pop(desk, True, 0))
            self.assertEqual(shown[-1], ((200, 300, 400, 500), set()), "where it was last")
            DesktopAgent.project_pop(desk, False)
            self.assertEqual(settings[DesktopAgent.PROJECT_POP_AT], [200, 300, 400, 500],
                             "a place off every screen is not kept")
            # Another project while it is shown: in the same window, where it stands - not moved back.
            already.append(1)
            count = len(shown)
            self.assertTrue(DesktopAgent.project_pop(desk, True, 0))
            self.assertEqual(shown[count:], [((-1900, 300, 380, 460), set())],
                             "brought to the front where it stands, not moved back (2026-12-09)")

    def test_its_page_moves_by_its_head_and_the_panel_asks_for_it_first(self) -> None:
        page = (WEB / "project_pop.html").read_text(encoding="utf-8")
        # Moved by its own code in the screen's own pixels - never pywebview's drag, which jumped it on a scaled screen
        # (the user, 2026-11-26: "我现在点击拖动他就会瞬移位置").
        self.assertNotIn("pywebview-drag-region", page)
        self.assertIn('id="pop-head"', page)
        self.assertIn("<title>Project - Personal Agent WaterMelon</title>", page, "the desktop finds it by its name")
        script = (WEB / "project_pop.js").read_text(encoding="utf-8")
        self.assertIn('new BroadcastChannel("side-project")', script)
        self.assertIn("body: JSON.stringify({ show: false })", script, "its × and Esc: hidden, its place kept")
        # A PRESS ONLY SAYS SO - THE DESKTOP FOLLOWS THE POINTER (the user, 2026-11-26: "resize应该是中轴线左右两边都有一些余量").
        self.assertIn('body: JSON.stringify({ which: "project", sides }) }', script)
        self.assertIn('pressed("move");', script)
        self.assertIn("pressed(edge.dataset.popEdge);", script)
        # SIZED BY ITS EDGES, ITS WORDS ZOOMED (the user, 2026-11-26: "你的panel要支持缩放，鼠标拖动改变size之类的").
        self.assertEqual(page.count('class="pop-edge" data-pop-edge='), 8, "four edges and four corners")
        self.assertIn('const ZOOM_KEY = "project-pop-zoom", ZOOM_LEAST = 0.6, ZOOM_MOST = 2.0;', script)
        self.assertNotIn('id="pop-smaller"', page, "no −/+ (the user, 2026-11-26: \"不需要 + - 按钮\")")
        self.assertIn('window.addEventListener("wheel"', script, "Ctrl with the wheel")
        # ITS NAME ONCE, ITS FIELDS PICKED OUT (the user, 2026-11-26: "你的输出structured item 能不能高亮 ... 你的标题显示了两次").
        self.assertIn('title.textContent = words("Project details");', script)
        self.assertIn('<div class="pop-row"><span class="pop-key">', script)
        self.assertIn(".pop-key { color: var(--accent); font-weight: 600;", page)
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('if (!document.querySelector("#side-project-pop") && await sideProjectInWindow(button, id, name0)) return;',
                      notes)
        routes = (support.ROOT / "personalized_agent" / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('@route("POST", "/api/side/project_pop")', routes)


class TheWindowMovedTests(unittest.TestCase):
    def test_moved_where_asked_and_where_it_is_said(self) -> None:
        from types import SimpleNamespace
        from unittest import mock
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        moved = []
        desk = SimpleNamespace(PROJECT_POP_TITLE="pop")
        with mock.patch.object(app_window, "move_titled", lambda titles, x, y: moved.append((x, y)) or True),                 mock.patch.object(app_window, "rect_titled", lambda titles: (-1800, 300, 570, 690)):
            self.assertEqual(DesktopAgent.project_pop_move(desk), (-1800, 300, 570, 690), "where it is: nothing moved")
            self.assertEqual(moved, [])
            DesktopAgent.project_pop_move(desk, -1500, 420)
            self.assertEqual(moved, [(-1500, 420)], "onto the screen at the left too")
        sized = []
        desk = SimpleNamespace(PROJECT_POP_TITLE="pop", PROJECT_POP_LEAST=DesktopAgent.PROJECT_POP_LEAST)
        with mock.patch.object(app_window, "move_titled", lambda titles, x, y, w=None, h=None: sized.append((x, y, w, h))),                 mock.patch.object(app_window, "dpi_titled", lambda titles: 144),                 mock.patch.object(app_window, "rect_titled", lambda titles: (0, 0, 600, 700)):
            DesktopAgent.project_pop_move(desk, 10, 20, 900, 1000)
            DesktopAgent.project_pop_move(desk, 10, 20, 50, 40)
        self.assertEqual(sized, [(10, 20, 900, 1000), (10, 20, 360, 240)], "never smaller than its least, at its scale")


class EdgesOnBothSidesOfTheLineTests(unittest.TestCase):
    """2026-11-26: "这个work panel也要可以鼠标resize" - "resize应该是中轴线左右两边都有一些余量" - "包括你刚刚那个project
    detail panel也要有". No window is made here."""

    def test_where_a_window_comes_to(self) -> None:
        from personalized_agent.platform_layer.app_window import sized_box
        rect = (100, 200, 500, 700)
        self.assertEqual(sized_box(rect, "move", 30, -20, 240, 160), (130, 180, 400, 500))
        self.assertEqual(sized_box(rect, "w", 30, -20, 240, 160), (130, 200, 370, 500), "its left edge alone")
        self.assertEqual(sized_box(rect, "se", 30, -20, 240, 160), (100, 200, 430, 480))
        self.assertEqual(sized_box(rect, "nw", 30, -20, 240, 160), (130, 180, 370, 520))
        self.assertEqual(sized_box(rect, "w", 390, 0, 240, 160), (260, 200, 240, 500), "never narrower than its least")

    def test_which_presses_are_followed_and_the_drawers_width_kept(self) -> None:
        from types import SimpleNamespace
        from unittest import mock
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        followed, settings = [], {}
        desk = SimpleNamespace(PROJECT_POP_TITLE="pop", PROJECT_POP_LEAST=(240, 160), DRAWER_TITLE="drawer",
                               DRAWER_LEAST=DesktopAgent.DRAWER_LEAST, DRAWER_WIDTH=DesktopAgent.DRAWER_WIDTH,
                               DRAWER_AT=DesktopAgent.DRAWER_AT, DRAWER_SMALL_HEIGHT=DesktopAgent.DRAWER_SMALL_HEIGHT,
                               config=SimpleNamespace(set=lambda key, value, internal=False: settings.__setitem__(key, value)))

        def drag(titles, sides, least, let_go=None, strips=None, outside=0):
            followed.append((sorted(titles)[0], sides))
            self.assertEqual(outside, DesktopAgent.WINDOW_EDGE_OUTSIDE, "its strips taken along")
            if let_go:
                let_go((100, 0, 900, 1200))
            return True
        with mock.patch.object(app_window, "drag_edges_titled", drag), \
                mock.patch.object(app_window, "dpi_titled", lambda titles: 144):
            self.assertTrue(DesktopAgent.window_drag(desk, "project", "move"))
            self.assertTrue(DesktopAgent.window_drag(desk, "project", "se"))
            self.assertFalse(DesktopAgent.window_drag(desk, "project", "x"))
            # FLOATING (the user, 2026-12-09: "你可以把那些弹出框都变成浮动的，不一定和侧边栏在一起"): moved, any edge.
            kept = dict(app_window._DRAWER_SIZE)
            self.addCleanup(lambda: app_window._DRAWER_SIZE.update(kept))
            app_window._DRAWER_SIZE.update(mode="full", box=None)
            self.assertTrue(DesktopAgent.window_drag(desk, "drawer", "w"))
            self.assertTrue(DesktopAgent.window_drag(desk, "drawer", "e"))
            self.assertTrue(DesktopAgent.window_drag(desk, "drawer", "move"))
            self.assertTrue(DesktopAgent.window_drag(desk, "drawer", "se"))
            # Its upper edge too (the user, 2026-12-12: "这些progress panel 什么的，上界也是允许resize的").
            self.assertTrue(DesktopAgent.window_drag(desk, "drawer", "n"))
            self.assertFalse(DesktopAgent.window_drag(desk, "drawer", "x"))
            app_window._DRAWER_SIZE["mode"] = "bar"
            self.assertFalse(DesktopAgent.window_drag(desk, "drawer", "s"), "its head alone: no taller by its edges")
            self.assertFalse(DesktopAgent.window_drag(desk, "drawer", "n"))
            self.assertTrue(DesktopAgent.window_drag(desk, "drawer", "e"), "but wider")
        self.assertEqual(followed, [("pop", "move"), ("pop", "se"), ("drawer", "w"), ("drawer", "e"), ("drawer", "move"),
                                    ("drawer", "se"), ("drawer", "n"), ("drawer", "e")])
        notes = (support.ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        css = (support.ROOT / "personalized_agent" / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        boot = notes[notes.index("function sideDrawerPageBoot("):notes.index("// SHOWN WITH NOTHING IN IT")]
        self.assertIn('api.post("/api/side/window_drag", { which: "drawer", sides: "n" })', boot, "the page's upper edge")
        self.assertIn(".side-drawer-edge.side-drawer-edge-n { bottom: auto; right: 0; width: auto; height: 5px; cursor: ns-resize; }", css)
        self.assertIn("body.side-drawer-bar .side-drawer-edge.side-drawer-edge-n { display: none; }", css)
        self.assertEqual(settings[DesktopAgent.DRAWER_WIDTH], 600, "its width kept at 96 dpi")
        self.assertEqual(settings[DesktopAgent.DRAWER_AT], [100, 0, 900, 1200], "where it was left, as tall as it was whole")
        self.assertFalse(app_window._DRAWER_SIZE["dragging"])
        # Its head only pressed (2026-12-11): nothing kept, and no longer held.
        settings.clear()
        with mock.patch.object(app_window, "drag_edges_titled", lambda *a, **k: a[3](None) or True):
            self.assertTrue(DesktopAgent.window_drag(desk, "drawer", "move"))
        self.assertEqual(settings, {})
        self.assertFalse(app_window._DRAWER_SIZE["dragging"])

    def test_the_strips_move_in_the_same_step_as_the_window(self) -> None:
        """2026-11-26: "窗口外侧的细条每 0.3 秒跟一次窗口位置 ... 这个好像不行吧"."""
        from personalized_agent.platform_layer.app_window import strip_boxes
        boxes = strip_boxes((100, 200, 400, 500), 6)
        self.assertEqual(boxes["w"], (94, 200, 6, 500))
        self.assertEqual(boxes["e"], (500, 200, 6, 500))
        self.assertEqual(boxes["n"], (94, 194, 412, 6), "over the corners")
        self.assertEqual(boxes["s"], (94, 700, 412, 6))
        source = (support.ROOT / "personalized_agent" / "platform_layer" / "app_window.py").read_text(encoding="utf-8")
        loop = source[source.index("def drag_edges_titled("):source.index("def outside_strip_titled(")]
        self.assertIn("place_strips(box, strips or {}, max(2, round(outside * dpi / 96)))", loop, "in the drag's own step")
        desktop = (support.ROOT / "personalized_agent" / "ui" / "desktop.py").read_text(encoding="utf-8")
        self.assertIn("DesktopAgent._strips_now(self)                 # its edges' strips beside it at once", desktop)
        self.assertIn("DesktopAgent._strips_now(self)                 # its edge's strip beside it at once", desktop)

    def test_each_drawer_s_place_and_size_its_own(self) -> None:
        """The user, 2026-12-11: "要注意work, calender这些panel, 每个打开的大小和位置都是单独保存的" - one window for them all, the
        place of each kept apart. No window is opened here."""
        import sys
        from types import SimpleNamespace
        from unittest import mock
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        if sys.platform != "win32":
            self.skipTest("its own window only on Windows")
        before = dict(app_window._DRAWER_SIZE)
        self.addCleanup(lambda: app_window._DRAWER_SIZE.update(before))
        app_window._DRAWER_SIZE.update(mode="full", box=None, which="", dragging=False)
        settings = {DesktopAgent.DRAWER_AT: [10, 20, 600, 700]}        # from before each had its own
        desk = SimpleNamespace(
            _notes_on_a_mac=lambda: False, _notes_titles=lambda: {"panel"}, DRAWER_TITLE="drawer", queue=mock.Mock(),
            DRAWER_LEAST=DesktopAgent.DRAWER_LEAST, DRAWER_WIDTH=DesktopAgent.DRAWER_WIDTH,
            DRAWER_AT=DesktopAgent.DRAWER_AT, DRAWER_SMALL_HEIGHT=DesktopAgent.DRAWER_SMALL_HEIGHT,
            config=SimpleNamespace(get=lambda key, default=None: settings.get(key, default),
                                   set=lambda key, value, internal=False: settings.__setitem__(key, value)))
        on, stood, pulled = [False], [], []

        def place(_titles, _drawer, _width):
            on[0] = True
            stood.append((app_window._DRAWER_SIZE["which"], app_window._DRAWER_SIZE["mode"],
                          app_window._DRAWER_SIZE["box"]))
            return True

        def drag(to):
            pulled[:] = [to]
            self.assertTrue(DesktopAgent.window_drag(desk, "drawer", "se"))
        with mock.patch.object(app_window, "_windows_page", lambda titles, hidden=False: 9 if hidden or on[0] else None), \
                mock.patch.object(app_window, "drawer_apart_titled", place), \
                mock.patch.object(app_window, "drawer_apart_size_titled", return_value=True) as sized, \
                mock.patch.object(app_window, "dpi_titled", lambda titles: 96), \
                mock.patch.object(app_window, "drag_edges_titled", lambda t, s, least, let_go, **_more:
                                  let_go(pulled[0]) or True):
            DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "ongoing")
            self.assertEqual(stood[-1], ("ongoing", "full", (10, 20, 600, 700)), "where they all stood, at first")
            drag((100, 100, 900, 800))
            # What was handed over, opened from a card of it: there too, till it is moved itself.
            DesktopAgent.drawer_size_notes_panel(desk, "full", "handed")
            self.assertEqual(stood[-1], ("handed", "full", (100, 100, 900, 800)))
            drag((200, 50, 1000, 900))
            # Another drawer in the window shown: its own place, its head alone as it was itself left.
            DesktopAgent.drawer_size_notes_panel(desk, "bar", "calendar")
            self.assertEqual(stood[-1], ("calendar", "bar", (10, 20, 600, 700)))
            app_window._DRAWER_SIZE["mode"] = "full"
            drag((300, 300, 500, 400))
            DesktopAgent.drawer_size_notes_panel(desk, "full", "ongoing")
            self.assertEqual(stood[-1], ("ongoing", "full", (100, 100, 900, 800)), "untouched by the others'")
            # Its head pressed, the same drawer in it: sized where it stands, not taken anywhere.
            places = len(stood)
            DesktopAgent.drawer_size_notes_panel(desk, "bar", "ongoing")
            self.assertEqual(len(stood), places)
            sized.assert_called_once()
            on[0] = False
            DesktopAgent.drawer_size_notes_panel(desk, "full", "handed")
            self.assertEqual(len(stood), places, "its window hidden: not shown by its page alone")
            DesktopAgent.drawer_apart_notes_panel(desk, 600, "full", "handed")
            self.assertEqual(stood[-1], ("handed", "full", (200, 50, 1000, 900)))
        self.assertEqual(settings[DesktopAgent.DRAWER_PLACES], {
            "ongoing": [100, 100, 900, 800], "handed": [200, 50, 1000, 900], "calendar": [300, 300, 500, 400]})
        self.assertEqual(settings[DesktopAgent.DRAWER_AT], [10, 20, 600, 700])

    def test_each_drawer_s_head_alone_or_whole_its_own_in_the_page(self) -> None:
        import json
        import shutil
        import subprocess
        if not shutil.which("node"):
            self.skipTest("no node here")
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        part = notes[notes.index("const SIDE_DRAWER_SIZES = "):notes.index("/* ITS HEAD HELD AND MOVED")]
        script = """
const kept = new Map(), posts = [];
const localStorage = { getItem: (k) => kept.has(k) ? kept.get(k) : null, setItem: (k, v) => kept.set(k, v) };
const list = { toggle() {} };
const document = { body: { classList: list }, querySelector: () => null, querySelectorAll: () => [] };
const $ = () => null, sideWords = (s) => s, SIDE_DRAWER_PAGE = true;
const api = { post: async (path, body) => { posts.push(body); } };
let sideDrawerNow = "ongoing";
""" + part + """
const open = (which) => { sideDrawerNow = which; sideDrawerSizeSet(sideDrawerSizeKept(), false); };
open("ongoing"); open("ongoing"); sideDrawerSizeNext(); open("calendar"); open("ongoing");
process.stdout.write(JSON.stringify(posts));"""
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual([(one["which"], one["size"]) for one in json.loads(ran.stdout)],
                         [("ongoing", "full"), ("ongoing", "bar"), ("calendar", "full"), ("ongoing", "bar")])

    def test_the_drawer_opens_as_wide_as_it_was_left(self) -> None:
        import sys
        from types import SimpleNamespace
        from unittest import mock
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        if sys.platform != "win32":
            self.skipTest("its own window only on Windows")
        asked = []
        desk = SimpleNamespace(_notes_on_a_mac=lambda: False, _notes_titles=lambda: {"panel"}, DRAWER_TITLE="drawer",
                               DRAWER_WIDTH=DesktopAgent.DRAWER_WIDTH, DRAWER_LEAST=DesktopAgent.DRAWER_LEAST,
                               config=SimpleNamespace(get=lambda key, default=None: 720 if key == DesktopAgent.DRAWER_WIDTH
                                                      else default))
        with mock.patch.object(app_window, "_windows_page", lambda titles, hidden=False: 9), \
                mock.patch.object(app_window, "drawer_apart_titled", lambda t, d, width: asked.append(width) or True):
            self.assertTrue(DesktopAgent.drawer_apart_notes_panel(desk, 600))
        self.assertEqual(asked, [720])

    def test_the_pages_and_the_strips(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('api.post("/api/side/window_drag", { which: "drawer", sides: "w" })', notes)
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn(":not(#side-project-pop):not(.side-drawer-edge)", css, "the drawer's edge not hidden by the page")
        # Nor by the drawer's own page (the user, 2026-11-26: "好像只有外侧的，没有内侧的了").
        self.assertIn("html.side-drawer-page body > :not(#side-visual):not(.side-drawer-edge)", css)
        desktop = (support.ROOT / "personalized_agent" / "ui" / "desktop.py").read_text(encoding="utf-8")
        self.assertIn("DesktopAgent._window_edge_strips(self)", desktop, "kept on the panel's own beat")
        self.assertIn('wanted = [("project", side, {self.PROJECT_POP_TITLE}) for side in "nsew"]', desktop)


class TheInstructionsOnlyInTheSidePanelTests(unittest.TestCase):
    """2026-11-26: "这个test不是早就没用了，为什么还没删掉" - "这个窗口我都不用了": the card on the desktop is gone; what was
    handed over always opens in the side panel, the panel brought out first when it is away. No window is made here."""

    def test_told_to_the_side_panel_and_the_panel_opened_first(self) -> None:
        from types import SimpleNamespace
        from personalized_agent.ui.desktop import DesktopAgent
        told, opened, later = [], [], []
        db = SimpleNamespace(query_one=lambda sql, args: None)
        side = SimpleNamespace(tell=lambda kind, **said: told.append((kind, said)))
        desk = SimpleNamespace(app=SimpleNamespace(side_events=side, db=db), _side_tab_on=False,
                               _notes_open_now=lambda: False, open_notifications=lambda: opened.append(1),
                               root=SimpleNamespace(after=lambda ms, call: later.append((ms, call))),
                               HANDED_AFTER_OPEN_MS=DesktopAgent.HANDED_AFTER_OPEN_MS)
        DesktopAgent._show_handed_note(desk, {"title": "Reply to the harbour office", "run": "run_h", "n": 0})
        self.assertEqual(opened, [1], "the panel brought out")
        self.assertEqual(told, [], "told once its page is up")
        later[0][1]()
        self.assertEqual(told[0][0], "handed")
        self.assertEqual(told[0][1]["note"]["title"], "Reply to the harbour office")
        # The panel on the screen already: told at once, nothing opened.
        told.clear()
        desk._notes_open_now = lambda: True
        DesktopAgent._show_handed_note(desk, {"title": "Again"})
        self.assertEqual(told[0][1]["note"]["title"], "Again")
        self.assertFalse((support.ROOT / "personalized_agent" / "ui" / "handed_note.py").exists(), "the card is gone")


if __name__ == "__main__":
    unittest.main()
