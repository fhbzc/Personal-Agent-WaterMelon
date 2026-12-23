"""THE MIGRATIONS (personalized_agent/migrations/; the user, 2026-11-28: "这个migration应该是其它用户也可以做的，需要作为一个
migration package, 对之前版本的用户做migration"): each once, in order, the data backed up first; one that fails rolled
back, kept as failed, the rest waiting; never in a work's own process. Everything here is made up."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent import migrations as mig
from personalized_agent.data_manage.storage.database import Database


def _module(ident, phase="data", fail=False, table="notes"):
    def run(ctx):
        with ctx.db.write() as conn:
            conn.execute(f"CREATE TABLE IF NOT EXISTS {table} (what TEXT)")
            conn.execute(f"INSERT INTO {table} (what) VALUES (?)", (ident,))
            if fail:
                raise RuntimeError("it fell over")
        return {"wrote": 1}
    return SimpleNamespace(ID=ident, PHASE=phase, SUMMARY=ident, run=run, BACKS_UP=())


class TheRunnerTests(unittest.TestCase):

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="pa-migrations-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = Database(self.dir / "database" / "agent.db")
        self.addCleanup(self.db.close)

    def _with(self, *modules):
        return mock.patch.object(mig, "migrations", lambda: list(modules))

    def test_each_once_in_order_and_again_nothing(self) -> None:
        with self._with(_module("m0001_a"), _module("m0002_b")):
            said = mig.run_pending(self.db, "data", data_dir=self.dir, version="9.9.9")
            self.assertEqual(said["ran"], ["m0001_a", "m0002_b"])
            self.assertEqual([row["what"] for row in self.db.query("SELECT what FROM notes")], ["m0001_a", "m0002_b"])
            self.assertEqual(mig.run_pending(self.db, "data", data_dir=self.dir)["ran"], [], "done already")
        kept = mig.done(self.db)
        self.assertEqual((kept["m0001_a"]["status"], kept["m0001_a"]["version"]), ("done", "9.9.9"))
        self.assertEqual(kept["m0002_b"]["report"], {"wrote": 1})

    def test_one_that_fails_is_rolled_back_kept_failed_and_the_rest_wait(self) -> None:
        with self._with(_module("m0001_a"), _module("m0002_b", fail=True), _module("m0003_c")):
            said = mig.run_pending(self.db, "data", data_dir=self.dir)
        self.assertEqual((said["ran"], said["failed"]), (["m0001_a"], "m0002_b"))
        self.assertEqual([row["what"] for row in self.db.query("SELECT what FROM notes")], ["m0001_a"],
                         "nothing of the one that failed is kept")
        self.assertIn("it fell over", mig.done(self.db)["m0002_b"]["report"]["error"])
        self.assertNotIn("m0003_c", mig.done(self.db), "after it: not run")
        # The app phase waits for the data phase.
        with self._with(_module("m0001_a"), _module("m0002_b", fail=True), _module("m0004_d", phase="app")):
            self.assertEqual(mig.run_pending(self.db, "app", data_dir=self.dir)["ran"], [])
        # Mended, the next start runs it and those after it.
        with self._with(_module("m0001_a"), _module("m0002_b"), _module("m0003_c")):
            self.assertEqual(mig.run_pending(self.db, "data", data_dir=self.dir)["ran"], ["m0002_b", "m0003_c"])

    def test_the_data_backed_up_first_the_last_few_kept(self) -> None:
        (self.dir / "things").mkdir()
        (self.dir / "things" / "log.jsonl").write_text("x", encoding="utf-8")
        one = _module("m0001_a")
        one.BACKS_UP = ("things",)
        with self._with(one):
            said = mig.run_pending(self.db, "data", data_dir=self.dir)
        backup = Path(said["backup"])
        self.assertTrue((backup / "agent.db").is_file())
        self.assertTrue((backup / "things" / "log.jsonl").is_file())
        # "1.0->2.0->3.0, 3.0更新完成后，1.0的copy就不要了": the update done, only its own copy kept.
        kept = [one.name for one in (self.dir / "backups").iterdir() if one.name.startswith(mig.BACKUP_PREFIX)]
        self.assertEqual(kept, [backup.name])
        (self.dir / "backups" / f"{mig.BACKUP_PREFIX}20000101-000000").mkdir()      # an older version's
        two = _module("m0002_b")
        with self._with(one, two):
            said = mig.run_pending(self.db, "data", data_dir=self.dir)
        kept = [one.name for one in (self.dir / "backups").iterdir() if one.name.startswith(mig.BACKUP_PREFIX)]
        self.assertEqual(kept, [Path(said["backup"]).name])

    def test_a_failed_update_keeps_every_copy(self) -> None:
        (self.dir / "backups" / f"{mig.BACKUP_PREFIX}20000101-000000").mkdir(parents=True)
        bad = _module("m0001_a")
        bad.run = lambda ctx: 1 / 0
        with self._with(bad):
            said = mig.run_pending(self.db, "data", data_dir=self.dir)
        self.assertEqual(said["failed"], "m0001_a")
        kept = [one.name for one in (self.dir / "backups").iterdir() if one.name.startswith(mig.BACKUP_PREFIX)]
        self.assertEqual(len(kept), 2)

    def test_never_in_a_works_own_process(self) -> None:
        with self._with(_module("m0001_a")), mock.patch.dict(os.environ, {mig.CHILD_ENV: "1"}):
            self.assertEqual(mig.run_pending(self.db, "data", data_dir=self.dir)["ran"], [])


class TheMigrationsTests(unittest.TestCase):

    def test_every_one_is_numbered_said_and_of_a_phase(self) -> None:
        folder = Path(mig.__file__).parent
        self.assertEqual(sorted(one.stem for one in folder.glob("m[0-9][0-9][0-9][0-9]_*.py")), list(mig.ALL),
                         "every module of the folder named in ALL, in order - a frozen build takes in only those")
        found = mig.migrations()
        self.assertEqual([one.ID for one in found], sorted(one.ID for one in found))
        for one in found:
            self.assertIn(one.PHASE, mig.PHASES, one.ID)
            self.assertTrue(one.SUMMARY.strip(), one.ID)

    def test_the_application_runs_them_all_and_records_them(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        kept = mig.done(agent.app.db)
        self.assertEqual({one.ID for one in mig.migrations()}, {key for key, one in kept.items() if one["status"] == "done"})

    def test_the_to_dos_and_the_stage_terms(self) -> None:
        from personalized_agent.migrations import m0001_todos_cleared, m0002_stage_terms_orphans
        folder = Path(tempfile.mkdtemp(prefix="pa-migrations-"))
        self.addCleanup(shutil.rmtree, folder, True)
        db = Database(folder / "agent.db")
        self.addCleanup(db.close)
        db.execute("INSERT INTO todo_items (id, created_at, text) VALUES ('t1', '2026-11-01', 'Buy tea')")
        ctx = mig.Context(db=db)
        self.assertEqual(m0001_todos_cleared.run(ctx), {"todos": 1})
        self.assertTrue(db.query_one("SELECT deleted_at FROM todo_items")["deleted_at"])
        self.assertEqual(m0001_todos_cleared.run(ctx), {"todos": 0}, "again: nothing")
        if ctx.has_table("stage_terms"):
            db.execute("INSERT INTO stage_terms (scope, stage_id, term, weight) VALUES ('live', 'gone', 'x', 1)")
            self.assertEqual(m0002_stage_terms_orphans.run(ctx), {"terms": 1})


class EveryMomentInUtcTests(unittest.TestCase):
    """2026-11-28: a state kept at "12:24:20-06:00" beside moments in UTC was compared as text, six hours wrong."""

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="pa-migrations-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = Database(self.dir / "agent.db")
        self.addCleanup(self.db.close)

    def test_with_an_offset_turned_a_date_kept_one_with_none_left(self) -> None:
        from personalized_agent.heartbeat.connections.store import ConnectionsStore
        from personalized_agent.migrations import m0005_moments_in_utc as m
        ConnectionsStore(self.db)                       # its tables
        now = "2026-11-26T18:41:56+00:00"
        self.db.execute("INSERT INTO states (id, title, starts_at, ends_at, created_at, updated_at) VALUES "
                        "('s1', 'x', '2026-11-26T12:24:20-06:00', '2026-11-26T12:36:32-06:00', ?, ?)", (now, now))
        self.db.execute("INSERT INTO states (id, title, starts_at, ends_at, created_at, updated_at) VALUES "
                        "('s2', 'y', '2026-11-26T18:00:00+00:00', '2026-11-26T19:00:00+00:00', ?, ?)", (now, now))
        for ident, at in (("a1", "2026-11-25"), ("a2", "2025-07"), ("a3", "2026-11-25T21:30:00-06:00")):
            self.db.execute("INSERT INTO connection_activity (id, person_id, at, what, updated_at, found_at, "
                            "created_at) VALUES (?, 'p', ?, 'x', ?, ?, ?)", (ident, at, now, now, now))
        said = m.run(mig.Context(db=self.db))
        self.assertEqual(said["states.starts_at"], {"turned": 1, "date": 0, "left": 0})
        rows = {row["id"]: row for row in self.db.query("SELECT id, starts_at, ends_at FROM states")}
        self.assertEqual(rows["s1"]["starts_at"], "2026-11-26T18:24:20+00:00")
        self.assertEqual(rows["s2"]["starts_at"], "2026-11-26T18:00:00+00:00", "UTC let be")
        at = {row["id"]: row["at"] for row in self.db.query("SELECT id, at FROM connection_activity")}
        self.assertEqual((at["a1"], at["a2"], at["a3"]), ("2026-11-25", "2025-07", "2026-11-26T03:30:00+00:00"))
        again = m.run(mig.Context(db=self.db))
        self.assertEqual(again["states.starts_at"]["turned"], 0, "run again: nothing")

    def test_a_state_written_with_an_offset_is_kept_in_utc_and_found_now(self) -> None:
        from datetime import datetime, timedelta, timezone
        from personalized_agent.agent.states.store import State, StateStore
        store = StateStore(self.db)
        here = datetime.now(timezone(timedelta(hours=-6)))
        store.add(State(title="Writing", starts_at=here - timedelta(minutes=30), ends_at=here + timedelta(hours=2)))
        row = self.db.query_one("SELECT starts_at FROM states")
        self.assertTrue(row["starts_at"].endswith("+00:00"), row["starts_at"])
        self.assertEqual([one.title for one in store.covering(datetime.now().astimezone())], ["Writing"],
                         "found at a moment given on the local clock too")


class TheWaitsOnACodingAgentClosedTests(unittest.TestCase):
    """2026-11-28: a thing waiting on the user's own Claude Code was asked about as "missing" a day after it was done."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_only_a_wait_from_a_coding_agent_is_closed_and_its_question_let_go(self) -> None:
        from personalized_agent.agent.approvals import WITH_ITS_THING
        from personalized_agent.migrations import m0007_coding_agent_waits_closed as m
        things = self.app.things
        mine = things.add("Claude Code to replay the cache", status="waiting",
                          waiting={"for": "the replay", "from": "Claude Code (coding agent)", "until": "2026-11-28"})
        letter = things.add("The reference letter", status="waiting",
                            waiting={"for": "the letter", "from": "Prof. Example", "until": ""})
        held = self.app.approvals.hold("work", "work_question", "Still not done - what now?",
                                       {"question": "Still not done - what now?",
                                        "work_stage": {"project": mine["id"], "todo": mine["id"]}})
        said = m.run(mig.Context(db=self.app.db, app=self.app))
        self.assertEqual(said["things"], [mine["id"]])
        self.assertEqual(things.get(mine["id"])["status"], "closed")
        self.assertEqual(things.get(letter["id"])["status"], "waiting", "a person is waited on still")
        # Its question ends with it, by the one place a thing's cards end (2026-12-08) - none left for the migration.
        self.assertEqual(self.app.db.query_one("SELECT status FROM approvals_held WHERE id = ?", (held,))["status"],
                         WITH_ITS_THING)
        self.assertEqual(said["questions_let_go"], 0)


    def test_what_a_coding_agent_asked_of_them_is_closed_and_their_own_matters_stay(self) -> None:
        from personalized_agent.migrations import m0008_coding_agent_asks_closed as m
        things = self.app.things
        asked = things.add("WaterMelon: decide whether Claude Code changes the drawer")
        letter = things.add("Reply to the professor about the letter")
        chat = things.add("Set up Claude Code on the lab Mac", source="chat")
        said = m.run(mig.Context(db=self.app.db, app=self.app))
        self.assertEqual(said["things"], [asked["id"]])
        self.assertEqual(things.get(asked["id"])["status"], "closed")
        self.assertEqual(things.get(letter["id"])["status"], "open")
        self.assertEqual(things.get(chat["id"])["status"], "open", "one the user gave in the chat is theirs")

    def test_one_typed_as_a_coding_agents_is_closed_though_its_title_names_none(self) -> None:
        from personalized_agent.migrations import m0009_coding_agent_asks_closed_by_type as m
        things = self.app.things
        typed = things.add("Do the time zones yourself and fix the check as part of it",
                           type_="coding agent implementation")
        theirs = things.add("Send the slides to the group", type_="presentation")
        said = m.run(mig.Context(db=self.app.db, app=self.app))
        self.assertEqual(said["things"], [typed["id"]])
        self.assertEqual(things.get(typed["id"])["status"], "closed")
        self.assertEqual(things.get(theirs["id"])["status"], "open")


class TheChatsOwnMarkedTests(unittest.TestCase):
    """2026-12-15: "chat里只认chat创建的会话" - the earlier conversations marked once, the chat's as its."""

    def test_the_chats_marked_and_those_made_elsewhere_not(self) -> None:
        from personalized_agent.migrations import m0020_chats_made_by_the_chat as m
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app, store = agent.app, agent.app.conversations
        side, notes = app.side_conversation(), app.notes_conversation()
        chat, empty, card, work, reply, old = (store.create() for _ in range(6))
        store.add_message(chat, "user", "When is the tide?")
        # A work handed from the chat says what it does there: still the chat's (judged by its first message).
        store.add_message(chat, "assistant", "Handed to work", metadata={"origin": "chat_work"})
        # Begun before the chat had its window (the main window's Chat tab): not begun in this chat.
        store.add_message(old, "user", "An old question")
        app.db.execute("UPDATE conversations SET created_at = '2026-11-15T17:48:47+00:00' WHERE id = ?", (old,))
        store.add_message(card, "user", "Already done", metadata={"origin": "report_event"})
        store.add_message(work, "user", "Draft the ferry note", metadata={"origin": "chat_work"})
        told = store.add_message(notes, "assistant", "The ferry leaves at noon", metadata={"origin": "notification"})
        store.set_metadata(told["id"], {"thread": reply})
        app.db.execute("UPDATE conversations SET made_by = NULL")
        said = m.run(mig.Context(db=app.db, config=app.config))
        mine = (side, notes, chat, empty, card, work, reply, old)
        made = {one: store.conversation(one)["made_by"] for one in mine}
        self.assertEqual({one for one, by in made.items() if by == "chat"}, {chat, empty})
        self.assertEqual({one for one, by in made.items() if by == m.OTHER}, {side, notes, card, work, reply, old})
        self.assertEqual(said, {"chats": 2, "elsewhere": 6})
        self.assertEqual(m.run(mig.Context(db=app.db, config=app.config)), {"chats": 0, "elsewhere": 0}, "once")
        # WHERE THE FIRST MARKING RAN BEFORE IT KNEW SO (m0021): marked again by its rules now.
        from personalized_agent.migrations import m0021_chats_begun_in_the_chat as again
        app.db.execute("UPDATE conversations SET made_by = 'chat' WHERE id = ?", (old,))
        app.db.execute("UPDATE conversations SET made_by = 'other' WHERE id = ?", (chat,))
        said = again.run(mig.Context(db=app.db, config=app.config))
        made = {one: store.conversation(one)["made_by"] for one in mine}
        self.assertEqual({one for one, by in made.items() if by == "chat"}, {chat, empty})
        self.assertEqual(said["before"], 1)


if __name__ == "__main__":
    unittest.main()
