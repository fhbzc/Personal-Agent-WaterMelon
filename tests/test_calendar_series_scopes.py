"""A REPEATING EVENT AS GOOGLE CALENDAR HAS IT (the user, 2026-12-03: "能不能用google calender的organize方法，重复事件相当于
很多都写，然后删的时候可以选是什么") - and what the user did to a thing's notification, told to the thing (the user,
2026-12-03: "你停掉或删掉一条提醒时，在那件事的记录里写一笔 ... 用户关掉的提醒不要再加回来，除非情况变了" - "就行"), and the
notification lessons read by the notification model ("notification model能看到就行").

- the side calendar draws a repeating event at each of its times, each "<event>#<index>";
- Delete asks which: only this one, this and the ones after, or all; Edit too - only this one its time, title or words;
- what was changed of one alone is what that run tells, a run deleted alone does not run, one moved does not drag the
  rest (a side agent found these, a run proved them, 2026-12-03);
- a thing's notification paused, deleted or changed is written in its log, and the work step is shown it each time;
- the notification model is given the notification lessons.
All people and places here are made up.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone

import support  # noqa: F401
from support import TemporaryAgent
from personalized_agent.common.events.models import ScheduledTask
from personalized_agent.scheduler.core import series

WEB = support.ROOT / "personalized_agent" / "api" / "web"


class _Ask:
    def __init__(self, body):
        self.body = body

    def get(self, key, default=None):
        return self.body.get(key, default)

    def require(self, key):
        return self.body[key]

    def int_param(self, key, default):
        return int(self.body.get(key, default))


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.scheduler = self.app.scheduler
        from personalized_agent.api.routes import build_routes
        self.routes = build_routes(self.app)
        self.start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=12, minute=0, second=0,
                                                                                 microsecond=0)

    def weekly(self, title="Net mending", count=None, **more):
        rule = {"every_seconds": 7 * 86400}
        if count:
            rule["count"] = count
        return self.scheduler.create_task(ScheduledTask(
            title=title, scheduled_at=self.start, task_payload={"notify_user": True, "message": "Mend the nets"},
            recurrence=rule, **more))

    def act(self, **body):
        return self.routes[("POST", "/api/tasks/action")](_Ask(body))

    def agenda(self):
        first = self.start.astimezone().date()
        return self.routes[("GET", "/api/calendar/agenda")](_Ask({
            "from": first.isoformat(), "to": (first + timedelta(days=41)).isoformat()}))

    def blocks(self):
        return [one for group in self.agenda()["days"] for one in group["events"]]


class TheRunsTests(_Base):
    """What a change to one alone does when it runs - before, only the calendar showed it."""

    def step(self, task_id):
        self.scheduler._repeat_if_due(self.scheduler.store.get(task_id), "completed")
        return self.scheduler.store.get(task_id)

    def test_one_deleted_alone_does_not_run(self) -> None:
        task = self.weekly()
        self.scheduler.skip_occurrence(task.id, 2)
        self.step(task.id)
        after = self.step(task.id)
        self.assertEqual(after.runs, 3)
        self.assertEqual(after.scheduled_at - self.start, timedelta(days=21), "the third week skipped")

    def test_one_moved_does_not_drag_the_rest(self) -> None:
        task = self.weekly()
        self.scheduler.override_occurrence(task.id, 0, {"scheduled_at": (self.start + timedelta(hours=2)).isoformat()})
        self.assertEqual(self.scheduler.store.get(task.id).scheduled_at, self.start + timedelta(hours=2))
        after = self.step(task.id)
        self.assertEqual(after.scheduled_at - self.start, timedelta(days=7), "the next on its own time")

    def test_one_with_its_own_words_tells_them(self) -> None:
        task = self.weekly()
        self.scheduler.override_occurrence(task.id, 0, {"title": "Net mending, bring gloves",
                                                         "description": "The tar is out"})
        told = series.this_run(self.scheduler.store.get(task.id))
        self.assertEqual((told.title, told.task_payload["message"]), ("Net mending, bring gloves", "The tar is out"))
        self.assertEqual(series.this_run(self.step(task.id)).title, "Net mending", "the next its series' own")


class TheBlocksAndScopesTests(_Base):

    def test_each_time_on_its_own_day(self) -> None:
        task = self.weekly()
        mine = [one for one in self.blocks() if one.get("series") == task.id]
        self.assertGreaterEqual(len(mine), 5, "every week in the six shown")
        self.assertEqual([one["id"] for one in mine[:3]], [f"{task.id}#0", f"{task.id}#1", f"{task.id}#2"])
        self.assertTrue(mine[0]["first"])
        self.assertEqual(mine[1]["series_title"], "Net mending")

    def test_delete_only_this_one(self) -> None:
        task = self.weekly()
        self.act(id=f"{task.id}#2", action="delete", scope="this")
        left = [one["index"] for one in self.blocks() if one.get("series") == task.id]
        self.assertNotIn(2, left)
        self.assertIn(1, left)
        self.assertIn(3, left)

    def test_delete_this_and_the_ones_after(self) -> None:
        task = self.weekly(count=10)
        said = self.act(id=f"{task.id}#3", action="delete", scope="following")
        self.assertEqual(said["scope"], "following")
        self.assertEqual([one["index"] for one in self.blocks() if one.get("series") == task.id], [0, 1, 2])
        self.assertEqual(self.scheduler.store.get(task.id).recurrence["count"], 3)

    def test_delete_from_the_next_is_all(self) -> None:
        task = self.weekly()
        self.act(id=f"{task.id}#0", action="delete", scope="following")
        self.assertIsNone(self.scheduler.store.get(task.id))

    def test_delete_all(self) -> None:
        task = self.weekly()
        self.act(id=f"{task.id}#4", action="delete", scope="all")
        self.assertIsNone(self.scheduler.store.get(task.id))

    def test_edit_only_this_one(self) -> None:
        task = self.weekly()
        self.act(id=f"{task.id}#1", action="edit", scope="this", title="Net mending at the slip",
                 at=(self.start + timedelta(days=7, hours=3)).isoformat())
        mine = {one["index"]: one for one in self.blocks() if one.get("series") == task.id}
        self.assertEqual(mine[1]["title"], "Net mending at the slip")
        self.assertEqual(mine[1]["time"], (self.start + timedelta(hours=3)).astimezone().strftime("%H:%M"))
        self.assertEqual(mine[2]["title"], "Net mending", "the others as they were")
        with self.assertRaises(Exception):
            self.act(id=f"{task.id}#1", action="edit", scope="this", repeat={"every": 1, "unit": "days"})

    def test_edit_this_and_the_ones_after(self) -> None:
        task = self.weekly(count=6, metadata={"thing": "th_none", "purpose": "along_the_way"})
        said = self.act(id=f"{task.id}#2", action="edit", scope="following", title="Net mending, new crew")
        self.assertEqual(said["scope"], "following")
        self.assertEqual(self.scheduler.store.get(task.id).recurrence["count"], 2, "the old ends before it")
        new = self.scheduler.store.get(said["id"])
        self.assertEqual(new.title, "Net mending, new crew")
        self.assertEqual(new.scheduled_at, self.start + timedelta(days=14))
        self.assertEqual(new.recurrence["count"], 4, "the times still to come")
        self.assertEqual((new.metadata["thing"], new.metadata["split_from"]), ("th_none", task.id))
        titles = [one["title"] for one in self.blocks() if one.get("series") in (task.id, new.id)]
        self.assertEqual(titles, ["Net mending"] * 2 + ["Net mending, new crew"] * 4)

    def test_pause_is_for_all_of_them(self) -> None:
        task = self.weekly()
        self.act(id=f"{task.id}#3", action="disable")
        self.assertEqual(self.scheduler.store.get(task.id).status, "disabled")
        self.assertTrue(all(one["status"] == "disabled" for one in self.blocks() if one.get("series") == task.id))


class TheThingIsToldTests(_Base):

    def test_paused_deleted_and_changed_in_its_log_and_shown_to_the_work_step(self) -> None:
        thing = self.app.things.add("Mend the harbour nets", status="open")
        task = self.weekly(metadata={"thing": thing["id"], "purpose": "along_the_way", "created_by": "work"})
        self.act(id=f"{task.id}#0", action="disable", why="I do this anyway on Mondays")
        self.act(id=f"{task.id}#0", action="enable")
        self.act(id=f"{task.id}#2", action="delete", scope="this")
        done = self.app.things_board.by_user_on_notices(thing["id"])
        whats = [one["what"] for one in done]
        self.assertTrue(whats[0].startswith('The user paused its notification: "Net mending" - why: I do this anyway'))
        self.assertIn("turned its notification back on", whats[1])
        self.assertIn("only", whats[2])
        shown = self.app.work_step.thing_text(self.app.things.get(thing["id"]))
        self.assertIn("by the user, of its notifications:", shown)
        self.assertIn("I do this anyway on Mondays", shown)
        self.assertEqual(self.app.things.get(thing["id"])["status"], "open", "the thing goes on")

    def test_the_user_s_own_reminder_has_no_thing_to_tell(self) -> None:
        task = self.weekly()
        self.act(id=f"{task.id}#0", action="disable")         # nothing raised, nothing written

    def test_the_rule_in_the_work_step_s_md(self) -> None:
        md = (support.ROOT / "personalized_agent" / "resources" / "step_rules" / "scheduler.md").read_text(
            encoding="utf-8")
        self.assertIn("## What the user did to a notification", md)
        self.assertIn("do not set it again", md)
        self.assertIn("never closes its thing", md)


class TheNotificationModelLearnsTests(unittest.TestCase):

    # NO LONGER (the user, 2026-12-08: "不读" - "lessons应该是被完全弃用了"): the notification model reads its own md alone.
    def test_no_lessons_in_its_prompt(self) -> None:
        from personalized_agent.agent.notify_model.decide import prompt_of
        said = prompt_of([], {"now": "2026-12-03 18:00", "lessons": "- [r1] Never on Sunday mornings (follow)"})
        self.assertNotIn("WHAT THE USER'S OWN CHANGES TO THEIR NOTIFICATIONS TAUGHT", said)
        self.assertNotIn("Never on Sunday mornings", said)

    def test_not_given_them_by_the_application(self) -> None:
        agent = TemporaryAgent()
        try:
            app = agent.app
            self.assertIsNone(getattr(app.notify_model, "lessons", None))
            context = app.notify_model.context([], datetime.now(timezone.utc))
            self.assertNotIn("lessons", context)
        finally:
            agent.cleanup()


class ThePageTests(unittest.TestCase):

    def test_which_asked_for_a_repeating_one_alone(self) -> None:
        if not shutil.which("node"):
            self.skipTest("no node here")
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        part = notes[notes.index("const SIDE_CAL_CLOSED"):notes.index("async function sideCalendarList")]
        block = {"id": "task_a#2", "series": "task_a", "index": 2, "runs": 0, "title": "Net mending",
                 "series_title": "Net mending", "message": "Mend the nets", "series_message": "Mend the nets",
                 "status": "scheduled", "state": "open", "day": "2026-12-14", "time": "12:00",
                 "at": "2026-12-14T12:00:00+00:00", "series_at": "2026-11-30T12:00:00+00:00",
                 "recurrence": {"every_seconds": 604800, "count": 6}}
        once = dict(block, id="task_b", series=None, recurrence={})
        script = ("const document = {documentElement: {lang: 'en-US'}};"
                  "const escapeHtml = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')"
                  ".replace(/\"/g, '&quot;');const sideWords = (s) => s;const $ = () => null;\n" + part + """
const block = %s, once = %s;
sideCal.sure = "task_a#2";
const sure = sideCalEventHtml(block, true);
sideCal.sure = "task_b";
const sureOnce = sideCalEventHtml(once, true);
sideCal.sure = ""; sideCal.editing = "task_a#2"; sideCal.editScope = "this";
const editThis = sideCalEventHtml(block, true);
sideCal.editScope = "all";
const editAll = sideCalEventHtml(block, true);
const following = sideCalBase(block, "following"), all = sideCalBase(block, "all");
const counts = [sideCalRepeatOf(block, following.from).count, sideCalRepeatOf(block, all.from).count];
process.stdout.write(JSON.stringify({sure, sureOnce, editThis, editAll, following, all, counts}));""" % (
            json.dumps(block), json.dumps(once)))
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        out = json.loads(ran.stdout)
        for value in ("this", "following", "all"):
            self.assertIn(f'name="scope" value="{value}"', out["sure"])
        self.assertIn('value="this" checked', out["sure"], "only this one, unless chosen otherwise")
        self.assertNotIn('name="scope"', out["sureOnce"], "one that does not repeat is not asked which")
        self.assertIn("It will not remind you again.", out["sureOnce"])
        this_repeat = re.search(r'<span class="side-cal-repeat"([^>]*)>', out["editThis"]).group(1)
        self.assertIn("hidden", this_repeat, "only this one: never how it repeats")
        self.assertNotIn("hidden", re.search(r'<span class="side-cal-repeat"([^>]*)>', out["editAll"]).group(1))
        self.assertIn("Next run", out["editAll"])
        self.assertEqual(out["counts"], [4, 6], "times left from this one; from the next run")
        self.assertEqual(out["following"]["at"][:10], "2026-12-14")
        self.assertIn('{ id, action, ...(why ? { why } : {}), ...(scope ? { scope } : {}) }', notes)


if __name__ == "__main__":
    unittest.main()
