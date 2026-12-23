"""THE POPUPS AT THE TOP RIGHT OF THE SCREEN (ui/popups.py; the user, 2026-12-03: "弹框从屏幕右上角弹出，永远是在
屏幕的右上角（也就是如果sidepanel是expand的，不算sidepanel的位置的右上)"; "注意mac也要兼容"). No window is made here."""

import unittest
from types import SimpleNamespace
from unittest import mock

from personalized_agent.ui import popups


class Widget:
    def winfo_screenwidth(self) -> int:
        return 1920

    def winfo_screenheight(self) -> int:
        return 1080


class Desk:
    def __init__(self, mac: bool = False) -> None:
        self.mac = mac
        self._bubble = None

    def _notes_titles(self):
        return ["side"]

    def _notes_on_a_mac(self) -> bool:
        return self.mac


class TopRightTests(unittest.TestCase):
    AREA = (0, 0, 1920, 1040)

    def place(self, platform: str, edge, size=(300, 120), below=0, mac=False):
        with mock.patch("personalized_agent.ui.window_parts.work_area", return_value=self.AREA), \
                mock.patch.object(popups.sys, "platform", platform), \
                mock.patch.object(popups, "_panel_left_windows", return_value=edge), \
                mock.patch.object(popups, "_panel_left_mac", return_value=edge):
            return popups.top_right(Desk(mac), Widget(), size, below)

    def test_the_top_right_of_the_room_for_windows(self) -> None:
        edge = popups.EDGE
        self.assertEqual(self.place("win32", None), (1920 - 300 - edge, edge))

    def test_the_side_panel_shown_is_left_out_on_windows(self) -> None:
        edge = popups.EDGE
        self.assertEqual(self.place("win32", 1500), (1500 - 300 - edge, edge), "beside the panel, not over it")

    def test_the_side_panel_shown_is_left_out_on_a_mac(self) -> None:
        edge = popups.EDGE
        self.assertEqual(self.place("darwin", 1500, mac=True), (1500 - 300 - edge, edge))

    def test_a_panel_put_away_off_the_screen_is_not_counted(self) -> None:
        edge = popups.EDGE
        self.assertEqual(self.place("win32", 1920), (1920 - 300 - edge, edge), "slid off at the edge")
        self.assertEqual(self.place("win32", 1919 + 400), (1920 - 300 - edge, edge))

    def test_below_another_and_never_past_the_bottom(self) -> None:
        edge = popups.EDGE
        self.assertEqual(self.place("win32", None, below=200)[1], edge + 200)
        self.assertEqual(self.place("win32", None, size=(300, 1000), below=200)[1], 1040 - 1000 - edge)


class FollowsThePanelTests(unittest.TestCase):
    """The user, 2026-12-16: "我程序刚启动，还没有expand完成你就弹出了，然后弹出在错误的地方"."""

    def test_the_side_panel_come_after_it_it_moves_beside_it(self) -> None:
        moved, later = [], []

        class Pop(Widget):
            _closing = False

            def winfo_exists(self) -> bool:
                return True

            def winfo_x(self) -> int:
                return moved[-1][0] if moved else 1920 - 300 - popups.EDGE

            def winfo_y(self) -> int:
                return popups.EDGE

            def geometry(self, where: str) -> None:
                x, y = where.lstrip("+").split("+")
                moved.append((int(x), int(y)))
        desk, pop = Desk(), Pop()
        desk._popup = pop
        desk.root = SimpleNamespace(after=lambda ms, then: later.append((ms, then)))
        edge = [None]
        with mock.patch("personalized_agent.ui.window_parts.work_area", return_value=(0, 0, 1920, 1040)), \
                mock.patch.object(popups.sys, "platform", "win32"), \
                mock.patch.object(popups, "_panel_left_windows", side_effect=lambda _desk: edge[0]):
            popups._follow(desk, pop, (300, 120))
            self.assertEqual(moved, [], "where it should be: not moved")
            edge[0] = 1500                                 # the panel come in meanwhile
            later.pop()[1]()
            self.assertEqual(moved, [(1500 - 300 - popups.EDGE, popups.EDGE)])
            self.assertEqual(later[-1][0], popups.FOLLOW_MS, "and kept on")
            desk._popup = None                             # gone: no more
            later.pop()[1]()
            self.assertEqual(later, [])


class PoppedByTheDesktopTests(unittest.TestCase):
    def test_the_side_panel_pops_none_where_the_desktop_does(self) -> None:
        from personalized_agent.agent import achievements
        told = []
        app = SimpleNamespace(db=None, paths=SimpleNamespace(data_dir="."), config=None,
                              side_events=SimpleNamespace(tell=lambda *a, **k: told.append(a)),
                              show_achievements=lambda: told.append("desktop"))
        with mock.patch.object(achievements, "check", return_value={"new": ["a"], "backfilled": []}):
            achievements.look(app)
        self.assertEqual(told, [("achievements",), "desktop"])


class OnePopupForBothTests(unittest.TestCase):
    """The report and an achievement: one popup, its look by its kind, one at a time (no window made: `_show` held)."""

    def desk(self):
        opened = []
        desk = Desk()
        desk.app = SimpleNamespace(open_page_at=lambda tab, place="": opened.append((tab, place)), db=None)
        desk._words = lambda text: text
        desk._fill = lambda key, *values: key.replace("{0}", str(values[0]))
        return desk, opened

    def test_the_report_pops_as_ready_and_opens_itself(self) -> None:
        desk, opened = self.desk()
        shown = []
        with mock.patch.object(popups, "_show", side_effect=lambda d, item: (shown.append(item),
                                                                             setattr(d, "_popup", object()))):
            popups.show_report(desk, {"issue": "iss1", "title": "Your report: 2 to know, 1 waiting for you",
                                      "lines": ["For you: 2", "Waiting for you: 1"]})
            popups.show_report(desk, {"issue": "iss1", "title": "Your report: 2 to know, 1 waiting for you"})
        self.assertEqual(len(shown), 1, "the same report never twice")
        item = shown[0]
        # As a Steam achievement's card (the user, 2026-12-05: "steam style是一个图片 ... 然后title, 然后描述+链接"): its
        # name, what is in it, and the link - no time strip.
        self.assertEqual((item["kind"], item["name"], item["lines"], item["accent"]),
                         ("report", "Your report is ready", ["For you: 2, Waiting for you: 1"], "Click to open it"))
        self.assertNotIn("when", item)
        self.assertIn("report", popups.LOOKS)
        self.assertNotEqual(popups.LOOKS["report"]["bg"], popups.LOOKS["achievement"]["bg"], "its own colours")
        item["press"]()
        self.assertEqual(opened, [("overview", "dailyreport=iss1")])

    def test_what_it_is_in_two_lines_at_most(self) -> None:
        """2026-12-05 ("还是太大了"): the rest an ellipsis - the whole of it is where a press opens. Measured by a stand-in:
        no font is made here."""
        long = ("For you to know: 2, Recommended for you: 1, Waiting for you: 4, Done by your agent: 19, "
                "Told you since the last report: 7, Not told, and why: 1")
        with mock.patch("tkinter.font.Font", side_effect=RuntimeError("no Tk here")):
            fitted = popups._fitted(long, ("Segoe UI", 10), 300, 2)
            short = popups._fitted("Waiting for you: 4", ("Segoe UI", 10), 300, 2)
            chinese = popups._fitted("需要你知道的 2 件，推荐 1 件，等你处理 4 件，agent 已完成 19 件，上次报告后告诉过你 7 件",
                                     ("Segoe UI", 10), 200, 2)
        self.assertEqual(len(fitted.split("\n")), 2)
        self.assertTrue(fitted.endswith("…"))
        self.assertTrue(fitted.startswith("For you to know: 2,"))
        self.assertTrue(all(len(line) * 10 <= 300 for line in fitted.split("\n")))
        self.assertEqual(short, "Waiting for you: 4")
        self.assertEqual(len(chinese.split("\n")), 2)
        self.assertTrue(chinese.endswith("…"))

    def test_the_picture_is_the_badges_own_medal(self) -> None:
        """2026-12-05 ("你这个图你设计一下"): the Achievements tab's badge - its icon, its category's face, its tier's rim -
        drawn as a picture filling the square; the report a medal of its own. No window is made."""
        from personalized_agent.ui import popup_picture as pp
        import re
        from pathlib import Path
        tab = Path(pp.__file__).resolve().parent.parent / "api" / "web" / "achievements.js"
        named = re.findall(r"^  (\w+): '", tab.read_text(encoding="utf-8"), re.M)
        self.assertEqual(sorted(pp.icons()), sorted(named), "every icon the tab draws")
        for name, body in pp.icons().items():
            self.assertTrue(pp.icon_lines(body), name)
        sprout = pp.picture("achievement", 64, "sprout", "together", 1)
        self.assertEqual(sprout.size, (64, 64))
        middle = sprout.getpixel((32, 32))
        self.assertGreater(middle[0], middle[2], "a red face for time together")
        self.assertEqual(pp.picture("report", 64).size, (64, 64))
        self.assertNotEqual(pp.picture("report", 64).getpixel((32, 20)), sprout.getpixel((32, 20)))
        self.assertEqual(pp.picture("achievement", 40, "no-such-icon").size, (40, 40), "the kind's own when unknown")
        # an arc, a curve, closing: the SVG path read as lines
        lines = pp.path_lines("M2 2h4v4z M10 10c1 1 2 2 3 3 M5 5a2 2 0 0 1 4 0")
        self.assertEqual([closed for _points, closed in lines], [True, False, False])
        self.assertAlmostEqual(lines[2][0][-1][0], 9.0, places=3)

    def test_one_at_a_time_the_next_after_it(self) -> None:
        desk, _opened = self.desk()
        shown = []
        with mock.patch.object(popups, "_show", side_effect=lambda d, item: (shown.append(item["key"]),
                                                                             setattr(d, "_popup", object()))):
            popups.add(desk, {"kind": "achievement", "key": "a"})
            popups.add(desk, {"kind": "report", "key": "r"})
            self.assertEqual(shown, ["a"], "the second waits")
            desk._popup = None
            popups._next(desk)
        self.assertEqual(shown, ["a", "r"])


if __name__ == "__main__":
    unittest.main()
