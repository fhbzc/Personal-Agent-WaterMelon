"""THE ONE DELIVERY OUTLET; QUIET AND THE DAY'S SUMMARIES BUILT IN; THE MONITOR DELETED (the user, 2026-11-22, the
redesign's outline and section 7: "single delivery outlet (dedupe, quiet in meetings) -> side panel"; "monitor.relay
-> its own 'notification delivery' module"; 2026-11-23: "monitor删掉").

The outlet dedupes by key and signature and by linked item ids, holds what comes in a meeting and tells it after,
lets a scam warning through; every sender goes through it, on and off by its module alone; the morning and evening
summaries come at their times from the routine with a link to the daily report; the Monitor, its tab, step_monitor and
its tools are gone, the activity signals on their own clock. Everything here is made up."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import ROOT, TemporaryAgent

from personalized_agent.common.events.bus import EventBus
from personalized_agent.common.notifications import NotificationService
from personalized_agent.data_manage.storage.database import Database
from personalized_agent.delivery import SENDERS, Delivery, quiet_now

PACKAGE = ROOT / "personalized_agent"


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)

    def set(self, key, value, **_kwargs):
        self[key] = value


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._dir.cleanup)
        self.db = Database(Path(self._dir.name) / "agent.db")
        self.addCleanup(self.db.close)
        self.config = _Config()
        self.bus = EventBus()
        self.published = []
        self.bus.subscribe("notification.*", lambda topic, payload: self.published.append((topic, payload)))
        self.notes = NotificationService(self.db, self.config, bus=self.bus, platform=SimpleNamespace())
        self.signals = {"present": True}
        self.followed = []
        self.delivery = Delivery(self.db, self.config, self.notes, signals=lambda: self.signals,
                                 follow_up=lambda ident, words: self.followed.append((ident, words)) or True)


class TheSameThingOnceTests(_Base):

    def test_the_same_key_in_the_same_words_once_across_a_restart(self) -> None:
        first = self.delivery.send("agent_work", "Draft ready", "The orchard plan is drafted", dedupe_key="k1")
        self.assertIsNotNone(first)
        self.assertIsNone(self.delivery.send("agent_work", "Draft ready", "The orchard plan is drafted",
                                             dedupe_key="k1"))
        # A restart: the notifications' own memory is gone; what was written is not.
        self.notes._last.clear()
        again = Delivery(self.db, self.config, self.notes, signals=lambda: self.signals)
        self.assertIsNone(again.send("agent_work", "Draft ready", "The orchard plan is drafted", dedupe_key="k1"))
        # Other words under the same key: something changed - told.
        self.assertIsNotNone(again.send("agent_work", "Draft ready", "The orchard plan is drafted, with costs",
                                        dedupe_key="k1"))

    def test_the_same_item_a_card_still_open_told_is_a_follow_up_in_its_thread(self) -> None:
        first = self.delivery.send("agent_work", "Pear trees", "Quotes gathered", links=["td_pears"])
        said = self.delivery.send("agent_work", "Pear trees again", "One more quote", links=["td_pears"])
        self.assertEqual(said["id"], first.id, "put under the first card")
        self.assertTrue(said["followed_up"])
        self.assertEqual(self.followed, [(first.id, "Pear trees again\nOne more quote")])
        # With no thread to put it in, it is not told at all.
        bare = Delivery(self.db, self.config, self.notes, signals=lambda: self.signals)
        self.assertIsNone(bare.send("agent_work", "Pear trees", "Quotes", links=["td_pears"]))
        # The card closed: a card of its own.
        self.notes.mark_read(first.id)
        self.assertIsNotNone(self.delivery.send("agent_work", "Pear trees", "A third quote", links=["td_pears"]))

    def test_the_notification_models_ids_are_its_links(self) -> None:
        first = self.delivery.send("agent_work", "Fence", "Measured", kind="info",
                                   metadata={"notify_model": {"entries": ["ho_1"], "todos": ["td_fence"]}})
        self.assertEqual(first.metadata["delivery"]["links"], ["ho_1", "td_fence"])
        said = self.delivery.send("agent_work", "Fence again", "Painted", kind="info",
                                  metadata={"notify_model": {"entries": ["ho_2"], "todos": ["td_fence"]}})
        self.assertEqual(said["id"], first.id)

    def test_a_mandatory_one_keeps_its_time_and_an_ask_keeps_its_card(self) -> None:
        work = self.delivery.send("agent_work", "Seeds", "Ordered", links=["task_seeds"])
        reminder = self.delivery.send("calendar_reminder", "Sow the seeds", "At 18:00",
                                      metadata={"task_id": "task_seeds"})
        self.assertNotEqual(getattr(reminder, "id", ""), work.id, "a reminder at its time is never held back")
        # An ask's buttons answer it - each its path (asks.py); one only said in the thread is no ask (2026-11-24).
        ask = self.delivery.send("agent_work", "Done already?", "Were the seeds sown?", kind="info",
                                 metadata={"quick": [{"label": "Done", "path": "/api/notify/ask/answer"}],
                                           "links": ["task_seeds"]})
        self.assertTrue(getattr(ask, "id", ""), "an ask keeps its own card and its buttons")


class QuietTests(_Base):

    def test_in_a_meeting_it_waits_and_goes_out_after(self) -> None:
        self.signals = {"present": True, "in_meeting": True}
        held = self.delivery.send("agent_work", "Draft ready", "The letter to the nursery")
        self.assertEqual(held.metadata["level"], "collapse", "nothing pops")
        self.assertEqual(held.metadata["held_by"], "In a meeting")
        self.assertTrue(held.metadata["delivery"]["after_quiet"])
        self.assertEqual(self.delivery.look(), [], "still in the meeting")
        self.published.clear()
        self.signals = {"present": True}
        self.assertEqual(self.delivery.look(), [held.id])
        row = self.notes.get(held.id)
        self.assertEqual(row["metadata"]["level"], "pop")
        self.assertEqual(row["metadata"]["released"], "after the quiet")
        self.assertEqual([topic for topic, _ in self.published], ["notification.created"], "it pops now")
        self.assertEqual(self.delivery.look(), [], "once")

    def test_presenting_and_deep_work_and_the_users_own(self) -> None:
        self.signals = {"presenting": True}
        self.assertEqual(self.delivery.quiet(), "While presenting")
        self.signals = {}
        self.delivery.deep_work = lambda: "Deep work until 15:00"
        self.assertEqual(self.delivery.quiet(), "Deep work until 15:00")
        self.delivery.deep_work = None
        self.config["monitor_no_notifications"] = True
        self.assertEqual(self.delivery.quiet(), "No notifications")
        self.config["monitor_no_notifications"] = False
        self.assertEqual(self.delivery.quiet(), "")
        # Always on, by its own name: the user's switches for them were the Monitor's (2026-11-23).
        self.assertEqual(quiet_now(self.config, {"in_meeting": True}), "In a meeting")
        self.assertEqual(quiet_now(self.config, {}, lambda: "Deep work"), "Deep work")

    def test_a_scam_warning_goes_through_a_meeting_not_the_users_own_silence(self) -> None:
        self.signals = {"in_meeting": True}
        warned = self.delivery.send("judgment", "This looks like a scam", "Do not click its links",
                                    metadata={"scam": {"by": "model"}, "judgment": {"kind": "scam"}})
        self.assertEqual(warned.metadata["level"], "pop")
        self.assertTrue(warned.metadata["through"])
        self.assertNotIn("held_by", warned.metadata)
        heads = self.delivery.send("judgment", "The date differs", "The invitation says Friday",
                                   metadata={"judgment": {"kind": "heads_up"}})
        self.assertEqual(heads.metadata["level"], "collapse", "a heads-up waits")
        self.config["monitor_no_notifications"] = True
        held = self.delivery.send("judgment", "This looks like a scam too", "Another page",
                                  metadata={"scam": {"by": "keywords"}})
        self.assertEqual(held.metadata["level"], "collapse")
        self.assertEqual(held.metadata["held_by"], "No notifications")

    def test_what_pops_whatever_is_said_is_not_popped_twice(self) -> None:
        self.signals = {"in_meeting": True}
        sent = self.delivery.send("deadline", "For your approval", "Before its time", kind="approval")
        self.assertNotIn("after_quiet", sent.metadata["delivery"])
        self.signals = {}
        self.assertEqual(self.delivery.look(), [])


class WhileChattingTests(_Base):
    """The user, 2026-11-23, on morning question 42: "这个我在聊天时 agent还是要暂缓给我report。你看看怎么处理"."""

    def setUp(self) -> None:
        super().setUp()
        self.ago = 30.0                                 # their last message in the chat, this many seconds ago
        self.delivery.chat = lambda: self.ago
        self.published.clear()

    def _listed(self):
        return [row["id"] for row in self.notes.for_the_side()]

    def test_a_works_report_waits_while_they_chat_and_is_told_after_the_quiet_window(self) -> None:
        from personalized_agent.delivery.outlet import CHAT_QUIET_MINUTES
        self.assertEqual(CHAT_QUIET_MINUTES, 5.0)
        self.assertTrue(self.delivery.chatting())
        held = self.delivery.send("agent_work", "Draft ready", "The letter to the nursery", dedupe_key="w1")
        self.assertTrue(held.metadata["held"])
        self.assertEqual(held.metadata["held_by"], "While chatting")
        self.assertTrue(held.metadata["delivery"]["chat_hold"])
        self.assertEqual(held.metadata["level"], "pop", "popped as it would have been, once told")
        self.assertEqual(self._listed(), [], "in no list, nothing told")
        self.assertEqual([topic for topic, _ in self.published], ["notification.held"])
        self.assertEqual(self.delivery.status()["waiting_for_chat"], 1)
        self.ago = 0.0                                  # the agent answering them
        self.assertEqual(self.delivery.look(), [], "still chatting")
        self.ago = 4 * 60.0
        self.assertEqual(self.delivery.look(), [], "not yet five minutes")
        self.ago = 5 * 60.0 + 1
        self.assertFalse(self.delivery.chatting())
        self.published.clear()
        self.assertEqual(self.delivery.look(), [held.id])
        row = self.notes.get(held.id)
        self.assertNotIn("held", row["metadata"])
        self.assertEqual(row["metadata"]["released"], "after the chat")
        self.assertTrue(row["metadata"]["released_at"], "shown where it is told")
        self.assertEqual(self._listed(), [held.id])
        self.assertEqual([topic for topic, _ in self.published], ["notification.created"], "told now")
        self.assertEqual(self.delivery.look(), [], "once")
        self.assertEqual(self.delivery.status()["waiting_for_chat"], 0)

    def test_what_must_not_wait_still_goes(self) -> None:
        goes = [
            self.delivery.send("calendar_reminder", "Sow the seeds", "At 18:00", metadata={"task_id": "t1"}),
            self.delivery.send("deadline", "Due soon", "The form"),
            self.delivery.send("judgment", "This looks like a scam", "Do not click its links",
                               metadata={"scam": {"by": "model"}, "judgment": {"kind": "scam"}}),
            self.delivery.send("deadline", "For your approval - before its time", "The survey", kind="approval"),
            self.delivery.send("agent_work", "Waiting for your click: sign in", "Approve it under Approvals",
                               metadata={"action_request": {"id": "ar_1"}}),
            self.delivery.send("system", "Sign in to the model again", "Its sign-in ran out", kind="warning"),
        ]
        for one in goes:
            self.assertNotIn("held", one.metadata, one.title)
        self.assertEqual(sorted(self._listed()), sorted(one.id for one in goes))
        # What waits: a heads-up, a recommendation, the summaries, the report, a question.
        for sender, said in (("judgment", {"judgment": {"kind": "heads_up"}}),
                             ("judgment", {"recommended": True, "judgment": {"kind": "recommendation"}}),
                             ("morning", {"summary": True}), ("summary", {"summary": True}),
                             ("question_agent", {"quick": [{"label": "Yes"}]})):
            self.assertTrue(self.delivery.send(sender, "Something", f"For {sender}", metadata=said).metadata["held"])

    def test_nothing_is_lost_in_order_and_one_told_in_the_chat_is_not_told_again(self) -> None:
        from personalized_agent.agent.information_queue import InformationQueue
        first = self.delivery.send("agent_work", "Pears", "Quotes gathered")
        second = self.delivery.send("summary", "Your report", "Three things")
        third = self.delivery.send("judgment", "A heads-up", "The date differs", metadata={"judgment": {}})

        class _Never:
            def invoke(self, *_a, **_k):
                raise AssertionError("not judged by the old queue")
        queue = InformationQueue(self.notes, _Never(), self.config, chatting=lambda: True)
        queue.look()                                    # never judged, nor dropped, there
        self.assertIn(first.id, queue.for_the_chat(), "the full agent answering them is given what waits")
        queue.told([second.id])                         # told in the chat's answer: read, held no more
        self.ago = None                                 # they have not said anything since
        self.assertEqual(self.delivery.look(), [first.id, third.id], "the rest told, in the order it came")
        self.assertTrue(self.notes.get(second.id)["read"])
        self.assertEqual(self.notes.held(), [])

    def test_quiet_again_under_a_meeting_it_waits_for_the_meeting(self) -> None:
        held = self.delivery.send("agent_work", "Draft ready", "The orchard plan")
        self.ago = None
        self.signals = {"present": True, "in_meeting": True}
        self.assertEqual(self.delivery.look(), [held.id], "out of the chat's hold, into the list")
        row = self.notes.get(held.id)
        self.assertEqual((row["metadata"]["level"], row["metadata"]["held_by"]), ("collapse", "In a meeting"))
        self.signals = {"present": True}
        self.assertEqual(self.delivery.look(), [held.id], "pops after the meeting")
        self.assertEqual(self.notes.get(held.id)["metadata"]["level"], "pop")

    def test_not_chatting_nothing_waits(self) -> None:
        self.ago = None
        self.assertNotIn("held", self.delivery.send("agent_work", "Done", "The plan").metadata)
        self.delivery.chat = None
        self.assertFalse(self.delivery.chatting())


class SwitchesTests(_Base):

    def test_its_modules_switch_alone(self) -> None:
        self.assertIsNotNone(self.delivery.send("agent_work", "On", "No switch of its own"))
        self.assertEqual(self.delivery.send("deadline", "Due soon", "The form").metadata["level"], "pop")
        self.config["module_judgment_enabled"] = False
        self.assertIsNone(self.delivery.send("judgment", "A heads-up", "With its module off"))
        self.assertIsNotNone(self.delivery.send("system", "Sign in again", "Its sign-in ran out", kind="warning"))
        # The summaries wait in the list by default, as the Monitor's day ahead did.
        self.assertEqual(self.delivery.mode_of("morning"), "wait")
        self.assertEqual(self.delivery.mode_of("agent_work"), "pop")


class _Model:
    """A notification model as the summaries read it."""

    def __init__(self, folder: Path, now: datetime) -> None:
        from personalized_agent.agent.notify_model.store import NotifyStore
        self.store = NotifyStore(folder)
        self.reminders = []
        self.scheduler = SimpleNamespace(store=SimpleNamespace(list=lambda start, end, limit=200: [
            one for one in self.reminders if start <= one.scheduled_at <= end]))
        self.pictures = self.handoff = self.asks = None
        self.waits = []
        self.waiting_for_user = lambda: self.waits
        self.did = []
        self.did_since = lambda since: self.did
        self.models = None
        self.words = lambda text, *values: text.format(*values)
        self.clock = lambda: now

    def queue(self):
        return []


class _Models:
    def __init__(self, text="The day ahead: the dentist at 15:00.\n- 15:00 Dentist", fail=False):
        self.asked, self.text, self.fail = [], text, fail

    def invoke(self, request, role=""):
        self.asked.append((request.task, role, request.messages[0]["content"]))
        if self.fail:
            raise RuntimeError("the small model is away")
        return SimpleNamespace(text=self.text, stop_reason="end_turn")


class SummariesTests(unittest.TestCase):

    def setUp(self) -> None:
        from personalized_agent.agent.notify_model.summaries import DaySummaries
        self._dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._dir.cleanup)
        local = datetime.now().astimezone()
        self.morning = local.replace(hour=8, minute=30, second=0, microsecond=0)
        self.model = _Model(Path(self._dir.name), self.morning)
        self.sent = []
        self.models = _Models()
        self.signals = {}
        self.summaries = DaySummaries(self.model, lambda: self.signals,
                                      lambda sender, title, message, **said: self.sent.append(
                                          (sender, title, message, said)) or {"id": f"n{len(self.sent)}"},
                                      models=self.models, clock=lambda: self.morning)
        self.day = self.morning.date().isoformat()
        self.model.reminders.append(SimpleNamespace(
            execution_type="notification", status="pending", task_payload={}, title="Dentist",
            scheduled_at=self.morning.replace(hour=15, minute=0)))

    def _at(self, hour: float, **signals):
        when = self.morning.replace(hour=int(hour), minute=int(round(hour % 1 * 60)))
        self.signals = dict({"present": True, "day": self.day, "hour": hour, "day_hour": hour,
                             "day_started_at": self.morning.replace(hour=6, minute=0).isoformat()}, **signals)
        return when

    def test_the_morning_from_the_routine_once_with_the_report_link(self) -> None:
        # Their first stretch usually begins at 09:30: not before 08:30.
        self.assertEqual(self.summaries.look(self._at(8.0, usual_start_hour=9.5)), {})
        said = self.summaries.look(self._at(8.75, usual_start_hour=9.5))
        self.assertTrue(said["morning"]["said"])
        [(sender, title, message, kw)] = self.sent
        self.assertEqual((sender, title), ("morning", "Your day ahead"))
        self.assertIn("Dentist", message)
        self.assertEqual(kw["metadata"]["daily_report"], {"issue": "latest", "link_only": True}, "the report's link before an issue")
        self.assertTrue(kw["metadata"]["summary"])
        self.assertEqual(self.models.asked[0][:2], ("notify_model_summary", "fast_reply"), "one small call")
        self.assertIn("15:00 Dentist", self.models.asked[0][2])
        self.assertEqual(self.summaries.look(self._at(10.0, usual_start_hour=9.5)), {}, "once a day")
        self.assertEqual(len(self.models.asked), 1)

    def test_not_at_the_computer_no_morning_and_the_default_when_unknown(self) -> None:
        self.assertEqual(self.summaries.look(self._at(7.5, present=False)), {})
        self.assertEqual(self.summaries.look(self._at(6.5)), {}, "07:00 while the routine is not known")
        self.assertTrue(self.summaries.look(self._at(7.25))["morning"]["said"])

    def test_nothing_to_say_no_call(self) -> None:
        self.model.reminders.clear()
        said = self.summaries.look(self._at(9.0))
        self.assertEqual(said["morning"], {"said": False, "why": "nothing to say"})
        self.assertEqual((self.models.asked, self.sent), ([], []))

    def test_the_evening_near_the_end_of_a_usual_day_with_the_latest_issue(self) -> None:
        self.model.store.keep_issue({"id": "rep_one", "at": self.morning.isoformat(), "since": "", "counts": {},
                                     "why": "at its time"})
        self.model.did = [{"title": "Answered the nursery"}]
        # Their days end early: a quarter of them by 17:00 - and they worked enough today.
        self.assertNotIn("evening", self.summaries.look(self._at(16.5, evening_report_hour=17.0,
                                                                 worked_today_minutes=300)))
        self.sent.clear()
        said = self.summaries.look(self._at(17.25, evening_report_hour=17.0, worked_today_minutes=300))
        self.assertTrue(said["evening"]["said"])
        [(sender, title, message, kw)] = [one for one in self.sent if one[0] == "evening"]
        self.assertEqual(title, "Your day")
        self.assertEqual(kw["metadata"]["daily_report"], {"issue": "rep_one", "link_only": True})

    def test_an_evening_however_little_was_worked_and_18_while_unknown(self) -> None:
        # The user, 2026-11-23: "drop the 60 minutes rule" - a day hardly worked has its evening too.
        self.model.did = [{"title": "Answered the nursery"}]
        self.assertTrue(self.summaries.look(self._at(19.0, worked_today_minutes=20))["evening"]["said"])
        self.summaries.model.store.change("state.json", {}, lambda kept: kept.pop("summaries", None))
        self.assertNotIn("evening", self.summaries.look(self._at(17.5, worked_today_minutes=200)))
        self.assertTrue(self.summaries.look(self._at(18.5, worked_today_minutes=200))["evening"]["said"])

    def test_the_report_right_after_the_summary_once_and_the_times_from_the_routine(self) -> None:
        """The user, 2026-11-23: "每日汇报和summary用同一个时间，改成每天2次 ... summary写完之后后面跟汇报"."""
        order = []
        made = {}

        def report_with_summary(which, day, now):
            if made.get((which, day)):
                return None
            made[(which, day)] = True
            order.append(("made", which))
            return {"id": f"rep_{which}"}
        self.model.report_with_summary = report_with_summary
        self.model.tell_report = lambda issue: order.append(("told", issue["id"]))
        real_send = self.summaries.send
        self.summaries.send = lambda *said, **more: order.append(("summary", said[0])) or real_send(*said, **more)
        said = self.summaries.look(self._at(8.75, usual_start_hour=9.5))
        self.assertEqual(order, [("made", "morning"), ("summary", "morning"), ("told", "rep_morning")],
                         "made, the summary told, then the report right after it")
        self.assertEqual(said["morning"]["report"], "rep_morning")
        self.assertEqual(self.sent[-1][3]["metadata"]["daily_report"], {"issue": "rep_morning", "link_only": True}, "linked to it")
        self.assertEqual(self.summaries.look(self._at(10.0, usual_start_hour=9.5)), {}, "once")
        # The times follow the routine: the next from the usual end of their day.
        self._at(10.0, usual_start_hour=9.5, evening_report_hour=16.5)
        self.assertEqual(self.summaries.next_time(self.morning.replace(hour=10)).strftime("%H:%M"), "16:30")
        self._at(17.0, usual_start_hour=9.5, evening_report_hour=16.5)
        self.assertEqual(self.summaries.next_time(self.morning.replace(hour=17)).strftime("%d %H:%M"),
                         (self.morning + timedelta(days=1)).replace(hour=8, minute=30).strftime("%d %H:%M"),
                         "tomorrow, an hour before their usual start")
        self.model.reminders.clear()                    # nothing to say in the evening: the report all the same
        self.model.did = []
        order.clear()
        said = self.summaries.look(self._at(17.0, evening_report_hour=16.5, worked_today_minutes=300))
        self.assertEqual(said["evening"]["why"], "nothing to say")
        self.assertEqual(order, [("made", "evening"), ("told", "rep_evening")])

    def test_the_model_away_the_facts_listed_by_code(self) -> None:
        self.summaries.models = _Models(fail=True)
        self.summaries.look(self._at(9.0))
        [(_sender, _title, message, kw)] = self.sent
        self.assertIn("On your calendar today", message)
        self.assertIn("15:00 Dentist", message)
        self.assertEqual(kw["metadata"]["day_summary"]["by"], "code")


class TheApplicationTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    # -- the Monitor's old relay's tests, the delivery's now ----------------------------------------------------------
    def test_a_reminder_said_by_its_module_and_held_by_its_silence(self) -> None:
        sent = self.app.delivery.send("calendar_reminder", "Water the beds", "At 18:00")
        self.assertIsNotNone(sent)
        self.assertNotIn("monitor", sent.metadata, "no Monitor's metadata any more")
        self.assertEqual((sent.metadata["delivery"]["sender"], sent.metadata["delivery"]["group"]),
                         ("calendar_reminder", "calendar"))
        self.assertEqual(sent.metadata["level"], "pop")
        # Under a silence: in the list, nothing popped - and told when it is over.
        self.app.activity.latest = {"present": True, "in_meeting": True}
        held = self.app.delivery.send("calendar_reminder", "Call the nursery", "At 18:30")
        self.assertEqual(held.metadata["level"], "collapse")
        self.assertEqual(held.metadata["held_by"], "In a meeting")
        self.assertFalse(held.metadata["through"])
        self.app.activity.latest = {"present": True}
        self.assertEqual(self.app.delivery.look(), [held.id])
        # Calendar's module off: nothing.
        self.app.config.set("module_calendar_enabled", False)
        self.assertIsNone(self.app.delivery.send("calendar_reminder", "Buy seeds", "At 19:00"))

    def test_the_application_itself_always(self) -> None:
        said = self.app.notifications.system("Sign in to the model again", "Its sign-in ran out.")
        self.assertIsNotNone(said)
        self.assertEqual(said.metadata["delivery"]["group"], "system")
        waiting = self.app.notifications.system("Updated", "To 9.9", kind="info", level="collapse")
        self.assertEqual(waiting.metadata["level"], "collapse", "rather waiting, as it asked")

    def test_no_per_sender_switch_left(self) -> None:
        """The user, 2026-11-23: the per-sender switches "之前可以不要" - only the modules' switches."""
        self.assertFalse(hasattr(self.app.delivery, "setting"))
        self.assertIsNotNone(self.app.delivery.send("agent_work", "Done", "The orchard plan"))
        self.assertIsNotNone(self.app.delivery.send("deadline", "Due soon", "The form"))
        for gone in ("heads_up", "co_play", "learning_question"):
            self.assertNotIn(gone, SENDERS)

    # -- every sender ---------------------------------------------------------------------------------------------
    def test_every_sender_goes_through_it(self) -> None:
        told = []
        with mock.patch.object(self.app.delivery, "send", side_effect=lambda *a, **k: told.append(a[0]) or None):
            self.app.executor.relay("calendar_reminder", "t", "m")
            self.app.notifications.system("t", "m")
            self.app.notify_model.outlet.relay("agent_work", "t", "m")
            self.app.judgment.tell("t", "m")
            self.app.briefing.notify("t", "m")
            self.app.notify_model.summaries.send("morning", "t", "m")
        # (The old daily agenda's work taken on by itself and its waiting on someone went with it, 2026-11-23.)
        self.assertEqual(told, ["calendar_reminder", "system", "agent_work", "judgment", "briefing", "morning"])

    def test_no_notification_is_made_around_it(self) -> None:
        source = (PACKAGE / "agent" / "approvals.py").read_text(encoding="utf-8") + \
            (PACKAGE / "agent" / "reports.py").read_text(encoding="utf-8")
        self.assertEqual(source.count('getattr(getattr(self.app, "delivery", None), "send", None)'), 3,
                         "the approvals and the report through the delivery")

    # -- the Monitor deleted ---------------------------------------------------------------------------------------
    def test_the_monitor_is_gone_and_the_signals_stay(self) -> None:
        """The user, 2026-11-23: "monitor删掉" - the activity signals on a clock of their own."""
        self.assertFalse((PACKAGE / "heartbeat" / "monitor").exists())
        for gone in ("monitor", "monitor_decider", "heads_up", "co_play", "learning_questions", "missed_chances"):
            self.assertFalse(hasattr(self.app, gone), gone)
        recorded = []
        self.app.activity.signals = SimpleNamespace(record_if_due=lambda when: recorded.append(when) or 1,
                                                    snapshot=lambda when: {"present": True, "events": []})
        self.assertEqual(self.app.activity.tick(), {"present": True, "events": []})
        self.assertEqual(len(recorded), 1)
        self.assertEqual(self.app.activity.latest, {"present": True, "events": []})
        self.assertEqual(self.app.activity.blocker, "")
        self.assertFalse(hasattr(self.app.heartbeat, "monitor_step"), "no step_monitor")
        self.assertEqual([spec.name for spec in self.app.agent.tools.specs if spec.name.startswith("monitor_")], [])
        self.assertNotIn("monitor_add", self.app.EVENT_ACTING_TOOLS)

    def test_the_monitor_tables_are_not_made_but_old_ones_stay(self) -> None:
        tables = {row["name"] for row in self.app.db.query("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertFalse({one for one in tables if one.startswith("monitor_")}, "a new database has none")

    def test_the_meeting_invitations_run_as_the_plain_rules(self) -> None:
        self.assertEqual([rule.name for rule in self.app.triggers.rules], ["invitation", "time_agreed"])
        self.assertFalse(self.app.triggers.enabled(), "off unless turned on (2026-12-08)")
        self.app.config.set("triggers_enabled", True)
        self.assertTrue(self.app.triggers.enabled())
        self.app.config.set("module_calendar_enabled", False)
        self.assertFalse(self.app.triggers.enabled(), "Calendar's switch")

    def test_the_monitor_tab_is_gone_and_no_notifications_is_in_settings(self) -> None:
        page = (PACKAGE / "api" / "web" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('data-tab="monitor"', page)
        self.assertNotIn('id="monitor"', page)
        from personalized_agent.common.config.schema import SETTINGS_SCHEMA as schema
        [field] = [one for one in schema if one.key == "monitor_no_notifications"]
        self.assertEqual((field.section, field.type, field.default, field.hidden), ("Notifications", "bool", False,
                                                                                    False))
        self.app.config.set("monitor_no_notifications", True)
        self.assertEqual(self.app.delivery.quiet(), "No notifications")

    def test_while_the_user_chats_the_application_holds_what_is_not_urgent(self) -> None:
        """The user, 2026-11-23: "这个我在聊天时 agent还是要暂缓给我report"."""
        import time
        self.assertEqual(self.app.delivery.chat, self.app._chat_seconds)
        self.assertIsNone(self.app._chat_seconds(), "nothing said yet")
        self.assertFalse(self.app.delivery.chatting())
        self.app.side_last_said = time.monotonic()        # what api/routes.py sets for every chat turn
        self.assertTrue(self.app.delivery.chatting())
        held = self.app.delivery.send("agent_work", "Draft ready", "The orchard plan")
        self.assertTrue(held.metadata["held"])
        reminder = self.app.delivery.send("calendar_reminder", "Water the beds", "At 18:00")
        self.assertNotIn("held", reminder.metadata)
        listed = [row["id"] for row in self.app.notifications.for_the_side()]
        self.assertIn(reminder.id, listed)
        self.assertNotIn(held.id, listed)
        # The agent answering: chatting too.
        self.app.side_last_said = time.monotonic() - 3600
        self.assertFalse(self.app.delivery.chatting())
        with mock.patch.object(self.app.two_speed, "answering", return_value=True):
            self.assertTrue(self.app.delivery.chatting())
        self.assertEqual(self.app.delivery.look(), [held.id], "the chat quiet: told")
        self.assertIn(held.id, [row["id"] for row in self.app.notifications.for_the_side()])
        routes = (PACKAGE / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertGreaterEqual(routes.count("app.side_last_said = time.monotonic()"), 2, "a chat turn, a thread")

    def test_the_summaries_are_the_notification_models_and_go_out_through_it(self) -> None:
        from personalized_agent.agent.notify_model.summaries import DaySummaries, TASK_SUMMARY
        from personalized_agent.common.modules import module_of
        from personalized_agent.models.usage_budget import tier_of
        self.assertIsInstance(self.app.notify_model.summaries, DaySummaries)
        self.assertEqual(module_of(TASK_SUMMARY), "notification_model")
        self.assertEqual(tier_of(TASK_SUMMARY), "important")
        sent = self.app.notify_model.summaries.send(
            "morning", "Your day ahead", "- 15:00 Dentist", kind="info",
            metadata={"summary": True, "daily_report": {"issue": "latest"}}, dedupe_key="day-summary:morning:x")
        self.assertEqual(sent.metadata["level"], "collapse", "it waits for them, as the day ahead did")
        self.assertEqual(sent.metadata["daily_report"], {"issue": "latest"})
        from personalized_agent.common.notifications import category_of
        self.assertEqual(category_of({"metadata": sent.metadata, "kind": "info"}), "Summaries")


if __name__ == "__main__":
    unittest.main()
