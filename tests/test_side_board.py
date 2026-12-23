"""What was kept of the small screen's tests when it went (2026-12-21): the screenshot's cut-out (ui/snip.py, Ctrl+Alt+A
shares it), the keys put in the chat's box when the panel is opened, and the box growing with its words. Everything here
is made up."""

from __future__ import annotations

import unittest
from pathlib import Path

from support import ROOT

WEB = ROOT / "personalized_agent" / "api" / "web"


class APartOfTheScreenCutOutTests(unittest.TestCase):
    """2026-11-17: "能不能我点一个快捷键，我能把某个矩形框的内容拖到image里面" - the cut-out the screenshot uses."""

    def test_a_drag_marks_a_part_a_press_marks_none(self) -> None:
        from personalized_agent.ui import snip
        self.assertEqual(snip.box_of((40, 30), (10, 90), (100, 100)), (10, 30, 40, 90), "any way it is dragged")
        self.assertEqual(snip.box_of((97, 97), (500, 500), (100, 100)), None, "off the screen, too small within it")
        self.assertEqual(snip.box_of((80, 80), (500, 500), (200, 200)), (80, 80, 200, 200), "kept within the screen")
        self.assertIsNone(snip.box_of((5, 5), (8, 9), (100, 100)), "a press")
        self.assertEqual(snip.command(Path("o.png"))[-3:], ["-m", "personalized_agent.ui.snip", "o.png"])

    def test_the_part_marked_is_moved_by_a_drag_inside_it(self) -> None:
        """2026-12-02: "像微信截图一样，能够移动这个框" - its size kept, never past the screen's edge. No window opened."""
        import inspect
        from personalized_agent.ui import snip
        self.assertEqual(snip.shifted((10, 10, 50, 40), (20, 5), (100, 100)), (30, 15, 70, 45))
        self.assertEqual(snip.shifted((10, 10, 50, 40), (500, -30), (100, 100)), (60, 0, 100, 30), "kept on the screen")
        self.assertTrue(snip.inside((10, 10, 50, 40), 10, 40))
        self.assertFalse(snip.inside((10, 10, 50, 40), 51, 20))
        self.assertFalse(snip.inside(None, 1, 1))
        source = inspect.getsource(snip._Layers)
        self.assertIn('state["moving"] = (state["chosen"], grip, event.x, event.y)', source, "pressed inside: moved")
        # 2026-12-02: "加" - its edges and corners dragged too, the rest kept, never smaller than LEAST
        box = (10, 10, 60, 50)
        self.assertEqual([snip.grip_of(box, *at) for at in ((10, 10), (35, 50), (61, 30), (35, 30), (90, 90))],
                         ["nw", "s", "e", "", ""])
        self.assertEqual(snip.changed(box, "se", (20, 30), (100, 100)), (10, 10, 80, 80))
        self.assertEqual(snip.changed(box, "w", (100, 0), (100, 100)), (60 - snip.LEAST, 10, 60, 50), "never too small")
        self.assertEqual(snip.changed(box, "n", (0, -50), (100, 100)), (10, 0, 60, 50), "never past the screen")
        self.assertEqual(snip.changed(box, "", (5, 5), (100, 100)), (15, 15, 65, 55), "no grip: moved whole")
        self.assertEqual(set(snip.GRIP_CURSOR), {"n", "s", "e", "w", "nw", "ne", "sw", "se"})
        # 2026-12-02: "我开始移动之后，旁边就不变灰了" - the screen as it was, pressed through the hole, never over the dimming
        self.assertIn("_never_active(self.under)", source)
        self.assertIn("0x08000000", inspect.getsource(snip._never_active))
        self.assertIn("if event.widget is self.ground and state.get(\"frozen\"):", source)
        self.assertIn("self.mask.after(1, self.in_order)", source)
        # 2026-12-02: "我拖拉的时候屏幕的暗色会闪" - pressed on a lid of its own, the screen as it was never lifted
        self.assertIn("self.lid = lid = window(LID_ALPHA)", source)
        self.assertLess(snip.LID_ALPHA, 0.05)
        self.assertEqual(source.count("self.lid_show(box)"), 2, "after a part marked and after it is moved or sized")
        # 2026-12-02: "有的时候我按下快捷键了，鼠标自动是resize的那个箭头" - each shot begins with the cross
        self.assertIn('for canvas in (self.veil, self.ground, self.lid_canvas):\n            canvas.configure(cursor="crosshair")',
                      source)
        in_order = inspect.getsource(snip._Layers.in_order)
        self.assertNotIn("self.under.lift()", in_order)
        self.assertIn('state["box"] = state["chosen"] = box             # still taken only by its tick', source)
        self.assertIn('"fleur"', source, "the pointer to move it, over it")


class OneButtonAndTheModelToldTests(unittest.TestCase):

    def test_opened_by_the_user_the_keys_are_in_the_box_not_on_the_search(self) -> None:
        """2026-11-17: "第一次按钮expand, 焦点会在search上(search按钮显示文字)" - activated, the page's first button had
        the keys."""
        import inspect
        from personalized_agent.ui.desktop import DesktopAgent
        opened = inspect.getsource(DesktopAgent.open_notifications)
        self.assertIn("by_user = not (quietly or at_start)", opened)
        self.assertIn("focus=by_user", opened)
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        # The keys to the chat's box - or, the Play view open, to the world (sideKeysHome, 2026-11-18).
        # 2026-11-20: "打开sidebar之后焦点自动回到Play上" - any of the head's buttons, not the search's only.
        self.assertIn('(now.closest && now.closest(".side-head-buttons"))) sideKeysHome();', notes)
        home = notes[notes.index("function sideKeysHome()"):notes.index("function sideKept()")]
        self.assertIn('(world || $("#side-input"))?.focus', home)


class TheInputGrowsWithItsWords(unittest.TestCase):
    def test_no_grip_its_height_follows_its_words(self) -> None:
        """2026-11-23: "不需要支持手动拉伸，根据长度自动缩放就行了"."""
        web = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
        self.assertNotIn("side-input-grip", (web / "notes.html").read_text(encoding="utf-8"))
        self.assertNotIn("side-input-grip", (web / "styles.css").read_text(encoding="utf-8"))
        notes = (web / "notes.js").read_text(encoding="utf-8")
        self.assertNotIn("sideInputGrip", notes)
        self.assertIn("const want = Math.max(SIDE_INPUT.least, Math.min(box.scrollHeight, SIDE_INPUT.grows));", notes)


if __name__ == "__main__":
    unittest.main()
