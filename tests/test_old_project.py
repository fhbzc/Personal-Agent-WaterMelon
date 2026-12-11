"""BACK TO AN OLD PROJECT (the user, 2026-11-07): "New work begins" taken out; back for a while at a
project left for days, the model looks at the screen and, if it is that project, says what was done,
what is left and where its things are. The two lines come from the user's own weeks. And what of a
piece of work is kept where, written with its tasks."""

from __future__ import annotations

import base64
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.heartbeat.activity import signals as sg
from personalized_agent.heartbeat.activity.operations import ProjectMatcher
from personalized_agent.heartbeat.states import task_projects as tp

#: A one-pixel picture.
PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


class WhenItIsSaidTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.signals = self.agent.app.activity_signals

    def _now(self, **more):
        said = {"present": True, "project_id": "p-orchard", "date": "2026-03-11",
                "project_dwell_minutes": 3.0, "project_days_since": 5.0,
                "old_project_least_minutes": 2.0, "old_project_least_days": 3.0}
        said.update(more)
        return said

    def test_back_long_enough_at_one_left_long_enough_until_told_that_day(self) -> None:
        self.assertTrue(self.signals._old_project(self._now()))
        self.assertTrue(self.signals._old_project(self._now()),
                        "looked at and not told: the day's chance is not spent")
        self.signals._set_kv(sg.OLD_TOLD.format("p-orchard"), "2026-03-11")
        self.assertFalse(self.signals._old_project(self._now()), "told: not again that day")
        self.assertTrue(self.signals._old_project(self._now(date="2026-03-12")))

    def test_a_window_looked_at_waits_half_an_hour_another_does_not(self) -> None:
        at = datetime(2026, 3, 11, 15, 0, tzinfo=timezone.utc)
        slack = {"application": "slack.exe", "title": "general (Channel) - Lab - Slack"}
        self.signals._set_kv(sg.OLD_LOOKED.format(sg.old_window_key(**slack)), at.isoformat())
        self.assertFalse(self.signals._old_project(self._now(
            at=(at + timedelta(minutes=29)).isoformat(), **slack)))
        self.assertTrue(self.signals._old_project(self._now(
            at=(at + timedelta(minutes=31)).isoformat(), **slack)))
        self.assertTrue(self.signals._old_project(self._now(
            at=(at + timedelta(minutes=10)).isoformat(), application="Code.exe",
            title="answers.csv - orchard - Visual Studio Code")), "another window: only the 5 minutes")

    def test_today_is_the_users_day_not_utcs(self) -> None:
        """The user, 2026-11-07: "今天是用用户的time zone判断的" - the zone the computer is in."""
        moment = datetime(2026, 3, 12, 3, 30, tzinfo=timezone.utc)
        self.signals.idle = lambda: 1.0
        said = self.signals.snapshot(moment)
        self.assertEqual(said["date"], moment.astimezone().date().isoformat())
        self.assertTrue(self.signals._old_project(self._now(date=said["date"])))
        self.signals._set_kv(sg.OLD_TOLD.format("p-orchard"), said["date"])
        self.assertFalse(self.signals._old_project(self._now(date=said["date"])))

    def test_not_for_a_glance_a_recent_one_a_new_one_or_nobody(self) -> None:
        self.assertFalse(self.signals._old_project(self._now(project_dwell_minutes=0.3)))
        self.assertFalse(self.signals._old_project(self._now(project_days_since=2.0)))
        self.assertFalse(self.signals._old_project(self._now(project_days_since=-1.0)),
                         "never worked on before is not an old one")
        self.assertFalse(self.signals._old_project(self._now(present=False)))
        self.assertFalse(self.signals._old_project(self._now(project_id="")))

    def test_the_event_is_said_with_the_rest(self) -> None:
        looked = SimpleNamespace(_previous={"project_id": "p-orchard"}, _closing_up=lambda: False,
                                 _old_project=lambda now: True)
        said = sg.Signals._events_of(looked, {
            "present": False, "back_after_minutes": 0, "date": "2026-03-11",
            "project_id": "p-orchard", "project_days_since": 5.0, "project_dwell_minutes": 3.0,
            "depth": "", "activity": "",
            "mode": ""})
        self.assertEqual(said, ["old_project"])

    def test_the_time_is_the_projects_own_and_carries_over_a_quarter(self) -> None:
        start = datetime(2026, 3, 11, 9, 0, tzinfo=timezone.utc)
        first = SimpleNamespace(start=start, minutes=15)
        self.signals._live = {"dwell": 60.0}
        self.assertEqual(self.signals._dwell(first, "p-orchard", start + timedelta(minutes=14)), 60.0)
        second = SimpleNamespace(start=start + timedelta(minutes=15), minutes=15)
        self.signals._live = {"dwell": 70.0}
        self.assertEqual(self.signals._dwell(second, "p-orchard", start + timedelta(minutes=17)),
                         130.0)
        self.assertEqual(self.signals._dwell(second, "p-harbour", start + timedelta(minutes=17)),
                         70.0, "another project before it adds nothing")
        self.signals._live = {"dwell": 900.0}
        third = SimpleNamespace(start=start + timedelta(minutes=45), minutes=15)
        self.assertEqual(self.signals._dwell(third, "p-orchard", start + timedelta(minutes=46)),
                         60.0, "never more than the time there was")

    def test_by_paths_only_names_that_are_the_projects_alone(self) -> None:
        with mock.patch.object(self.signals, "_path_map", lambda: {
                "orchard_survey": {"p-orchard"}, "shared_notes": {"p-orchard", "p-harbour"}}):
            self.assertEqual(self.signals._seconds_by_paths({
                "t:orchard_survey - Visual Studio Code": 50.0, "p:shared_notes": 40.0,
                "h:example.org": 30.0}, "p-orchard"), 50.0)

    def test_by_history_only_what_speaks_for_it(self) -> None:
        matcher = ProjectMatcher()
        start = datetime(2026, 3, 10, 9, tzinfo=timezone.utc)
        matcher.learn([("p-orchard", {"t:orchard.ipynb": 600.0, "h:mail.example": 60.0}, start),
                       ("p-harbour", {"t:tides.py": 600.0, "h:mail.example": 600.0},
                        start + timedelta(hours=2))])
        self.assertEqual(matcher.seconds_for({"t:orchard.ipynb": 80.0, "h:mail.example": 40.0},
                                             "p-orchard"), 80.0)


class TheLinesFromTheirWeeksTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.signals = self.agent.app.activity_signals
        self.db = self.signals.db
        self.now = datetime.now(timezone.utc).astimezone().replace(hour=12, minute=0, second=0,
                                                                  microsecond=0)

    def _window(self, when: datetime, rate: float, project: str = "") -> None:
        self.db.execute("INSERT INTO activity_windows (start_at, minutes, local_start, main, "
                        "switch_rate, project_id) VALUES (?, 15, ?, 'coding', ?, ?)",
                        (when.astimezone(timezone.utc).isoformat(), when.isoformat(), rate, project))

    def test_too_little_seen_two_minutes_and_three_days(self) -> None:
        self.assertEqual(self.signals._old_project_lines(self.now),
                         {"old_project_least_minutes": 2.0, "old_project_least_days": 3.0})

    def test_from_how_they_move_and_how_long_they_leave_a_project(self) -> None:
        for one in range(7):             # two projects, each every 4 days: 12 times away of 4
            self._window(self.now - timedelta(days=4 * one, hours=2), 0.0, "p-orchard")
            self._window(self.now - timedelta(days=4 * one, hours=3), 0.0, "p-harbour")
        for one in range(12):            # 90 focus changes an hour: 40 s a window, four of them
            self._window(self.now - timedelta(days=one, hours=1), 90.0)
        said = self.signals._old_project_lines(self.now)
        self.assertEqual(said["old_project_least_days"], 4.0)
        self.assertEqual(said["old_project_least_minutes"], 2.7)

    def test_held_between_their_bounds(self) -> None:
        for one in range(12):            # daily, 600 changes an hour
            self._window(self.now - timedelta(days=one, hours=1), 600.0, "p-orchard")
        said = self.signals._old_project_lines(self.now)
        self.assertEqual(said["old_project_least_days"], 2.0)
        self.assertEqual(said["old_project_least_minutes"], 1.0)


class SummariesAreAKindOfTheirOwnTests(unittest.TestCase):
    """The user, 2026-11-07: back to an old project and the evening report are summaries; the line
    beside the avatar says what kinds wait."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_the_line_a_row_a_kind_notifications_summaries_recommendations(self) -> None:
        from personalized_agent.common.notifications import waiting_lines
        same = lambda text: text  # noqa: E731
        self.assertEqual(waiting_lines({"Recommended content": 2, "Summaries": 1, "Reminders": 1,
                                        "Needs you": 1, "Work update": 1}, same),
                         [("notifications", "3 notifications"), ("summaries", "1 summary"),
                          ("recommendations", "2 recommendations")])
        self.assertEqual(waiting_lines({"Summaries": 2}, same), [("summaries", "2 summaries")])
        self.assertEqual(waiting_lines({}, same), [])
        zh = {"{0} summary": "{0} 条总结", "{0} recommendations": "{0} 条推荐"}
        self.assertEqual(waiting_lines({"Summaries": 1, "Recommended content": 2}, zh.get),
                         [("summaries", "1 条总结"), ("recommendations", "2 条推荐")])

    def test_each_row_its_colour(self) -> None:
        from personalized_agent.common.notifications import LINE_KINDS
        from personalized_agent.ui import desktop
        colours = [desktop.WAITING_INK[kind] for kind, _groups, _said in LINE_KINDS]
        self.assertEqual(len(set(colours)), len(LINE_KINDS), "each its own")
        self.assertEqual(desktop.SUMMARY_DOT, desktop.WAITING_INK["summaries"])


class ResourcesTests(unittest.TestCase):

    def test_a_task_keeps_only_places_its_states_have(self) -> None:
        places = ["D:\\work\\orchard\\answers.csv", "https://maps.example/orchards?x=1"]
        got = tp.read_resources([
            {"kind": "main", "where": "D:\\work\\orchard", "what": "its folder"},
            {"kind": "main", "where": "D:\\work\\orchard\\answers.csv", "what": "the answers"},
            {"kind": "page", "where": "https://elsewhere.example/", "what": "made up"},
            {"kind": "strange", "where": "https://maps.example/orchards?x=1", "what": "the map"},
            {"kind": "data", "where": "D:\\work\\orchard", "what": "twice"}], places)
        self.assertEqual([(one["kind"], one["where"]) for one in got], [
            ("main", "D:\\work\\orchard"), ("other", "D:\\work\\orchard\\answers.csv"),
            ("other", "https://maps.example/orchards?x=1")])
        self.assertEqual(tp.read_resources("not a list", places), [])

    def test_a_project_has_each_place_once_its_main_first(self) -> None:
        tasks = [{"ends_at": "2026-03-05", "resources": [
                     {"kind": "data", "where": "D:\\work\\orchard\\answers.csv", "what": "answers"},
                     {"kind": "main", "where": "D:\\work\\orchard", "what": "its folder"}]},
                 {"ends_at": "2026-03-01", "resources": [
                     {"kind": "main", "where": "D:/work/orchard/", "what": "older words"},
                     {"kind": "main", "where": "D:\\old\\orchard", "what": "where it was"}]}]
        got = tp.resources_of(tasks)
        self.assertEqual(got[0], {"kind": "main", "where": "D:\\work\\orchard", "what": "its folder",
                                  "tasks": 2, "last": "2026-03-05"})
        self.assertEqual([one["kind"] for one in got].count("main"), 1)
        self.assertEqual(len(got), 3)

    def test_written_with_its_tasks_and_read_back(self) -> None:
        state = SimpleNamespace(id="st1", title="Cleaning answers", detail="",
                                metadata={"kind": "work",
                                          "sources": ["D:\\work\\orchard\\answers.csv"]})
        answer = {"tasks": [{"title": "Clean the answers", "states": ["s1"], "resources": [
            {"kind": "data", "where": "D:\\work\\orchard\\answers.csv", "what": "the answers"}]}]}
        written = tp.read_tasks(answer, [state], {"st1": "s1"}, {})
        self.assertEqual(written[0]["resources"][0]["what"], "the answers")
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        store = tp.RunTasks(agent.app.db)
        store.add([dict(written[0], id="t-9", project_id="p-orchard")])
        self.assertEqual(store.one("t-9")["resources"], written[0]["resources"])

    def test_the_writer_is_asked_for_them(self) -> None:
        self.assertIn('"resources"', tp.WRITER_SYSTEM)
        self.assertIn("a link someone posted in a chat", tp.WRITER_SYSTEM)


if __name__ == "__main__":
    unittest.main()
