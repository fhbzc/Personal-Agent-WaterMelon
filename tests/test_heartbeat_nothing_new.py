"""NOTHING NEW, NOT ASKED (the user, 2026-11-24: "这个可以做"): a step whose window holds nothing it
could act on is not sent to the model - its marks moved on as if it had answered "nothing". Measured
over the 7 days before: step one asked on windows with no events 108 times of 349, the notifications
step 44 of 148, every one of them answered "nothing"; the people step still tidies its contacts on an
empty window once every PEOPLE_TIDY_EVERY_HOURS. Everything here is made up."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from support import TemporaryAgent

from personalized_agent.common.events.models import ListenerEvent, ScheduledTask, new_id, utcnow
from personalized_agent.heartbeat.core import heartbeat as beat

# THE NOTIFICATIONS STEP IS NOT RUN ANY MORE (the user, 2026-12-03: "你直接切换" - agent/things/notices.py): its code is
# kept to go back to, and tested here as it would run - the pause lifted while these tests run.
def setUpModule() -> None:
    global _PAUSED_BEFORE
    _PAUSED_BEFORE = beat.PAUSED_STEPS
    beat.PAUSED_STEPS = tuple(one for one in beat.PAUSED_STEPS if one != "step_notify")


def tearDownModule() -> None:
    beat.PAUSED_STEPS = _PAUSED_BEFORE


def _reply(text):
    return SimpleNamespace(text=text, stop_reason="end_turn", tool_calls=None, usage=None,
                           raw_content=text, model="fake", provider="fake")


class _Models:
    def __init__(self):
        self.asked = []

    def invoke(self, request, *args, **kwargs):
        self.asked.append(request)
        if request.task == "heartbeat:step_state":
            return _reply(json.dumps({"states": [{"title": "Sorting the lighthouse logbook",
                                                  "detail": "Page by page."}]}))
        if request.task == "heartbeat:step_people":
            return _reply('{"people": []}')
        return _reply('{"notifications": []}')

    def resolve(self, *a, **k):
        return SimpleNamespace(to_dict=lambda: {})

    def check_availability(self, *a, **k):
        return SimpleNamespace(available=True, to_dict=lambda: {}, state=None)


class NothingNewTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.beat = self.app.heartbeat
        self.beat.models = self.models = _Models()
        self.app.config.set("heartbeat_interval_seconds", 900)
        self.app.config.set(beat.SUMMARISED_UNTIL,
                            (utcnow() - timedelta(minutes=15)).isoformat(), internal=True)
        # The people step not due, unless a test says otherwise.
        self._ran("step_people", minutes_ago=30)

    def _ran(self, step, minutes_ago, asked_minutes_ago=None):
        kept = dict(self.app.config.get(beat.STEP_RAN, None) or {})
        then = (utcnow() - timedelta(minutes=minutes_ago)).isoformat()
        one = {"at": then, "until": then}
        if asked_minutes_ago is not None:
            one["asked"] = (utcnow() - timedelta(minutes=asked_minutes_ago)).isoformat()
        kept[step] = one
        self.app.config.set(beat.STEP_RAN, kept, internal=True)

    def _event(self, text, minutes_ago=3):
        self.app.raw_store.add_event(ListenerEvent(
            event_type="screen.text", source="screen",
            timestamp=utcnow() - timedelta(minutes=minutes_ago),
            application="Code.exe", data={"text": text}))

    def _asked(self):
        out = [one.task for one in self.models.asked if one.task.startswith("heartbeat:step_")]
        self.models.asked.clear()
        return out

    def test_an_empty_window_is_not_asked_and_is_marked_read(self) -> None:
        with self.assertLogs(beat.log, "INFO") as said:
            report = self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), [], "nothing new: no model call")
        self.assertEqual(set(report["steps_skipped"]), {"step_state", "step_notify"})
        self.assertTrue(any("heartbeat step_state not asked" in line for line in said.output))
        self.assertTrue(any("heartbeat step_notify not asked" in line for line in said.output))
        # The window is read: the mark at its end, as after an answer of "nothing".
        mark = beat._as_utc(self.app.config.get(beat.SUMMARISED_UNTIL, ""))
        self.assertLess(abs((utcnow() - mark).total_seconds()), 60)
        self.assertFalse(report.get("states_failed"))
        # And the notifications step's clock moved, so it is not due again at once.
        ran = self.app.config.get(beat.STEP_RAN, None)["step_notify"]
        self.assertTrue(ran["until"] and ran["at"])
        self.assertFalse(self.beat._step_due("step_notify"))
        row = next(one for one in report["steps"] if one["id"] == "step_state")
        self.assertTrue(row.get("skipped"))
        self.assertFalse(row.get("calls"), "nothing charged")
        # The next round reads from there: no pile-up, nothing read again.
        again = self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), [])
        self.assertEqual(set(again["steps_not_due"]), {"step_notify", "step_people"})

    def test_activity_is_asked_as_before(self) -> None:
        self._event("Lighthouse logbook: the winter pages")
        report = self.beat.run_once(trigger="timer")
        self.assertEqual(set(self._asked()), {"heartbeat:step_state", "heartbeat:step_notify"})
        self.assertEqual(report["steps_skipped"], {})

    def test_a_reminder_coming_due_is_still_asked_about(self) -> None:
        self.app.scheduler_store.create(ScheduledTask(
            title="Return the harbour charts", description="To the library, before it closes.",
            scheduled_at=utcnow() + timedelta(minutes=10)))
        report = self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), ["heartbeat:step_notify"],
                         "step one has nothing; the notifications step has a reminder coming due")
        self.assertEqual(set(report["steps_skipped"]), {"step_state"})

    def test_a_reminder_far_ahead_does_not_ask(self) -> None:
        self.app.scheduler_store.create(ScheduledTask(
            title="Return the harbour charts", description="To the library.",
            scheduled_at=utcnow() + timedelta(days=3)))
        self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), [])

    def test_what_was_read_late_is_still_asked_about(self) -> None:
        at = (utcnow() - timedelta(hours=5)).isoformat()
        state = new_id("state")
        self.app.db.execute(
            "INSERT INTO states (id, title, detail, source, about, starts_at, ends_at, status, "
            "created_at, updated_at) VALUES (?, ?, 'Sent at last.', 'agent', 'user', ?, ?, "
            "'active', ?, ?)",
            (state, "Sent Ossian Varga the tide tables", at, at, at, at))
        self.app.config.set(beat.READ_LATE, [state], internal=True)
        self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), ["heartbeat:step_notify"])
        self.assertEqual(self.app.config.get(beat.READ_LATE, None), [], "and seen")

    def test_states_since_it_last_ran_are_still_asked_about(self) -> None:
        self._ran("step_notify", minutes_ago=45)
        at = (utcnow() - timedelta(minutes=30)).isoformat()
        self.app.db.execute(
            "INSERT INTO states (id, title, detail, source, about, starts_at, ends_at, status, "
            "created_at, updated_at) VALUES (?, ?, 'By Friday.', 'agent', 'user', ?, ?, "
            "'active', ?, ?)",
            (new_id("state"), "Promised the tide tables to Ossian Varga", at, at, at, at))
        self.beat.run_once(trigger="timer")
        self.assertIn("heartbeat:step_notify", self._asked())

    def test_activity_alone_is_not_new_to_the_notifications_step(self) -> None:
        """The notifications step reads the states, not the screen (the user, 2026-12-01): activity
        before the round's window that no state was written from is nothing new to it - the round's
        window empty, it is not asked."""
        self._ran("step_notify", minutes_ago=45)
        self._event("Lighthouse logbook: the spring pages", 30)
        report = self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), [])
        self.assertIn("step_notify", report["steps_skipped"])

    def test_a_round_by_hand_asks_every_step(self) -> None:
        report = self.beat.run_once(trigger="manual_debug")
        self.assertEqual(set(self._asked()),
                         {"heartbeat:step_state", "heartbeat:step_people", "heartbeat:step_notify"})
        self.assertEqual(report["steps_skipped"], {})

    def test_people_skipped_on_an_empty_window_but_tidied_every_12_hours(self) -> None:
        self.assertEqual(beat.PEOPLE_TIDY_EVERY_HOURS, 12)
        # Due (it last answered three hours ago), asked an hour ago: nothing new, not asked.
        self._ran("step_people", minutes_ago=180, asked_minutes_ago=60)
        self._ran("step_notify", minutes_ago=5)
        with self.assertLogs(beat.log, "INFO") as said:
            report = self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), [])
        self.assertIn("step_people", report["steps_skipped"])
        self.assertTrue(any("heartbeat step_people not asked" in line for line in said.output))
        ran = self.app.config.get(beat.STEP_RAN, None)["step_people"]
        self.assertLess(abs((utcnow() - datetime.fromisoformat(ran["at"])).total_seconds()), 60,
                        "its clock moves on, so it is not due again next round")
        self.assertLess(abs((utcnow() - timedelta(minutes=60)
                             - datetime.fromisoformat(ran["asked"])).total_seconds()), 60,
                        "but not when it was last asked")
        # Thirteen hours since it was asked: asked on the empty window, for its contacts.
        self._ran("step_people", minutes_ago=180, asked_minutes_ago=13 * 60)
        with self.assertLogs(beat.log, "INFO") as said:
            report = self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), ["heartbeat:step_people"])
        self.assertNotIn("step_people", report["steps_skipped"])
        self.assertTrue(any("tidy" in line for line in said.output))
        ran = self.app.config.get(beat.STEP_RAN, None)["step_people"]
        self.assertLess(abs((utcnow() - datetime.fromisoformat(ran["asked"])).total_seconds()), 60)

    def test_people_never_asked_is_asked(self) -> None:
        kept = dict(self.app.config.get(beat.STEP_RAN, None) or {})
        kept.pop("step_people", None)
        self.app.config.set(beat.STEP_RAN, kept, internal=True)
        self._ran("step_notify", minutes_ago=5)
        self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), ["heartbeat:step_people"])


if __name__ == "__main__":
    unittest.main()
