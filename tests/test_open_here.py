"""STILL OPEN FROM THIS PLACE (heartbeat/activity/open_here.py; the user, 2026-12-02: "你能不能用代码把这些东西connect
起来"): beside a window the state step reads, what is still open from the same conversation, however long ago it was
noted - so "a table for 6.30/7 pm" is read with the Friday it answers. All names here are made up."""

from __future__ import annotations

import json
import sqlite3
import unittest


class _Db:
    def __init__(self) -> None:
        self.c = sqlite3.connect(":memory:")
        self.c.row_factory = sqlite3.Row
        self.c.executescript("""
            CREATE TABLE things (id TEXT, title TEXT, status TEXT, due TEXT, created_at TEXT, updated_at TEXT);
            CREATE TABLE state_items (id TEXT, state_id TEXT, thing_id TEXT, evidence TEXT);
            CREATE TABLE raw_events (id TEXT, application TEXT, data TEXT);
            CREATE TABLE states (id TEXT, metadata TEXT);
            CREATE TABLE pending_confirmations (id TEXT, title TEXT, evidence TEXT, status TEXT, created_at TEXT,
                                                updated_at TEXT);
        """)

    def query(self, sql, params=()):
        return self.c.execute(sql, params).fetchall()

    def query_one(self, sql, params=()):
        return self.c.execute(sql, params).fetchone()

    def thing(self, ident, title, events=(), state="", noted="2026-11-30T20:00:00+00:00", due="", status="open"):
        self.c.execute("INSERT INTO things VALUES (?, ?, ?, ?, ?, ?)", (ident, title, status, due, noted, noted))
        self.c.execute("INSERT INTO state_items VALUES (?, ?, ?, ?)",
                       ("item_" + ident, state, ident, json.dumps(list(events))))

    def event(self, ident, **data):
        self.c.execute("INSERT INTO raw_events VALUES (?, '', ?)", (ident, json.dumps(data)))

    def state(self, ident, *sources):
        self.c.execute("INSERT INTO states VALUES (?, ?)", (ident, json.dumps({"sources": list(sources)})))


CHANNEL = "picnic-club (Channel) - Example Lab - Slack"


class OpenHereTests(unittest.TestCase):

    def setUp(self) -> None:
        from personalized_agent.heartbeat.activity import open_here
        self.oh = open_here
        self.db = _Db()
        self.db.event("event_poll", window_title=CHANNEL)
        self.db.thing("th_friday", "Example Lab send-off this Friday: say what you would like to do",
                      events=["event_poll"], due="2026-12-04")
        self.db.event("event_other", window_title="random (Channel) - Example Lab - Slack")
        self.db.thing("th_other", "A book club pick in #random", events=["event_other"])

    def window(self, title="", chat=""):
        data = {"window_title": title}
        if chat:
            data["wechat_chat"] = chat
        return {"event_type": "window", "data": data}

    def test_a_name_without_its_unread_marks(self) -> None:
        name = self.oh.name_of
        self.assertEqual(name("! picnic-club (Channel) - Example Lab - 1 new item - Slack"), name(CHANNEL))
        self.assertEqual(name("Inbox (29,360) - someone@example.com - Gmail — Mozilla Firefox"),
                         "inbox - someone@example.com - gmail")
        self.assertEqual(self.oh.places_of_event(self.window("Weixin")), [], "an application's name is no place")

    def test_what_is_open_from_this_window_is_given_beside_it(self) -> None:
        events = [self.window("! picnic-club (Channel) - Example Lab - 2 new items - Slack"),
                  self.window(CHANNEL)]
        self.assertEqual(self.oh.attach(self.db, events), 1)
        listed = [one["id"] for one in events[0]["open_here"]["listed"]]
        self.assertEqual(listed, ["th_friday"], "from this place only")
        self.assertNotIn("open_here", events[1], "a place listed once")
        lines = "\n".join(self.oh.lines(events[0]["open_here"], lambda at: str(at)[:10]))
        self.assertIn("STILL OPEN FROM THIS PLACE", lines)
        self.assertIn("[th_friday] open: Example Lab send-off this Friday", lines)
        self.assertIn("noted 2026-11-30; due 2026-12-04", lines)

    def test_what_was_done_or_noted_after_the_stretch_is_not_given(self) -> None:
        self.db.c.execute("UPDATE things SET status = 'done' WHERE id = 'th_friday'")
        self.db.event("event_later", window_title=CHANNEL)
        self.db.thing("th_later", "Noted only after this stretch", events=["event_later"],
                      noted="2026-12-02T21:00:00+00:00")
        events = [self.window(CHANNEL)]
        self.assertEqual(self.oh.attach(self.db, events, before="2026-12-02T21:00:00+00:00"), 0)

    def test_where_its_events_are_gone_a_state_naming_few_places_says_where(self) -> None:
        self.db.state("state_narrow", "WeChat chat: Picnic planners")
        self.db.thing("th_chat", "The picnic's day, still to be set", state="state_narrow")
        self.db.state("state_wide", "WeChat chat: Picnic planners", "a", "b", "c")
        self.db.thing("th_wide", "Something from a pass over many places", state="state_wide")
        events = [self.window("Weixin", chat="Picnic planners")]
        self.oh.attach(self.db, events)
        self.assertEqual([one["id"] for one in events[0]["open_here"]["listed"]], ["th_chat"])

    def test_a_wait_for_a_time_is_given_too(self) -> None:
        self.db.c.execute("INSERT INTO pending_confirmations VALUES ('wait_picnic', 'The picnic, its day not set', "
                          "?, 'open', '2026-12-01T19:00:00+00:00', '2026-12-01T19:00:00+00:00')",
                          (json.dumps(["event_poll"]),))
        events = [self.window(CHANNEL)]
        self.oh.attach(self.db, events)
        lines = "\n".join(self.oh.lines(events[0]["open_here"], lambda at: str(at)[:10]))
        self.assertIn("[wait_picnic] waiting for a time: The picnic, its day not set", lines)

    def test_the_state_step_is_told_what_it_is_and_that_a_post_s_day_is_not_its_day(self) -> None:
        from personalized_agent.heartbeat.core.heartbeat import STEP_PROMPTS, StateFloor
        event = {"event_type": "window", "application": "slack.exe", "timestamp": "2026-12-02T20:28:00+00:00",
                 "data": {"window_title": CHANNEL},
                 "open_here": {"listed": [{"id": "th_friday", "title": "Example Lab send-off this Friday",
                                           "kind": "thing", "due": "2026-12-04",
                                           "noted": "2026-11-30T20:00:00+00:00"}], "more": 0}}
        text = StateFloor(minutes=60, events=[event], states=[]).context_text()
        self.assertIn("STILL OPEN FROM THIS PLACE, under a window", text)
        self.assertIn("[th_friday] open: Example Lab send-off this Friday", text)
        said = " ".join(STEP_PROMPTS["step_state"]["instruction"].split())
        self.assertIn("A TIME WITH NO DAY IS NOT ON THE DAY IT WAS POSTED", said)


if __name__ == "__main__":
    unittest.main()
