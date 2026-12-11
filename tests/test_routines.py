"""ROUTINES (the user, 2026-11-26: "你应该加一个工具，是edit routinue task的。就是work或者user都可以要求加routinue task (比如每隔
一段时间一次），你需要有一个natural的scheduler结构，到点就被call"; at its time "按任务选两种"; a work's: "这个让模型自己判断，需要我
点头或者不需要 ... 但是不需要我点头模型也要告知我scheudle了"). Everything here is made up."""

from __future__ import annotations

import unittest
from datetime import timedelta
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent import routines as rt
from personalized_agent.common.events.models import ScheduledTask, utcnow


class RoutinesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.routines = self.app.routines
        self.handed = []
        self.app.notify_model.taking = True
        self.addCleanup(setattr, self.app.notify_model, "taking", False)
        self.app.notify_model.handed = lambda entry: self.handed.append(entry) or False

    def test_the_chat_and_a_work_have_the_tool_and_a_routine_makes_none(self) -> None:
        self.assertIn("routine", [spec.name for spec in self.app.agent.tools.specs])
        from personalized_agent.agent.core.agent_core import WITHHELD_FROM
        self.assertIn("routine", WITHHELD_FROM["scheduler"])
        self.assertIsNotNone(getattr(self.app.work, "routine", None))
        self.assertIn("ask_user", rt.schema(work=True)["properties"])
        self.assertNotIn("ask_user", rt.schema(work=False)["properties"])

    def test_asked_in_the_chat_made_at_once_changed_paused_and_removed(self) -> None:
        said = self.app.agent.tools.call("routine", {
            "action": "add", "title": "Tide table check", "instruction": "Look at the tide table and say the low tides.",
            "how": "answer", "every": 1, "unit": "days", "why": "the user asked"})
        self.assertTrue(said.get("id"), said)
        task = self.app.scheduler.store.get(said["id"])
        self.assertEqual(task.execution_type, "routine")
        self.assertEqual(task.recurrence["every_seconds"], 86400)
        self.assertEqual([one["id"] for one in self.routines.listed()], [said["id"]])
        self.assertEqual(self.handed, [], "asked by the user: nothing to tell them")
        # Changed: how often and what it does.
        changed = self.routines.tool({"action": "change", "id": said["id"], "every": 2, "unit": "days",
                                      "instruction": "Look at the tide table; say low tides under 0.5 m."})
        self.assertTrue(changed.get("changed"), changed)
        task = self.app.scheduler.store.get(said["id"])
        self.assertEqual(task.recurrence["every_seconds"], 2 * 86400)
        self.assertIn("under 0.5 m", task.task_payload["instruction"])
        # Paused and going again.
        self.routines.tool({"action": "change", "id": said["id"], "paused": True})
        self.assertEqual(self.app.scheduler.store.get(said["id"]).status, "disabled")
        self.assertTrue(self.routines.listed()[0]["paused"])
        self.routines.tool({"action": "change", "id": said["id"], "paused": False})
        self.assertEqual(self.app.scheduler.store.get(said["id"]).status, "pending")
        # Removed: kept on the calendar as cancelled, never run.
        self.assertTrue(self.routines.tool({"action": "remove", "id": said["id"], "why": "not needed"})["removed"])
        self.assertEqual(self.app.scheduler.store.get(said["id"]).status, "cancelled")
        self.assertEqual(self.routines.listed(), [])

    def test_what_cannot_be_is_said(self) -> None:
        self.assertIn("error", self.routines.tool({"action": "add", "instruction": "x", "how": "answer", "every": 5,
                                                   "unit": "minutes"}), "too often")
        self.assertIn("error", self.routines.tool({"action": "add", "instruction": "x", "how": "work", "every": 30,
                                                   "unit": "minutes"}), "a work: at most hourly")
        self.assertIn("error", self.routines.tool({"action": "add", "instruction": "x", "how": "fly", "every": 1,
                                                   "unit": "days"}))
        self.assertIn("error", self.routines.tool({"action": "change", "id": "task_none"}))

    def test_a_works_routine_asks_first_or_starts_and_tells(self) -> None:
        asked = self.app.work.routine({"action": "add", "title": "Reef photo sort", "instruction": "Sort new reef photos.",
                                       "how": "work", "every": 1, "unit": "weeks", "ask_user": True,
                                       "why": "photos come in weekly"}, run="run_reef", title="Reef survey")
        self.assertTrue(asked.get("asked"), asked)
        self.assertEqual(self.routines.listed(), [], "not before the yes")
        self.app.approvals.decide(f"held:{asked['asked']}", True)
        self.assertEqual([one["title"] for one in self.routines.listed()], ["Reef photo sort"], "made on the yes")
        started = self.app.work.routine({"action": "add", "title": "Buoy log", "instruction": "Read the buoy log.",
                                         "how": "answer", "every": 6, "unit": "hours", "ask_user": False},
                                        run="run_buoy", title="Buoy study")
        self.assertTrue(started.get("id"), started)
        self.assertEqual(len(self.handed), 1, "the user told it was scheduled")
        self.assertEqual(self.handed[0]["source"], "routine")
        self.assertIn("scheduled a routine", self.handed[0]["status"])
        self.assertIn("Buoy log", self.handed[0]["summary"])

    def test_at_its_time_answered_or_a_work_started_and_it_repeats(self) -> None:
        light = self.routines.tool({"action": "add", "title": "Kelp count", "instruction": "Count the kelp notes.",
                                    "how": "answer", "every": 1, "unit": "hours"})
        heavy = self.routines.tool({"action": "add", "title": "Weekly kelp report", "instruction": "Write the report.",
                                    "how": "work", "every": 1, "unit": "weeks"})
        with mock.patch.object(self.app.agent, "scheduled_runner", return_value="Twelve kelp notes.") as asked:
            task = self.app.scheduler.store.get(light["id"])
            first = task.scheduled_at
            self.app.scheduler.store.update(task.id, scheduled_at=utcnow() - timedelta(minutes=1))
            self.app.scheduler.run_task(self.app.scheduler.store.get(task.id))
        self.assertIn("Count the kelp notes.", asked.call_args[0][0])
        self.assertEqual(asked.call_args[0][1]["origin"], "scheduler", "no routine made from it")
        self.assertEqual(self.handed[-1]["summary"], "Twelve kelp notes.")
        after = self.app.scheduler.store.get(light["id"])
        self.assertEqual(after.status, "pending", "on to its next time")
        self.assertGreater(after.scheduled_at, utcnow())
        del first
        with mock.patch.object(self.app.chat_work, "start", return_value={"id": "cw_report"}) as started:
            self.app.scheduler.store.update(heavy["id"], scheduled_at=utcnow() - timedelta(minutes=1))
            self.app.scheduler.run_task(self.app.scheduler.store.get(heavy["id"]))
        self.assertEqual(started.call_args[0][0]["instruction"], "Write the report.")

    def test_a_routines_results_on_one_card_removed_and_put_back_whole(self) -> None:
        """2026-11-26: "定期任务所有的汇报collapose在一个work下，只是不同时间有不同的结果"."""
        made = self.routines.tool({"action": "add", "title": "Gull count", "instruction": "Count the gulls.",
                                   "how": "answer", "every": 1, "unit": "hours"})
        store = self.app.work_activity
        for n, at in enumerate(("2026-11-26T08:00:00+00:00", "2026-11-26T09:00:00+00:00", "2026-11-26T10:00:00+00:00")):
            store.decided({"id": f"ho_{n}", "project_title": "Gull count", "status": "done", "from": "routine",
                           "routine": made["id"]}, {"decision": "report", "title": f"{n + 7} gulls"},
                          {"how": "kept for the report"}, at=at)
        store.decided({"id": "ho_other", "project_title": "Tide desk", "status": "done"},
                      {"decision": "now", "title": "Tides read"}, {"how": "sent"}, at="2026-11-26T09:30:00+00:00")
        said = self.app.chat_work.ongoing()
        listed, cards = said["activity"], said["routines"]
        self.assertEqual(len(cards), 1, "one card for the routine - in the routines' own part")
        self.assertEqual(cards[0]["title"], "9 gulls", "its newest result")
        self.assertEqual([run["title"] for run in cards[0]["runs"]], ["8 gulls", "7 gulls"], "its earlier ones under it")
        self.assertIn("every hour", cards[0]["routine_repeats"])
        self.assertEqual([one["work"] for one in listed], ["Tide desk"], "and the other activity on its own")
        # Removed: the card whole; put back: whole.
        self.assertTrue(store.remove(cards[0]["id"]))
        bare = self.app.chat_work.ongoing()["routines"]
        self.assertEqual(len(bare), 1, "the routine still runs: in its part, with no result shown")
        self.assertEqual((bare[0]["id"], bare[0]["runs"]), ("", []))
        trash = self.app.chat_work.ongoing()["trash"]
        self.assertEqual(len([one for one in trash if one["title"] == "Gull count"]), 1, "once in the trash")
        self.assertTrue(store.restore(cards[0]["id"]))
        back = self.app.chat_work.ongoing()["routines"]
        self.assertEqual(len(back[0]["runs"]), 2)
        # A work a routine started: under the routine's card, not a card of its own.
        self.app.db.execute("INSERT INTO chat_works (id, draft_id, title, created_at, routine) VALUES (?, ?, ?, ?, ?)",
                            ("cw_gulls", "draft_none", "Gull count", "2026-11-26T11:00:00+00:00", made["id"]))
        self.assertNotIn("cw_gulls", [one["id"] for one in self.app.chat_work.ongoing()["works"]])

    def test_work_in_parts_by_state_and_the_routines_one(self) -> None:
        """2026-11-26: "你的routinue task 单独有一个subsection (在work之下吧)。除了routinue之外，不同states (waiting for you,
        finished 这都是分单独的category)"."""
        import json
        import shutil
        import subprocess
        made = self.routines.tool({"action": "add", "title": "Seal log", "instruction": "Read the seal log.",
                                   "how": "answer", "every": 2, "unit": "hours"})
        self.assertEqual([one["work"] for one in self.app.chat_work.ongoing()["routines"]], ["Seal log"],
                         "a routine with no result yet is in its part too")
        notes = (support.ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        # The parts as they are now: waiting on others (1467e1e) and closed added beside the first five.
        self.assertIn('const parts = { waiting: [], others: [], running: [], routines: routines, finished: [], '
                      'stopped: [], closed: [] };', notes)
        self.assertIn('["routines", "Routines"]', notes, "the routines a part of their own, with its heading")
        if not shutil.which("node"):
            return
        start = notes.index("function sideWorkStateOf(")
        body = notes[start:notes.index("\n}\n", start) + 3]
        cases = [{"activity": True, "needs": "answer"}, {"activity": True, "needs": "resume"},
                 {"activity": True, "needs": "done"}, {"activity": True, "needs": "stopped"},
                 {"one_click": True, "state": "waiting"}, {"state": "running"}, {"state": "starting"},
                 {"state": "waiting"}, {"state": "done"}, {"state": "stopped"},
                 {"waiting": True, "waiting_on": {"on": "you"}}, {"waiting": True, "waiting_on": {"on": "them"}},
                 {"activity": True, "needs": "others"}, {"activity": True, "needs": "closed"},
                 # A question ended without an answer (2026-12-03): under Closed, not Finished.
                 {"activity": True, "needs": "unanswered"}, {"activity": True, "needs": "declined"},
                 {"activity": True, "needs": "expired"}, {"activity": True, "needs": "answered"}]
        done = subprocess.run(["node", "-e", body + f"process.stdout.write(JSON.stringify({json.dumps(cases)}.map(sideWorkStateOf)));"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), ["waiting", "waiting", "finished", "stopped", "waiting", "running",
                                                   "running", "waiting", "finished", "stopped",
                                                   "waiting", "others", "others", "closed",
                                                   "closed", "closed", "closed", "finished"])
        del made

    def test_nothing_else_on_the_calendar_runs(self) -> None:
        """Only notifications and routines run - a script, an agent task, a model task as before: not."""
        from personalized_agent.scheduler.core.scheduler import RUNS
        self.assertEqual(RUNS, ("notification", "routine"))
        with self.assertRaises(ValueError):
            self.app.scheduler.create_task(ScheduledTask(title="x", description="x", scheduled_at=utcnow(),
                                                         execution_type="agent_task"))


if __name__ == "__main__":
    unittest.main()
