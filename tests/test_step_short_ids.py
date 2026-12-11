"""THE EVENTS' IDS SHORT, BOTH WAYS (the user, 2026-12-04: "注意模型写的时候也可以用这个短编号，最后用代码换回来"): a step is
shown `ev1`, `ev2`... for the events' ids, opens by them, writes them, and what it wrote is read with the ids; and a
title or an address said once in a stretch, an address whole ("https:// 这些不要去掉了").
Everything here is made up."""

from __future__ import annotations

import json
import unittest
from datetime import timedelta
from types import SimpleNamespace

from support import TemporaryAgent

from personalized_agent.common.events.models import ListenerEvent, utcnow
from personalized_agent.heartbeat.core import heartbeat as beat


class AliasesTests(unittest.TestCase):
    def test_both_ways_and_an_unknown_number_left(self) -> None:
        aliases = beat.EventAliases()
        said = aliases.shorten("ids: event_0123456789abcdef, event_fedcba9876543210, event_0123456789abcdef")
        self.assertEqual(said, "ids: ev1, ev2, ev1")
        self.assertEqual(aliases.expand('{"materials": ["ev2", "ev1"], "detail": "ev9 and every day"}'),
                         '{"materials": ["event_fedcba9876543210", "event_0123456789abcdef"], '
                         '"detail": "ev9 and every day"}')
        self.assertEqual(aliases.expand_one(" ev2 "), "event_fedcba9876543210")
        self.assertEqual(aliases.expand_one("event_0123456789abcdef"), "event_0123456789abcdef")


def _reply(text, tool_calls=None):
    return SimpleNamespace(text=text, stop_reason="end_turn", tool_calls=tool_calls, usage=None,
                           raw_content=text, model="fake", provider="fake")


class _Models:
    """step_state opens its first event by its short number, then answers citing it."""

    def __init__(self) -> None:
        self.asked = []

    def invoke(self, request, *args, **kwargs):
        self.asked.append(request)
        if request.task == "heartbeat:step_state":
            if len([one for one in self.asked if one.task == request.task]) == 1:
                return _reply("Reading it whole.", tool_calls=[SimpleNamespace(
                    id="call_1", name="open_by_id", arguments={"ids": ["ev1"]})])
            return _reply(json.dumps({"states": [{"title": "Counting the orchard's pear trees",
                                                  "detail": "In the survey sheet.", "materials": ["ev1"]}]}))
        if request.task == "heartbeat:step_people":
            return _reply('{"people": []}')
        return _reply('{"notifications": []}')

    def resolve(self, *a, **k):
        return SimpleNamespace(to_dict=lambda: {})

    def check_availability(self, *a, **k):
        return SimpleNamespace(available=True, to_dict=lambda: {}, state=None)


class TheStepUsesThemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.beat = self.app.heartbeat
        self.beat.models = self.models = _Models()
        self.app.config.set("heartbeat_interval_seconds", 900)
        self.app.config.set(beat.SUMMARISED_UNTIL, (utcnow() - timedelta(minutes=15)).isoformat(), internal=True)
        event = ListenerEvent(event_type="screen.text", source="screen", timestamp=utcnow() - timedelta(minutes=3),
                              application="firefox.exe",
                              data={"text": "Orchard survey: the pear trees, row four",
                                    "url": "https://www.example.org/orchard/survey", "window_title": "Survey"})
        self.app.raw_store.add_event(event)
        self.event_id = event.id

    def test_shown_short_opened_and_written_by_them_read_back_whole(self) -> None:
        opened, answers = [], []
        run_tool, ask = self.beat._run_state_tool, self.beat._ask_step_one

        def watch_tool(floor, name, arguments, *a, **k):
            outcome = run_tool(floor, name, arguments, *a, **k)
            opened.append(floor.trail[-1].get("id"))
            return outcome

        def watch_ask(*a, **k):
            response = ask(*a, **k)
            if a and getattr(a[0], "id", "") == "step_state":
                answers.append(response.text)
            return response

        self.beat._run_state_tool, self.beat._ask_step_one = watch_tool, watch_ask
        self.beat.run_once(trigger="manual_debug")
        first = next(one for one in self.models.asked if one.task == "heartbeat:step_state")
        message = first.messages[0]["content"]
        self.assertNotIn(self.event_id, message, "never the long id")
        self.assertIn("ids: ev1", message)
        self.assertIn("url: https://www.example.org/orchard/survey", message, "an address whole")
        self.assertEqual(opened, [self.event_id], "opened by its short number, the event itself read")
        self.assertTrue(answers and self.event_id in answers[0] and '"ev1"' not in answers[0],
                        "what it wrote read with the id")


class EachNameOnceTests(unittest.TestCase):
    def test_a_title_said_once_in_a_stretch(self) -> None:
        events = [{"event_type": "screen.text", "application": "firefox.exe", "timestamp": utcnow().isoformat(),
                   "data": {"window_title": "Survey", "url": "http://example.org/a"}},
                  {"event_type": "screen.text", "application": "firefox.exe", "timestamp": utcnow().isoformat(),
                   "data": {"window_title": "Survey", "url": "http://example.org/b"}}]
        text = beat.StateFloor(minutes=15, events=events, states=[])._events_text()
        self.assertEqual(text.count("window_title: Survey"), 1)
        self.assertIn("url: http://example.org/a", text)
        self.assertIn("url: http://example.org/b", text)


class AFileOpenedInTheBrowserTests(unittest.TestCase):
    """2026-12-08: "修 %20 的问题" - a file:// address's path given with its %20s turned back into spaces."""

    ADDRESS = "file:///C:/Users/someone/Shared%20Papers/cv%20final.pdf"

    def test_the_path_beside_the_address(self) -> None:
        from personalized_agent.common.local_files import path_of_file_url
        events = [{"event_type": "browser.navigation", "application": "Chrome", "timestamp": utcnow().isoformat(),
                   "data": {"title": "cv final.pdf", "url": self.ADDRESS}},
                  {"event_type": "browser.navigation", "application": "Chrome", "timestamp": utcnow().isoformat(),
                   "data": {"title": "Survey", "url": "https://example.org/a%20b"}}]
        text = beat.StateFloor(minutes=15, events=events, states=[])._events_text()
        local = path_of_file_url(self.ADDRESS)
        self.assertIn("url: " + self.ADDRESS, text, "the address whole, as before")
        self.assertIn(f"file on this computer: {local}", text)
        self.assertEqual(local.name, "cv final.pdf")
        self.assertIn("Shared Papers", str(local))
        self.assertEqual(text.count("file on this computer:"), 1, "a web address is no file")

    def test_none_for_a_web_address_or_a_share(self) -> None:
        from personalized_agent.common.local_files import path_of_file_url
        self.assertIsNone(path_of_file_url("https://example.org/a%20b"))
        self.assertIsNone(path_of_file_url("file://server/share/a.pdf"))
        self.assertEqual(path_of_file_url("file:///C:/notes/%E7%AE%80%E5%8E%86.pdf").name, "简历.pdf")

    def test_the_trail_gives_it_as_the_path(self) -> None:
        entry = beat._event_for_trail({"event_type": "browser.navigation", "data": {"url": self.ADDRESS}})
        self.assertTrue(entry["path"].endswith("cv final.pdf"))
        self.assertNotIn("%20", entry["path"])


if __name__ == "__main__":
    unittest.main()
