"""What is in view, and only what changed in it (the user, 2026-12-02: "改成读屏幕上看得到的文字", "只留变化").

No real window is read: the text pattern is a stand-in.
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from personalized_agent.listener.providers.screen import LEFT_OUT, ScreenProvider, pieces_of, segments
from personalized_agent.platform_layer.window_text import WindowTextReader


class _Range:
    def __init__(self, text: str, start: int) -> None:
        self.text, self.start, self.end = text, start, start + len(text)

    def GetText(self, _most: int) -> str:
        return self.text

    def CompareEndpoints(self, mine: int, other: "_Range", theirs: int) -> int:
        here = self.end if mine == 1 else self.start
        there = other.end if theirs == 1 else other.start
        return (here > there) - (here < there)


class _Ranges:
    def __init__(self, ranges) -> None:
        self.ranges = ranges
        self.Length = len(ranges)

    def GetElement(self, index: int) -> _Range:
        return self.ranges[index]


class _Pattern:
    """A document's text pattern: its whole text, and the ranges in view."""

    def __init__(self, whole: str, in_view, fails: bool = False) -> None:
        self.DocumentRange = _Range(whole, 0)
        self.in_view, self.fails = in_view, fails

    def GetVisibleRanges(self) -> _Ranges:
        if self.fails:
            raise OSError("not implemented")
        return _Ranges(self.in_view)

    def QueryInterface(self, _interface) -> "_Pattern":
        return self


class _Element:
    def __init__(self, pattern: _Pattern) -> None:
        self.pattern = pattern

    def GetCurrentPattern(self, which: int):
        return self.pattern if which == 10014 else None


def _reader() -> WindowTextReader:
    reader = WindowTextReader()
    reader._uia = SimpleNamespace(IUIAutomationTextPattern=object, IUIAutomationValuePattern=object)
    return reader


class WhatIsInViewTests(unittest.TestCase):
    PAGE = "Top of the page. " * 40 + "Where the user is reading now. The next part." + " Bottom." * 40

    def _pattern(self, fails: bool = False) -> _Pattern:
        at = self.PAGE.index("Where the user")
        return _Pattern(self.PAGE, [_Range("Where the user ", at), _Range("is reading now.", at + 15),
                                    _Range("A menu far away", 5000)], fails)

    def test_the_ranges_in_view_joined_where_they_touch_a_new_line_where_not(self) -> None:
        reader = _reader()
        reader._asked.visible, reader._asked.wholes = True, []
        got = reader._text_of(_Element(self._pattern()))
        self.assertEqual(got, "Where the user is reading now.\nA menu far away")
        self.assertEqual(reader._asked.wholes, [self.PAGE], "the whole document kept to be put apart")

    def test_a_pattern_that_cannot_say_what_is_in_view_is_read_whole(self) -> None:
        reader = _reader()
        reader._asked.visible, reader._asked.wholes = True, []
        self.assertEqual(reader._text_of(_Element(self._pattern(fails=True))), self.PAGE)

    def test_what_is_in_view_says_where_its_time_went(self) -> None:
        """2026-12-06: a WeChat article's in view took 63 s - "我要弄清楚情况": asking for the ranges, how many, reading them."""
        reader = _reader()
        reader._asked.visible, reader._asked.wholes, reader._asked.phases = True, [], {}
        reader._text_of(_Element(self._pattern()))
        phases = reader._asked.phases
        self.assertEqual(phases["ranges in view"], 3)
        for part in ("of which asking which ranges are in view", "of which reading each range",
                     "of which what is in view"):
            self.assertGreaterEqual(phases[part], 0.0, part)

    def test_not_asked_for_what_is_in_view_the_whole_as_before(self) -> None:
        self.assertEqual(_reader()._text_of(_Element(self._pattern())), self.PAGE)


class ABrowserIsNeverWalkedTests(unittest.TestCase):
    """2026-12-04: a game page in Chrome read by walking its window, six to nine seconds every five - "浏览器里文字很少的
    页面...不再走整窗口遍历...可以的". A browser's page: its document text, and little found is little kept."""

    def _read(self, program: str, still_marked: bool = False):
        from unittest import mock
        from personalized_agent.platform_layer import window_text
        reader = _reader()
        reader._automation = SimpleNamespace(ElementFromHandle=lambda handle: object())
        if still_marked:
            reader._still_since[program.lower()] = __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc)
        walked = []
        with mock.patch.object(window_text, "_Watch", lambda handle: mock.MagicMock(
                answers=lambda: True, still=SimpleNamespace(is_set=lambda: False))), \
                mock.patch.object(reader, "_text_of", lambda element: "Level 3"), \
                mock.patch.object(reader, "_of_type", lambda element, control, still=None: ("", 0)), \
                mock.patch.object(reader, "_walk", lambda *a, **k: walked.append("walk") or ("menu words", 60)), \
                mock.patch.object(reader, "_visit", lambda *a, **k: walked.append("visit") or []):
            got = reader._read(77, program)
        return got, walked

    def test_a_browser_page_with_little_text_is_not_walked(self) -> None:
        got, walked = self._read("chrome.exe")
        self.assertEqual(walked, [])
        self.assertEqual(got.text, "Level 3")

    def test_not_even_when_it_was_seen_standing_still(self) -> None:
        got, walked = self._read("firefox.exe", still_marked=True)
        self.assertEqual(walked, [])

    def test_another_program_is_still_walked(self) -> None:
        got, walked = self._read("Code.exe")
        self.assertEqual(walked, ["walk"])


class WhereAReadingsTimeWentTests(unittest.TestCase):
    """2026-12-06: WeChat's Moments stuttered while scrolled, read within bounds in 0.7-1.6 s - "先做3": each part of a
    reading timed (`WindowText.phases`), for a Debugger build's log; nothing read or kept differently."""

    def test_a_reading_within_bounds_says_its_route_and_its_parts(self) -> None:
        from unittest import mock
        reader = _reader()
        reader._automation = SimpleNamespace(ElementFromHandle=lambda handle: _Element(None))
        reader._still_since["weixin.exe"] = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        with mock.patch.object(WindowTextReader, "available", new_callable=mock.PropertyMock, return_value=True), \
                mock.patch.object(reader, "_visit", lambda root: []):
            got = reader.read(77, "Weixin.exe", visible=True)
        self.assertEqual(got.phases["route"], "within bounds, seen standing still")
        for part in ("its own text", "the bounded walk", "texts of each document", "texts of all it met"):
            self.assertGreaterEqual(got.phases[part], 0.0, part)
        self.assertEqual(got.phases["texts asked"], 1, "the window's own text, asked once")
        self.assertNotIn("phases", got.to_dict(), "never kept with the reading")
        self.assertEqual(reader._asked.phases, {}, "nothing left for the next reading")


class WeChatsDocumentsWholeTests(unittest.TestCase):
    """2026-12-06: a WeChat article scrolled to its comments took 1.8 s to say which ranges were in view, once 63 s - its
    whole text asked instead; and a document asked once a reading, not again among all the walk met - "一起改"."""

    def _read(self, program: str):
        from unittest import mock
        reader = _reader()
        reader._automation = SimpleNamespace(ElementFromHandle=lambda handle: object())
        seen = {}
        with mock.patch.object(WindowTextReader, "available", new_callable=mock.PropertyMock, return_value=True), \
                mock.patch.object(reader, "_read", lambda handle, prog: seen.update(
                    visible=reader._asked.visible) or SimpleNamespace(text="t", phases={})):
            reader.read(77, program, visible=True)
        return seen["visible"]

    def test_wechat_and_its_browser_are_asked_for_the_whole_text(self) -> None:
        self.assertFalse(self._read("Weixin.exe"))
        self.assertFalse(self._read("WeChatAppEx.exe"))
        self.assertTrue(self._read("Code.exe"), "any other program: what is in view, as before")

    def test_a_document_is_asked_once_a_reading_within_bounds(self) -> None:
        from unittest import mock
        from personalized_agent.platform_layer import window_text as wt

        class _Found:
            def __init__(self, kind, name=""):
                self.values = {wt._CONTROL_TYPE_PROPERTY: kind, wt._NAME_PROPERTY: name,
                               wt._HAS_TEXT_PATTERN: kind == wt._DOCUMENT}

            def GetCachedPropertyValue(self, which):
                return self.values.get(which)
        page = _Found(wt._DOCUMENT)
        found = [page] + [_Found(50000, f"Button {n}") for n in range(30)]
        asked = []
        reader = _reader()
        with mock.patch.object(reader, "_visit", lambda root: found), \
                mock.patch.object(reader, "_text_of", lambda element: asked.append(element) or (
                    "A short comment." if element is page else "")):
            text, how, _count = reader._ask_bounded(object())
        self.assertEqual(asked.count(page), 1, "the page asked once, not again among all the walk met")
        self.assertIn("A short comment.", text)
        self.assertIn("Button 29", text)
        self.assertEqual(how, "walk")


class AGameIsNotReadTests(unittest.TestCase):
    """2026-12-04: "有可能用户真的打开游戏了，也要面向游戏的优化。比如就读个窗口就行了" - a game in front: its title, nothing
    read. Made-up titles and paths."""

    def test_a_game_in_a_browser_is_a_page_like_any_other(self) -> None:
        """"浏览器游戏不用按照游戏模式来" - read as a browser's page is, never walked."""
        from personalized_agent.platform_layer.window_text import a_game_in_front
        self.assertFalse(a_game_in_front(0, 0, "chrome.exe", "Orchard Tycoon_html5游戏在线玩 - Google Chrome"))
        self.assertFalse(a_game_in_front(0, 0, "firefox.exe", "Pear Drop - Poki — Mozilla Firefox"))

    def test_known_by_where_it_is_installed(self) -> None:
        from unittest import mock
        from personalized_agent.platform_layer import window_text
        with mock.patch("psutil.Process", lambda pid: SimpleNamespace(
                exe=lambda: r"D:\SteamLibrary\steamapps\common\Orchard\Orchard.exe")):
            self.assertTrue(window_text.a_game_in_front(0, 42, "Orchard.exe", "Orchard"))
        with mock.patch("psutil.Process", lambda pid: SimpleNamespace(exe=lambda: r"C:\Program Files\Editor\editor.exe")):
            self.assertFalse(window_text.a_game_in_front(0, 42, "editor.exe", "notes.txt"))

    def test_in_front_its_title_and_nothing_read(self) -> None:
        from unittest import mock
        from personalized_agent.platform_layer import window_text
        asked = []
        with mock.patch.object(window_text, "front_window", lambda: (5, "Orchard", 42)), \
                mock.patch.object(window_text, "a_game_in_front", lambda *a: True), \
                mock.patch.object(window_text, "reader", lambda: asked.append("read") or None), \
                mock.patch("psutil.Process", lambda pid: SimpleNamespace(name=lambda: "Orchard.exe")):
            got = window_text.text_in_front(visible=True)
        self.assertEqual(asked, [])
        self.assertEqual((got.how, got.text, got.title, got.application), ("game", "", "Orchard", "Orchard.exe"))


class AnExtensionsPageIsNotReadTests(unittest.TestCase):
    """2026-12-04: "改成先判断：扩展最近说过这页在显示什么，就直接不读屏，只记标题" - "可以的". Made-up titles."""

    def _front(self, title: str):
        from unittest import mock
        from personalized_agent.platform_layer import window_text
        asked = []
        with mock.patch.object(window_text, "front_window", lambda: (5, title, 42)), \
                mock.patch.object(window_text, "reader", lambda: asked.append("read") or SimpleNamespace(
                    read=lambda *a, **k: window_text.WindowText(text="menu words", how="document"))), \
                mock.patch("psutil.Process", lambda pid: SimpleNamespace(name=lambda: "firefox.exe")):
            got = window_text.text_in_front(visible=True)
        return got, asked

    def test_its_title_and_the_window_not_asked(self) -> None:
        from personalized_agent.common import web_covered
        web_covered.heard("Ferry times to the orchard island")
        self.addCleanup(web_covered._pages.clear)
        got, asked = self._front("Ferry times to the orchard island — Mozilla Firefox")
        self.assertEqual(asked, [])
        self.assertEqual((got.how, got.text, got.title), ("extension", "", "Ferry times to the orchard island — Mozilla Firefox"))

    def test_a_page_it_said_nothing_of_is_read(self) -> None:
        got, asked = self._front("Pear harvest notes — Mozilla Firefox")
        self.assertEqual(asked, ["read"])
        self.assertEqual(got.text, "menu words")


class AVideosPageIsNotReadTests(AnExtensionsPageIsNotReadTests):
    """2026-12-04: "B 站视频页不让读屏读文字" - "这个可以"; "弹幕是肯定不要读的". Made-up titles."""

    def test_a_bilibili_video_its_title_alone_extension_or_not(self) -> None:
        got, asked = self._front("Pruning pear trees in winter_哔哩哔哩_bilibili — Mozilla Firefox")
        self.assertEqual(asked, [])
        self.assertEqual((got.how, got.text), ("video", ""))

    def test_its_home_and_another_programs_window_read_as_before(self) -> None:
        from personalized_agent.platform_layer.window_text import a_video_page
        self.assertFalse(a_video_page("firefox.exe", "哔哩哔哩 (゜-゜)つロ 干杯~-bilibili — Mozilla Firefox"))
        self.assertFalse(a_video_page("Code.exe", "notes_哔哩哔哩_bilibili"))
        self.assertTrue(a_video_page("chrome.exe", "Pears_哔哩哔哩_bilibili - Google Chrome - Orchard"))


class ABrowsersOwnSmallWindowIsNotReadTests(AnExtensionsPageIsNotReadTests):
    """2026-12-04: the extensions menu read whole - "这个可以不读吗" - "记下来，可以的"; "继续做". Made-up titles."""

    def test_its_title_alone(self) -> None:
        from unittest import mock
        from personalized_agent.platform_layer import window_text
        with mock.patch.object(window_text, "_owned_or_small", lambda handle: True):
            got, asked = self._front("Extensions")
        self.assertEqual(asked, [])
        self.assertEqual((got.how, got.text, got.title), ("popup", "", "Extensions"))

    def test_a_page_and_an_installed_apps_window_are_read(self) -> None:
        from unittest import mock
        from personalized_agent.platform_layer import window_text
        with mock.patch.object(window_text, "_owned_or_small", lambda handle: True):
            self.assertFalse(window_text.a_browser_popup(5, "firefox.exe", "Pear harvest notes — Mozilla Firefox"))
            self.assertFalse(window_text.a_browser_popup(5, "chrome.exe", "Orchard - Google Chrome - Orchard"))
            self.assertFalse(window_text.a_browser_popup(5, "Code.exe", "Extensions"))
        with mock.patch.object(window_text, "_owned_or_small", lambda handle: False):
            self.assertFalse(window_text.a_browser_popup(5, "chrome.exe", "Orchard Mail"), "a web app's own window")


class OnlyWhatChangedTests(unittest.TestCase):
    PARAGRAPH = ("The ferry leaves the harbour at nine on weekdays. It stops at the north pier for ten minutes. "
                 "Tickets are sold on board and at the kiosk. The last boat back is at six in the evening. "
                 "Bicycles go free.")

    def _provider(self):
        class Config:
            def get(self_inner, key, default=None):
                return default

            def lines(self_inner, key):
                return []
        return ScreenProvider(Config(), SimpleNamespace(name="test", activity=None))

    def _reading(self, text: str):
        return SimpleNamespace(handle=9, application="firefox.exe", title="Ferry times - Mozilla Firefox",
                               text=text, how="document", milliseconds=1.0, capture_scope="")

    def test_a_long_line_is_compared_in_its_sentences(self) -> None:
        self.assertEqual(len(segments(self.PARAGRAPH)), 5)
        self.assertEqual(segments("A short line."), ["A short line."])
        self.assertEqual([one[1] for one in pieces_of(self.PARAGRAPH + "\nshort one", 3)], [0, 1, 2, 3, 4, 0])

    def test_one_sentence_changed_in_a_long_line_is_the_one_kept(self) -> None:
        provider = self._provider()
        first = provider._without_the_furniture(self._reading(self.PARAGRAPH),
                                                provider._what_is_new(self._reading(self.PARAGRAPH)))
        self.assertEqual(first, self.PARAGRAPH, "read the first time: all of it")
        changed = self.PARAGRAPH.replace("at the kiosk", "at the kiosk by the gate")
        again = provider._without_the_furniture(self._reading(changed),
                                                provider._what_is_new(self._reading(changed)))
        self.assertEqual(again, f"{LEFT_OUT} Tickets are sold on board and at the kiosk by the gate. {LEFT_OUT}")

    def test_nothing_changed_nothing_kept(self) -> None:
        provider = self._provider()
        provider._what_is_new(self._reading(self.PARAGRAPH))
        self.assertEqual(provider._what_is_new(self._reading(self.PARAGRAPH)), [])

    # A VIDEO PAGE READ AS ONE RUN, AND ITS PLAYER TICKING (the user, 2026-12-04: "没标点的长行切得更细 ... 做"; "只有数字，
    # 其它得一模一样才算不变" - "可以的"). A made-up page, its parts two or more spaces apart.
    BAR = "Home Shows Live Games Shop Comics Get the app"
    TITLE = "Twenty hours in, a player gives up on the open world and says why, part by part"
    ABOUT = "A long review comparing the two games' stories, voices and pacing, mission by mission, with clips"

    def _page(self, clock: str, watching: int) -> str:
        return "      ".join([self.BAR, self.TITLE, f"{clock} / 16:24 720P", f"{watching} watching now",
                              self.ABOUT, "Up next: autoplay"])

    def test_a_long_run_without_sentence_marks_is_parted_at_its_gaps(self) -> None:
        self.assertEqual(segments(self._page("00:41", 25)),
                         [self.BAR, self.TITLE, "00:41 / 16:24 720P", "25 watching now", self.ABOUT,
                          "Up next: autoplay"])
        self.assertEqual(segments("A short  run."), ["A short  run."], "a short line stays one piece")

    def test_a_player_ticking_is_not_new_and_the_page_not_sent_again(self) -> None:
        provider = self._provider()
        self.assertEqual(len(provider._what_is_new(self._reading(self._page("00:41", 25)))), 6)
        self.assertEqual(provider._what_is_new(self._reading(self._page("00:46", 27))), [],
                         "only its clock and count changed, the old ones gone")
        self.assertEqual(provider._what_is_new(self._reading(self._page("00:51", 27))), [])
        changed = self._page("00:56", 27).replace("Up next: autoplay", "Up next: a different video")
        self.assertEqual([one[3] for one in provider._what_is_new(self._reading(changed))],
                         ["Up next: a different video"], "a word changed is new")

    def test_a_new_message_differing_only_in_its_number_is_new(self) -> None:
        provider = self._provider()
        provider._what_is_new(self._reading("Meet at 3 pm in room 12"))
        fresh = provider._what_is_new(self._reading("Meet at 3 pm in room 12\nMeet at 5 pm in room 12"))
        self.assertEqual([one[3] for one in fresh], ["Meet at 5 pm in room 12"], "the first is still on the screen")

    def test_a_number_changed_in_a_sheet_is_kept(self) -> None:
        """Web pages only (2026-12-04: "这个规定只对网页消息生效"): in a sheet, a value changed in place is the user's work."""
        provider = self._provider()
        sheet = lambda text: SimpleNamespace(handle=11, application="EXCEL.EXE", title="Budget.xlsx - Excel",  # noqa: E731
                                             text=text, how="document", milliseconds=1.0, capture_scope="")
        provider._what_is_new(sheet("Q1 orchard costs 300 400"))
        self.assertEqual([one[3] for one in provider._what_is_new(sheet("Q1 orchard costs 350 400"))],
                         ["Q1 orchard costs 350 400"])
        # AN ONLINE SHEET IN A BROWSER, by its title ("可以让 agent 把这些在线文档的网址或标题排除在这条规则之外" - "这个可以的").
        for title in ("Orchard budget - Google Sheets - Mozilla Firefox", "果园预算 - 腾讯文档", "Budget | 飞书云文档"):
            online = lambda text, title=title: SimpleNamespace(  # noqa: E731
                handle=12, application="firefox.exe", title=title, text=text, how="document", milliseconds=1.0,
                capture_scope="")
            provider = self._provider()
            provider._what_is_new(online("Q1 orchard costs 300 400"))
            self.assertEqual([one[3] for one in provider._what_is_new(online("Q1 orchard costs 350 400"))],
                             ["Q1 orchard costs 350 400"], title)



class TheAgentsOwnWindowNotReadTests(unittest.TestCase):
    """2026-12-02: the agent's own panel in front read whole, four to six seconds each time, before it was let go -
    "读之前先拿到最前面窗口的进程号，是自己的窗口就不读" - "可以"."""

    def test_a_window_not_allowed_is_never_read(self) -> None:
        from unittest import mock
        from personalized_agent.platform_layer import window_text
        asked, read = [], []
        fake = SimpleNamespace(read=lambda *a, **k: read.append(a) or window_text.WindowText(text="words"),
                               wechat_frame=lambda handle: None)
        with mock.patch.object(window_text, "front_window", return_value=(42, "Personal Agent", 1234)),                 mock.patch.object(window_text, "reader", return_value=fake):
            got = window_text.text_in_front(visible=True, allowed=lambda front: asked.append(front) or False)
            self.assertIsNone(got)
            self.assertEqual(read, [], "not a word read")
            self.assertEqual((asked[0].pid, asked[0].title, asked[0].handle), (1234, "Personal Agent", 42))
            got = window_text.text_in_front(visible=True, allowed=lambda front: True)
            self.assertEqual((got.text, got.pid, got.title), ("words", 1234, "Personal Agent"))
            self.assertEqual(len(read), 1)

    def test_the_listener_asks_before_reading_on_windows(self) -> None:
        from unittest import mock
        from personalized_agent.platform_layer import window_text
        from personalized_agent.platform_layer.windows import WindowsActivityProvider
        said = {}
        with mock.patch.object(window_text, "text_in_front", side_effect=lambda **k: said.update(k)):
            WindowsActivityProvider.text_in_front_allowed(SimpleNamespace(), "ALLOWED")
        self.assertEqual(said, {"visible": True, "allowed": "ALLOWED"})
        provider = ScreenProvider.__new__(ScreenProvider)
        own = SimpleNamespace(pid=__import__("os").getpid(), application="python.exe", title="x")
        self.assertTrue(provider._is_the_agent_itself(own))


class SlowReadingsSaidTests(unittest.TestCase):
    """2026-12-02: "可以加" - every slow reading in the log, its program's name and its cost, never its words."""

    def test_slow_ones_said_by_program_without_title_or_words(self) -> None:
        from unittest import mock
        provider = ScreenProvider.__new__(ScreenProvider)
        provider._slow_reads, provider._slow_said_at = [], 0.0
        reading = lambda ms, app: SimpleNamespace(milliseconds=ms, elements=900, how="document", application=app,  # noqa: E731
                                                  title="A private title", text="private words")
        clock = mock.patch("personalized_agent.listener.providers.screen.time.monotonic",
                           side_effect=[100.0, 101.0, 112.0])
        with self.assertLogs("personalized_agent.listener.providers.screen", level="INFO") as said, clock:
            provider._slow_read_said(reading(4700, "chrome.exe"), "chrome.exe")     # said at once (first)
            provider._slow_read_said(reading(120, "WINWORD.EXE"), "WINWORD.EXE")   # not slow, too soon
            provider._slow_read_said(reading(900, "WINWORD.EXE"), "WINWORD.EXE")   # ten seconds on
        lines = "\n".join(said.output)
        self.assertIn("chrome.exe: 1 read(s), the longest 4700 ms (900 elements, document)", lines)
        self.assertIn("WINWORD.EXE: 1 read(s), the longest 900 ms", lines)
        self.assertNotIn("private", lines)
        self.assertEqual(len(said.output), 2)

    def _said_with_phases(self, debugger: bool) -> str:
        from unittest import mock
        provider = ScreenProvider.__new__(ScreenProvider)
        provider._slow_reads, provider._slow_said_at = [], 0.0
        reading = SimpleNamespace(milliseconds=980.0, elements=400, how="walk", application="Weixin.exe",
                                  title="A private title", text="private words",
                                  phases={"route": "within bounds, seen standing still", "its own text": 12.0,
                                          "the bounded walk": 503.4, "texts of all it met": 431.0,
                                          "texts asked": 37, "tried as a chat first": 151.0,
                                          "ranges in view": 1480})
        with self.assertLogs("personalized_agent.listener.providers.screen", level="INFO") as said, \
                mock.patch.object(ScreenProvider, "_debugger_built", staticmethod(lambda: debugger)):
            provider._slow_read_said(reading, "Weixin.exe")
        return "\n".join(said.output)

    def test_a_debugger_build_says_where_the_longest_readings_time_went(self) -> None:
        """The user, 2026-12-06: WeChat's Moments stuttered while scrolled - "先做3": measured before it is changed."""
        lines = self._said_with_phases(debugger=True)
        self.assertIn("Weixin.exe: 1 read(s), the longest 980 ms (400 elements, walk; within bounds, seen standing "
                      "still, its own text 12 ms, the bounded walk 503 ms, texts of all it met 431 ms, tried as a chat "
                      "first 151 ms, 37 texts asked one by one, 1480 ranges in view)", lines)
        self.assertNotIn("private", lines)

    def test_the_installed_build_says_no_more_than_before(self) -> None:
        lines = self._said_with_phases(debugger=False)
        self.assertIn("Weixin.exe: 1 read(s), the longest 980 ms (400 elements, walk)", lines)
        self.assertNotIn("bounded walk", lines)

if __name__ == "__main__":
    unittest.main()
