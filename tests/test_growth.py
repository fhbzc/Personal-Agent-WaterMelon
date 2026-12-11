"""HOW THE USER IS GROWING (the user, 2026-12-03: "能不能不断显示agent给你的评价，类似你的成长什么的。你有没有什么属性值" -
"属性值每天评价一次，可以的"): six attributes, a base counted by code and the agent's part from ONE call a day - with a fake
model only, on made-up days."""

from __future__ import annotations

import json
import sqlite3
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import support  # noqa: F401

from personalized_agent.agent import growth
from personalized_agent.heartbeat.activity.store import SCHEMA as WINDOWS_SCHEMA
from personalized_agent.models.manager import ModelUnavailable


class _Db:
    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(WINDOWS_SCHEMA)
        for sql in ("CREATE TABLE states (id TEXT, title TEXT, source TEXT, about TEXT, starts_at TEXT, ends_at TEXT, "
                    "metadata TEXT)",
                    "CREATE TABLE things (id TEXT, title TEXT, status TEXT, created_at TEXT, closed_at TEXT, "
                    "updated_at TEXT)",
                    "CREATE TABLE work_runs (unit_id TEXT, unit_name TEXT, status TEXT, started_at TEXT, "
                    "ended_at TEXT, updated_at TEXT)",
                    "CREATE TABLE society_messages (created_at TEXT)",
                    "CREATE TABLE raw_events (timestamp TEXT, event_type TEXT)"):
            self.conn.execute(sql)

    def query(self, sql, args=()):
        return [dict(row) for row in self.conn.execute(sql, args).fetchall()]

    @contextmanager
    def write(self):
        yield self.conn
        self.conn.commit()


class _Models:
    """A fake model: answers what it is given, records each request - never a real call."""

    def __init__(self, text: str = "", fail: Exception = None) -> None:
        self.text, self.fail, self.requests = text, fail, []

    def invoke(self, request, role=None):
        self.requests.append((request, role))
        if self.fail is not None:
            raise self.fail
        return SimpleNamespace(text=self.text, stop_reason="end_turn")


class _Held(ModelUnavailable):
    def __init__(self) -> None:                     # noqa: D401 - held for the subscription's room
        Exception.__init__(self, "held to keep the subscription's room")


def _config(**values):
    return SimpleNamespace(get=lambda key, default=None: values.get(key, default))


ANSWER = json.dumps({"text": "A steady morning on the tide chart script; two of its parts done.",
                     "deltas": {"focus": {"delta": 9, "why": "two long stretches"},
                                "output": {"delta": 2, "why": "two to-dos closed"},
                                "social": {"delta": "lots", "why": ""},
                                "learning": {"delta": 1, "why": "read the chart library's guide"},
                                "creating": 2,
                                "rhythm": {"delta": -7, "why": "ended late"}}})


def _noon(days_back: int = 0) -> datetime:
    return (datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0)
            - timedelta(days=days_back))


def _window(db: _Db, local: datetime, main: str, minutes: int = 15, idle: float = 0.0, switches: float = 0.0,
            activities: dict = None) -> None:
    db.conn.execute("INSERT INTO activity_windows (start_at, minutes, local_start, main, activities, switch_rate, "
                    "idle_share) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (local.astimezone(timezone.utc).isoformat(), minutes, local.isoformat(), main,
                     json.dumps(activities or {main: 1.0}), switches, idle))


def _a_day(db: _Db, days_back: int) -> None:
    """A made-up day: 09:00-11:00 coding (a two-hour stretch), 11:00 a quarter hour away, 11:15-11:45 messages, 11:45
    a quarter hour reading, 13:00-13:30 coding again (too short to be focus) and a quarter hour of games."""
    start = _noon(days_back).replace(hour=9)
    for step in range(8):
        _window(db, start + timedelta(minutes=15 * step), "coding")
    _window(db, start + timedelta(minutes=120), "away")
    _window(db, start + timedelta(minutes=135), "communication")
    _window(db, start + timedelta(minutes=150), "communication")
    _window(db, start + timedelta(minutes=165), "reading")
    _window(db, start + timedelta(hours=4), "coding")
    _window(db, start + timedelta(hours=4, minutes=15), "coding")
    _window(db, start + timedelta(hours=4, minutes=30), "entertainment")


class TheBaseTests(unittest.TestCase):
    def test_each_attribute_counted_from_what_is_kept(self) -> None:
        db = _Db()
        for back in (1, 2, 3):
            _a_day(db, back)
        yesterday = _noon(1)
        db.conn.execute("INSERT INTO things VALUES ('t1', 'Send the tide chart', 'done', ?, ?, ?)",
                        ((yesterday - timedelta(days=2)).isoformat(),) + (yesterday.isoformat(),) * 2)
        db.conn.execute("INSERT INTO things VALUES ('t2', 'Book the boat', 'closed', ?, ?, ?)",
                        (yesterday.isoformat(),) * 3)
        db.conn.execute("INSERT INTO work_runs VALUES ('p1', 'Draft the survey note', 'done', ?, ?, ?)",
                        (yesterday.isoformat(),) * 3)
        db.conn.execute("INSERT INTO work_runs VALUES ('dbg_1', 'A debugger run', 'done', ?, ?, ?)",
                        (yesterday.isoformat(),) * 3)
        day = _noon(0).date()
        days, span = growth.daily(db, day - timedelta(days=growth.DAYS_BASE - 1), day)
        one = days[_noon(1).date()]
        self.assertEqual(one["minutes"], 210, "everything but the away quarter")
        self.assertEqual(one["focus"], 120, "only the two-hour stretch; the half hour after lunch is too short")
        self.assertEqual(one["longest"], 120)
        self.assertEqual(span[_noon(1).date()], [9.0, 13.75])
        bases = growth.bases_on(days, span, day)
        self.assertEqual(bases["focus"]["measure"]["minutes_a_day"], 120)
        self.assertAlmostEqual(bases["focus"]["base"], round(60 * 120 / 270, 1))
        self.assertEqual(bases["output"]["measure"], {"things_done": 1, "works_done": 1}, "a debugger run not counted")
        self.assertAlmostEqual(bases["output"]["base"], round(60 * 3.5 / 63.5, 1))
        self.assertAlmostEqual(bases["social"]["base"], round(60 * 30 / 120, 1))
        self.assertAlmostEqual(bases["learning"]["base"], round(60 * 15 / 60, 1))
        self.assertAlmostEqual(bases["creating"]["base"], round(60 * 150 / 300, 1))
        self.assertEqual(bases["rhythm"]["base"], 60.0, "the same start and end each day, never late")
        for key in growth.KEYS:
            self.assertLessEqual(bases[key]["base"], growth.BASE_MOST)

    def test_rhythm_needs_a_few_days_and_a_late_night_belongs_to_its_day(self) -> None:
        db = _Db()
        _a_day(db, 1)
        day = _noon(0).date()
        days, span = growth.daily(db, day - timedelta(days=29), day)
        self.assertEqual(growth.bases_on(days, span, day)["rhythm"]["base"], 0.0, "one day is not a rhythm")
        _window(db, _noon(1).replace(hour=23, minute=45), "coding")
        _window(db, _noon(0).replace(hour=0, minute=0), "coding")
        _window(db, _noon(0).replace(hour=1, minute=30), "coding")
        days, span = growth.daily(db, day - timedelta(days=29), day)
        self.assertEqual(span[_noon(1).date()][1], 25.75, "past midnight, still the day before's")

    def test_nothing_kept_counts_nothing(self) -> None:
        db = _Db()
        said = growth.Growth(db, None, _config()).state(_noon(0))
        self.assertEqual([one["value"] for one in said["attributes"]], [0] * 6)
        self.assertEqual(said["evaluations"], [])
        self.assertEqual(len(said["history"]), growth.DAYS_SHOWN)


class TheDailyCallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = _Db()
        _a_day(self.db, 1)
        _a_day(self.db, 2)
        self.models = _Models(ANSWER)
        self.now = _noon(0).replace(hour=9)
        self.keeper = growth.Growth(self.db, self.models, _config(), clock=lambda: self.now)

    def test_once_a_day_and_only_for_a_day_at_the_computer(self) -> None:
        self.assertEqual(self.keeper.due(), _noon(1).date())
        said = self.keeper.after_heartbeat()
        self.assertEqual(said["status"], "done")
        self.assertEqual(said["day"], _noon(1).date().isoformat())
        self.assertEqual(len(self.models.requests), 1)
        request, role = self.models.requests[0]
        self.assertEqual(request.task, growth.TASK)
        self.assertEqual(role, "primary", "the large model, never the small one")
        self.assertIsNotNone(request.language, "written in the display language")
        self.assertIn("THE DAY: " + _noon(1).date().isoformat(), request.messages[0]["content"])
        self.assertIn("TIME BY KIND", request.messages[0]["content"])
        # Again after the next heartbeat, the same day: no call.
        self.assertIsNone(self.keeper.after_heartbeat())
        self.assertEqual(len(self.models.requests), 1)
        # The next morning: the day before had nobody at the computer - no call; the day before it was done.
        self.now = self.now + timedelta(days=1)
        self.assertIsNone(self.keeper.due())
        self.assertIsNone(self.keeper.after_heartbeat())
        self.assertEqual(len(self.models.requests), 1)

    def test_not_before_the_day_turns(self) -> None:
        self.now = _noon(0).replace(hour=growth.DAY_TURNS_HOUR - 2)
        self.assertEqual(self.keeper.due(), _noon(2).date(), "the night is still the day before's")

    def test_a_day_too_short_is_not_evaluated(self) -> None:
        db = _Db()
        _window(db, _noon(1), "coding")                      # a quarter hour
        keeper = growth.Growth(db, self.models, _config(), clock=lambda: self.now)
        self.assertIsNone(keeper.due())
        self.assertIsNone(keeper.after_heartbeat())
        self.assertEqual(self.models.requests, [])

    def test_kept_and_its_deltas_held_to_their_bounds(self) -> None:
        self.keeper.after_heartbeat()
        row = self.db.query("SELECT * FROM growth_days")[0]
        self.assertEqual(row["status"], "done")
        self.assertEqual(row["asked_on"], self.now.date().isoformat())
        self.assertEqual(json.loads(row["deltas"]),
                         {"focus": 5, "output": 2, "social": 0, "learning": 1, "creating": 2, "rhythm": -3})
        self.assertEqual(json.loads(row["reasons"])["focus"], "two long stretches")
        said = self.keeper.state()
        attributes = {one["key"]: one for one in said["attributes"]}
        self.assertEqual(set(attributes), set(growth.KEYS))
        for key, one in attributes.items():
            self.assertEqual(one["value"], int(round(min(100, max(0, one["base"] + one["from_agent"])))), key)
            self.assertEqual(one["level"], growth.level_of(one["value"])[0])
        self.assertEqual(attributes["focus"]["from_agent"], 5)
        self.assertEqual(attributes["rhythm"]["from_agent"], -3)
        self.assertEqual(said["evaluations"][0]["text"], "A steady morning on the tide chart script; two of its parts done.")
        self.assertEqual(said["evaluations"][0]["deltas"]["output"], 2)
        self.assertEqual(said["history"][-1]["values"]["focus"], attributes["focus"]["value"])
        self.assertEqual(said["history"][-3]["values"]["focus"],
                         int(round(said["history"][-3]["values"]["focus"])), "a day before it, no part yet")

    def test_the_agents_part_held_as_it_goes(self) -> None:
        kept = [{"day": f"2026-01-{day:02d}", "deltas": {"focus": 5}} for day in range(1, 16)]
        self.assertEqual(growth.agent_parts(kept)["focus"], growth.AGENT_MOST)
        kept.append({"day": "2026-01-16", "deltas": {"focus": -3}})
        self.assertEqual(growth.agent_parts(kept)["focus"], growth.AGENT_MOST - 3, "back down at once")
        low = [{"day": f"2026-02-{day:02d}", "deltas": {"rhythm": -3}} for day in range(1, 20)]
        self.assertEqual(growth.agent_parts(low)["rhythm"], growth.AGENT_LOWEST)
        self.assertEqual(growth._value(60, 50), 100)
        self.assertEqual(growth._value(10, -30), 0)
        self.assertEqual(growth.level_of(0), (1, "Seed"))
        self.assertEqual(growth.level_of(100), (len(growth.LEVELS), "Ripe"))

    def test_module_off_no_call(self) -> None:
        keeper = growth.Growth(self.db, self.models, _config(module_growth_enabled=False), clock=lambda: self.now)
        self.assertFalse(keeper.on())
        self.assertIsNone(keeper.after_heartbeat())
        self.assertEqual(self.models.requests, [])
        self.assertFalse(keeper.state()["on"])

    def test_a_held_call_is_no_call_and_a_failed_one_counts(self) -> None:
        self.models.fail = _Held()
        self.assertIsNone(self.keeper.after_heartbeat())
        self.assertEqual(self.db.query("SELECT * FROM growth_days"), [], "held: tried again after a later heartbeat")
        self.models.fail = None
        self.models.text = "not an answer"
        self.assertEqual(self.keeper.after_heartbeat()["status"], "failed")
        self.assertIsNone(self.keeper.after_heartbeat(), "one call a day, a failed one too")
        self.assertEqual(len(self.models.requests), 2)
        self.assertEqual(self.keeper.state()["evaluations"], [])
        # The next day it is the day before's turn again (the failed day still within reach).
        self.now = self.now + timedelta(days=1)
        _a_day(self.db, 0)
        self.models.text = ANSWER
        self.assertEqual(self.keeper.after_heartbeat()["status"], "done")


class TheMigrationTests(unittest.TestCase):
    def test_its_table_made_once(self) -> None:
        from personalized_agent import migrations as mig
        from personalized_agent.migrations import m0016_growth_days as m
        db = _Db()
        self.assertEqual(m.run(mig.Context(db=db)), {"made": True})
        self.assertEqual(m.run(mig.Context(db=db)), {"made": False})
        self.assertIn("m0016_growth_days", mig.ALL)


class ItsModuleTests(unittest.TestCase):
    def test_its_own_switch_class_and_tier(self) -> None:
        from personalized_agent.common import modules
        from personalized_agent.common.config.schema import SCHEMA_BY_KEY
        from personalized_agent.models.usage_budget import tier_of
        self.assertEqual(modules.module_of(growth.TASK), "growth")
        self.assertIn("growth", modules.SWITCHES)
        self.assertEqual(modules.BY_KEY["growth"]["setting"], "module_growth_enabled")
        self.assertIn("module_growth_enabled", SCHEMA_BY_KEY)
        self.assertEqual(tier_of(growth.TASK), "optional")
        self.assertEqual(modules.feature_name(growth.TASK), "The day's evaluation")


class TheGrowthOverTimeTests(unittest.TestCase):
    """THE ACHIEVEMENTS' GROWTH VIEW (the user, 2026-12-03: "这个要放到achievement里，关键是longitudinal 的growth")."""

    def test_all_goes_back_to_the_first_day_with_data_and_a_span_no_further(self) -> None:
        db = _Db()
        _a_day(db, 44)
        _a_day(db, 1)
        keeper = growth.Growth(db, None, _config())
        said = keeper.state(_noon(0), days="all")
        self.assertEqual(said["span"]["first_day"], _noon(44).date().isoformat())
        self.assertEqual((said["span"]["days"], said["span"]["step"]), (45, 1))
        self.assertEqual(said["history"][0]["day"], _noon(44).date().isoformat())
        self.assertEqual(said["history"][-1]["day"], _noon(0).date().isoformat())
        self.assertEqual(len(keeper.state(_noon(0), days=90)["history"]), 45, "never back past the data")
        self.assertEqual(len(keeper.state(_noon(0), days=30)["history"]), 30)

    def test_a_long_time_a_point_a_week_ending_today(self) -> None:
        db = _Db()
        _a_day(db, 200)
        _a_day(db, 1)
        said = growth.Growth(db, None, _config()).state(_noon(0), days="all")
        self.assertEqual(said["span"]["step"], growth.THIN_STEP)
        self.assertEqual(said["history"][-1]["day"], _noon(0).date().isoformat())
        days = [datetime.fromisoformat(one["day"]) for one in said["history"]]
        self.assertTrue(all((b - a).days == growth.THIN_STEP for a, b in zip(days, days[1:])))
        self.assertLessEqual(len(said["history"]), growth.THIN_PAST // growth.THIN_STEP + 20)

    def test_the_states_passed_over_are_only_those_that_count_nothing(self) -> None:
        db = _Db()
        _a_day(db, 1)
        at = _noon(1).astimezone(timezone.utc).isoformat()
        for title, meta in (("Studying the tide textbook", {"minutes": 40}), ("看书：潮汐", {"minutes": 20}),
                            ("Writing the survey", {"minutes": 90, "people": [{"name": "Ana Reef"}]}),
                            ("Writing the survey", {"minutes": 90})):
            db.conn.execute("INSERT INTO states (id, title, source, about, starts_at, metadata) VALUES "
                            "(?, ?, 'agent', 'user', ?, ?)", (title, title, at, json.dumps(meta)))
        day = _noon(0).date()
        days, _span = growth.daily(db, day - timedelta(days=29), day)
        one = days[_noon(1).date()]
        self.assertEqual(one["learning_states"], 30.0, "both learning titles, half their minutes")
        self.assertEqual(one["people"], {"ana reef"})
        for word in ("learn", "learning", "course", "courses", "tutorial", "lecture", "lectures", "studying", "study",
                     "textbook", "学习", "课程", "教程", "讲座", "看书", "读书"):
            self.assertTrue(growth.LEARNING_WORDS.search(word), word)
            self.assertTrue(any(hint in word for hint in growth.LEARNING_HINTS), word)

    def test_it_is_a_view_of_the_achievements_not_of_the_overview(self) -> None:
        web = support.ROOT / "personalized_agent" / "api" / "web"
        page = (web / "index.html").read_text(encoding="utf-8")
        achievements = page[page.index('<section id="achievements"'):page.index("</section>", page.index('<section id="achievements"'))]
        self.assertIn('data-ach-view="growth"', achievements)
        self.assertIn('<div id="ach-growth" class="ach-pane" data-ach-pane="growth" hidden></div>', achievements)
        self.assertNotIn("tg-growth", page)
        self.assertNotIn("growthLoad", (web / "together.js").read_text(encoding="utf-8"))
        self.assertIn('} else if (achState.view === "growth") {\n    if (typeof growthLoad === "function") growthLoad();',
                      (web / "achievements.js").read_text(encoding="utf-8"))
        script = (web / "growth.js").read_text(encoding="utf-8")
        self.assertIn("/api/growth?days=", script)
        self.assertNotIn("tg-growth", script)


class ItsRouteTests(unittest.TestCase):
    def test_the_page_reads_it(self) -> None:
        from support import TemporaryAgent
        from personalized_agent.api.routes import build_routes
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        self.assertIsInstance(agent.app.growth, growth.Growth)
        asked = {}
        said = build_routes(agent.app)[("GET", "/api/growth")](SimpleNamespace(get=lambda name, default=None: asked.get(name, default)))
        asked["days"] = "all"
        self.assertIn("span", build_routes(agent.app)[("GET", "/api/growth")](
            SimpleNamespace(get=lambda name, default=None: asked.get(name, default))))
        self.assertEqual([one["key"] for one in said["attributes"]], list(growth.KEYS))
        for one in said["attributes"]:
            for field in ("key", "name", "value", "level", "level_name", "base", "from_agent"):
                self.assertIn(field, one)
        self.assertEqual(said["evaluations"], [])
        self.assertEqual(len(said["history"]), growth.DAYS_SHOWN)
        self.assertTrue(said["on"])


if __name__ == "__main__":
    unittest.main()
