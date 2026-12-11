"""THE ACTIVITY PATH (the user, 2026-12-03: "activity path, 类似用游戏的树状图，画出你不同activity, 并且登记你的play给你设计的
design 物件(大的物件图片也大)"): the tree of what the user did, lit where the agent took part, Play's keepsakes hung on
it - read only, laid out by code. Fictional data only."""

from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent import activitypath

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "personalized_agent" / "api" / "web"


def at(day: str, hour: int = 12, minutes: int = 0) -> str:
    """A moment of the computer's own day, written as the app keeps it."""
    local = datetime.fromisoformat(day).replace(hour=hour, minute=minutes).astimezone()
    return local.isoformat()


NOW = datetime.fromisoformat("2026-11-25").replace(hour=15).astimezone()


class _Db:
    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        for sql in (
                "CREATE TABLE states (id TEXT, title TEXT, source TEXT, starts_at TEXT, ends_at TEXT)",
                "CREATE TABLE state_items (state_id TEXT, thing_id TEXT)",
                "CREATE TABLE event_activity (state_id TEXT)",
                "CREATE TABLE messages (created_at TEXT, role TEXT)",
                "CREATE TABLE approvals_held (status TEXT, decided_at TEXT)",
                "CREATE TABLE action_requests (answered_at TEXT)",
                "CREATE TABLE state_tasks (id TEXT, described TEXT)",
                "CREATE TABLE state_run_tasks (id TEXT, scope TEXT, put_away TEXT, title TEXT, summary TEXT, "
                "title_display TEXT, summary_display TEXT, kind TEXT, states TEXT, minutes REAL, starts_at TEXT, "
                "ends_at TEXT, project_id TEXT)"):
            self.conn.execute(sql)

    def query(self, sql, args=()):
        return self.conn.execute(sql, args).fetchall()

    def add(self, table, *rows):
        for row in rows:
            self.conn.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(row))})", row)

    def state(self, ident, title, day, hour=12, length=30):
        self.add("states", (ident, title, "agent", at(day, hour), at(day, hour, length)))

    def run_task(self, ident, project, kind, minutes, day, states=(), title=""):
        self.add("state_run_tasks", (ident, "live", "", title or f"Task {ident}", "", "", "", kind,
                                     json.dumps(list(states)), minutes, at(day, 10), at(day, 11), project))


class _Play:
    """A Play folder of its own: its day threads, its keepsakes, the world standing and the keepsakes' pictures."""

    def __init__(self) -> None:
        self.folder = Path(tempfile.mkdtemp())
        self.threads: dict = {}
        self.days: dict = {}
        self.keepsakes: dict = {}
        self.world: dict = {}

    def close(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    def thread(self, ident, name, what, kind, days):
        self.threads[ident] = {"name": name, "what": what, "kind": kind, "days": dict(days),
                               "first": min(days), "last": max(days)}
        for day in days:
            self.days.setdefault(day, {"summary": "", "threads": [], "milestones": []})["threads"].append(ident)

    def milestone(self, day, thread, title, what=""):
        self.days[day]["milestones"].append({"id": f"ms_{len(self.days[day]['milestones'])}", "title": title,
                                             "what": what, "at": day, "thread": thread, "kind": "made"})

    def keepsake(self, kid, thread, when, size="small", picture=True, world="w1"):
        painting = f"keepsake-{kid}"
        self.keepsakes[kid] = {"id": kid, "name": f"Keepsake {kid}", "size": size, "idea": "An idea.", "why": "Why.",
                               "moment": {"id": f"milestone:{kid}", "source": "milestone", "source_id": kid,
                                          "when": when, "what": "something made", "task": thread},
                               "moment_line": "The day it was made.", "painting": painting,
                               "painting_svg": '<svg viewBox="0 0 8 8"></svg>', **({"world": world} if world else {})}
        if picture:
            (self.folder / "pictures").mkdir(exist_ok=True)
            (self.folder / "pictures" / f"{painting}.jpg").write_bytes(b"\xff\xd8 not really a picture")

    def write(self):
        (self.folder / "digest.json").write_text(json.dumps({"days": self.days, "threads": self.threads}), encoding="utf-8")
        (self.folder / "keepsakes.json").write_text(json.dumps({"keepsakes": self.keepsakes}), encoding="utf-8")
        if self.world:
            (self.folder / "world.json").write_text(json.dumps(self.world), encoding="utf-8")
        return self.folder


def _branch(said, ident):
    return next(b for b in said["branches"] if b["id"] == ident)


def _node(said, ident, day):
    return next(n for n in _branch(said, ident)["nodes"] if n["day"] == day)


class PlayThreadsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = _Db()
        self.play = _Play()
        self.addCleanup(self.play.close)
        self.play.thread("pt_garden", "Greenhouse sensor dashboard", "Building the greenhouse sensor dashboard",
                         "work", {"2026-11-20": 120, "2026-11-21": 30, "2026-11-23": 240})
        self.play.thread("pt_chess", "Evening chess videos", "Watching chess commentary videos", "leisure",
                         {"2026-11-21": 60})
        self.play.milestone("2026-11-23", "pt_garden", "Dashboard first release", "Shipped the greenhouse dashboard")

    def test_a_branch_a_thread_a_node_a_day_its_size_the_minutes(self) -> None:
        said = activitypath.path(self.db, self.play.write(), weeks=2, now=NOW)
        self.assertEqual(said["source"], "play")
        self.assertEqual(said["from"], "2026-11-12")
        self.assertEqual(said["to"], "2026-11-25")
        self.assertEqual(sorted(said["read"]), ["2026-11-20", "2026-11-21", "2026-11-23"])
        self.assertEqual(said["unread"], ["2026-11-22", "2026-11-24", "2026-11-25"],
                         "from the first day Play read: before it, nothing was to be read")
        self.assertEqual([t["id"] for t in said["trunks"]], ["work", "leisure"])
        garden = _branch(said, "pt_garden")
        self.assertEqual(garden["trunk"], "work")
        self.assertEqual(garden["title"], "Greenhouse sensor dashboard")
        self.assertEqual([n["day"] for n in garden["nodes"]], ["2026-11-20", "2026-11-21", "2026-11-23"])
        self.assertEqual([n["minutes"] for n in garden["nodes"]], [120, 30, 240])
        self.assertEqual((garden["first"], garden["last"], garden["minutes"], garden["days"]),
                         ("2026-11-20", "2026-11-23", 390, 3))
        self.assertEqual(_node(said, "pt_garden", "2026-11-23")["marks"][0]["title"], "Dashboard first release")
        self.assertEqual(_branch(said, "pt_chess")["trunk"], "leisure")

    def test_a_day_is_lit_where_an_activity_on_it_was_taken_part_in_by_the_agent(self) -> None:
        # Hung on the day's thread its words match; lit by a matter taken on, or by the user's words to the agent.
        self.db.state("s1", "Wiring the greenhouse sensor dashboard charts", "2026-11-20", 9)
        self.db.state("s2", "Fixing the greenhouse dashboard sensor units", "2026-11-21", 9)
        self.db.state("s3", "Watching chess commentary videos on an endgame", "2026-11-21", 20)
        self.db.state("s4", "Tidying the greenhouse sensor dashboard layout", "2026-11-23", 14)
        self.db.state("s5", "Paying the electricity bill", "2026-11-23", 16)
        self.db.add("state_items", ("s1", "thing-1"), ("s4", ""))
        self.db.add("messages", (at("2026-11-21", 20, 10), "user"), (at("2026-11-23", 3), "user"))
        said = activitypath.path(self.db, self.play.write(), weeks=2, now=NOW)
        first, second, third = (_node(said, "pt_garden", d) for d in ("2026-11-20", "2026-11-21", "2026-11-23"))
        self.assertTrue(first["lit"], "a matter seen in it became one of the agent's things")
        self.assertEqual((first["activities"], first["with_agent"]), (1, 1))
        self.assertFalse(second["lit"], "matched, and the agent took no part")
        self.assertEqual((third["activities"], third["with_agent"], third["lit"]), (1, 0, False),
                         "the bill matched no thread; a message hours before is not during")
        chess = _node(said, "pt_chess", "2026-11-21")
        self.assertTrue(chess["lit"], "the user wrote to the agent while it went on")
        self.assertEqual(said["counts"]["lit_days"], 2)
        self.assertEqual(said["counts"]["activities"], 5)

    def test_an_activity_held_by_its_thread_as_play_read_the_day_for_certain(self) -> None:
        """2026-12-03 ("可以的"): Play's day read names the states each thread holds - hung there, words or not; the
        rest of the day still by their words."""
        self.db.state("s1", "Answering a short note", "2026-11-21", 9)
        self.db.state("s2", "Fixing the greenhouse dashboard sensor units", "2026-11-21", 10)
        self.play.days["2026-11-21"]["thread_states"] = {"pt_chess": ["s1"], "pt_gone": ["s2"]}
        said = activitypath.path(self.db, self.play.write(), weeks=2, now=NOW)
        self.assertEqual(_node(said, "pt_chess", "2026-11-21")["activities"], 1, "held by its thread, no word shared")
        self.assertEqual(_node(said, "pt_garden", "2026-11-21")["activities"], 1,
                         "named by a thread not of that day: by its words")

    def test_keepsakes_hang_on_their_moment_large_and_small(self) -> None:
        self.play.keepsake("k1", "pt_garden", "2026-11-23", size="large")
        self.play.keepsake("k2", "pt_garden", "2026-11-22", picture=False)       # no knot that day: the nearest
        self.play.keepsake("k3", "pt_chess", "2026-11-21")
        self.play.keepsake("k4", "pt_garden", "2026-10-01")                      # before the window: not drawn
        self.play.keepsake("k5", "pt_gone", "2026-11-21")                        # its thread not drawn
        said = activitypath.path(self.db, self.play.write(), weeks=2, now=NOW)
        kept = {k["id"]: k for k in said["keepsakes"]}
        self.assertEqual(sorted(kept), ["k1", "k2", "k3"])
        self.assertEqual(kept["k1"]["size"], "large")
        self.assertEqual(kept["k3"]["size"], "small")
        self.assertEqual(kept["k1"]["node"], "pt_garden@2026-11-23")
        self.assertEqual(kept["k2"]["node"], "pt_garden@2026-11-21", "the nearest day, the earlier on a tie")
        self.assertEqual(kept["k1"]["picture_url"], "/api/play/picture?id=keepsake-k1")
        self.assertEqual(kept["k2"]["picture_url"], "", "no picture kept beside the world")
        self.assertTrue(kept["k1"]["painting"])
        self.assertEqual(kept["k1"]["moment"], "The day it was made.")
        self.assertEqual(_node(said, "pt_garden", "2026-11-23")["keepsakes"], ["k1"])
        self.assertEqual(said["counts"]["keepsakes_off_path"], 1)
        self.assertEqual(said["counts"]["large"], 1)

    def test_only_the_keepsakes_of_the_world_standing(self) -> None:
        self.play.keepsake("k1", "pt_garden", "2026-11-20", world="w1")
        self.play.keepsake("k2", "pt_garden", "2026-11-20", world="w0")          # of a world drawn before
        self.play.keepsake("k3", "pt_garden", "2026-11-20", world=None)          # held by the world
        self.play.world = {"born": "w1", "items": [{"keepsake": "k3"}]}
        said = activitypath.path(self.db, self.play.write(), weeks=2, now=NOW)
        self.assertEqual(sorted(k["id"] for k in said["keepsakes"]), ["k1", "k3"])

    def test_play_words_in_the_language_shown_where_it_put_them(self) -> None:
        folder = self.play.write()
        (folder / "translated.json").write_text(json.dumps({"zh": {"Evening chess videos": "晚上的棋局视频"}}),
                                                encoding="utf-8")
        said = activitypath.path(self.db, folder, weeks=2, now=NOW, language="zh")
        self.assertEqual(_branch(said, "pt_chess")["title"], "晚上的棋局视频")
        self.assertEqual(_branch(said, "pt_garden")["title"], "Greenhouse sensor dashboard")

    def test_its_painting_for_the_card(self) -> None:
        self.play.keepsake("k1", "pt_garden", "2026-11-20")
        self.play.keepsakes["k2"] = {"painting_svg": "<script>no</script>"}
        folder = self.play.write()
        self.assertTrue(activitypath.painting_of(folder, "k1").startswith("<svg"))
        self.assertEqual(activitypath.painting_of(folder, "k2"), "")
        self.assertEqual(activitypath.painting_of(folder, "k9"), "")
        self.assertEqual(activitypath.painting_of(None, "k1"), "")


class HeartbeatProjectsTests(unittest.TestCase):
    """With no day of the window read by Play: the state heartbeat's projects."""

    def test_a_branch_a_project_its_tasks_by_day_lit_by_the_activities_they_hold(self) -> None:
        db = _Db()
        db.add("state_tasks", ("p-1", json.dumps({"title": "Pottery studio website", "line_display": "A site for a studio"})),
               ("p-2", json.dumps({"title": "Morning runs"})))
        db.state("s1", "Editing the pottery site", "2026-11-20", 10)
        db.state("s2", "Editing the pottery site again", "2026-11-20", 10, 10)
        db.state("s3", "Running", "2026-11-21", 7)
        db.add("event_activity", ("s2",))
        db.run_task("t1", "p-1", "work", 50, "2026-11-20", ["s1", "s2"], "Pottery site header")
        db.run_task("t2", "p-1", "work", 25, "2026-11-20", [], "Pottery site footer")
        db.run_task("t3", "p-1", "leisure", 10, "2026-11-22")
        db.run_task("t4", "p-2", "routine", 40, "2026-11-21", ["s3"])
        db.run_task("t5", "", "work", 5, "2026-11-21")                          # in no project
        db.add("state_run_tasks", ("t6", "live", "2026-11-22", "Put away", "", "", "", "work", "[]", 99,
                                   at("2026-11-22"), at("2026-11-22", 13), "p-1"))
        said = activitypath.path(db, None, weeks=2, now=NOW)
        self.assertEqual(said["source"], "heartbeat")
        site = _branch(said, "p-1")
        self.assertEqual(site["title"], "Pottery studio website")
        self.assertEqual(site["summary"], "A site for a studio")
        self.assertEqual(site["trunk"], "work", "the kind it was most")
        self.assertEqual([(n["day"], n["minutes"]) for n in site["nodes"]], [("2026-11-20", 75), ("2026-11-22", 10)],
                         "a task put away not drawn")
        first = site["nodes"][0]
        self.assertEqual([m["title"] for m in first["marks"]], ["Pottery site header", "Pottery site footer"])
        self.assertEqual((first["activities"], first["with_agent"], first["lit"]), (2, 1, True))
        self.assertEqual(_branch(said, "p-2")["trunk"], "routine")
        self.assertFalse(_branch(said, "p-2")["nodes"][0]["lit"])
        loose = _branch(said, activitypath.MERGED + "work")
        self.assertTrue(loose["merged"])
        self.assertEqual(loose["minutes"], 5)

    def test_nothing_kept_nothing_drawn(self) -> None:
        said = activitypath.path(_Db(), None, now=NOW)
        self.assertEqual((said["source"], said["branches"], said["keepsakes"]), ("", [], []))
        self.assertEqual(said["weeks"], activitypath.WEEKS)


class CapsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.play = _Play()
        self.addCleanup(self.play.close)

    def test_the_smallest_merged_into_their_trunks_smaller_things_and_their_keepsakes_with_them(self) -> None:
        for i in range(8):
            self.play.thread(f"pt_{i}", f"Thread {i}", "", "work", {"2026-11-20": 100 + i, "2026-11-21": 50})
        self.play.thread("pt_tiny", "A glance", "", "work", {"2026-11-22": 5})
        self.play.thread("pt_nap", "A nap", "", "leisure", {"2026-11-22": 10})
        self.play.keepsake("k1", "pt_0", "2026-11-21", size="large")
        self.play.keepsake("k2", "pt_tiny", "2026-11-22")
        with mock.patch.object(activitypath, "MOST_BRANCHES", 5):
            said = activitypath.path(_Db(), self.play.write(), weeks=2, now=NOW)
        own = [b for b in said["branches"] if not b["merged"]]
        self.assertEqual([b["id"] for b in own], ["pt_7", "pt_6", "pt_5", "pt_4", "pt_3"], "the biggest kept")
        work = _branch(said, activitypath.MERGED + "work")
        self.assertEqual(work["count"], 4, "three over the cap and one under SMALL_MINUTES")
        self.assertIn("A glance", work["names"])
        self.assertEqual(_node(said, activitypath.MERGED + "work", "2026-11-20")["minutes"], 100 + 101 + 102)
        self.assertEqual(_branch(said, activitypath.MERGED + "leisure")["count"], 1)
        kept = {k["id"]: k for k in said["keepsakes"]}
        self.assertEqual(kept["k1"]["branch"], activitypath.MERGED + "work")
        self.assertEqual(kept["k1"]["size"], "large")
        self.assertEqual(kept["k2"]["node"], activitypath.MERGED + "work@2026-11-22")

    def test_at_most_so_many_nodes(self) -> None:
        days = {(datetime(2026, 11, 25) - timedelta(days=i)).date().isoformat(): 60 for i in range(28)}
        for i in range(6):
            self.play.thread(f"pt_{i}", f"Thread {i}", "", "work", days)
        with mock.patch.object(activitypath, "MOST_NODES", 50):
            said = activitypath.path(_Db(), self.play.write(), weeks=4, now=NOW)
        self.assertLessEqual(said["counts"]["nodes"], 50)
        self.assertEqual(said["counts"]["nodes"], sum(len(b["nodes"]) for b in said["branches"]))

    def test_the_window_held(self) -> None:
        self.assertEqual(activitypath.window(NOW, 99)[2], activitypath.MOST_WEEKS)
        self.assertEqual(activitypath.window(NOW, 0)[2], 1)
        self.assertEqual(activitypath.window(NOW, "x")[2], activitypath.WEEKS)
        first, last, weeks = activitypath.window(NOW, 1)
        self.assertEqual((first.isoformat(), last.isoformat()), ("2026-11-19", "2026-11-25"))


class PageTests(unittest.TestCase):
    def test_the_page_and_its_route(self) -> None:
        script = (WEB / "activitypath.js").read_text(encoding="utf-8")
        self.assertIn("async function activityPathLoad(", script)
        self.assertIn("/api/achievements/path?weeks=", script)
        self.assertNotIn("fetch(", script, "through api.get, as the page's others")
        routes = (ROOT / "personalized_agent" / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('@route("GET", "/api/achievements/path")', routes)
        self.assertIn('@route("GET", "/api/achievements/path/painting")', routes)
        self.assertIn('id="ach-path"', (WEB / "index.html").read_text(encoding="utf-8"))
        styles = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".ap-root {", styles)


if __name__ == "__main__":
    unittest.main()
