"""THE ACHIEVEMENTS (the user, 2026-12-03: "再加一个panel，是成就系统 ... 你和agent做的一些事，或者解锁什么新功能，会解锁成就
（变亮），并且会弹框"): counted by code from what is kept; found already met on the first look - one summary popup, never
one each; one met later pops once; a counted one shows its progress. Fictional data only."""

from __future__ import annotations

import json
import re
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import support  # noqa: F401

from personalized_agent.agent import achievements

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "personalized_agent" / "api" / "web"


class _Db:
    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        for sql in ("CREATE TABLE activity_windows (start_at TEXT, minutes INTEGER, idle_share REAL, main TEXT)",
                    "CREATE TABLE messages (id TEXT, conversation_id TEXT, created_at TEXT, role TEXT, content TEXT, "
                    "metadata TEXT)",
                    "CREATE TABLE conversations (id TEXT)",
                    "CREATE TABLE notifications (created_at TEXT)",
                    "CREATE TABLE approvals_held (status TEXT, decided_at TEXT)",
                    "CREATE TABLE action_requests (status TEXT, answered_at TEXT, used_at TEXT, created_at TEXT)",
                    "CREATE TABLE work_runs (unit_id TEXT, status TEXT, started_at TEXT, ended_at TEXT, updated_at TEXT)",
                    "CREATE TABLE things (id TEXT, status TEXT, created_at TEXT, updated_at TEXT, closed_at TEXT)",
                    "CREATE TABLE society_state (key TEXT, value TEXT)",
                    "CREATE TABLE rec_collection (collected_at TEXT)"):
            self.conn.execute(sql)

    def query(self, sql, args=()):
        return [dict(row) for row in self.conn.execute(sql, args).fetchall()]

    @contextmanager
    def write(self):
        yield self.conn
        self.conn.commit()

    def add(self, table, *rows):
        for row in rows:
            self.conn.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(row))})", row)


def _at(now: datetime, days: float = 0) -> str:
    return (now - timedelta(days=days)).isoformat()


def _message(db: _Db, at: str, role: str = "user", content: str = "hello", metadata: dict = None) -> None:
    db.add("messages", ("m", "c1", at, role, content, json.dumps(metadata or {})))


class DefinitionsTests(unittest.TestCase):
    def test_each_has_its_parts_and_a_measure_code_knows(self) -> None:
        found = achievements.definitions()
        self.assertGreaterEqual(len(found), 30)
        ids = [one["id"] for one in found]
        self.assertEqual(len(ids), len(set(ids)), "each id once")
        categories = {one["id"] for one in achievements.CATEGORIES}
        for one in found:
            for key in ("id", "name", "description", "icon", "category", "measure", "target", "tier"):
                self.assertTrue(one.get(key), f"{one.get('id')}: {key}")
            self.assertIn(one["category"], categories)
            self.assertIn(one["measure"], achievements.MEASURES, one["id"])
            self.assertIn(one["tier"], (1, 2, 3))

    def test_every_icon_is_drawn_by_the_page(self) -> None:
        drawn = set(re.findall(r"^  ([a-z]+): '", (WEB / "achievements.js").read_text(encoding="utf-8"), re.M))
        self.assertEqual(sorted({one["icon"] for one in achievements.ACHIEVEMENTS} - drawn), [])

    def test_the_side_panel_loads_its_popup(self) -> None:
        notes = (WEB / "notes.html").read_text(encoding="utf-8")
        self.assertLess(notes.index("/achievements.js"), notes.index("/notes.js"))
        self.assertIn('addEventListener("achievements"', (WEB / "notes.js").read_text(encoding="utf-8"))


class ConditionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)
        self.db = _Db()

    def found(self, config=None, data_dir=None):
        return achievements.measure(achievements.Sources(self.db, data_dir, config, self.now))

    def test_counted_from_what_is_kept_each_dated(self) -> None:
        for back in (40, 10, 5):
            _message(self.db, _at(self.now, back))
        _message(self.db, _at(self.now, 1), role="assistant", metadata={"kind": "screen_control"})
        _message(self.db, _at(self.now, 1), metadata={"attachments": [{"name": "whiteboard.png", "picture": True}]})
        self.db.add("work_runs", ("u1", "done", _at(self.now, 3), _at(self.now, 2), ""),
                    ("dbg_1", "done", _at(self.now, 3), _at(self.now, 2), ""),
                    ("u2", "interrupted", _at(self.now, 3), "", ""))
        self.db.add("approvals_held", ("approved", _at(self.now, 4)), ("done_by_agent", _at(self.now, 4)))
        self.db.add("things", ("t1", "done", _at(self.now, 9), "", _at(self.now, 6)), ("t2", "open", _at(self.now, 9), "", ""))
        found = self.found()
        self.assertEqual(found["messages"][0], 4)
        self.assertEqual(found["works_done"][0], 1, "a debugger's work is not the user's")
        self.assertEqual(found["works_done"][1][0], datetime.fromisoformat(_at(self.now, 2)))
        self.assertEqual(found["answers"][0], 1, "done by the agent is not an answer")
        self.assertEqual(found["things_done"][0], 1)
        self.assertEqual(found["screen_control"][0], 1)
        self.assertEqual(found["board"][0], 1)
        self.assertEqual(found["pictures"][0], 0, "a small screen's drawing is not a file sent")
        self.assertEqual(found["days_together"][0], 41, "since the first thing kept")

    def test_settings_and_the_play_world(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            play = Path(folder) / "playworld"
            play.mkdir()
            (play / "world.json").write_text(json.dumps({"born": _at(self.now, 3)}), encoding="utf-8")
            (play / "keepsakes.json").write_text(json.dumps({"keepsakes": {
                "k1": {"made": _at(self.now, 2)}, "k2": {"made": _at(self.now, 1)}}}), encoding="utf-8")
            found = self.found({"model_chain": [{"provider": "p1", "model": "a"}, {"provider": "p2", "model": "b"}],
                                "character": "watermelon_flat"}, folder)
        self.assertEqual(found["play_world"][0], 1)
        self.assertEqual(found["play_outside"][0], 0)
        self.assertEqual(found["keepsakes"][0], 2)
        self.assertEqual(found["models"][0], 2)
        self.assertEqual(found["avatar"][0], 1)
        self.assertEqual(self.found({"character": "watermelon"})["avatar"][0], 0)

    def test_a_missing_table_counts_nothing(self) -> None:
        found = self.found()
        self.assertEqual(found["society_friends"], (0, []))
        self.assertEqual(found["extension"], (0, []))


class UnlockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)
        self.db = _Db()

    def test_found_already_met_is_one_summary_and_dated_when_it_happened(self) -> None:
        for back in range(120, 0, -1):
            _message(self.db, _at(self.now, back))
        said = achievements.check(self.db, now=self.now)
        self.assertEqual(said["new"], [], "nothing pops one by one on the first look")
        self.assertIn("first_words", said["backfilled"])
        self.assertIn("messages_100", said["backfilled"])
        kept = achievements.unlocked(self.db)
        self.assertTrue(kept["first_words"]["backfilled"])
        self.assertEqual(kept["first_words"]["unlocked_at"][:10], _at(self.now, 120)[:10], "when it really happened")
        self.assertEqual(kept["messages_100"]["unlocked_at"][:10], _at(self.now, 21)[:10], "the 100th message")
        popups = achievements.pending(self.db)
        self.assertEqual(len(popups), 1)
        self.assertEqual(popups[0]["kind"], achievements.SUMMARY_KIND)
        self.assertEqual(popups[0]["count"], len(said["backfilled"]))
        achievements.mark_seen(self.db, popups[0]["ids"])
        self.assertEqual(achievements.pending(self.db), [])

    def test_a_new_one_pops_once(self) -> None:
        achievements.check(self.db, now=self.now)            # the first look, on nothing
        self.assertEqual(achievements.pending(self.db), [])
        _message(self.db, _at(self.now, 0))
        said = achievements.check(self.db, now=self.now)
        self.assertEqual(said, {"new": ["first_words"], "backfilled": []})
        popups = achievements.pending(self.db)
        self.assertEqual([one["id"] for one in popups], ["first_words"])
        self.assertEqual(popups[0]["name"], "First words")
        self.assertEqual(achievements.mark_seen(self.db, ["first_words"]), 1)
        self.assertEqual(achievements.pending(self.db), [])
        self.assertEqual(achievements.check(self.db, now=self.now), {"new": [], "backfilled": []}, "kept once")

    def test_one_new_in_a_later_version_is_found_already_met(self) -> None:
        _message(self.db, _at(self.now, 3))
        achievements.check(self.db, now=self.now)
        achievements.mark_seen(self.db, [one for popup in achievements.pending(self.db) for one in popup["ids"]])
        known = [one["id"] for one in achievements.ACHIEVEMENTS if one["id"] != "collection"]
        self.db.conn.execute("UPDATE kv SET value = ? WHERE key = ?", (json.dumps(known), achievements.KNOWN_KEY))
        self.db.add("rec_collection", (_at(self.now, 30),))
        said = achievements.check(self.db, now=self.now)
        self.assertEqual(said, {"new": [], "backfilled": ["collection"]})

    def test_progress_and_a_hidden_one(self) -> None:
        for back in range(37):
            _message(self.db, _at(self.now, back / 24))
        said = achievements.listing(self.db, now=self.now)
        by_id = {one["id"]: one for one in said["achievements"]}
        self.assertEqual(said["total"], len(achievements.ACHIEVEMENTS))
        self.assertEqual(by_id["messages_100"]["progress"], 37)
        self.assertFalse(by_id["messages_100"]["unlocked"])
        self.assertEqual(by_id["messages_100"]["name"], "Chatterbox", "a locked one keeps its name")
        self.assertEqual(by_id["night_owl"]["name"], "???", "a hidden one, till met")
        self.assertEqual(by_id["night_owl"]["description"], "")
        achievements.check(self.db, now=self.now)
        said = achievements.listing(self.db, now=self.now)
        lit = {one["id"]: one for one in said["achievements"] if one["unlocked"]}
        self.assertIn("first_words", lit)
        self.assertEqual(said["unlocked"], len(lit))


if __name__ == "__main__":
    unittest.main()
