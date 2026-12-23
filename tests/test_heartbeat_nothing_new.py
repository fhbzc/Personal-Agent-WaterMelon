"""NOTHING NEW, NOT ASKED (the user, 2026-11-24: "这个可以做"): a step whose window holds nothing it
could act on is not sent to the model - its marks moved on as if it had answered "nothing". Measured
over the 7 days before: step one asked on windows with no events 108 times of 349, the notifications
step (deleted 2026-12-15) 44 of 148, every one of them answered "nothing"; the people step still tidies its contacts on an
empty window once every PEOPLE_TIDY_EVERY_HOURS. Everything here is made up."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from support import TemporaryAgent

from personalized_agent.common.events.models import ListenerEvent, ScheduledTask, utcnow
from personalized_agent.heartbeat.core import heartbeat as beat

# (THE NOTIFICATIONS STEP and its tests here deleted - the user, 2026-12-15: "step_notify的代码你也可以检查一下，应该也是
# 不用的，可以删了".)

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
        self.assertEqual(set(report["steps_skipped"]), {"step_state"})
        self.assertTrue(any("heartbeat step_state not asked" in line for line in said.output))
        # The window is read: the mark at its end, as after an answer of "nothing".
        mark = beat._as_utc(self.app.config.get(beat.SUMMARISED_UNTIL, ""))
        self.assertLess(abs((utcnow() - mark).total_seconds()), 60)
        self.assertFalse(report.get("states_failed"))
        row = next(one for one in report["steps"] if one["id"] == "step_state")
        self.assertTrue(row.get("skipped"))
        self.assertFalse(row.get("calls"), "nothing charged")
        # The next round reads from there: no pile-up, nothing read again.
        self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), [])

    def test_activity_is_asked_as_before(self) -> None:
        self._event("Lighthouse logbook: the winter pages")
        report = self.beat.run_once(trigger="timer")
        self.assertEqual(set(self._asked()), {"heartbeat:step_state"})
        self.assertEqual(report["steps_skipped"], {})

    def test_a_reminder_far_ahead_does_not_ask(self) -> None:
        self.app.scheduler_store.create(ScheduledTask(
            title="Return the harbour charts", description="To the library.",
            scheduled_at=utcnow() + timedelta(days=3)))
        self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), [])

    def test_a_round_by_hand_asks_every_step(self) -> None:
        report = self.beat.run_once(trigger="manual_debug")
        self.assertEqual(set(self._asked()), {"heartbeat:step_state", "heartbeat:step_people"})
        self.assertEqual(report["steps_skipped"], {})

    def test_people_skipped_on_an_empty_window_but_tidied_every_12_hours(self) -> None:
        self.assertEqual(beat.PEOPLE_TIDY_EVERY_HOURS, 12)
        # Due (it last answered three hours ago), asked an hour ago: nothing new, not asked.
        self._ran("step_people", minutes_ago=180, asked_minutes_ago=60)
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
        self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), ["heartbeat:step_people"])


if __name__ == "__main__":
    unittest.main()
