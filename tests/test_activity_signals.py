"""THE ACTIVITY SIGNALS (heartbeat/activity/): real-time signals by code - the windows, the user's day, what is in
front. Moved from tests/test_monitor.py when the Monitor was deleted (the user, 2026-11-23: "monitor删掉"); its
Activators' tests went with it. Everything here is made up."""

from __future__ import annotations

import json
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.heartbeat.activity.types import Window


class SignalsTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.signals = self.agent.app.activity_signals
        self.idle = [1.0]
        self.signals.idle = lambda: self.idle[0]

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_a_project_only_glanced_at_before_is_not_new_work(self) -> None:
        """The user, 2026-11-07: read a minute at a time on three days, never a window's main work,
        it was "never worked on before" - its own states say when it was."""
        db = self.signals.db
        midnight = datetime(2026, 3, 11, tzinfo=timezone.utc).astimezone().replace(
            hour=0, minute=0, second=0, microsecond=0)
        for ident, starts in (("s-old", (midnight - timedelta(days=1, hours=3)).isoformat()),
                              ("s-today", (midnight + timedelta(hours=9)).isoformat())):
            db.execute("INSERT INTO states (id, title, detail, source, about, starts_at, ends_at, "
                       "status, created_at, updated_at, metadata) VALUES (?, 'Tidewell', '', 'agent', "
                       "'user', ?, '', 'active', ?, ?, '{}')", (ident, starts, starts, starts))
        for ident, members in (("p-glanced", ["s-old", "s-today"]), ("p-fresh", ["s-today"])):
            db.execute("INSERT INTO state_tasks (id, number, members, described, created_at, "
                       "updated_at) VALUES (?, 1, ?, '{}', ?, ?)",
                       (ident, json.dumps(members), midnight.isoformat(), midnight.isoformat()))
        self.assertEqual(self.signals._days_since("p-glanced", midnight), 2.0)
        self.assertEqual(self.signals._days_since("p-fresh", midnight), -1.0)
        self.assertEqual(self.signals._days_since("p-nowhere", midnight), -1.0)

    def test_back_after_an_absence(self) -> None:
        now = datetime.now(timezone.utc)
        self.signals.snapshot(now)
        self.idle[0] = 2400.0                    # forty minutes with no keyboard
        away = self.signals.snapshot(now + timedelta(seconds=10))
        self.assertFalse(away["present"])
        self.idle[0] = 2.0
        back = self.signals.snapshot(now + timedelta(seconds=20))
        self.assertIn("back", back["events"])
        self.assertGreaterEqual(back["back_after_minutes"], 39)
        self.assertNotIn("back", self.signals.snapshot(now + timedelta(seconds=30))["events"],
                         "said once")

    def test_a_key_pressed_at_the_lock_screen_is_nobody_back(self) -> None:
        now = datetime.now(timezone.utc)
        self.signals.snapshot(now)
        self.idle[0] = 2400.0
        self.signals.snapshot(now + timedelta(seconds=10))
        self.idle[0] = 2.0
        self.signals._front = lambda _local: {"application": "LockApp.exe", "title": ""}
        locked = self.signals.snapshot(now + timedelta(seconds=20))
        self.assertFalse(locked["present"])
        self.assertNotIn("back", locked["events"])
        self.signals._front = lambda _local: {"application": "chrome.exe", "title": ""}
        self.assertIn("back", self.signals.snapshot(now + timedelta(seconds=30))["events"])

    def _say(self, held="", microphone=(), programs=()):
        self.signals.platform = SimpleNamespace(what_holds_the_screen=lambda: held,
                                                microphone_users=lambda: list(microphone))
        self.signals.programs = lambda: list(programs)
        self.signals._running_due = 0.0
        return self.signals.snapshot(datetime.now(timezone.utc))

    def _in_front(self, application, title):
        self.signals._front = lambda _local: {"application": application, "title": title}

    def test_what_is_running_is_a_signal(self) -> None:
        said = self._say(programs=["chrome", "zoom"])
        self.assertEqual(said["running"], "chrome, zoom")
        self.assertFalse(said["in_meeting"], "a meeting program open is no meeting")

    def test_a_lock_screen_is_a_signal(self) -> None:
        self._in_front("LockApp.exe", "")
        self.assertTrue(self._say()["screen_locked"])
        self._in_front("chrome.exe", "Seeds")
        self.assertFalse(self._say()["screen_locked"])

    def test_slides_shown_are_told_from_reading_about_them(self) -> None:
        self._in_front("POWERPNT.EXE", "PowerPoint Slide Show - Beds.pptx")
        self.assertTrue(self._say()["presenting"])
        self._in_front("POWERPNT.EXE", "Beds.pptx - PowerPoint")
        self.assertFalse(self._say()["presenting"], "editing them")
        self._in_front("chrome.exe", "Beds - Google Slides")
        self.assertFalse(self._say()["presenting"], "editing them in a page")
        self.assertTrue(self._say(held="fullscreen")["presenting"], "over the whole screen")
        self._in_front("chrome.exe", "A film")
        said = self._say(held="fullscreen")
        self.assertTrue(said["full_screen"])
        self.assertFalse(said["presenting"], "a film is no presentation")
        self.assertTrue(self._say(held="presentation")["presenting"], "the system says so")

    def test_a_meeting_is_told_by_its_window_process_or_microphone(self) -> None:
        self._in_front("Zoom.exe", "Zoom Meeting")
        self.assertTrue(self._say()["in_meeting"])
        self._in_front("Zoom.exe", "Zoom Workplace")
        self.assertFalse(self._say()["in_meeting"])
        self._in_front("Code.exe", "beds.py")
        self.assertTrue(self._say(programs=["CptHost"])["in_meeting"], "behind other windows")
        self.assertTrue(self._say(microphone=["msteams"])["in_meeting"])
        self.assertFalse(self._say(microphone=["chrome"])["in_meeting"], "voice typing in a page")
        self.signals._pages_lately = lambda _local: ["https://docs.example.org/notes"]
        self.assertFalse(self._say(microphone=["chrome"])["in_meeting"])
        self.signals._pages_lately = lambda _local: ["https://meet.google.com/abc-defg-hij"]
        self.assertTrue(self._say(microphone=["chrome"])["in_meeting"], "a meeting's own address")
        self.assertFalse(self._say()["in_meeting"], "the address alone: it may have been left")
        self.assertFalse(self._say(microphone=["audacity"])["in_meeting"], "recording is no call")
        self._in_front("chrome.exe", "Meet - abc-defg-hij")
        self.assertTrue(self._say()["in_meeting"])
        self._in_front("chrome.exe", "How to meet deadlines")
        self.assertFalse(self._say()["in_meeting"])

    def test_the_system_can_be_asked_here(self) -> None:
        from personalized_agent.platform_layer import get_platform
        here = get_platform().activity
        self.assertIn(here.what_holds_the_screen(), ("", "fullscreen", "presentation"))
        self.assertIsInstance(here.microphone_users(), list)

    def test_weeks_of_habits(self) -> None:
        local = datetime.now(timezone.utc).astimezone()
        windows = []
        for days in range(1, 15):
            day = (local - timedelta(days=days)).replace(hour=9, minute=0, second=0, microsecond=0)
            if day.weekday() >= 5 or (local.weekday() >= 5) != (day.weekday() >= 5):
                continue
            for n in range(8):                   # 09:00 to 11:00, a break after an hour
                windows.append(Window(start=day + timedelta(minutes=15 * n), main="writing",
                                      since_break_min=15.0 * ((n % 4) + 1), project="Garden book",
                                      project_id="project_garden"))
        self.signals.store.add(windows)
        said = self.signals.habits(local)
        if said["habit_days"] >= 3:
            self.assertEqual(said["usual_start_hour"], 9.0)
            self.assertEqual(said["usual_stretch_minutes"], 60.0)
            self.assertIn("Garden book", [one["project"] for one in said["projects_this_week"]])

    def test_the_work_stretch_and_the_steps_away_are_habits_too(self) -> None:
        from personalized_agent.heartbeat.activity.types import AWAY
        local = datetime.now(timezone.utc).astimezone()
        windows = []
        for days in range(1, 15):
            day = (local - timedelta(days=days)).replace(hour=9, minute=0, second=0, microsecond=0)
            if day.weekday() >= 5 or (local.weekday() >= 5) != (day.weekday() >= 5):
                continue
            # 09:00-10:15 at work, 30 min away, 10:45-12:00 at work.
            for n in range(10):
                away = n in (5, 6)
                windows.append(Window(start=day + timedelta(minutes=15 * n),
                                      main=AWAY if away else "writing",
                                      since_break_min=0.0 if away else 15.0 * ((n % 7) + 1),
                                      own_work_min=0.0 if away else 15.0 * ((n % 7) + 1)))
        self.signals.store.add(windows)
        said = self.signals.habits(local)
        if said["habit_days"] >= 3:
            self.assertEqual(said["usual_absence_minutes"], 30.0)
            self.assertGreater(said["usual_work_stretch_minutes"], 0)


class TheUsersDayTests(unittest.TestCase):
    """The user, 2026-11-07: a day from waking to sleep - some end after midnight, and asleep the
    computer may be on, untouched; the report ahead of the end of their day."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.signals = self.agent.app.activity_signals
        self.signals.idle = lambda: 0.0

    def tearDown(self) -> None:
        self.agent.cleanup()

    @staticmethod
    def _work(start, hours, main="writing"):
        return [Window(start=start + timedelta(minutes=15 * n), main=main)
                for n in range(int(hours * 4))]

    def test_the_time_away_runs_together_and_the_unwatched_time_is_away(self) -> None:
        from personalized_agent.heartbeat.activity import signals as sg
        from personalized_agent.heartbeat.activity.types import AWAY
        start = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)
        windows = (self._work(start, 1) + self._work(start + timedelta(hours=1), 1, AWAY)
                   + self._work(start + timedelta(hours=2), 1)
                   + self._work(start + timedelta(hours=10), 1))
        runs = sg.away_runs(windows)
        self.assertEqual([(a.hour, b.hour, closed) for a, b, closed in runs],
                         [(10, 11, True), (12, 19, True)], "away, then not watched")

    def test_after_midnight_it_is_still_the_day_they_woke_on(self) -> None:
        local = datetime.now(timezone.utc).astimezone()
        today = local.replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday = today - timedelta(days=1)
        # Up late two nights ago, asleep, then a day from 10:00 to 01:30 last night.
        self.signals.store.add(self._work(yesterday - timedelta(hours=1), 1)
                               + self._work(yesterday + timedelta(hours=10), 15.5))
        at_one = today + timedelta(hours=1)
        began = self.signals.day_began(at_one, True)
        self.assertEqual(began, (yesterday + timedelta(hours=10)).astimezone())
        # Asleep at 08:00, the computer on and untouched: still that day.
        self.assertEqual(self.signals.day_began(today + timedelta(hours=8), False), began)
        # Back at 09:00: a new day.
        back = Window(start=today + timedelta(hours=9), main="writing")
        self.assertEqual(self.signals.day_began(today + timedelta(hours=9, minutes=5), True, back),
                         (today + timedelta(hours=9)).astimezone())

    def test_the_report_is_due_by_when_their_days_end_after_midnight_too(self) -> None:
        from personalized_agent.heartbeat.activity.types import day_type
        local = datetime.now(timezone.utc).astimezone()
        kind = day_type(local.weekday())
        windows = []
        for days in range(1, 22):
            # On the clock of its own date: the clocks changed on 1 November.
            day = datetime.combine((local - timedelta(days=days)).date(),
                                   datetime.min.time().replace(hour=9)).astimezone()
            if day_type(day.weekday()) != kind:
                continue
            windows += self._work(day, 16)               # 09:00 to 01:00 the next morning
        self.signals.store.add(windows)
        nights = self.signals._nights(local - timedelta(days=28), local)
        if nights["usual_day_minutes"] >= 0:
            self.assertEqual(nights["evening_report_hour"], 25.0, "01:00 of their day")
            self.assertEqual(nights["usual_day_minutes"], 960.0)
            self.assertGreaterEqual(nights["sleep_least_minutes"], 120)

    def test_gone_for_the_night_ends_their_day_once(self) -> None:
        self.signals._closing_up = lambda: False
        self.signals._previous = {"present": True}
        morning = datetime(2026, 3, 3, 7, 0).astimezone()
        now = {"present": False, "away_minutes": 300.0, "sleep_least_minutes": 240.0,
               "day": "2026-03-02", "date": "2026-03-03", "back_after_minutes": 0.0,
               "worked_today_minutes": 600.0, "mode": "away", "project_id": "",
               "project_dwell_minutes": 0.0, "activity": "away", "at": morning.isoformat()}
        self.assertIn("day_ended", self.signals._events_of(now))
        self.assertNotIn("day_ended", self.signals._events_of(now), "once")
        self.assertNotIn("day_ended", self.signals._events_of(
            dict(now, day="2026-03-03", away_minutes=60.0)), "an hour away is no night")
        afternoon = datetime(2026, 3, 4, 18, 0).astimezone()
        self.assertNotIn("day_ended", self.signals._events_of(
            dict(now, day="2026-03-04", at=afternoon.isoformat())),
            "five hours away in the afternoon is no night")

    def test_a_long_time_away_in_the_day_is_no_night(self) -> None:
        """The user, 2026-11-07: "长离开里最像夜里的那段是" - a long class is not sleep."""
        local = datetime.now(timezone.utc).astimezone()
        today = local.replace(hour=0, minute=0, second=0, microsecond=0)
        # Asleep until 09:00, at work until 13:00, five hours out, back at 18:00.
        self.signals.store.add(self._work(today - timedelta(hours=2), 1)
                               + self._work(today + timedelta(hours=9), 4)
                               + self._work(today + timedelta(hours=18), 1))
        began = self.signals.day_began(today + timedelta(hours=19), True)
        self.assertEqual(began, (today + timedelta(hours=9)).astimezone())


class AVideoInFocusTests(unittest.TestCase):
    """The user, 2026-11-06: which window is on top says what they are at, not what an assistant
    is doing in a folder."""

    NOW = datetime(2026, 3, 11, 18, 10, tzinfo=timezone.utc)

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.made = self.agent.app.activity_signals
        self.rows = 0

    def _focus(self, seconds_ago, title, application="firefox.exe") -> None:
        self.rows += 1
        self.made.db.execute(
            "INSERT INTO raw_events (id, event_type, source, timestamp, application, data, metadata, "
            "processed) VALUES (?, 'application.focused', 'test', ?, ?, ?, '{}', 0)",
            (f"e{self.rows}", (self.NOW - timedelta(seconds=seconds_ago)).isoformat(), application,
             json.dumps({"window_title": title})))

    def test_watching_for_a_while(self) -> None:
        self._focus(120, "notes.txt - Notepad", "notepad.exe")
        self._focus(40, "Tide tables explained - YouTube")
        self.assertTrue(self.made._watching(self.NOW))

    def test_a_glance_is_not_watching(self) -> None:
        self._focus(120, "notes.txt - Notepad", "notepad.exe")
        self._focus(10, "Tide tables explained - YouTube")
        self.assertFalse(self.made._watching(self.NOW))

    def test_one_video_after_another_is_one_stretch(self) -> None:
        self._focus(120, "notes.txt - Notepad", "notepad.exe")
        self._focus(50, "Tide tables explained - YouTube")
        self._focus(5, "Spring tides - YouTube")
        self.assertTrue(self.made._watching(self.NOW))

    def test_back_at_work_it_is_over(self) -> None:
        self._focus(300, "Tide tables explained - YouTube")
        self._focus(10, "notes.txt - Notepad", "notepad.exe")
        self.assertFalse(self.made._watching(self.NOW))

    def test_nothing_seen_is_not_watching(self) -> None:
        self.assertFalse(self.made._watching(self.NOW))

    def _placed(self, paths_say="harbour") -> SimpleNamespace:
        live = SimpleNamespace(start=self.NOW - timedelta(minutes=5), minutes=5, project_id="", project="")
        self.made._labelling = {"started_in": {}, "matcher": None, "index": None}
        with mock.patch.object(self.made, "_place_by_paths", return_value=(paths_say, "Harbour")) as paths, \
                mock.patch.object(self.made, "_place_by_words", return_value=("", "")) as words:
            self.made._place_live(live, [], self.NOW, self.NOW)
        live.asked = (paths.called, words.called)
        return live

    def test_the_paths_stand_aside(self) -> None:
        self._focus(40, "Tide tables explained - YouTube")
        live = self._placed()
        self.assertEqual((live.project_id, live.asked), ("", (False, False)))

    def test_elsewhere_the_paths_speak(self) -> None:
        self._focus(40, "notes.txt - Notepad", "notepad.exe")
        live = self._placed()
        self.assertEqual((live.project_id, live.asked), ("harbour", (True, False)))

    def test_the_words_on_the_screen_place_nothing_under_way(self) -> None:
        self._focus(40, "notes.txt - Notepad", "notepad.exe")
        self.assertEqual((self._placed(paths_say="").project_id), "")


class WhatAWindowTeachesTests(unittest.TestCase):
    """The user, 2026-11-06: of what is in a window, the model says what belongs to which."""

    START = datetime(2026, 3, 11, 17, 15, tzinfo=timezone.utc)

    def _index(self):
        from personalized_agent.heartbeat.activity.projects import ProjectIndex
        a, b = self.START.isoformat(), (self.START + timedelta(minutes=15)).isoformat()
        rows = {"state_projects": [{"id": "p1", "name": "Harbour", "tasks": '["t1"]'}],
                "state_tasks": [{"id": "t1", "members": '["s1"]', "described": "{}", "archived_at": ""}],
                "FROM states": [
                    {"id": "s1", "title": "Survey", "detail": "", "starts_at": a, "ends_at": b,
                     "metadata": json.dumps({"sources": ["WindowsTerminal.exe window 'Tide work'"]})},
                    {"id": "s2", "title": "The week", "detail": "", "starts_at": a, "ends_at": b,
                     "metadata": json.dumps({"sources": [
                         "firefox.exe window 'Calendar - Week of March 9 \u2014 Mozilla Firefox'",
                         "https://example.org/watch/1"]})},
                    {"id": "s3", "title": "Old", "detail": "", "starts_at": a, "ends_at": b,
                     "metadata": "{}"}]}
        db = SimpleNamespace(query=lambda sql, _args=(): next(
            found for key, found in rows.items() if key in sql))
        return ProjectIndex(db, self.START, self.START + timedelta(minutes=15))

    def test_what_only_another_state_names_teaches_nothing_of_this_one(self) -> None:
        window = SimpleNamespace(start=self.START, minutes=15)
        items = {"t:tide work": 300.0, "t:calendar - week of march 9 — mozilla firefox": 500.0,
                 "t:unnamed": 30.0,
                 "h:example.org": 30.0}
        self.assertEqual(self._index().taught(window, "p1", items),
                         {"t:tide work": 300.0, "t:unnamed": 30.0, "h:example.org": 30.0})

    def test_a_window_elsewhere_is_as_it_was(self) -> None:
        window = SimpleNamespace(start=self.START + timedelta(hours=3), minutes=15)
        items = {"t:calendar - week of march 9": 500.0}
        self.assertEqual(self._index().taught(window, "p1", items), items)

    def test_what_a_source_names(self) -> None:
        from personalized_agent.heartbeat.activity.operations import named_in
        self.assertEqual(named_in("firefox.exe window 'Tides \u2014 Mozilla Firefox'"), {"t:tides — mozilla firefox"})
        self.assertEqual(named_in("https://example.org/watch/1"), set())
        said = named_in("C:\\Survey\\scripts\\fetch.py")
        self.assertLessEqual({"f:c:/survey/scripts/fetch.py", "d:survey/scripts", "p:fetch.py"}, said)
        self.assertEqual(named_in(""), {"f:"})


class PlacedByWordsTests(unittest.TestCase):
    """THE USER, 2026-11-03: the events are in every language - a window is
    placed by the words it shares with each piece of work, not by an English
    model of meanings."""

    def test_words_in_any_language(self) -> None:
        from personalized_agent.heartbeat.activity.signals import words_of
        self.assertEqual(words_of("Raised beds - drainage plan"),
                         {"raised", "beds", "drainage", "plan"})
        self.assertTrue({"菜园", "园排", "排水"} <= words_of("菜园排水计划"))
        self.assertNotIn("google", words_of("Google Chrome"), "a program's name says nothing")


class ScatteredIsTheirOwnTests(unittest.TestCase):
    def _signals(self, rates):
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        signals = agent.app.activity_signals
        now = datetime.now(timezone.utc)
        windows = [Window(start=now - timedelta(hours=1), minutes=15, main="work", switch_rate=rate)
                   for rate in rates]
        return signals, now, mock.patch.object(signals.store, "since", return_value=windows)

    def test_the_top_quarter_of_their_own_weeks(self) -> None:
        signals, now, kept = self._signals(range(1, 101))
        with kept:
            self.assertEqual(signals.scattered_at(now), 75)

    def test_read_once_a_while_not_at_every_look(self) -> None:
        signals, now, kept = self._signals(range(1, 101))
        with kept as since:
            signals.scattered_at(now)
            signals.scattered_at(now)
        self.assertEqual(since.call_count, 1)

    def test_too_few_windows_say_nothing_of_them(self) -> None:
        signals, now, kept = self._signals([200] * 10)
        with kept:
            self.assertEqual(signals.scattered_at(now), 12)

    def test_the_look_goes_by_it(self) -> None:
        signals, now, kept = self._signals(range(1, 101))
        live = Window(start=now, minutes=15, main="work", switch_rate=60.0)
        with kept, mock.patch.object(signals, "live_window", return_value=live):
            self.assertNotEqual(signals.snapshot(now)["depth"], "scattered", "ordinary for them")
            live.switch_rate = 90.0
            self.assertEqual(signals.snapshot(now)["depth"], "scattered")


class AGlanceIsNotASwitchTests(unittest.TestCase):
    def test_only_a_stay_of_two_seconds_counts_as_a_focus_change(self) -> None:
        from personalized_agent.heartbeat.activity import windows as ws
        start = datetime(2026, 11, 5, 9, tzinfo=timezone.utc)

        def stay(at, seconds):
            ended = start + timedelta(seconds=at + seconds)
            return {"event_type": "application.focus_ended", "timestamp": ended.isoformat(),
                    "application": "Tides", "data": {"deactivation_time": ended.isoformat(),
                                                     "duration_seconds": seconds,
                                                     "window_title": "Tide tables"}}
        events = [stay(0, 300), stay(300, 0.5), stay(301, 1.9), stay(303, 2.0), stay(305, 595)]
        window = ws.build_windows(start, start + timedelta(minutes=15), 15, events)[0]
        self.assertEqual(window.switch_rate, 3 * 4, "three stays in a quarter of an hour")


if __name__ == "__main__":
    unittest.main()
