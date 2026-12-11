"""THE WINDOW AS ITS ELEMENTS BEFORE A PICTURE, AND THE SCREENS AS THEY ARE (agent/screen_control.py; the user, 2026-11-29:
"能不能先对屏幕做一个structural的extraction ... 这样会比直接看图片更省token和更快吗"; "不同的屏幕size可能不一样 ... 如果一开始
操作屏幕的时候是在大屏幕上，然后用户突然切到小屏幕上了"; a Mac's second screen: "可以的"). Nothing of the real screen is read
or moved: the window's elements, the screens, the hands and the words read off a picture are all stand-ins."""
from __future__ import annotations

import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent import screen_control as sc
from personalized_agent.platform_layer import displays
from test_screen_control import Hands


class _Window:
    """The window in front, as a stand-in for the system's accessibility tree."""

    def __init__(self):
        self.title = "Harbour form"
        self.items = [
            {"kind": "edit", "name": "Vessel name", "value": "", "focused": False, "enabled": True, "password": False,
             "x": 0.40, "y": 0.30},
            {"kind": "button", "name": "Save", "value": "", "focused": False, "enabled": True, "password": False,
             "x": 0.40, "y": 0.60},
            {"kind": "button", "name": "Save", "value": "", "focused": False, "enabled": False, "password": False,
             "x": 0.60, "y": 0.60},
            {"kind": "link", "name": "Tide tables", "value": "", "focused": False, "enabled": True, "password": False,
             "x": 0.20, "y": 0.80},
            {"kind": "checkbox", "name": "Moored", "value": "", "focused": False, "enabled": True, "password": False,
             "x": 0.20, "y": 0.70},
            {"kind": "button", "name": "Panel's own", "value": "", "focused": False, "enabled": True,
             "password": False, "x": 0.95, "y": 0.50},
            {"kind": "button", "name": "Off this screen", "value": "", "focused": False, "enabled": True,
             "password": False, "x": 0.5, "y": 0.5, "inside": False}]

    def read(self, most, where=None):
        seen, out = {}, []
        for one in self.items:
            key = (one["kind"], one["name"])
            out.append(dict({"inside": True}, **one, nth=seen.get(key, 0)))
            seen[key] = seen.get(key, 0) + 1
        return {"window": self.title, "elements": out, "complete": True}


class _Screens:
    def __init__(self):
        self.signature = "one"
        self.display = None

    def area(self):
        return {"box": (0.0, 0.0, 1920.0, 1080.0), "display": self.display, "signature": self.signature}


class _Hands(Hands):
    def __init__(self):
        super().__init__()
        self.areas = []

    def work_on(self, box):
        self.areas.append(box)


def _control(window=None, screens=None):
    told, hands = [], _Hands()
    window, screens = window or _Window(), screens or _Screens()
    control = sc.ScreenControl(SimpleNamespace(get=lambda key, default=None: default), said=told.append,
                               panel=lambda on: None, hands=hands, picture=lambda: None, read_elements=window.read,
                               read_area=screens.area, panel_box=lambda: (0.9, 0.0, 1.0, 1.0))
    return control, told, hands, window, screens


@mock.patch.object(sc, "SAY_PAUSE", 0)
@mock.patch.object(sc, "AFTER_PAUSE", 0)
@mock.patch.object(sc, "AFTER_CHANGE", 0)
@mock.patch.object(sc, "CLICK_SETTLE", 0)
@mock.patch.object(sc, "COUNT_PAUSE", 0)
@mock.patch("personalized_agent.common.privacy_folders.why_no_picture", lambda config=None: "")
@mock.patch("personalized_agent.platform_layer.input_control.supported", lambda: True)
class TheWindowsElementsTests(unittest.TestCase):
    def test_started_with_its_elements_not_a_picture_each_by_an_id_that_stays(self) -> None:
        control, told, hands, window, screens = _control()
        said = control.start("fill in the harbour form")
        self.assertNotIn("_pictures", said, "no picture at the start")
        lines = said["elements"].splitlines()
        self.assertEqual(lines[:3], ['e1 edit "Vessel name"', 'e2 button "Save"', 'e3 button "Save" (disabled)'],
                         "two of the same told apart by their place")
        self.assertNotIn("Panel's own", said["elements"], "never the user's side panel")
        self.assertNotIn("Off this screen", said["elements"], "nor what is off the screen it works on")
        window.items.insert(0, {"kind": "button", "name": "Help", "value": "", "focused": False, "enabled": True,
                                "password": False, "x": 0.1, "y": 0.1})
        again = control.elements({})
        self.assertIn('e1 edit "Vessel name"', again["elements"], "the same id when listed again")
        self.assertIn('e6 button "Help"', again["elements"], "a new one, a new id (none given to what is left out)")

    @mock.patch.object(sc, "BETWEEN_PAUSE", 0)
    def test_replace_keys_and_then_keys_in_one_step_no_picture(self) -> None:
        """The user, 2026-12-01: "常用组合直接做成一个动作" - "可以": replace selects what is in it and types over it; a
        common key or keys on it; keys after, in the same step - what changed said back, never a picture."""
        control, told, hands, window, screens = _control()
        control.start("fill in the harbour form")
        # the box takes the focus once clicked (as the window would say)
        real_click = hands.click
        hands.click = lambda x, y, button="left", times=1: (
            [one.update(focused=abs(one["x"] - x) < 0.01 and abs(one["y"] - y) < 0.01) for one in window.items],
            real_click(x, y, button, times))[1]
        said = control.element_act({"say": "Putting the new name in and going on.", "element": "e1",
                                    "action": "replace", "text": "Seabird", "then_keys": ["tab"]})
        self.assertTrue(said["done"])
        self.assertNotIn("_pictures", said)
        self.assertEqual([one[0] if one[0] != "keys" else one for one in hands.done[-4:]],
                         ["click", ("keys", tuple(sc.shortcut("select_all"))), "type", ("keys", ("tab",))])
        self.assertEqual(hands.done[-2], ("type", "Seabird"))
        control.element_act({"say": "Copying it.", "element": "e1", "action": "copy"})
        self.assertEqual(hands.done[-1], ("keys", tuple(sc.shortcut("copy"))))
        control.element_act({"say": "Sending.", "element": "e1", "action": "keys", "keys": ["ctrl", "enter"]})
        self.assertEqual(hands.done[-1], ("keys", ("ctrl", "enter")))
        self.assertIn("error", control.element_act({"say": "x", "element": "e1", "action": "keys"}), "keys to press")
        self.assertIn("error", control.element_act({"say": "x", "element": "e1", "action": "click",
                                                    "then_keys": ["win", "d"]}), "never the panel put away")

    @mock.patch.object(sc, "BETWEEN_PAUSE", 0)
    def test_nothing_typed_or_entered_where_the_focus_did_not_go(self) -> None:
        """A side agent, 2026-12-01 (the user: "你这个改动可以的"): one click off, and what follows would go in the wrong
        place - the element's focus seen first, or nothing typed, nothing pressed."""
        control, told, hands, window, screens = _control()
        control.start("fill in the harbour form")
        before = len(hands.done)
        said = control.element_act({"say": "Putting the new name in and sending.", "element": "e1",
                                    "action": "replace", "text": "Seabird", "then_keys": ["enter"]})
        self.assertIn("did not take the focus", said["error"])
        self.assertEqual([one[0] for one in hands.done[before:]], ["click"], "clicked - nothing typed, no Enter")
        before = len(hands.done)
        said = control.element_act({"say": "Saving.", "element": "e2", "action": "click", "then_keys": ["enter"]})
        self.assertIn("Enter was not pressed", said["error"])
        self.assertEqual([one[0] for one in hands.done[before:]], ["click"])

    def test_found_again_where_it_is_now_said_first_and_what_changed_said_back(self) -> None:
        control, told, hands, window, screens = _control()
        control.start("fill in the harbour form")
        window.items[1]["x"] = 0.45                          # Save moved before the step
        window.title = "Harbour form - saved"

        def saved(*_a):
            window.items[1]["enabled"] = False
            return True
        hands.click = lambda x, y, button="left", times=1: (hands.done.append(("click", round(x, 3), round(y, 3))),
                                                             saved())[1]
        said = control.element_act({"say": "Saving the form.", "element": "e2"})
        self.assertEqual(told[-1], "Saving the form.")
        self.assertEqual(hands.done[-1], ("click", 0.45, 0.6), "where it is now, not where it was listed")
        self.assertEqual(said["window"], "Harbour form - saved")
        self.assertIn('e2 button "Save" (disabled)', said["changed"])
        self.assertNotIn("_pictures", said, "what changed, not a picture")

    def test_typed_into_letter_by_letter_clicked_into_first_unless_it_has_the_keys(self) -> None:
        control, told, hands, window, screens = _control()
        control.start("fill in the harbour form")
        real_click = hands.click                       # the box takes the focus once clicked, as the window says
        hands.click = lambda x, y, button="left", times=1: (
            [one.update(focused=abs(one["x"] - x) < 0.01 and abs(one["y"] - y) < 0.01) for one in window.items],
            real_click(x, y, button, times))[1]
        control.element_act({"say": "Writing the name.", "element": "e1", "action": "type", "text": "Tern"})
        self.assertEqual(hands.done[-2:], [("click", 0.4, 0.3, "left", 1), ("type", "Tern")])
        window.items[0]["focused"] = True
        control.elements({})
        before = len(hands.done)
        control.element_act({"say": "More.", "element": "e1", "action": "type", "text": " II"})
        self.assertEqual(hands.done[before:], [("type", " II")], "it has the keys: not clicked again")

    def test_refused_gone_unknown_unsaid_or_the_screens_changed(self) -> None:
        control, told, hands, window, screens = _control()
        control.start("fill in the harbour form")
        self.assertIn("say first", control.element_act({"element": "e2"})["error"])
        self.assertIn("list them again", control.element_act({"say": "x", "element": "e99"})["error"])
        gone = window.items.pop(3)
        self.assertIn("no longer there", control.element_act({"say": "x", "element": "e4"})["error"])
        window.items.insert(3, gone)
        screens.signature = "two"                            # a screen plugged in, a lid closed
        refused = control.element_act({"say": "x", "element": "e2"})
        self.assertIn("the screens changed since you last looked", refused["error"])
        self.assertIn("the screens changed", control.act({"action": "click", "say": "x", "x": 1, "y": 1})["error"])
        self.assertEqual([one for one in hands.done if one[0] == "click"], [], "nothing clicked")
        control.elements({})                                 # looked again: acted on as it is now
        self.assertTrue(control.element_act({"say": "x", "element": "e2"})["done"])

    def test_too_few_elements_the_words_on_the_screen_and_where_they_are(self) -> None:
        window = _Window()
        window.items = window.items[:1]
        control, told, hands, window, screens = _control(window)
        from PIL import Image
        control.picture = lambda: Image.new("RGB", (1000, 500), "white")
        reader = SimpleNamespace(read_spots=lambda path: [{"text": "Publish app", "x": 100, "y": 100, "w": 200, "h": 50},
                                                          {"text": "On the panel", "x": 950, "y": 10, "w": 40, "h": 20}])
        with mock.patch("personalized_agent.platform_layer.ocr.current", return_value=reader):
            said = control.start("publish the app")
        self.assertEqual(said["words_on_the_screen"], 't1 "Publish app"', "never the side panel's words")
        control.element_act({"say": "Pressing Publish.", "element": "t1"})
        self.assertEqual(hands.done[-1], ("click", 0.2, 0.25, "left", 1), "where its words were read")

    def test_not_listed_it_looks_and_a_macs_second_screen_is_where_it_works(self) -> None:
        screens = _Screens()
        screens.display = 7
        control, told, hands, window, _ = _control(screens=screens)
        control.start("fill in the harbour form")
        self.assertEqual(hands.areas[-1], (0.0, 0.0, 1920.0, 1080.0), "a Mac's hands told which screen")
        control.read_elements = lambda most, where=None: {"error": "no tree"}
        control._own_picture = True
        from test_screen_control import Picture
        control.picture = lambda: Picture()
        control.stop()
        said = control.start("fill in the harbour form")
        self.assertIn("_pictures", said, "the window cannot be listed: a picture")


class WhereTheyAreOfferedTests(unittest.TestCase):
    def test_in_the_users_own_chat_alone(self) -> None:
        from personalized_agent.agent.core.agent_core import CHAT_ONLY_TOOLS
        for name in ("screen_elements", "screen_element_act"):
            self.assertIn(name, CHAT_ONLY_TOOLS)
        self.assertIn("SEE IT BY ITS ELEMENTS FIRST", sc.RULES)


class TheChatsLookTests(unittest.TestCase):
    """The user, 2026-11-29: "那你这个能在chat里 ... 也这么做吗" - the chat's look at the screen: its window's elements first."""

    def test_its_windows_elements_first_the_picture_when_asked_or_none_listed(self) -> None:
        from support import TemporaryAgent
        fixture = TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        two = fixture.app.two_speed
        picture = [{"media_type": "image/jpeg", "data": "AAAA"}]
        two._offer_now = {"pictures": picture, "message_id": "m1", "looked": False,
                          "elements": lambda: 'button "Publish app" (disabled) - 40% across, 27% down the window'}
        said = two._look_now({})
        self.assertIn("Publish app", said["window_elements"])
        self.assertNotIn("_pictures", said, "no picture till it is asked")
        self.assertFalse(two._offer_now["looked"])
        self.assertEqual(two._look_now({"picture": True})["_pictures"], picture)
        two._offer_now = {"pictures": picture, "message_id": "m2", "looked": False, "elements": lambda: ""}
        self.assertEqual(two._look_now({})["_pictures"], picture, "none listed: the picture")
        spec = next(one for one in fixture.app.agent.tools.specs if one.name == "look_at_screen")
        self.assertIn("picture", spec.input_schema["properties"])


class TheScreensTests(unittest.TestCase):
    def test_shares_points_and_a_layout_in_a_word(self) -> None:
        box = (1920.0, 0.0, 1280.0, 800.0)                   # a second screen to the right
        self.assertEqual(displays.share(2560, 400, box), (0.5, 0.5))
        self.assertEqual(displays.point(0.5, 0.5, box), (2560.0, 400.0))
        self.assertEqual(displays.share(100, 100, box), (0.0, 0.125), "off it: held to its edge")
        one = displays.signature([(0, 0, 1920, 1080)])
        self.assertEqual(one, displays.signature([(0, 0, 1920, 1080)]))
        self.assertNotEqual(one, displays.signature([(0, 0, 1920, 1080), (1920, 0, 1280, 800)]), "a screen plugged in")
        self.assertNotEqual(one, displays.signature([(0, 0, 1280, 800)]), "a smaller screen")

    def test_a_macs_second_screen_drawn_on_too(self) -> None:
        """Mac's second screen (2026-11-29: "可以的"): the screen marked up is the one the user's window is on."""
        import sys
        from pathlib import Path
        if sys.platform != "darwin":
            self.assertIsNone(displays.mac_screen_of("Harbour form"), "off a Mac: as before")
        desktop = (Path(sc.__file__).resolve().parents[1] / "ui" / "desktop.py").read_text(encoding="utf-8")
        body = desktop[desktop.index("    def open_markup("):desktop.index("    def toggle_notes_panel(")]
        self.assertIn("displays.mac_screen_of(", body)
        self.assertIn("displays.picture_of(on_screen)", body, "pictured, and taken again, there")
        self.assertIn("displays.windows_screen_of(handle)", body, "and on Windows (2026-11-29: '你也改吧')")

    def test_a_windows_second_screen_its_picture_and_the_area_beside_the_side_panel(self) -> None:
        """A second screen to the right, scaled 150%: drawn on as this window system counts it, pictured in pixels."""
        from PIL import Image
        from personalized_agent.ui.desktop import DesktopAgent
        grabbed = []

        def grab(bbox=None, all_screens=False):
            grabbed.append((bbox, all_screens))
            return Image.new("RGB", (bbox[2] - bbox[0], bbox[3] - bbox[1]), "white")
        on_screen = {"here": (1920, 0, 1280, 720), "pixels": (2880, 0, 4800, 1080), "primary": False}
        with mock.patch("PIL.ImageGrab.grab", side_effect=grab):
            picture, area, ratio = DesktopAgent._windows_screen_taken(on_screen, None)
            self.assertEqual((grabbed[-1], area, round(ratio, 2), picture.size),
                             (((2880, 0, 4800, 1080), True), (1920, 0, 1280, 720), 1.5, (1920, 1080)))
            # The side panel docked at that screen's right: only the screen beside it.
            picture, area, ratio = DesktopAgent._windows_screen_taken(on_screen, (2880, 0, 3200, 720))
            self.assertEqual(area, (1920, 0, 960, 720))
            self.assertEqual(picture.size, (1440, 1080))
            # The side panel on the main screen: the whole of the other.
            _p, area, _r = DesktopAgent._windows_screen_taken(on_screen, (1500, 0, 1920, 1080))
            self.assertEqual(area, (1920, 0, 1280, 720))
        if sys.platform != "win32":
            self.assertIsNone(displays.windows_screen_of(1))


@mock.patch.object(sc, "SAY_PAUSE", 0)
@mock.patch.object(sc, "AFTER_PAUSE", 0)
@mock.patch.object(sc, "AFTER_CHANGE", 0)
@mock.patch.object(sc, "CLICK_SETTLE", 0)
@mock.patch.object(sc, "COUNT_PAUSE", 0)
@mock.patch("personalized_agent.common.privacy_folders.why_no_picture", lambda config=None: "")
@mock.patch("personalized_agent.platform_layer.input_control.supported", lambda: True)
class AStepsChangeAsWordsTests(unittest.TestCase):
    """2026-12-05 (the user: "只返回变化 ... 允许模型进行完整截图（如果他觉得需要）" - "你做吧"): after a step on the screen,
    what changed as words - a picture only when asked, or when a list cannot say it."""

    def setUp(self) -> None:
        from test_screen_control import Picture
        self.window = _Window()
        self.window.items[:0] = [
            {"kind": "edit", "name": "Berth", "value": "", "focused": False, "enabled": True, "password": False,
             "x": 0.40, "y": 0.20},
            {"kind": "edit", "name": "Captain", "value": "", "focused": False, "enabled": True, "password": False,
             "x": 0.40, "y": 0.25},
            {"kind": "button", "name": "Cancel", "value": "", "focused": False, "enabled": True, "password": False,
             "x": 0.50, "y": 0.60}]
        self.control = sc.ScreenControl(SimpleNamespace(get=lambda key, default=None: default), said=lambda w: None,
                                        panel=lambda on: None, hands=_Hands(), picture=lambda: Picture(),
                                        read_elements=self.window.read, read_area=_Screens().area,
                                        panel_box=lambda: (0.9, 0.0, 1.0, 1.0))
        self.control.start("fill in the harbour form")
        self.control.look()

    def tearDown(self) -> None:
        if self.control.on:
            self.control.stop("done")

    def test_what_changed_comes_back_as_words_not_a_picture(self) -> None:
        self.window.items[3].update(value="Kestrel", focused=True)          # what the typing did
        said = self.control.act({"say": "Type the vessel's name", "action": "type", "text": "Kestrel"})
        self.assertNotIn("_pictures", said)
        self.assertEqual(said["window"], "Harbour form")
        self.assertEqual(said["listed"], 8)
        self.assertIn('"Vessel name" = "Kestrel" (focused)', said["changed"])
        self.assertIn('"Vessel name" = "Kestrel" (focused)', said["focused"])
        self.assertNotIn("Tide tables", said["changed"], "only what changed")
        # nothing changed: words, no picture
        said = self.control.act({"say": "Wait a moment", "action": "wait", "seconds": 0})
        self.assertEqual(said["after"], "nothing in the window's list changed")
        self.assertNotIn("_pictures", said)

    def test_a_position_of_a_picture_the_screen_changed_since_is_not_clicked(self) -> None:
        self.window.items[3].update(value="Kestrel")
        self.control.act({"say": "Type the vessel's name", "action": "type", "text": "Kestrel"})
        refused = self.control.act({"say": "Click Save", "action": "click", "x": 500, "y": 400})
        self.assertIn("since your last picture", refused["error"])
        # keys need no position: they go on
        self.assertNotIn("error", self.control.act({"say": "Next box", "action": "keys", "keys": ["tab"]}))
        # asked for a picture with the step: positions good again
        said = self.control.act({"say": "Next box", "action": "keys", "keys": ["tab"], "look": True})
        self.assertIn("_pictures", said)
        self.assertEqual(said["picture_because"], "you asked for it")
        self.assertNotIn("error", self.control.act({"say": "Click Save", "action": "click", "x": 500, "y": 400}))

    def test_a_click_at_the_end_brings_a_picture_unless_told_not_to(self) -> None:
        """The user, 2026-12-05: "点击后默认截图 ... 可以"."""
        self.window.items[3].update(focused=True)
        said = self.control.act({"say": "Click the vessel's name", "action": "click", "x": 400, "y": 300})
        self.assertIn("_pictures", said)
        self.assertEqual(said["picture_because"], "the step ended with a click")
        self.window.items[4].update(focused=True)
        said = self.control.act({"say": "Click Save", "steps": [{"action": "click", "x": 400, "y": 600}],
                                 "look": False})
        self.assertNotIn("_pictures", said, "told not to")
        self.assertIn("changed", said)
        click_and_type = {"say": "Click, then type", "steps": [{"action": "click", "x": 400, "y": 200},
                                                                {"action": "type", "text": "B7"}]}
        self.assertIn("since your last picture", self.control.act(click_and_type)["error"],
                      "the screen changed since its last picture")
        self.control.look()
        self.window.items[0].update(value="B7")
        said = self.control.act(click_and_type)
        self.assertNotIn("_pictures", said, "it ended with typing: words alone")
        self.assertIn('"Berth" = "B7"', said["changed"])

    def test_a_picture_when_a_list_cannot_say_it(self) -> None:
        self.window.title = "Tide tables - harbour office"                  # another page came
        said = self.control.act({"say": "Open the tide tables", "action": "click", "x": 200, "y": 700,
                                 "look": False})
        self.assertIn("_pictures", said)
        self.assertEqual(said["picture_because"], "another window is in front")
        del self.window.items[:6]                                           # a canvas: too few listed
        said = self.control.act({"say": "Scroll", "action": "scroll", "x": 500, "y": 500, "amount": 2})
        self.assertIn("_pictures", said)
        self.assertEqual(said["picture_because"], "the window lists too few elements")


if __name__ == "__main__":
    unittest.main()
