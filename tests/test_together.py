"""THE OVERVIEW (the user, 2026-12-03: "你做一个新的overview panel( 在那个打开的main panel里)。 里面是avatar的形象，然后有使用
时长，和avatar的互动次数，等等"): counted from what is kept, read only - the time only while the user was there."""

from __future__ import annotations

import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import support  # noqa: F401

from personalized_agent.agent import together

ROOT = Path(__file__).resolve().parents[1]


class _Db:
    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        for sql in ("CREATE TABLE activity_windows (start_at TEXT, minutes INTEGER, idle_share REAL, main TEXT)",
                    "CREATE TABLE messages (created_at TEXT, role TEXT)",
                    "CREATE TABLE conversations (id TEXT)",
                    "CREATE TABLE notifications (created_at TEXT)",
                    "CREATE TABLE approvals_held (status TEXT)",
                    "CREATE TABLE action_requests (status TEXT)",
                    "CREATE TABLE work_runs (status TEXT)",
                    "CREATE TABLE things (status TEXT)"):
            self.conn.execute(sql)

    def query(self, sql, args=()):
        return self.conn.execute(sql, args).fetchall()

    def add(self, table, *rows):
        for row in rows:
            self.conn.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(row))})", row)


class CountsTests(unittest.TestCase):
    def test_time_only_while_there_and_each_count(self) -> None:
        now = datetime.now(timezone.utc)
        at = lambda days, minutes=0: (now - timedelta(days=days, minutes=minutes)).isoformat()   # noqa: E731
        db = _Db()
        db.add("activity_windows", (at(0), 15, 0.0, "coding"), (at(0, 1), 15, 0.2, "browsing"),
               (at(0, 2), 15, 1.0, "away"), (at(3), 15, 0.0, "coding"), (at(40), 15, 0.0, "coding"))
        db.add("messages", (at(50), "user"), (at(0), "user"), (at(0), "assistant"))
        db.add("conversations", ("c1",), ("c2",))
        db.add("notifications", (at(10),))
        db.add("approvals_held", ("approved",), ("declined",), ("unconfirmed",), ("done_by_agent",))
        db.add("action_requests", ("used",), ("expired",))
        db.add("work_runs", ("done",), ("interrupted",))
        db.add("things", ("done",), ("closed",))
        said = together.counts(db, now)
        self.assertEqual(said["time"]["today"], 27, "15 + 15 less its idle fifth; the away stretch not counted")
        self.assertEqual(said["time"]["week"], 42)
        self.assertEqual(said["time"]["total"], 57)
        self.assertEqual(len(said["time"]["daily"]), together.DAYS_SHOWN)
        self.assertEqual(said["time"]["daily"][-1]["minutes"], 27)
        self.assertEqual(said["together"]["days"], 51, "since the first thing kept")
        self.assertEqual(said["together"]["days_at_computer"], 3)
        self.assertEqual(said["talked"], {"messages": 2, "messages_today": 1, "conversations": 2, "answered": 3})
        self.assertEqual(said["for_you"], {"works_done": 1, "things_done": 1, "notifications": 1})

    def test_the_agents_part_each_day_and_over_the_30_days(self) -> None:
        """2026-12-03: "agent involvement rate" - "显示参与率是最近30天的，然后每天的ratio有longitudional的"."""
        now = datetime.now().astimezone().replace(hour=12, minute=40, second=0, microsecond=0)   # midday: one day
        slot = lambda minutes: (now - timedelta(minutes=minutes)).isoformat()   # noqa: E731
        db = _Db()
        db.conn.execute("CREATE TABLE raw_events (timestamp TEXT, event_type TEXT)")
        db.conn.execute("DROP TABLE work_runs")
        db.conn.execute("CREATE TABLE work_runs (started_at TEXT, ended_at TEXT, updated_at TEXT, status TEXT)")
        db.conn.execute("DROP TABLE approvals_held")
        db.conn.execute("CREATE TABLE approvals_held (status TEXT, decided_at TEXT)")
        db.conn.execute("DROP TABLE action_requests")
        db.conn.execute("CREATE TABLE action_requests (status TEXT, answered_at TEXT)")
        # four quarter hours at the computer today, 15 minutes each
        for back in (0, 15, 30, 45):
            db.add("activity_windows", (together._slot(slot(back)).isoformat(), 15, 0.0, "coding"))
        db.add("messages", (slot(0), "user"))                               # talked in the first
        db.add("work_runs", (slot(30), slot(30), None, "done"))           # worked in the third
        db.add("approvals_held", ("unconfirmed", slot(45)))               # not the user's answer
        said = together.counts(db, now)
        today = said["time"]["daily"][-1]
        self.assertEqual((today["minutes"], today["with_agent"], today["talking"], today["working"]), (60, 30, 15, 15))
        # WEIGHED (2026-12-03): talked in one quarter hour, whole; only worked in another, half - 22.5 of 60 minutes;
        # no activities or matters kept here, so the time is the whole of it.
        self.assertEqual(today["parts"], {"time": 0.375, "activities": None, "matters": None})
        self.assertEqual(today["rate"], 0.375)
        self.assertEqual(said["involvement"]["rate"], 0.375)
        self.assertEqual(said["involvement"]["time_share"], 0.5, "with the agent at all: half the time")
        self.assertIsNone(said["time"]["daily"][0]["rate"], "a day with nothing to count: no share")

    def test_the_share_weighed_of_time_activities_and_matters(self) -> None:
        """2026-12-03: "最终参与率是时间/activity等等的一系列加权" - time 0.4, activities 0.3, matters 0.3 ("可以的")."""
        now = datetime.now().astimezone().replace(hour=12, minute=40, second=0, microsecond=0)
        at = lambda minutes: (now - timedelta(minutes=minutes)).isoformat()   # noqa: E731
        db = _Db()
        for sql in ("CREATE TABLE raw_events (timestamp TEXT, event_type TEXT)",
                    "CREATE TABLE states (id TEXT, source TEXT, starts_at TEXT, ends_at TEXT)",
                    "CREATE TABLE state_items (state_id TEXT, seen_at TEXT, created_at TEXT, thing_id TEXT)",
                    "CREATE TABLE event_activity (event_id TEXT, state_id TEXT)",
                    "DROP TABLE things",
                    "CREATE TABLE things (id TEXT, status TEXT, timing TEXT, created_at TEXT, updated_at TEXT,"
                    " closed_at TEXT)",
                    "DROP TABLE work_runs",
                    "CREATE TABLE work_runs (unit_id TEXT, started_at TEXT, ended_at TEXT, updated_at TEXT, status TEXT)"):
            db.conn.execute(sql)
        for back in (0, 15, 30, 45):
            db.add("activity_windows", (together._slot(at(back)).isoformat(), 15, 0.0, "coding"))
        db.add("messages", (at(0), "user"))                                   # talked: one quarter hour of four
        db.add("work_runs", ("task-1", at(30), at(30), None, "done"),         # worked in the background: another
               ("dbg_1:full", at(30), at(30), None, "done"))                  # the debugger's: not the user's work
        # Four activities: one a matter came of, one talked with it during, one only while it worked, one alone.
        db.add("states", ("s1", "agent", at(50), at(48)), ("s2", "agent", at(2), at(1)),
               ("s3", "agent", at(31), at(29)), ("s4", "agent", at(46), at(46)), ("s5", "task", at(46), at(46)))
        # Matters: four seen, three taken on; of those over, one done of two.
        db.add("state_items", ("s1", at(50), at(50), "th1"), ("s1", at(50), at(50), "th2"),
               ("s4", at(46), at(46), "th3"), ("s4", at(46), at(46), ""))
        db.add("things", ("th1", "done", '{"starts": "2026-12-25T10:00:00+00:00"}', at(50), at(50), at(10)),
               ("th2", "closed", "", at(50), at(50), at(10)), ("th3", "open", "", at(46), at(46), None))
        said = together.counts(db, now)
        involved = said["involvement"]
        self.assertEqual(involved["parts"]["time"], 0.375)
        # s1 (its matters taken on), s2 (talked during), s4 (a matter taken on); s3 only while it worked - not counted.
        self.assertEqual(involved["activities"], {"count": 4, "with_agent": 3})
        self.assertEqual(involved["parts"]["activities"], 0.75)
        self.assertEqual(involved["matters"], {"noticed": 4, "taken_up": 3, "done": 1, "ended": 2})
        self.assertEqual(involved["parts"]["matters"], 0.625, "(3/4 + 1/2) / 2")
        self.assertEqual(involved["rate"], round(0.4 * 0.375 + 0.3 * 0.75 + 0.3 * 0.625, 3))
        self.assertEqual((involved["events"], involved["works_done"], involved["things_done"],
                          involved["done_with_help"], involved["things_taken"]), (1, 1, 1, 2, 3))
        self.assertEqual(said["time"]["daily"][-1]["rate"], involved["rate"])

    def test_a_run_left_open_counts_at_most_its_hours(self) -> None:
        db = _Db()
        db.conn.execute("DROP TABLE work_runs")
        db.conn.execute("CREATE TABLE work_runs (started_at TEXT, ended_at TEXT, updated_at TEXT, status TEXT)")
        start = datetime(2026, 11, 1, 9, tzinfo=timezone.utc)
        db.add("work_runs", (start.isoformat(), None, (start + timedelta(days=5)).isoformat(), "interrupted"))
        _talking, working = together._involved(db)
        self.assertEqual(len(working), together.MOST_RUN_HOURS * 4 + 1)

    def test_a_new_data_folder_counts_nothing(self) -> None:
        class Empty:
            def query(self, sql, args=()):
                raise sqlite3.OperationalError("no such table")
        said = together.counts(Empty())
        self.assertEqual((said["together"]["days"], said["time"]["total"], said["talked"]["messages"]), (1, 0, 0))


class ThePageTests(unittest.TestCase):
    def test_the_main_panel_opens_it(self) -> None:
        web = ROOT / "personalized_agent" / "api" / "web"
        page = (web / "index.html").read_text(encoding="utf-8")
        self.assertIn('<button data-tab="overview" class="active">Overview</button>', page)   # the first tab shown
        self.assertIn('<section id="overview" class="tab active">', page)
        self.assertIn('<script src="/together.js"></script>', page)
        app = (web / "app.js").read_text(encoding="utf-8")
        self.assertNotIn('overview: ["settings", "modules"]', app, "#overview no longer sent to Settings")
        desktop = (ROOT / "personalized_agent" / "ui" / "desktop.py").read_text(encoding="utf-8")
        self.assertIn('self.open_url("/#overview")', desktop)
        routes = (ROOT / "personalized_agent" / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('@route("GET", "/api/overview/together")', routes)


if __name__ == "__main__":
    unittest.main()
