"""THE SCREEN READ WHOLE, WHAT IS IN VIEW FIRST; A FIND LOOKED FOR ONCE A PAGE, SAID IN THE CHAT WHILE THE USER IS STILL ON
IT, ELSE KEPT FOR THE REPORT (a recommendation till 2026-12-14, the agent's chat since) (the user, 2026-12-03: "屏幕一直是存全部内容"; "是屏幕在显示的部分，不是从头开始"; "用网址
（normalized)和窗口标题去重"; "还在这件事上就可以出"; the user's things for the large model alone). Every screen, page and
thing here is made up; the models are fakes."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone

from support import TemporaryAgent
from test_judgment import BEANS, FIND, FakeModels, answer

from personalized_agent.agent.front_screen import front_now
from personalized_agent.common.long_text import keep
from personalized_agent.common.step_notes import StepNotes, steps_root
from personalized_agent.heartbeat.judgment import look as jl

FLAG = FIND


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("listener_enabled", True)
        self.n = 0

    def event(self, kind: str, application: str = "", **data) -> None:
        self.n += 1
        self.app.db.execute(
            "INSERT INTO raw_events (id, event_type, source, timestamp, application, data, metadata, processed) "
            "VALUES (?, ?, 'test', ?, ?, ?, '{}', 0)",
            (f"e{self.n}", kind, f"2026-12-03T10:{self.n:02d}:00+00:00", application, json.dumps(data)))


class TheScreenReadWholeTests(Base):
    def test_the_whole_window_when_it_fits(self) -> None:
        whole = "Chapter one. The tide came in.\nChapter two. The boats went out at noon."
        self.event("application.focused", "firefox.exe", pid=1, window_title="Tides - Firefox")
        self.event("screen.text", "firefox.exe", window_title="Tides - Firefox", handle=7,
                   text="The boats went out at noon.", full=keep(self.app.db, whole))
        self.assertEqual(front_now(self.app.db, self.app.config)["text"], whole, "not only what was new")

    def test_a_long_page_what_is_in_view_first_not_its_top(self) -> None:
        sections = "".join(f"\n\n## Part {n}\n" + f"Line {n} of the harbour guide. " * 40 for n in range(1, 9))
        whole = "THE TOP OF THE HARBOUR GUIDE." + sections
        in_view = "Line 6 of the harbour guide. The ferry leaves from pier six."
        self.event("application.focused", "firefox.exe", pid=1, window_title="Harbour guide - Firefox")
        self.event("screen.text", "firefox.exe", window_title="Harbour guide - Firefox", handle=7,
                   text="The ferry leaves from pier six.", in_view=in_view, full=keep(self.app.db, whole))
        said = front_now(self.app.db, self.app.config, most=2500)["text"]
        self.assertLessEqual(len(said), 2500)
        self.assertIn("pier six", said)
        self.assertLess(said.index("pier six"), said.index("Part 1"), "what is in view before the page's parts")

    def test_a_terminal_whose_title_mark_changed_is_still_found(self) -> None:
        self.event("application.focused", "WindowsTerminal.exe", pid=1, window_title="✳ Fix the tide tests")
        self.event("screen.text", "WindowsTerminal.exe", window_title="◑ Fix the tide tests", handle=9,
                   text="3 tests failed in tide_test.py")
        self.assertEqual(front_now(self.app.db, self.app.config)["text"], "3 tests failed in tide_test.py")

    def test_a_window_read_before_it_came_to_the_front_is_read(self) -> None:
        self.event("screen.text", "notepad.exe", window_title="harbour.txt - Notepad", handle=5,
                   text="Pier six, at noon.")
        self.event("application.focused", "firefox.exe", pid=1, window_title="Tides - Firefox")
        self.event("application.focused", "notepad.exe", pid=2, window_title="harbour.txt - Notepad")
        self.assertEqual(front_now(self.app.db, self.app.config)["text"], "Pier six, at noon.",
                         "it did not change since: its last reading")

    def test_its_latest_reading_by_its_window_whatever_its_title_says(self) -> None:
        self.event("application.focused", "WindowsTerminal.exe", pid=1, window_title="Fix the tide tests")
        self.event("screen.text", "WindowsTerminal.exe", window_title="Fix the tide tests", handle=9,
                   text="running the tests")
        self.event("screen.text", "WindowsTerminal.exe", window_title="Tide tests fixed", handle=9,
                   text="all 12 passed")
        said = front_now(self.app.db, self.app.config)
        self.assertEqual((said["text"], said["handle"]), ("all 12 passed", "9"))


class KeysTests(unittest.TestCase):
    def test_an_address_normalized(self) -> None:
        self.assertEqual(jl.page_key("https://www.Example.org/Watch/?v=abc&utm_source=x&t=40#top"),
                         "example.org/watch?v=abc")
        self.assertEqual(jl.page_key("http://example.org/a/"), jl.page_key("https://example.org/a?trackid=9"))
        self.assertEqual(jl.page_key(""), "")

    def test_a_flag_by_its_page_and_its_titles_words(self) -> None:
        one = {"title": "✳ Fix the tide tests", "address": ""}
        two = {"title": "◑ Fix the tide tests", "address": ""}
        self.assertEqual(jl.flag_key(one, "a"), jl.flag_key(two, "b"), "a spinner's mark is not the title")
        page = dict(BEANS)
        moved = dict(BEANS, address=BEANS["address"] + "?utm_campaign=y")
        self.assertEqual(jl.flag_key(page), jl.flag_key(moved))
        self.assertNotEqual(jl.flag_key(page), jl.flag_key(dict(BEANS, address="https://beanclub.example.org/b")))


class RecommendationTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.models = FakeModels()
        self.shown = dict(BEANS, handle="7")
        self.after = None

        def large_then_moved(request, role=None, invoke=self.models.invoke):
            said = invoke(request, role)
            if role != "fast_reply" and self.after is not None:
                self.shown = dict(self.after)
            return said
        self.judge = jl.Judgment(self.app.db, self.models, self.app.config, self.app.paths.data_dir,
                                 screen=lambda: dict(self.shown), context=lambda: "",
                                 tell=lambda t, m, **k: self.app.delivery.send("judgment", t, m, **k),
                                 search=lambda q: {"results": [{"url": "https://soak.example.net/chart"}]},
                                 fetch=lambda url: {"url": url, "text": "a chart"}, later=lambda job: job(),
                                 say_in_chat=lambda t, m, **k: self.app.delivery.send("agent_chat", t, m, **k))
        self.models.invoke = large_then_moved
        self.now = datetime.now(timezone.utc)

    def told(self):
        """The chats the agent started - notifications, its own sender's."""
        return [one for one in self.app.db.query("SELECT message, metadata FROM notifications")
                if '"agent_chat"' in str(one["metadata"] or "")]

    def kept(self):
        from personalized_agent.agent.reports import did_since
        return [one for one in did_since(self.app.db) if one["kind"] == jl.RECOMMENDATION_KEPT]

    def large_calls(self):
        return [one for one in self.models.asked if one[1] != "fast_reply"]

    def test_still_on_the_page_said_at_once(self) -> None:
        self.models.small.append(answer(chat=FLAG))
        self.assertEqual(self.judge.tick(self.now)["chat"], "started")
        rows = self.told()
        self.assertEqual(len(rows), 1)
        meta = json.loads(rows[0]["metadata"])
        self.assertEqual(meta["adds"], "soaking times for every bean on one page")
        self.assertEqual(self.kept(), [])

    def test_one_page_flagged_once_whatever_the_model_calls_it(self) -> None:
        self.models.small.append(answer(chat=FLAG))
        self.judge.tick(self.now)
        self.shown["text"] += " Rinse them."
        self.models.small.append(answer(chat=dict(FLAG, about="beans, worded anew")))
        self.assertEqual(self.judge.tick(self.now + timedelta(minutes=2))["chat"], "looked for before")
        self.assertEqual(len(self.large_calls()), 1)

    def test_moved_on_kept_for_the_next_reports_own_section(self) -> None:
        self.after = {"application": "OUTLOOK.EXE", "title": "Harbour fees - Inbox - Outlook", "handle": "11",
                      "text": "The harbour fees go up in March."}
        self.models.small.append(answer(chat=FLAG))
        self.assertEqual(self.judge.tick(self.now)["chat"], "started")
        self.assertEqual(self.told(), [], "not told now")
        kept = self.kept()
        self.assertEqual([one["title"] for one in kept], ["the Bean Club soaking page"])
        self.assertEqual(kept[0]["ref"], "https://soak.example.net/chart")
        from personalized_agent.agent.reports import did_since
        model = self.app.notify_model
        model.did_since = lambda since: did_since(self.app.db, since)
        sections = model._gather("", datetime.now(timezone.utc))
        self.assertEqual([(one["title"], one["url"]) for one in sections["recommended"]],
                         [("the Bean Club soaking page", "https://soak.example.net/chart")])
        self.assertNotIn("the Bean Club soaking page", [one["title"] for one in sections["done"]])
        from personalized_agent.agent.notify_model import report
        page = report.page({"id": "rep_1", "at": self.now.isoformat(), "sections": sections}, [], lambda t, *a: t)
        self.assertIn("Recommended for you", page)
        self.assertIn('href="https://soak.example.net/chart"', page)

    def test_another_window_of_the_same_subject_is_still_on_it(self) -> None:
        self.after = {"application": "WINWORD.EXE", "title": "beans.docx - Word", "handle": "12",
                      "text": "My soaking chart for the Bean Club: pinto, kidney, black."}
        self.models.small.append(answer(chat=FLAG))
        self.judge.tick(self.now)
        self.assertEqual(len(self.told()), 1, "a screen of the same subject: still on it")

    def test_nothing_it_adds_or_a_page_opened_before_nothing_sent(self) -> None:
        self.models.large = dict(self.models.large, adds="")
        self.models.small.append(answer(chat=FLAG))
        self.judge.tick(self.now)
        self.assertEqual((self.told(), self.kept()), ([], []))
        self.models.large = dict(self.models.large, adds="soaking times")
        self.event("browser.navigation", url="https://soak.example.net/chart?utm_source=mail", title="Chart")
        self.shown = dict(BEANS, handle="7", address="https://beanclub.example.org/other", text="Other beans.")
        self.models.small.append(answer(chat=FLAG))
        self.judge.tick(self.now + timedelta(minutes=2))
        self.assertEqual(len(self.large_calls()), 2)
        self.assertEqual((self.told(), self.kept()), ([], []), "the user opened that page already")

    def test_the_users_things_go_to_the_large_model_alone(self) -> None:
        self.app.things.add("Make a soaking chart for the bean club", status="open")
        self.app.things.add("Renew the harbour permit", status="open")
        self.models.small.append(answer(chat=FLAG))
        self.judge.tick(self.now)
        small = json.loads([one for one in self.models.asked if one[1] == "fast_reply"][0][0].messages[0]["content"])
        self.assertNotIn("things_going_on", small, "the minute's look: the screen alone")
        large = json.loads(self.large_calls()[0][0].messages[0]["content"])
        self.assertEqual([one["title"] for one in large["things_going_on"]],
                         ["Make a soaking chart for the bean club"])


class RulesMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile
        from pathlib import Path
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)

    def run_it(self):
        from types import SimpleNamespace
        from personalized_agent.migrations import m0010_recommendation_rules as m
        return m.run(SimpleNamespace(data_dir=self.data))

    def test_no_longer_written_the_defaults_apart(self) -> None:
        """2026-12-03 ("你就两份md，每次只更新初始md就行"): the rules are the application's defaults now, read with
        every call - never written into the user's md. Since 2026-12-15 they are the agent chat's
        (resources/step_rules/agent_chat.md): what is worth finding is what its chats bring."""
        notes = StepNotes("agent_chat", steps_root(self.data))
        notes.write_md("Pages over videos.", "the user said so")
        self.assertFalse(self.run_it()["written"])
        self.assertEqual(notes.md(), "Pages over videos.")
        given = notes.context()
        self.assertIn("## What is worth finding", given)
        self.assertIn("For fun", given)

if __name__ == "__main__":
    unittest.main()
