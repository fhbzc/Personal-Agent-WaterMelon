"""The screen marked up as on a slide (the user, 2026-11-22): the marks drawn onto the picture, said in words, kept as
the screen the agent sees for a while; the side panel's button opens it; the agent's pictures in the chat. No window is
opened here."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

import support  # noqa: F401

from personalized_agent.ui.annotate import marks_said, render

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"


class MarkupTests(unittest.TestCase):
    def test_the_marks_drawn_on_the_picture_at_its_own_size(self) -> None:
        from PIL import Image
        picture = Image.new("RGB", (200, 100), "#000000")
        marks = [{"tool": "box", "colour": "#ff0000", "points": [(10, 10)], "end": (40, 40)},
                 {"tool": "arrow", "colour": "#00ff00", "points": [(50, 50)], "end": (90, 50)},
                 {"tool": "pen", "colour": "#0000ff", "points": [(5, 90), (30, 95)]},
                 {"tool": "text", "colour": "#ffffff", "points": [(60, 20)], "text": "here"}]
        out = Image.open(io.BytesIO(render(picture, marks, scale=2.0)))
        self.assertEqual(out.size, (200, 100))
        self.assertEqual(out.getpixel((20, 40))[:3], (255, 0, 0), "the box's edge, scaled to the picture")
        self.assertIn("written on it: here", marks_said(marks))
        self.assertIn("1 box", marks_said(marks))

    def test_on_the_screen_itself_the_marks_go_on_the_screen_as_it_is_now(self) -> None:
        """The user, 2026-11-25: "我就直接在我的屏幕上画，然后你截屏能看到就行了" - no copy of the screen to draw on: the
        picture is the screen taken when it is asked for, the marks on it. (No window is opened here.)"""
        from PIL import Image
        from personalized_agent.ui.annotate import ScreenMarkup
        markup = ScreenMarkup.__new__(ScreenMarkup)
        then, now = Image.new("RGB", (200, 100), "white"), Image.new("RGB", (200, 100), "black")
        markup.picture, markup.scale, markup.live, markup.grab = then, 1.0, True, lambda: now
        markup.marks = [{"tool": "box", "colour": "#e5484d", "points": [(10, 10)], "end": (60, 60)}]
        out = Image.open(io.BytesIO(markup.rendered())).convert("RGB")
        self.assertEqual(out.getpixel((150, 80)), (0, 0, 0), "the screen as it is now, not as it was")
        self.assertNotEqual(out.getpixel((10, 30)), (0, 0, 0), "the box drawn on it")
        markup.live = False
        self.assertEqual(Image.open(io.BytesIO(markup.rendered())).convert("RGB").getpixel((150, 80)), (255, 255, 255))

    def test_the_tools_come_back_over_the_sheet_after_each_press(self) -> None:
        """The user, 2026-11-25: once drawn, another tool could not be chosen - the sheet came over the tools."""
        from types import SimpleNamespace
        from personalized_agent.ui.annotate import ScreenMarkup
        lifted = []
        markup = ScreenMarkup.__new__(ScreenMarkup)
        markup.catcher = SimpleNamespace()
        markup.top = SimpleNamespace(lift=lambda: lifted.append("ink"))
        markup.bar_window = SimpleNamespace(lift=lambda: lifted.append("tools"))
        markup.marks, markup._drawing = [], {"tool": "box", "colour": "#e5484d", "points": [(1, 1)], "end": (9, 9),
                                             "ids": []}
        markup._up(None)
        self.assertEqual(lifted, ["ink", "tools"])
        self.assertEqual(len(markup.marks), 1)

    def test_the_tools_beside_the_button_or_where_they_were_left(self) -> None:
        """The user, 2026-11-25: "一开始出现就是在那个button旁边的 ... 用户移动他保存的位置是会记录的，下次打开还是那里"."""
        from personalized_agent.ui.annotate import bar_place
        from personalized_agent.ui.desktop import button_height
        area = (0, 0, 1102, 823)
        self.assertEqual(bar_place(area[:2], 1102, 823, 120, 300), (970, 12), "nothing known: at the top")
        self.assertEqual(bar_place(area[:2], 1102, 823, 120, 300, (None, 400)), (970, 250), "beside the button")
        self.assertEqual(bar_place(area[:2], 1102, 823, 120, 300, (None, 800)), (970, 519), "kept on the screen")
        self.assertEqual(bar_place(area[:2], 1102, 823, 120, 300, (500, 60)), (500, 60), "where it was left")
        # The panel's box in the screen's pixels at 175%: its button 40% down it.
        self.assertEqual(button_height((1928, 0, 2560, 1440), 1463, 823, 2560 / 1463, 0.4), 329)
        self.assertIsNone(button_height(None, 1463, 823, 1.0, 0.4))

    def test_the_agent_sees_the_marked_up_screen_for_a_while(self) -> None:
        from personalized_agent.agent.front_picture import FrontPictures
        pictures = FrontPictures.__new__(FrontPictures)
        import threading
        pictures._done, pictures._shot = threading.Event(), {}
        pictures._done.set()
        folder = tempfile.mkdtemp()
        pictures.mark_up(str(Path(folder) / "marked.png"), "Harbour budget.pdf", "this column is wrong; 1 box")
        shot = pictures.latest("Harbour budget.pdf")
        self.assertTrue(shot["path"].endswith("marked.png"))
        self.assertIn("THE USER MARKED UP THIS SCREEN", shot["words"])
        self.assertEqual(pictures.latest("Another window"), {}, "not once they moved on")
        # WHILE IT IS BEING MARKED UP: any message's picture is the marked one, as it is now
        pictures.marking = lambda: (str(Path(folder) / "live.png"), "2 boxes")
        shot = pictures.latest("Another window")
        self.assertTrue(shot["path"].endswith("live.png"))
        self.assertIn("IS MARKING UP", shot["words"])

    def test_the_button_opens_it_and_the_agents_pictures_are_in_the_chat(self) -> None:
        board = (WEB / "side-board.js").read_text(encoding="utf-8")
        self.assertIn('api.post("/api/markup/start", down === null ? {} : { button: down }).catch(() => sideBoardOpen());', board)
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('line.addEventListener("annotated", (event) => {', notes)
        self.assertIn('box.className = "side-msg-viz";', notes)


class SidePanelLeftAsItIsTests(unittest.TestCase):
    def test_only_the_screen_beside_the_side_panel_is_covered(self) -> None:
        desktop = (Path(__file__).resolve().parents[1] / "personalized_agent" / "ui" / "desktop.py").read_text(encoding="utf-8")
        start = desktop.index("    def open_markup(self, button: Optional[float] = None) -> None:")
        body = desktop[start:desktop.index("    def toggle_notes_panel(self) -> bool:", start)]
        self.assertNotIn("hide_notes_panel()", body, "the side panel is not put away")
        self.assertIn("screen_beside(box, screen_w, screen_h, ratio)", body)
        # ONE KIND OF UNIT (the user, 2026-11-25, at 175%): the panel's box in the screen's pixels or the window's.
        from personalized_agent.ui.desktop import screen_beside
        self.assertEqual(screen_beside((1928, 0, 2560, 1440), 1463, 823, 2560 / 1463), (0, 0, 1102, 823))
        self.assertEqual(screen_beside((1102, 0, 1463, 823), 1463, 823, 2560 / 1463), (0, 0, 1102, 823))
        self.assertEqual(screen_beside((1928, 0, 2560, 1440), 2560, 1440, 1.0), (0, 0, 1928, 1440))
        self.assertIsNone(screen_beside(None, 2560, 1440))
        self.assertIn("area=area", body)
        self.assertIn("pictures.marking = live", body, "the marks in a message's picture meanwhile")
        self.assertIn("def toggle_markup(self, button: Optional[float] = None) -> None:", desktop)
        annotate = (Path(__file__).resolve().parents[1] / "personalized_agent" / "ui" / "annotate.py").read_text(encoding="utf-8")
        self.assertIn("bar.place(x=max(0, width - bar.winfo_reqwidth() - 12), y=12)", annotate)


if __name__ == "__main__":
    unittest.main()
