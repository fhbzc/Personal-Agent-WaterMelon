"""AN ANSWER CUT OFF IS NOT AN ANSWER, in the heartbeats (the user, 2026-11-07: "完整计划开始").

An answer stopped at the output limit, empty, or not JSON was read as {} - "nothing to do" - and
what it was about was marked read, done, seen or judged, and never asked again. Each place here
takes only a whole answer (models/answers.py); a batch cut off is asked again in halves,
and what is still not whole is recorded as failed and moved past - never the same question
again the same way. Everything here is made up.
"""

from __future__ import annotations

import json
import unittest
from datetime import timedelta
from types import SimpleNamespace

from support import TemporaryAgent

from personalized_agent.common.events.models import ListenerEvent, utcnow
from personalized_agent.heartbeat.core import heartbeat as beat

#: The ways an answer is not whole: cut by the model's word, cut mid-JSON, empty, not JSON.
NOT_WHOLE = {
    "cut by the model's word": ('{"states": []}', "max_tokens"),
    "JSON left open": ('{"states": [{"title": "Orchard survey", "detail": "Counting', "end_turn"),
    "empty": ("", "end_turn"),
    "not JSON": ("I could not decide what the user was doing.", "end_turn"),
}

# (THE NOTIFICATIONS STEP and the instant triggers, and their tests here, deleted - the user, 2026-12-15:
# "step_notify的代码你也可以检查一下，应该也是不用的，可以删了".)


def _reply(text, stop="end_turn"):
    return SimpleNamespace(text=text, stop_reason=stop, tool_calls=None, usage=None,
                           raw_content=text, model="fake", provider="fake")


class _Models:
    """Answers each call by its task: `answers[task]` is (text, stop_reason) or a function of
    the request; anything else is a whole, empty answer."""

    def __init__(self, answers=None, default=('{"states": []}', "end_turn")):
        self.answers = dict(answers or {})
        self.default = default
        self.asked = []

    def invoke(self, request, *args, **kwargs):
        self.asked.append(request)
        said = self.answers.get(getattr(request, "task", ""), self.default)
        if callable(said):
            said = said(request)
        return _reply(*said)

    def resolve(self, *a, **k):
        return SimpleNamespace(to_dict=lambda: {})

    def check_availability(self, *a, **k):
        return SimpleNamespace(available=True, to_dict=lambda: {}, state=None)


# -- 1. step one and the mark of how far the summaries got ----------------------------------

class StepOneRecordsAFailedStretchAndMovesPastItTests(unittest.TestCase):
    """The user, 2026-11-07: never ask the same thing again the same way."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.beat = self.app.heartbeat
        self.app.config.set("heartbeat_interval_seconds", 900)
        self.mark = (utcnow() - timedelta(minutes=28)).isoformat()
        self.app.config.set(beat.SUMMARISED_UNTIL, self.mark, internal=True)
        self.beat._began_at = utcnow() - timedelta(minutes=15)
        self.app.raw_store.add_event(ListenerEvent(
            event_type="screen.text", source="screen", timestamp=utcnow() - timedelta(minutes=5),
            application="Code.exe", data={"text": "Orchard survey: the tree counts"}))

    def _run(self, step_one):
        self.beat.models = _Models({"heartbeat:step_state": step_one},
                                   default=('{"notifications": []}', "end_turn"))
        return self.beat.run_once(trigger="manual_debug")

    def _moved(self):
        moved = beat._as_utc(self.app.config.get(beat.SUMMARISED_UNTIL))
        return abs((utcnow() - moved).total_seconds()) < 30

    def _step_one_prompts(self):
        # The system prompt too: the activity is at its end (the user, 2026-11-11).
        return [json.dumps([one.system] + [m.get("content") for m in one.messages], default=str)
                for one in self.beat.models.asked if one.task == "heartbeat:step_state"]

    def test_an_answer_not_whole_writes_nothing_is_recorded_and_moved_past(self) -> None:
        for name, said in NOT_WHOLE.items():
            with self.subTest(name):
                self.app.config.set(beat.SUMMARISED_UNTIL, self.mark, internal=True)
                before = len(self.app.config.get(beat.STATE_FAILED, None) or [])
                with self.assertLogs("personalized_agent.heartbeat.core.heartbeat", "WARNING"):
                    report = self._run(said)
                self.assertTrue(self._moved(), "moved past the failed stretch")
                self.assertTrue(report["states_failed"]["why"])
                self.assertEqual(report["states_failed"]["until"],
                                 self.app.config.get(beat.SUMMARISED_UNTIL))
                kept = self.app.config.get(beat.STATE_FAILED, None)
                self.assertEqual(len(kept), before + 1)
                self.assertIn({"step": "step_state", "why": report["states_failed"]["why"]},
                              report["failed"])
                step = next(one for one in report["steps"] if one["id"] == "step_state")
                self.assertTrue(step["not_taken"])
                self.assertNotIn("states_written", report)

    def test_not_asked_again_the_same_way(self) -> None:
        self._run(("", "end_turn"))
        self.assertTrue(any("the tree counts" in one for one in self._step_one_prompts()))
        self._run(('{"states": []}', "end_turn"))
        self.assertFalse(any("the tree counts" in one for one in self._step_one_prompts()),
                         "the next review reads new work, not the failed stretch")

    def test_an_answer_without_states_is_not_whole(self) -> None:
        report = self._run(('{"state_analysis": "The user is surveying an orchard."}', "end_turn"))
        self.assertIn("states_failed", report)

    def test_an_idle_stretch_moves_on_and_is_no_failure(self) -> None:
        report = self._run(('{"states": []}', "end_turn"))
        self.assertNotIn("states_failed", report)
        self.assertTrue(self._moved())
        self.assertFalse(self.app.config.get(beat.STATE_FAILED, None))

    def test_every_round_spent_asking_for_more_is_a_failure(self) -> None:
        call = SimpleNamespace(id="c1", name="search_records", arguments={"words": ["orchard"]})
        models = _Models({"heartbeat:step_state": ("Let me look further.", "tool_use")},
                         default=('{"notifications": []}', "end_turn"))
        real = models.invoke

        def invoke(request, *a, **k):
            reply = real(request, *a, **k)
            if request.task == "heartbeat:step_state":
                reply.tool_calls = [call]
            return reply

        models.invoke = invoke
        self.beat.models = models
        self.app.config.set("heartbeat_state_max_rounds", 2)
        report = self.beat.run_once(trigger="manual_debug")
        self.assertIn("states_failed", report)
        self.assertTrue(self._moved())


class AStepNotAnsweredWholeIsAskedAgainInHalvesTests(unittest.TestCase):
    """The user, 2026-11-07: "失败之后分段问重做, 如果还解决不了的标为失败" - asked again shorter,
    once; what is still not whole is the failed part."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.beat = self.app.heartbeat
        self.app.config.set("heartbeat_interval_seconds", 900)
        self.app.config.set(beat.SUMMARISED_UNTIL,
                            (utcnow() - timedelta(minutes=28)).isoformat(), internal=True)
        self.beat._began_at = utcnow() - timedelta(minutes=15)
        for minutes, application, text in ((20, "EXCEL.EXE", "the barn ledger"),
                                           (5, "Code.exe", "the tree counts")):
            self.app.raw_store.add_event(ListenerEvent(
                event_type="screen.text", source="screen",
                timestamp=utcnow() - timedelta(minutes=minutes),
                application=application, data={"text": text}))

    @staticmethod
    def _said(request):
        # The system prompt too: the activity is at its end (the user, 2026-11-11).
        return json.dumps([request.system] + [m.get("content") for m in request.messages],
                          default=str)

    def _step_one(self, second_half):
        def answer(request):
            text = self._said(request)
            if "the barn ledger" in text and "the tree counts" in text:
                return ('{"states": [{"title": "Orchard', "end_turn")
            if "the barn ledger" in text:
                return (json.dumps({"states": [{"title": "Barn ledger", "detail": "d"}]}),
                        "end_turn")
            return second_half
        return answer

    def _run(self, step_one):
        self.beat.models = _Models({"heartbeat:step_state": step_one},
                                   default=('{}', "end_turn"))
        return self.beat.run_once(trigger="manual_debug")

    def _asked(self, task):
        return [self._said(one) for one in self.beat.models.asked if one.task == task]

    def test_both_halves_answered_write_both_and_nothing_failed(self) -> None:
        report = self._run(self._step_one(
            (json.dumps({"states": [{"title": "Orchard survey", "detail": "d"}]}), "end_turn")))
        asked = self._asked("heartbeat:step_state")
        self.assertEqual(len(asked), 3, "the whole, then each half")
        self.assertTrue("the barn ledger" in asked[1] and "the tree counts" not in asked[1])
        self.assertTrue("the tree counts" in asked[2] and "the barn ledger" not in asked[2])
        titles = [one.get("title") for one in report.get("states_written") or []]
        self.assertIn("Barn ledger", titles)
        self.assertIn("Orchard survey", titles)
        self.assertNotIn("states_failed", report)
        self.assertFalse(self.app.config.get(beat.STATE_FAILED, None))
        step = next(one for one in report["steps"] if one["id"] == "step_state")
        self.assertEqual(len(step["halves"]), 2)

    def test_a_half_still_not_whole_is_the_part_that_failed(self) -> None:
        with self.assertLogs("personalized_agent.heartbeat.core.heartbeat", "WARNING"):
            report = self._run(self._step_one(('{"states": [{"title": "Orch', "max_tokens")))
        self.assertEqual(len(self._asked("heartbeat:step_state")), 3, "asked once in halves")
        titles = [one.get("title") for one in report.get("states_written") or []]
        self.assertEqual(titles, ["Barn ledger"])
        failed = report["states_failed_parts"]
        self.assertEqual(len(failed), 1)
        halves = next(one for one in report["steps"] if one["id"] == "step_state")["halves"]
        self.assertEqual(failed[0]["from"], halves[1]["from"])
        self.assertEqual(failed[0]["until"], halves[1]["until"])
        self.assertEqual(len(self.app.config.get(beat.STATE_FAILED, None)), 1)

    def test_neither_half_whole_is_the_whole_stretch_failed(self) -> None:
        def cut(request):
            return ('{"states": [{"title": "Orch', "max_tokens")
        with self.assertLogs("personalized_agent.heartbeat.core.heartbeat", "WARNING"):
            report = self._run(cut)
        self.assertEqual(len(self._asked("heartbeat:step_state")), 3)
        self.assertNotIn("states_written", report)
        self.assertTrue(report["states_failed"]["why"])

class TheSameNotificationCheckTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.beat = self.agent.app.heartbeat

    def test_a_check_cut_off_is_no_verdict_and_is_logged(self) -> None:
        self.beat.models = _Models({"heartbeat:same_notification": (
            '{"same_as": "", "create_anyway": false, "why": "a different', "end_turn")})
        alike = [SimpleNamespace(id="task_1", title="Send the orchard counts",
                                 description="Due Friday.", scheduled_at=utcnow(),
                                 task_payload={})]
        with self.assertLogs("personalized_agent.heartbeat.core.heartbeat", "WARNING"):
            check = self.beat._is_it_the_same(
                {"type": "reminder", "title": "Send the orchard counts", "message": "Friday."},
                utcnow(), alike, None)
        self.assertFalse(check["create"])
        self.assertIn("could not be read", check["why"])
        self.assertEqual(len(self.beat.models.asked), 1, "not asked again")

    def test_a_check_not_whole_is_asked_again_against_the_closest_half(self) -> None:
        answers = iter([('{"same_as": "", "why": "a diff', "max_tokens"),
                        ('{"same_as": "task_1", "create_anyway": false, "why": "the same"}',
                         "end_turn")])
        self.beat.models = _Models({"heartbeat:same_notification": lambda request: next(answers)})
        alike = [SimpleNamespace(id="task_2", title="Water the orchard rows",
                                 description="Weekend.", scheduled_at=utcnow(), task_payload={}),
                 SimpleNamespace(id="task_1", title="Send the orchard counts",
                                 description="Due Friday.", scheduled_at=utcnow(),
                                 task_payload={})]
        check = self.beat._is_it_the_same(
            {"type": "reminder", "title": "Send the orchard counts", "message": "Due Friday."},
            utcnow(), alike, None)
        self.assertEqual(len(self.beat.models.asked), 2, "asked again, once")
        again = self.beat.models.asked[1].messages[0]["content"]
        self.assertIn("task_1", again)
        self.assertNotIn("task_2", again, "only the closest half")
        self.assertEqual(check["same_as"], "task_1")
        self.assertFalse(check["create"])
        self.assertEqual(check["asked_again"]["alike"], ["task_1"])


# -- 2. the triggers - deleted with them, 2026-12-15 ------------------------------------------

# -- 3. the notification lessons - deleted with the lessons engine, 2026-12-21 ----------------

# -- 4. the state heartbeat ----------------------------------------------------------------------

# -- 5. the plan of what is left -------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main()
