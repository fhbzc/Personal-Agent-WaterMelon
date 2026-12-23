"""A THING'S OWN NOTIFICATIONS (the user, 2026-12-03: "时间这种东西，能不能把info留着，具体notification怎么发，交给work自己定？
（包括相关的close notification, 也由事自己定?)"; "你直接切换"; events "就正常track就行了"; "可能感兴趣" - "你放日历就行").

Its time kept on the thing; its notifications set, changed, moved and cancelled by the work step; at its time, its thing
still going on, handed to the notification model with what code knows of it now; a thing over - not told, said in the
report; an event over - done. The heartbeat's notifications step is not run. Everything here is made up."""
from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from support import TemporaryAgent

from personalized_agent.agent.things import notices as tn


def _local(delta: timedelta) -> str:
    return (datetime.now().astimezone() + delta).strftime("%Y-%m-%d %H:%M")


class ThingNoticesTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        self.things, self.notices = self.app.things, self.app.thing_notices
        self.handed = []
        self.notices.notify = SimpleNamespace(taking=True, others=lambda *a, **k: self.handed.append((a, k)) or
                                              {"id": "ot_1"})
        self.report_at = datetime.now(timezone.utc) + timedelta(hours=10)
        self.notices.next_report = lambda: self.report_at

    def said(self, kind):
        from personalized_agent.agent.reports import did_since
        return [one for one in did_since(self.app.db) if one["kind"] == kind]

    def add(self, thing, at, purpose="before_due", title="Send the dock permit form", **more):
        got = self.notices.apply(thing, {"add": [dict({"at_local": at, "zone": "user", "purpose": purpose,
                                                       "title": title, "message": "The harbour office closes at 5.",
                                                       "why": "the form is due"}, **more)]})
        return got

    def test_timing_kept_on_the_thing(self) -> None:
        thing = self.things.add("Call with the ferry board", status="open")
        timing = tn.timing_given({"starts": {"at_local": "2027-03-04 15:00", "zone": "user"},
                                  "place": "Room 2, Pier House", "link": "https://meet.example/ferry",
                                  "as_written": "Thursday 3pm"})
        self.things.update(thing["id"], timing=timing)
        got = self.things.get(thing["id"])["timing"]
        self.assertEqual(got["place"], "Room 2, Pier House")
        self.assertTrue(got["starts"].endswith("+00:00"), "a time on the user's clock kept in UTC")
        kept = tn.timing_given({"ends": {"at_local": "2027-03-04 16:00", "zone": "user"}}, got)
        self.assertEqual(kept["link"], "https://meet.example/ferry", "only what is given changes")

    def test_set_shown_changed_and_cancelled_its_own_alone(self) -> None:
        thing = self.things.add("Send the dock permit form", status="open")
        other = self.things.add("Book the ferry", status="open")
        got = self.add(thing, _local(timedelta(days=2)))
        [added] = got["added"]
        task = self.app.scheduler_store.get(added["id"])
        self.assertEqual((task.metadata["thing"], task.metadata["purpose"], task.metadata["created_by"]),
                         (thing["id"], "before_due", "work"))
        self.assertTrue(task.task_payload["notify_user"])
        self.assertIn(f"[{task.id}]", self.app.work_step.thing_text(thing))
        self.assertIn("notification to come", self.app.work_step.thing_text(thing))
        refused = self.notices.apply(other, {"cancel": [{"id": task.id, "why": "x"}]})
        self.assertEqual(refused["refused"][0]["id"], task.id, "another thing's is not its to cancel")
        moved_at = _local(timedelta(days=3))
        self.notices.apply(thing, {"change": [{"id": task.id, "at_local": moved_at, "zone": "user",
                                               "why": "the office moved the date"}]})
        self.assertEqual(self.app.scheduler_store.get(task.id).scheduled_at.astimezone().strftime("%Y-%m-%d %H:%M"),
                         moved_at)
        self.notices.apply(thing, {"cancel": [{"id": task.id, "why": "sent already"}]})
        closed = self.app.scheduler_store.get(task.id)
        self.assertEqual((closed.status, closed.metadata["closed_reason"]), ("closed", "sent already"))
        self.assertEqual(self.notices.lines_of(thing["id"]), [])

    def test_a_time_passed_or_words_missing_refused(self) -> None:
        thing = self.things.add("Send the dock permit form", status="open")
        self.assertIn("passed", self.add(thing, _local(-timedelta(days=1)))["refused"][0]["why"])
        got = self.notices.apply(thing, {"add": [{"at_local": _local(timedelta(days=1)), "title": "x"}]})
        self.assertIn("title, message and why", got["refused"][0]["why"])

    def test_one_that_may_interest_them_on_the_calendar_quietly(self) -> None:
        thing = self.things.add("Harbour history talk", status="open")
        [added] = self.add(thing, _local(timedelta(days=4)), purpose="may_interest")["added"]
        task = self.app.scheduler_store.get(added["id"])
        self.assertFalse(task.task_payload["notify_user"])
        self.assertEqual(task.metadata["event"], "explore")
        from personalized_agent.scheduler.execution.executors import _wants_notification
        self.assertFalse(_wants_notification(task), "never told")

    def test_moved_to_the_event_when_the_decision_is_let_go(self) -> None:
        decision = self.things.add("Whether to move the ferry board call", status="open")
        event = self.things.add("Call with the ferry board", status="open")
        [added] = self.add(decision, _local(timedelta(days=1)), purpose="event_start", title="Ferry board call")["added"]
        self.notices.apply(decision, {"change": [{"id": added["id"], "thing": event["id"], "why": "the call stays"}]})
        self.things.close(decision["id"], "kept the time")
        self.assertEqual([t.id for t in self.notices.of(event["id"])], [added["id"]])
        self.assertEqual(self.notices.of(decision["id"]), [])

    def test_at_its_time_a_thing_over_is_not_told_and_said_in_the_report(self) -> None:
        thing = self.things.add("Review for the harbour conference", status="open")
        [added] = self.add(thing, _local(timedelta(days=1)), title="Reviews due")["added"]
        self.things.close(thing["id"], "The user has no papers assigned.")
        task = self.app.scheduler_store.get(added["id"])
        outcome = self.app.executor._notification(task)
        self.assertIn("not told: its thing is closed", outcome.result if hasattr(outcome, "result") else str(outcome))
        self.assertEqual(self.handed, [])
        [told] = self.said("notification_outdated")
        self.assertIn("Reviews due", told["title"])
        self.assertIn("no papers assigned", told["why"])

    def test_at_its_time_handed_to_the_notification_model_with_its_facts(self) -> None:
        due = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        thing = self.things.add("Send the dock permit form", status="open", due=due)
        first = self.add(thing, _local(timedelta(hours=1)), purpose="along_the_way")["added"][0]
        last = self.add(thing, _local(timedelta(days=1)), title="The form is due tomorrow")["added"][0]
        first_task = self.app.scheduler_store.get(first["id"])
        self.app.executor._notification(first_task)
        (source, title, message), more = self.handed[0][0][:3], self.handed[0][1]
        self.assertEqual((source, more["thing"], more["task_id"], more["builtin"]),
                         (tn.SOURCE, thing["id"], first_task.id, "calendar_reminder"))
        facts = more["facts"]
        self.assertFalse(facts["last_before_it"], "another of its notifications comes before its deadline")
        self.assertAlmostEqual(facts["hours_left"], 48, delta=1)
        self.assertFalse(facts["comes_before_the_next_report"])
        self.assertEqual(facts["purpose"], tn.PURPOSES["along_the_way"])
        facts = self.notices.facts(self.app.scheduler_store.get(last["id"]), self.things.get(thing["id"]))
        self.assertTrue(facts["last_before_it"])

    def test_an_events_start_and_its_place(self) -> None:
        thing = self.things.add("Call with the ferry board", status="open")
        starts = datetime.now(timezone.utc) + timedelta(hours=2)
        self.things.update(thing["id"], timing={"starts": starts.isoformat(), "place": "Pier House"})
        [added] = self.add(self.things.get(thing["id"]), _local(timedelta(hours=1)), purpose="event_start",
                           title="Ferry board call")["added"]
        facts = self.notices.facts(self.app.scheduler_store.get(added["id"]), self.things.get(thing["id"]))
        self.assertEqual(facts["place"], "Pier House")
        self.assertTrue(facts["comes_before_the_next_report"])
        self.assertIn("event_start", facts)

    def test_a_weekly_event_is_one_notification_that_repeats(self) -> None:
        """The user, 2026-12-04: a weekly meeting on their own calendar is drawn every week with its reminder - one
        notification for the series, its repeat in the shape the work step is told; a repeat in words is refused,
        said why."""
        thing = self.things.add("Weekly ferry board call", status="open")
        [added] = self.add(self.things.get(thing["id"]), _local(timedelta(days=2)), purpose="event_start",
                           title="Ferry board call at 10:00", repeat={"every": 1, "unit": "weeks"})["added"]
        task = self.app.scheduler_store.get(added["id"])
        self.assertEqual(task.recurrence["every_seconds"], 7 * 86400)
        refused = self.add(self.things.get(thing["id"]), _local(timedelta(days=3)), purpose="event_start",
                           title="Harbour talk", repeat="weekly")
        self.assertEqual(refused["added"], [])
        self.assertIn("repeat could not be read", refused["refused"][0]["why"])

    def test_an_event_over_is_woken_once_for_the_work_step_not_closed(self) -> None:
        """The user, 2026-12-03: "判断一次" - code closes nothing; a meeting of several days or work after it is the
        work step's to see."""
        over = self.things.add("Visit to the dentist", status="open")
        self.things.update(over["id"], timing={"starts": (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()})
        weekly = self.things.add("Weekly ferry board call", status="open")
        self.things.update(weekly["id"], timing={"starts": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
                                                 "repeat": "weekly"})
        soon = self.things.add("Harbour talk", status="open")
        self.things.update(soon["id"], timing={"starts": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()})
        self.assertEqual(self.notices.tidy(), [over["id"]])
        got = self.things.get(over["id"])
        self.assertEqual(got["status"], "open", "not closed by code")
        self.assertTrue(got["woken_why"].startswith(tn.EVENT_OVER))
        self.assertEqual([one["id"] for one in self.things.woken()], [over["id"]], "weekly and two hours: not woken")
        self.things.taken([over["id"]])
        self.assertEqual(self.notices.tidy(), [], "once")
        moved = (datetime.now(timezone.utc) - timedelta(hours=2, minutes=30)).isoformat()
        self.things.update(over["id"], timing=dict(got["timing"], starts=moved))
        self.assertEqual(self.notices.tidy(), [over["id"]], "its time moved: judged again once it too has passed")


class TheWorkStepSetsThemTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_its_answer_sets_timing_and_notifications(self) -> None:
        thing = self.app.things.add("Call with the ferry board", status="open")
        at = _local(timedelta(days=1))
        out = self.app.work_step.apply({"things": [{
            "thing": thing["id"], "status": "open", "class": "mine", "why": "a call the user will attend",
            "timing": {"starts": {"at_local": at, "zone": "user"}, "link": "https://meet.example/ferry"},
            "notify": {"add": [{"at_local": at, "zone": "user", "purpose": "event_start", "title": "Ferry board call",
                                "message": "Join at https://meet.example/ferry", "why": "it starts now"}]}}]},
            [], [], [])
        got = self.app.things.get(thing["id"])
        self.assertEqual(got["timing"]["link"], "https://meet.example/ferry")
        self.assertEqual(len(out["notifications"][0]["added"]), 1)
        self.assertEqual(len(self.app.thing_notices.of(thing["id"])), 1)
        self.assertIn("its timing: starts", self.app.work_step.thing_text(got))

    def test_the_rules_it_is_given(self) -> None:
        from personalized_agent.agent.things.work_step import SYSTEM
        self.assertIn("TIMES AND NOTIFICATIONS ARE YOURS", SYSTEM)
        self.assertIn("ask_again", SYSTEM)


class TheOldStepTests(unittest.TestCase):

    def test_the_notifications_step_is_not_run_and_items_with_a_time_are_never_left_out(self) -> None:
        from personalized_agent.heartbeat.core import heartbeat as hb
        # Paused 2026-12-03, deleted 2026-12-15.
        self.assertNotIn("step_notify", hb.STEP_PROMPTS)
        self.assertIn("THREE ARE NEVER LEFT OUT", hb.STEP_PROMPTS["step_state"]["system"]
                      if "system" in hb.STEP_PROMPTS["step_state"] else str(hb.STEP_PROMPTS["step_state"]))

    def test_the_notification_model_is_shown_the_facts(self) -> None:
        from personalized_agent.agent.notify_model.decide import entry_view
        from personalized_agent.agent.notify_model.service import NotificationModel
        entry = NotificationModel._from_other({"id": "ot_1", "title": "Reviews due", "message": "Due tomorrow.",
                                               "thing": "th_ferry", "task_id": "task_1", "builtin": "calendar_reminder",
                                               "facts": {"last_before_it": True, "hours_left": 20.0}})
        self.assertEqual((entry["todos"], entry["task_id"], entry["builtin"]), (["th_ferry"], "task_1",
                                                                               "calendar_reminder"))
        self.assertEqual(entry_view(entry)["facts"], {"last_before_it": True, "hours_left": 20.0})


class OldRemindersArrangedTests(unittest.TestCase):
    """The user, 2026-12-03: "你看看现在所有的旧提醒，有个migration stage, 能arrange到事情的connect上，不能的直接关掉。做个一次性的
    migration其它user也会有"."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.store = self.app.scheduler_store

    def old(self, title, days, kind="reminder"):
        from personalized_agent.common.events.models import ScheduledTask
        return self.app.scheduler.create_task(ScheduledTask(
            title=title, description=title, scheduled_at=datetime.now(timezone.utc) + timedelta(days=days),
            task_payload={"message": title, "notify_user": kind != "explore"}, created_by="heartbeat",
            reason="the heartbeat's notifications step",
            metadata={"created_by": "heartbeat", "notification_type": kind,
                      **({"event": "explore"} if kind == "explore" else {})})).id

    def migrate(self):
        from personalized_agent.migrations import m0012_old_reminders_to_things as m
        from personalized_agent.migrations import Context
        return m.run(Context(db=self.app.db))

    def test_marked_once_then_each_put_to_its_thing_or_closed(self) -> None:
        letter = self.app.things.add("Accept or decline the harbour committee invitation", status="open")
        decision = self.app.things.add("Whether to take the earlier dentist visit", status="open")
        self.app.things.close(decision["id"], "kept the visit as it was")
        answer = self.old("Answer the harbour committee invitation by 8 Dec", 1)
        visit = self.old("Dentist visit at 1:30 PM", 12)
        league = self.old("Winter kite league starts", 6, kind="explore")
        own = self.app.scheduler.create_task(__import__(
            "personalized_agent.common.events.models", fromlist=["ScheduledTask"]).ScheduledTask(
            title="Water the plants", scheduled_at=datetime.now(timezone.utc) + timedelta(days=1),
            created_by="user")).id
        self.assertEqual(self.migrate(), {"marked": 3})
        self.assertEqual(self.migrate(), {"marked": 0}, "run again: nothing changed")
        self.assertNotIn("to_arrange", self.store.get(own).metadata, "the user's own are not the step's")
        step = self.app.work_step
        self.assertEqual({t.id for t in self.app.thing_notices.to_arrange()}, {answer, visit, league})
        step.arranging = self.app.thing_notices.to_arrange()
        text = step.prompt([], [], [], datetime.now(timezone.utc))
        self.assertIn("OLD REMINDERS TO ARRANGE", text)
        self.assertIn(f"close to: [{letter['id']}]", text)
        self.assertIn(f"close to: [{decision['id']}]", text, "an ended one shown, said ended")
        refused = self.app.thing_notices.arrange(visit, decision["id"])
        self.assertFalse(refused["ok"], "an ended thing cannot take it")
        step.arranging = self.app.thing_notices.to_arrange()
        out = step.apply({"new": [{"key": "new:1", "title": "Dentist visit, 15 Dec 1:30 PM"}],
                          "old_reminders": [
                              {"id": answer, "thing": letter["id"], "purpose": "before_due", "why": "the same"},
                              {"id": visit, "thing": "new:1", "purpose": "event_start", "why": "the visit stands"},
                              {"id": league, "thing": "none", "why": "nothing the user does"}]}, [], [], [])
        self.assertEqual(len([one for one in out["old_reminders"] if one["ok"]]), 3)
        task = self.store.get(answer)
        self.assertEqual((task.metadata["thing"], task.metadata["created_by"]), (letter["id"], "work"))
        self.assertNotIn("to_arrange", task.metadata)
        made = self.store.get(visit).metadata["thing"]
        self.assertEqual(self.app.things.get(made)["title"], "Dentist visit, 15 Dec 1:30 PM")
        self.assertEqual(self.store.get(league).status, "closed")
        from personalized_agent.agent.reports import did_since
        self.assertIn("An old reminder closed - of no thing going on: Winter kite league starts",
                      [one["title"] for one in did_since(self.app.db)])
        self.assertEqual(self.app.thing_notices.to_arrange(), [])

    def test_one_not_answered_for_given_twice_then_left_as_it_was(self) -> None:
        ident = self.old("Look at the replay results", 3)
        self.migrate()
        step = self.app.work_step
        for _ in range(2):
            step.arranging = self.app.thing_notices.to_arrange()
            self.assertEqual([t.id for t in step.arranging], [ident])
            step.apply({}, [], [], [])
        self.assertEqual(self.app.thing_notices.to_arrange(), [])
        self.assertEqual(self.store.get(ident).status, "pending", "told at its time as before")


class ThingsWithoutNotificationsTests(unittest.TestCase):
    """The user, 2026-12-03: "可以加" - a thing with a deadline ahead and none set, put once to the work step."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_woken_once_those_with_one_or_past_or_ended_left(self) -> None:
        from personalized_agent.migrations import Context
        from personalized_agent.migrations import m0013_things_without_notifications as m
        things = self.app.things
        ahead = (datetime.now().astimezone() + timedelta(days=7)).date().isoformat()
        bare = things.add("Present the tide model at the group meeting", status="open", due=ahead)
        covered = things.add("Send the dock permit form", status="open", due=ahead)
        self.app.thing_notices.apply(covered, {"add": [{"at_local": _local(timedelta(days=2)), "zone": "user",
                                                        "title": "Dock permit", "message": "Send it.", "why": "due"}]})
        past = things.add("Old ferry survey", status="open",
                          due=(datetime.now().astimezone() - timedelta(days=3)).date().isoformat())
        ended = things.add("Harbour talk", status="open", due=ahead)
        things.close(ended["id"], "went")
        words = things.add("Hear back from the pier office", status="waiting", due="later")
        ctx = Context(db=self.app.db)
        self.assertEqual(m.run(ctx)["woken"], 1)
        self.assertEqual([one["id"] for one in things.woken()], [bare["id"]])
        self.assertTrue(things.get(bare["id"])["woken_why"].startswith("No notification set yet"))
        self.assertEqual(things.get(bare["id"])["status"], "open", "its status as it was")
        self.assertEqual(m.run(ctx)["woken"], 0, "run again: nothing changed")
        self.assertEqual({one["id"] for one in (covered, past, words)} & {one["id"] for one in things.woken()}, set())


class RulesMigrationTests(unittest.TestCase):

    def test_no_longer_written_the_defaults_apart(self) -> None:
        """2026-12-03 ("你就两份md，每次只更新初始md就行"): the application's defaults (resources/step_rules/), read
        with every call - never written into the user's md."""
        import tempfile
        from pathlib import Path
        from personalized_agent.common.step_notes import StepNotes, steps_root
        from personalized_agent.migrations import m0011_thing_notification_rules as m
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        StepNotes("notification_model", steps_root(data)).write_md("Never at night.", "the user said so")
        self.assertFalse(m.run(SimpleNamespace(data_dir=data))["written"])
        self.assertEqual(StepNotes("notification_model", steps_root(data)).md(), "Never at night.")
        self.assertIn("## A question the user did not answer", StepNotes("work_scheduler", steps_root(data)).context())
        self.assertIn("Told at once", StepNotes("notification_model", steps_root(data)).context())

if __name__ == "__main__":
    unittest.main()
