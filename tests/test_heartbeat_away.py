"""WHILE THE USER IS AWAY, READ AT MOST EVERY AWAY_READ_EVERY_HOURS (the user, 2026-12-02: "A 可以，4小时读一次"):
a round by the clock while they have been away since before where the reviews got to is not asked - what came in
meanwhile (a mail into an open inbox) is read in one round once they are back, or once the hours have passed.
Everything here is made up."""

from __future__ import annotations

import unittest
from datetime import timedelta

from support import TemporaryAgent
from test_heartbeat_nothing_new import _Models

from personalized_agent.common.events.models import ListenerEvent, utcnow
from personalized_agent.heartbeat.core import heartbeat as beat


class ReadLessWhileAwayTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.beat = self.app.heartbeat
        self.beat.models = self.models = _Models()
        self.app.config.set("heartbeat_interval_seconds", 900)

    def _mark(self, minutes_ago):
        self.app.config.set(beat.SUMMARISED_UNTIL,
                            (utcnow() - timedelta(minutes=minutes_ago)).isoformat(), internal=True)

    def _presence(self, kind, minutes_ago, source="application"):
        self.app.raw_store.add_event(ListenerEvent(
            event_type=kind, source=source, timestamp=utcnow() - timedelta(minutes=minutes_ago), data={}))

    def _mail(self, minutes_ago=3):
        self.app.raw_store.add_event(ListenerEvent(
            event_type="browser.capture", source="browser", application="Firefox",
            timestamp=utcnow() - timedelta(minutes=minutes_ago),
            data={"url": "https://mail.example.org/inbox", "title": "Inbox (12)", "kind": "page",
                  "content": "unread, Harbour Office, Tide tables for next week"}))

    def _asked(self):
        out = [one.task for one in self.models.asked if one.task.startswith("heartbeat:step_")]
        self.models.asked.clear()
        return out

    def test_away_since_before_the_mark_is_held_and_the_mark_stays(self) -> None:
        self._presence("presence.away", minutes_ago=60)
        self._mark(15)
        before = self.app.config.get(beat.SUMMARISED_UNTIL, "")
        self._mail()
        report = self.beat.run_once(trigger="timer")
        self.assertEqual(self._asked(), [], "a mail while they are away: no call")
        self.assertIn("away", report["skipped"])
        self.assertEqual(self.app.config.get(beat.SUMMARISED_UNTIL, ""), before, "kept to be read later")
        # The run lock was let go: the next round may run.
        self.assertTrue(self.beat._running.acquire(blocking=False))
        self.beat._running.release()

    def test_back_again_everything_since_is_read(self) -> None:
        self._presence("presence.away", minutes_ago=120)
        self._mark(100)
        self._mail(minutes_ago=50)
        self._presence("presence.back", minutes_ago=1)
        report = self.beat.run_once(trigger="timer")
        self.assertNotIn("skipped", report)
        self.assertIn("heartbeat:step_state", self._asked())

    def test_the_round_they_left_in_is_read(self) -> None:
        self._mark(15)
        self._presence("presence.away", minutes_ago=8)
        self._mail()
        self.beat.run_once(trigger="timer")
        self.assertIn("heartbeat:step_state", self._asked(), "left after the mark: this round is read whole")

    def test_after_the_hours_it_is_read_while_still_away(self) -> None:
        self._presence("presence.away", minutes_ago=60 * 6)
        self._mark(60 * beat.AWAY_READ_EVERY_HOURS + 1)
        self._mail()
        self.beat.run_once(trigger="timer")
        self.assertIn("heartbeat:step_state", self._asked())

    def test_the_monitors_own_gaps_and_a_run_by_hand_are_not_held(self) -> None:
        self._presence("presence.away", minutes_ago=60, source="monitor")
        self._mark(15)
        self._mail()
        self.beat.run_once(trigger="timer")
        self.assertIn("heartbeat:step_state", self._asked(), "the monitor's gap is not the user leaving")
        self._presence("presence.away", minutes_ago=60)
        self._mark(15)
        self._mail(minutes_ago=2)
        self.beat.run_once(trigger="manual_debug")
        self.assertIn("heartbeat:step_state", self._asked(), "by hand: every step, as before")


if __name__ == "__main__":
    unittest.main()
