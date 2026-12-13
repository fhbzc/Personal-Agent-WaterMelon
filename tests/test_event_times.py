"""AN EVENT'S OWN TIME, APART FROM ITS REMINDER'S (the user, 2026-12-11: "会议和提醒时间就分开就行，单独改时间"; "如果没有结束时间，
能不能让model选类似会议的时间长度进行判断呢").

- a meeting stands on the calendar at its own time, its reminder's beside it; reminded of twice, it is there once;
- edited apart: one moved leaves the other; a repeating one this / this and after / all; its thing's time follows;
- an end its source did not write is the work step's guess, kept apart from a known one and never in its place, judged
  from past events it finds by words with a tool of its own - one whose end was itself guessed is not among them;
- a guess never has an event judged over sooner; what was there before is given its time once, nothing guessed for it.
All people and places here are made up.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone

import support
from support import TemporaryAgent
from personalized_agent.agent.things import event_lengths, notices as tn
from personalized_agent.api.server import ApiError
from personalized_agent.common.events.models import ScheduledTask, parse_iso
from personalized_agent.migrations import m0018_event_times
from personalized_agent.scheduler.core import agent_calendar, event_times, series

WEB = support.ROOT / "personalized_agent" / "api" / "web"
HOUR, DAY, WEEK = timedelta(hours=1), timedelta(days=1), timedelta(days=7)


# The page's linkify as these parts need it: a web address made a link (the whole one is notes.js's own).
LINKIFY = 'const linkify = (s) => s.replace(/https?:[/][/][^ <]+/g, (u) => `<a href="${u}">${u}</a>`);'


class _Ask:
    def __init__(self, body):
        self.body = body

    def get(self, key, default=None):
        return self.body.get(key, default)

    def require(self, key):
        return self.body[key]


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.scheduler, self.things, self.notices = self.app.scheduler, self.app.things, self.app.thing_notices
        from personalized_agent.api.routes import build_routes
        self.routes = build_routes(self.app)
        # Noon on the local clock, two days on: no test crosses a midnight.
        self.start = (datetime.now().astimezone() + 2 * DAY).replace(hour=12, minute=0, second=0, microsecond=0)

    def local(self, moment):
        return moment.astimezone().strftime("%Y-%m-%d %H:%M")

    def meeting(self, before=timedelta(minutes=10), title="Ferry board meeting", repeat=None, **timing):
        thing = self.things.add(title, status="open")
        self.things.update(thing["id"], timing=tn.timing_given(
            {"starts": {"at_local": self.local(self.start), "zone": "user"}, **timing}))
        return thing["id"], self.remind(thing["id"], before, title, repeat)

    def remind(self, thing, before, title="Ferry board meeting", repeat=None, purpose="event_start"):
        got = self.notices.apply(self.things.get(thing), {"add": [{
            "at_local": self.local(self.start - before), "zone": "user", "purpose": purpose, "title": title,
            "message": "At the Pier House", "why": "they attend it", **({"repeat": repeat} if repeat else {})}]})
        self.assertEqual(got["refused"], [])
        return got["added"][0]["id"]

    def at(self, moment):
        return {"at_local": self.local(moment), "zone": "user"}

    def agenda(self, first=None, days=41):
        first = (first or self.start).astimezone().date()
        said = self.routes[("GET", "/api/calendar/agenda")](_Ask({
            "from": first.isoformat(), "to": (first + timedelta(days=days)).isoformat()}))
        return [one for group in said["days"] for one in group["events"]]

    def edit(self, ident, **body):
        return self.routes[("POST", "/api/tasks/action")](_Ask({"id": ident, "action": "edit", **body}))

    def event(self, ident):
        return event_times.event_of(self.scheduler.store.get(ident))


class OnTheCalendarTests(_Base):

    def test_it_stands_at_its_own_time_its_reminder_beside(self) -> None:
        _thing, ident = self.meeting(ends=self.at(self.start + HOUR))
        [one] = self.agenda()
        self.assertEqual((one["id"], one["time"], one["time_to"], one["remind"], one["ends_guess"]),
                         (ident, "12:00", "13:00", "11:50", False))
        self.assertEqual(parse_iso(one["at"]), self.start - timedelta(minutes=10), "what its reminder is edited from")

    def test_its_link_is_given_to_be_pressed(self) -> None:
        # The user, 2026-12-11: a meeting with an address is shown as a link that goes straight in.
        self.meeting(link="https://meet.example.com/abc-defg-hij", place="Video call")
        [one] = self.agenda()
        self.assertEqual((one["link"], one["where"]), ("https://meet.example.com/abc-defg-hij", "Video call"))

    def test_with_no_link_given_the_first_address_in_its_words(self) -> None:
        _thing, ident = self.meeting()
        task = self.scheduler.store.get(ident)
        self.scheduler.store.update(ident, task_payload=dict(
            task.task_payload or {}, message="Ferry board call: https://call.example.org/room/12. Bring the plan."))
        [one] = self.agenda()
        self.assertEqual(one["link"], "https://call.example.org/room/12")

    def test_no_address_no_link(self) -> None:
        self.meeting()
        [one] = self.agenda()
        self.assertNotIn("link", one)

    def test_reminded_of_the_day_before_it_stands_on_its_own_day(self) -> None:
        _thing, ident = self.meeting(before=DAY)
        [one] = self.agenda(days=0)
        self.assertEqual((one["id"], one["day"]), (ident, self.start.date().isoformat()))
        self.assertEqual(one["remind"], (self.start - DAY).strftime("%m-%d 12:00"))
        self.assertEqual(one["time_to"], "", "no end known, none guessed: none said")
        self.assertEqual(self.agenda(first=self.start - DAY, days=0), [], "not on its reminder's day too")

    def test_reminded_of_twice_it_is_there_once(self) -> None:
        thing, near = self.meeting()
        early = self.remind(thing, 3 * HOUR)
        [one] = self.agenda()
        self.assertEqual((one["id"], [other["id"] for other in one["others"]]), (early, [near]))
        self.assertEqual(one["remind"], "09:00, 11:50")

    def test_a_deadline_s_reminder_stands_at_its_own_time(self) -> None:
        thing, _ident = self.meeting()
        due = self.remind(thing, 2 * HOUR, "Send the agenda", purpose="before_due")
        self.assertIsNone(self.event(due))
        self.assertIn((due, "10:00"), [(one["id"], one["time"]) for one in self.agenda()])

    def test_the_agent_reads_both_and_a_guess_as_one(self) -> None:
        self.meeting(ends_guess=self.at(self.start + HOUR), ends_why="like the May meeting")
        read = agent_calendar.read(self.scheduler, {"start": self.local(self.start), "end": self.local(self.start + HOUR)})
        [one] = read["events"]
        self.assertTrue(one["start"].startswith(self.local(self.start)))
        self.assertTrue(one["end"].startswith(self.local(self.start + HOUR)))
        self.assertIn("a guess, not known: like the May meeting", one["end"])
        self.assertTrue(one["reminds_at"].startswith(self.local(self.start - timedelta(minutes=10))))

    def test_a_weekly_one_at_each_of_its_times(self) -> None:
        _thing, ident = self.meeting(repeat={"every": 1, "unit": "weeks"}, ends=self.at(self.start + HOUR))
        found = self.agenda()
        self.assertEqual(len(found), 6)
        self.assertEqual({(one["time"], one["time_to"], one["remind"]) for one in found}, {("12:00", "13:00", "11:50")})
        self.assertEqual(found[2]["day"], (self.start + 2 * WEEK).date().isoformat())
        # Told: it stays on its day, at its event's time.
        task = self.scheduler.store.get(ident)
        self.scheduler.store.update(ident, metadata=dict(task.metadata, told=series.with_told(task)), runs=1,
                                    scheduled_at=task.scheduled_at + WEEK)
        found = self.agenda()
        self.assertTrue(found[0]["told"])
        self.assertEqual((found[0]["time"], found[0]["time_to"]), ("12:00", "13:00"))
        self.assertEqual(len(found), 6)


class EditedApartTests(_Base):

    def test_one_moved_leaves_the_other(self) -> None:
        thing, ident = self.meeting(ends=self.at(self.start + HOUR))
        before = self.scheduler.store.get(ident).scheduled_at
        said = self.edit(ident, event_starts=(self.start + 2 * HOUR).isoformat())
        self.assertEqual(said["changed"], ["event time"])
        self.assertEqual(self.scheduler.store.get(ident).scheduled_at, before, "the reminder where it was")
        self.assertEqual((self.event(ident)["starts"], self.event(ident)["ends"]),
                         (self.start + 2 * HOUR, self.start + 3 * HOUR), "its length kept")
        self.edit(ident, at=(self.start + HOUR).isoformat())
        self.assertEqual(self.event(ident)["starts"], self.start + 2 * HOUR, "the event where it was")
        timing = self.things.get(thing)["timing"]
        self.assertEqual(parse_iso(timing["starts"]), self.start + 2 * HOUR, "its thing's time follows")
        log = json.dumps(self.app.things_board.context(thing), ensure_ascii=False, default=str)
        self.assertIn(f"the event is now {self.local(self.start + 2 * HOUR)}", log)

    def test_a_guess_stays_one_until_the_user_says_the_end(self) -> None:
        thing, ident = self.meeting(ends_guess=self.at(self.start + HOUR), ends_why="the usual")
        self.edit(ident, event_starts=(self.start + HOUR).isoformat())
        self.assertTrue(self.event(ident)["ends_guess"])
        self.edit(ident, event_ends=(self.start + 4 * HOUR).isoformat())
        self.assertEqual((self.event(ident)["ends_guess"], self.event(ident)["why"]), (False, ""))
        timing = self.things.get(thing)["timing"]
        self.assertEqual(parse_iso(timing["ends"]), self.start + 4 * HOUR)
        self.assertNotIn("ends_guess", timing)
        self.edit(ident, event_ends="")
        self.assertIsNone(self.event(ident)["ends"])
        self.assertNotIn("ends", self.things.get(thing)["timing"])

    def test_what_cannot_be_is_refused(self) -> None:
        _thing, ident = self.meeting()
        for body in ({"event_ends": (self.start - HOUR).isoformat()}, {"event_starts": ""},
                     {"event_starts": (self.start + timedelta(days=90)).isoformat()},
                     {"at": (self.start + timedelta(days=90)).isoformat()}):
            with self.assertRaises(ApiError):
                self.edit(ident, **body)
        self.assertEqual(self.event(ident)["starts"], self.start)

    def test_its_other_reminder_tells_the_same_time(self) -> None:
        thing, near = self.meeting()
        early = self.remind(thing, 3 * HOUR)
        self.edit(near, event_starts=(self.start + HOUR).isoformat())
        self.assertEqual(self.event(early)["starts"], self.start + HOUR)
        self.assertEqual(len(self.agenda()), 1)

    def test_only_this_one_of_a_weekly(self) -> None:
        thing, ident = self.meeting(repeat={"every": 1, "unit": "weeks"}, ends=self.at(self.start + HOUR))
        self.edit(f"{ident}#1", scope="this", event_starts=(self.start + WEEK + HOUR).isoformat())
        found = self.agenda()
        self.assertEqual([(one["time"], one["time_to"]) for one in found[:3]],
                         [("12:00", "13:00"), ("13:00", "14:00"), ("12:00", "13:00")])
        self.assertEqual({one["remind"] for one in found}, {"11:50"})
        self.assertEqual(parse_iso(self.things.get(thing)["timing"]["starts"]), self.start, "the thing's is the series'")
        # And that run tells its own when it comes.
        self.scheduler.store.update(ident, runs=1, scheduled_at=self.start + WEEK - timedelta(minutes=10))
        self.assertEqual(series.event_now(self.scheduler.store.get(ident))["starts"], self.start + WEEK + HOUR)

    def test_all_of_them_and_this_and_the_ones_after(self) -> None:
        thing, ident = self.meeting(repeat={"every": 1, "unit": "weeks"})
        self.edit(f"{ident}#2", scope="following", event_starts=(self.start + 2 * WEEK + HOUR).isoformat())
        self.assertEqual([one["time"] for one in self.agenda()], ["12:00", "12:00"] + ["13:00"] * 4)
        self.assertEqual(parse_iso(self.things.get(thing)["timing"]["starts"]), self.start)
        # The work step says the next week's start: the later ones stay as the user set them.
        before = self.things.get(thing)
        self.things.update(thing, timing=tn.timing_given({"starts": self.at(self.start + WEEK)}, before["timing"]))
        self.assertEqual(self.notices.timed(before, self.things.get(thing)), 0)
        self.assertEqual([one["time"] for one in self.agenda()], ["12:00", "12:00"] + ["13:00"] * 4)
        self.edit(f"{ident}#0", scope="all", event_starts=(self.start - HOUR).isoformat())
        self.assertEqual([one["time"] for one in self.agenda()][:2], ["11:00", "11:00"])


class AnEndGuessedTests(_Base):

    def test_kept_apart_and_never_in_place_of_a_known_one(self) -> None:
        guessed = tn.timing_given({"starts": self.at(self.start), "ends_guess": self.at(self.start + HOUR),
                                   "ends_why": "like the May meeting"})
        self.assertNotIn("ends", guessed)
        self.assertEqual(parse_iso(guessed["ends_guess"]), self.start + HOUR)
        moved = tn.timing_given({"starts": self.at(self.start + DAY)}, guessed)
        self.assertEqual(parse_iso(moved["ends_guess"]), self.start + DAY + HOUR, "its length kept as it moves")
        known = tn.timing_given({"ends": self.at(self.start + 2 * HOUR)}, guessed)
        self.assertEqual(("ends_guess" in known, "ends_why" in known), (False, False))
        again = tn.timing_given({"ends_guess": self.at(self.start + HOUR)}, known)
        self.assertNotIn("ends_guess", again)
        for wrong in (self.start - HOUR, self.start + 2 * DAY):
            self.assertNotIn("ends_guess", tn.timing_given({"starts": self.at(self.start), "ends_guess": self.at(wrong)}))

    def test_changed_by_the_work_step_its_notification_follows(self) -> None:
        thing, ident = self.meeting()
        self.app.work_step.apply({"things": [{"thing": thing, "status": "open", "class": "mine", "why": "moved",
                                              "timing": {"starts": self.at(self.start + HOUR),
                                                         "ends_guess": self.at(self.start + 2 * HOUR),
                                                         "ends_why": "like the May meeting"}}]}, [], [], [])
        event = self.event(ident)
        self.assertEqual((event["starts"], event["ends"], event["ends_guess"], event["why"]),
                         (self.start + HOUR, self.start + 2 * HOUR, True, "like the May meeting"))
        self.assertIn("ends_why like the May meeting", self.app.work_step.thing_text(self.things.get(thing)))

    def test_never_judged_over_sooner_for_a_guess_only_later(self) -> None:
        now = datetime.now(timezone.utc)
        ids = {}
        for name, hours in (("short", 0.5), ("long", 4)):
            ids[name] = self.things.add(f"Harbour talk, {name}", status="open")["id"]
            self.things.update(ids[name], timing={"starts": now.isoformat(),
                                                  "ends_guess": (now + hours * HOUR).isoformat()})
        self.assertEqual(self.notices.tidy(now + HOUR), [])
        self.assertEqual(self.notices.tidy(now + 2.1 * HOUR), [ids["short"]])
        self.assertEqual(self.notices.tidy(now + 4.1 * HOUR), [ids["long"]])

    def test_the_rule_and_the_tool_are_the_work_step_s(self) -> None:
        from personalized_agent.agent.things.work_step import ENDS_RULE, SYSTEM
        self.assertIn(ENDS_RULE, SYSTEM)
        specs, run = self.app.work_step._tools()
        self.assertIn("past_events", [one.name for one in specs])
        self.assertIn("note", run("past_events", {"words": "ferry"}))
        self.assertIn("error", run("past_events", {"words": " "}))


class PastEventsTests(_Base):

    def past(self, title, message, days, **metadata):
        task = self.scheduler.create_task(ScheduledTask(
            title=title, scheduled_at=self.start, task_payload={"message": message}, metadata=metadata))
        self.scheduler.store.update(task.id, status="completed",
                                    scheduled_at=datetime.now(timezone.utc) - timedelta(days=days))

    def test_found_by_words_as_they_were_written_those_with_a_length_only(self) -> None:
        self.past("Harbour dinner at 7", "Dinner at the Pier House, 7:00-10:00 pm", 9)
        self.past("Harbour dinner tomorrow", "Dinner at the Pier House, 7:00-10:00 pm", 10)
        self.past("Dinner with Tess", "At the Pier House at 6:30 pm", 4)
        self.past("Net mending call", "A call from 15:00 to 15:45", 3)
        found = event_lengths.find(self.scheduler.store, self.things, "dinner")["events"]
        self.assertEqual([one["title"] for one in found], ["Harbour dinner at 7"], "one an event, none without a length")
        self.assertIn("7:00-10:00 pm", found[0]["said"])
        self.assertEqual(event_lengths.find(self.scheduler.store, self.things, "regatta")["events"], [])

    def test_a_thing_s_known_end_is_one_a_guessed_one_is_not(self) -> None:
        self.meeting(title="Ferry board meeting", ends=self.at(self.start + HOUR))
        thing, _ident = self.meeting(title="Ferry crew meeting", ends_guess=self.at(self.start + HOUR))
        self.past("Ferry crew meeting at noon", "Today 12:00-13:00", 1, thing=thing)
        found = event_lengths.find(self.scheduler.store, self.things, "ferry meeting")["events"]
        self.assertEqual([one["title"] for one in found], ["Ferry board meeting"])

    def test_what_says_a_length(self) -> None:
        for text in ("10:00-11:00", "from 3 to 4 pm", "3pm – 4:30pm", "下午3点到5点", "a 90-minute call", "lasts 2 hours",
                     "开两个小时"):
            self.assertTrue(event_lengths.said_of(text), text)
        for text in ("at 10:00", "in 10 minutes", "pages 3-4", "2026-12-11", "Pier 3 to Pier 4", "starts at 3 pm", "50-60%"):
            self.assertEqual(event_lengths.said_of(text), "", text)


class WhatWasThereBeforeTests(_Base):

    def test_given_its_time_once_nothing_guessed(self) -> None:
        _thing, ident = self.meeting()
        far, other = self.meeting(title="Net mending class")
        self.things.update(far, timing={"starts": (self.start - DAY).isoformat()})      # an old time left on the thing
        for one in (ident, other):
            metadata = dict(self.scheduler.store.get(one).metadata)
            metadata.pop(event_times.EVENT)
            metadata["event"] = "going"
            self.scheduler.store.update(one, metadata=metadata)
        from personalized_agent.migrations import Context
        ctx = Context(db=self.app.db)
        self.assertEqual(m0018_event_times.run(ctx), {"given": 1})
        self.assertEqual((self.event(ident)["starts"], self.event(ident)["ends"]), (self.start, None))
        self.assertEqual(self.scheduler.store.get(ident).metadata["event"], "going", "what else it keeps is left")
        self.assertIsNone(self.event(other), "a start a day before its reminder is not what it reminds of")
        self.assertEqual(m0018_event_times.run(ctx), {"given": 0}, "once")


class ThePageTests(unittest.TestCase):

    def run_page(self, script, **given):
        if not shutil.which("node"):
            self.skipTest("no node here")
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        part = notes[notes.index("const SIDE_CAL_CLOSED"):notes.index("async function sideCalendarList")]
        head = ("const document = {documentElement: {lang: 'en-US'}};"
                "const escapeHtml = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')"
                ".replace(/\"/g, '&quot;');const sideWords = (s) => s;const $ = () => null;" + LINKIFY + "\n")
        given = "".join(f"const {name} = {json.dumps(value)};\n" for name, value in given.items())
        ran = subprocess.run(["node", "-e", head + part + given + script], capture_output=True, text=True,
                             encoding="utf-8", timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return json.loads(ran.stdout)

    ONE = {"id": "task_a", "title": "Ferry board meeting", "time": "10:00", "time_to": "11:00", "remind": "09:50",
           "ends_guess": True, "ends_why": "like the May meeting", "status": "pending", "state": "open",
           "at": "2026-11-24T09:50:00", "starts": "2026-11-24T10:00:00", "ends": "2026-11-24T11:00:00", "message": "m",
           "others": [{"id": "task_b", "title": "Ferry board meeting today", "time": "10:00", "remind": "07:00",
                       "starts": "2026-11-24T10:00:00", "at": "2026-11-24T07:00:00", "status": "pending"}]}

    def test_its_times_and_its_form(self) -> None:
        out = self.run_page("""
sideCal.byId.set("task_b", {...one.others[0], nested: true});
const shut = sideCalEventHtml(one, false), open = sideCalEventHtml(one, true);
const known = sideCalEventHtml({...one, ends_guess: false}, true);
sideCal.editing = "task_a";
const form = sideCalEventHtml(one, true);
const plain = sideCalEditHtml({...one, starts: "", ends: ""});
const gaps = [["09:50", "10:00"], ["10:00", "10:00"], ["10:05", "10:00"], ["08:30", "10:00"]]
  .map(([a, b]) => sideCalGap(`2026-11-24T${a}`, `2026-11-24T${b}`));
process.stdout.write(JSON.stringify({shut, open, known, form, plain, gaps}));""", one=self.ONE)
        self.assertIn("–about 11:00", out["shut"])
        self.assertIn("Reminder at 09:50", out["shut"])
        self.assertIn("like the May meeting", out["open"])
        self.assertIn("Its other reminders", out["open"])
        self.assertIn('data-cal-event="task_b"', out["open"])
        self.assertNotIn("about", out["known"])
        self.assertNotIn("like the May meeting", out["known"])
        for name in ("starts", "ends", "at"):
            self.assertIn(f'name="{name}"', out["form"])
        self.assertIn("Ends (estimated)", out["form"])
        self.assertNotIn('name="starts"', out["plain"], "a reminder of no event has its own time only")
        self.assertEqual(out["gaps"], ["Reminds you 10 min before it starts", "Reminds you as it starts",
                                       "The reminder comes after it starts",
                                       "Reminds you 1 hour 30 min before it starts"])

    def test_its_link_under_its_title_outside_the_button(self) -> None:
        out = self.run_page("""
const linked = {...one, link: "https://meet.example.com/abc-defg-hij", description: "Join at https://meet.example.com/abc-defg-hij"};
process.stdout.write(JSON.stringify({shut: sideCalEventHtml(linked, false), open: sideCalEventHtml(linked, true),
  bad: sideCalEventHtml({...one, link: "javascript:alert(1)"}, false), none: sideCalEventHtml(one, false)}));""", one=self.ONE)
        self.assertIn('<a class="side-cal-link" href="https://meet.example.com/abc-defg-hij" target="_blank"', out["shut"])
        self.assertIn(">meet.example.com/abc-defg-hij</a>", out["shut"])
        self.assertLess(out["shut"].index("</button>"), out["shut"].index("side-cal-link"), "not inside the head's button")
        self.assertIn('<a href="https://meet.example.com/abc-defg-hij"', out["open"], "its words' address pressed too")
        self.assertNotIn("side-cal-link", out["bad"])
        self.assertNotIn("side-cal-link", out["none"])

    def test_its_words_are_in_the_chinese_table(self) -> None:
        zh = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        for words in ("–about {0}", "Reminder at {0}", "End estimated:", "its source does not say when it ends",
                      "Its other reminders", "Starts", "Ends", "Ends (estimated)", "Remind me at", "{0} day", "{0} days",
                      "{0} hour", "{0} hours", "{0} min", "Reminds you as it starts", "The reminder comes after it starts",
                      "Reminds you {0} before it starts",
                      "The reminder comes after the event starts - press Save again to keep it so"):
            self.assertTrue(zh.get(words), words)


if __name__ == "__main__":
    unittest.main()
