"""What a token pause held, resumed once the room comes back (the user, 2026-11-23: "你之前pause了之后，有token了要resume之前
pause的activity"). models/usage_budget.py records and notices; models/usage_resume.py resumes, each feature by its own
"now" path (app.py `_resumers`). Everything here is made up; no model is asked."""

from __future__ import annotations

import json
import time
import unittest
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.models import usage_budget
from personalized_agent.models.usage_budget import HELD_KEY, RESUMED_SHOWN_SECONDS, UsageBudget
from personalized_agent.models.usage_resume import ResumeQueue, feature_of, plan_of

HOUR = 3600


def _five(share: float, gone: float = 0.1) -> dict:
    """The client's word on the 5-hour window alone: `share` used, `gone` of its time gone - early in it, where the
    whole share is kept for the user (the kept share grows smaller as a window runs out - 2026-12-01)."""
    resets = int(time.time() + (1 - gone) * 5 * HOUR)
    return {"status": "allowed", "rateLimitType": "five_hour",
            "unifiedWindows": {"five_hour": {"utilization": share, "resetsAt": resets, "status": "allowed"}}}


PAUSE, SAVE, NORMAL = 0.75, 0.6, 0.1          # keep_for_me 30, a tenth gone: PAUSE from 73%; SAVE by the pace


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.budget = self.app.usage_budget
        self.app.config.set("usage_keep_for_me", 30)
        # What the bus tells the application's queue is not resumed for real here: the told kept, nothing run.
        self.app.usage_resume.resumers = {}
        self.told = []
        self.app.bus.subscribe("usage.resumed", lambda _topic, said: self.told.append(said))

    def level(self, share: float, budget: UsageBudget = None) -> str:
        budget = budget or self.budget
        # SAVE ONLY BY THE PACE (2026-12-01): its share with a third of the window gone - faster than the time goes
        budget.rate_limit(_five(share, 0.3 if share == SAVE else 0.1))
        return budget.level()

    def kept(self) -> dict:
        row = self.app.db.query_one("SELECT value FROM kv WHERE key = ?", (HELD_KEY,))
        return json.loads(row["value"]) if row else {}


class RecordedAndNoticedTests(_Base):
    def test_a_held_call_is_recorded_with_its_module(self) -> None:
        self.assertEqual(self.level(PAUSE), "pause")
        self.assertIn("background", self.budget.check("work_session"))
        one = self.kept()["work_session"]
        self.assertEqual((one["module"], one["tier"], one["level"], one["count"]),
                         ("work_sessions", "background", "pause", 1))
        self.assertTrue(one["first"] and one["last"])
        # Held again within the minute: counted, not written again yet (no write more than once a minute a task).
        self.budget.check("work_session")
        self.assertEqual(self.kept()["work_session"]["count"], 1)
        self.assertEqual(self.budget.held_record()["work_session"]["count"], 2)
        # What goes is not recorded; what is only asked (models/manager.py `held`) neither.
        self.assertEqual(self.budget.check("agent_instruction"), "")
        self.assertIn("optional", self.budget.check("play_world_grow", record=False))
        self.assertNotIn("agent_instruction", self.kept())
        self.assertNotIn("play_world_grow", self.kept())

    def test_a_call_made_for_a_module_is_recorded_as_its(self) -> None:
        from personalized_agent.common.observability import started
        from personalized_agent.models.base import ModelRequest
        from personalized_agent.models.manager import ModelUnavailable
        usage_budget.BUDGET = self.budget
        self.level(PAUSE)
        resolved = mock.Mock(provider_id="claude_code", is_override=True)
        with mock.patch.object(self.app.models, "resolve", return_value=resolved), started.on_behalf("work_sessions"):
            with self.assertRaises(ModelUnavailable):
                self.app.models.invoke(ModelRequest(messages=[{"role": "user", "content": "x"}],
                                                    task="work_quality_check"), role="primary")
        self.assertEqual(self.kept()["work_quality_check"]["module"], "work_sessions")

    def test_pause_to_normal_tells_once_with_the_held_modules_and_clears_the_record(self) -> None:
        self.level(PAUSE)
        self.budget.check("work_session")
        self.budget.check("play_world_grow")
        self.assertEqual(self.level(NORMAL), "normal")
        said = self.budget.look(force=True)
        self.assertEqual(said["tasks"], ["play_world_grow", "work_session"])
        self.assertEqual(said["modules"], ["play_world", "work_sessions"])
        self.assertEqual((said["was"], said["level"]), ("pause", "normal"))
        self.assertEqual(len(self.told), 1)
        self.assertEqual(self.kept(), {})
        self.assertEqual(self.budget.held_record(), {})
        self.assertIsNone(self.budget.look(force=True))
        self.assertEqual(len(self.told), 1, "told once")

    def test_save_to_normal_resumes_only_what_save_held(self) -> None:
        self.assertEqual(self.level(SAVE), "save")
        self.assertEqual(self.budget.check("work_session"), "", "background goes at SAVE")
        self.assertIn("optional", self.budget.check("question_agent_look"))
        self.level(NORMAL)
        self.assertEqual(self.budget.look(force=True)["tasks"], ["question_agent_look"])

    def test_pause_to_save_lets_the_background_go_and_keeps_the_optional(self) -> None:
        self.level(PAUSE)
        self.budget.check("work_session")
        self.budget.check("play_world_grow")
        self.assertEqual(self.level(SAVE), "save")
        self.assertEqual(self.budget.look(force=True)["tasks"], ["work_session"])
        self.assertEqual(list(self.kept()), ["play_world_grow"])

    def test_a_level_still_at_pause_resumes_nothing(self) -> None:
        self.level(PAUSE)
        self.budget.check("work_session")
        self.assertEqual(self.level(PAUSE + 0.05), "pause")
        self.assertIsNone(self.budget.look(force=True))
        self.assertEqual(self.told, [])
        self.assertIn("work_session", self.kept())

    def test_once_a_minute_at_most(self) -> None:
        self.level(PAUSE)
        self.budget.check("work_session")
        self.level(NORMAL)
        self.budget._looked = time.time()
        self.assertIsNone(self.budget.look(), "looked less than a minute ago")
        self.assertIsNotNone(self.budget.look(now=time.time() + 61))

    def test_after_a_restart_the_record_left_is_resumed_when_allowed(self) -> None:
        self.level(PAUSE)
        self.budget.check("learning_read")
        self.budget.check("work_small_batch")
        again = UsageBudget(self.app.db, self.app.config)         # the application started again
        self.assertEqual(again.level(), "pause")
        self.assertIsNone(again.look(force=True))
        self.level(NORMAL, again)
        said = again.look(force=True)
        self.assertEqual(said["tasks"], ["learning_read", "work_small_batch"])
        self.assertEqual(said["modules"], ["learning", "work_sessions"])

    def test_the_size_is_capped(self) -> None:
        self.level(PAUSE)
        for n in range(usage_budget.HELD_MOST + 20):
            self.budget.check(f"work_session_{n:03d}")
        self.assertLessEqual(len(self.kept()), usage_budget.HELD_MOST)


class _Recorder:
    """A budget's part the queue uses, as a fake."""

    def __init__(self, level: str = "normal") -> None:
        self.now, self.again, self.names = level, {}, []

    def level(self) -> str:
        return self.now

    def hold_again(self, held: dict) -> None:
        self.again.update(held)

    def mark_resumed(self, names) -> None:
        self.names.append(list(names))


def _held(*tasks: str) -> dict:
    from personalized_agent.common import modules
    return {"held": {task: {"module": modules.module_of(task), "count": 1, "level": "pause"} for task in tasks}}


class TheQueueTests(unittest.TestCase):
    def test_each_feature_once_in_order_the_rest_left(self) -> None:
        ran = []
        budget = _Recorder()
        queue = ResumeQueue(budget, {name: (lambda held, name=name: ran.append((name, sorted(held))) or {})
                                     for name in ("state_heartbeat", "work_stage", "play_world", "learning")})
        queue.threaded = False
        queued = queue.resumed(_held("play_world_grow", "play_world_room:grown", "work_session", "work_small_batch",
                                     "state_heartbeat", "learning_read", "lessons_work", "heartbeat:step_state",
                                     "judgment_look", "work_quality_check", "newspaper"))
        self.assertEqual(queued, ["state_heartbeat", "work_stage", "learning", "play_world"])
        self.assertEqual(ran, [("state_heartbeat", ["state_heartbeat"]),
                               ("work_stage", ["work_session", "work_small_batch"]),
                               ("learning", ["learning_read", "lessons_work"]),
                               ("play_world", ["play_world_grow", "play_world_room:grown"])])
        self.assertEqual(budget.names, [["State heartbeat", "Work sessions", "Learning from your work and feedback",
                                         "Play"]])

    def test_what_is_left_to_its_own_clock(self) -> None:
        for task in ("heartbeat:step_state", "judgment_look", "work_quality_check", "scheduled_task", "newspaper",
                     "lessons_package", "chat_digest", "information_queue_judge", "brief the user"):
            self.assertEqual(feature_of(task), "", task)
        plan, left = plan_of(_held("judgment_look", "work_session")["held"])
        self.assertEqual([one for one, _tasks in plan], ["work_stage"])
        self.assertIn("judgment_look", left)

    def test_the_queue_stops_what_the_level_holds_again(self) -> None:
        ran = []
        budget = _Recorder()

        def heartbeat(_held):
            ran.append("state_heartbeat")
            budget.now = "pause"                  # a fresh pause while it runs
        queue = ResumeQueue(budget, {"state_heartbeat": heartbeat, "notification_model": lambda _h: ran.append("notify"),
                                     "work_stage": lambda _h: ran.append("work"),
                                     "play_world": lambda _h: ran.append("play")})
        queue.threaded = False
        queue.resumed(_held("state_heartbeat", "notify_model", "work_session", "play_world_grow"))
        self.assertEqual(ran, ["state_heartbeat", "notify"], "important goes at pause; the rest waits")
        self.assertEqual(sorted(budget.again), ["play_world_grow", "work_session"])

    def test_the_work_stage_is_not_run_again_behind_the_pictures_round(self) -> None:
        ran = []
        queue = ResumeQueue(_Recorder(), {"project_pictures": lambda _h: ran.append("pictures") or {"projects": []},
                                          "work_stage": lambda _h: ran.append("work")})
        queue.threaded = False
        queue.resumed(_held("project_picture", "work_session"))
        self.assertEqual(ran, ["pictures"])
        ran.clear()
        queue = ResumeQueue(_Recorder(), {"project_pictures": lambda _h: ran.append("pictures") or {"skipped": "going"},
                                          "work_stage": lambda _h: ran.append("work")})
        queue.threaded = False
        queue.resumed(_held("project_picture", "work_session"))
        self.assertEqual(ran, ["pictures", "work"], "a round that did not go sets nothing going behind it")


class EachFeaturesOwnPathTests(unittest.TestCase):
    """app.py `_resumers`: each feature's own run-now path - patched, nothing run for real."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def _resume(self, *tasks: str) -> ResumeQueue:
        queue = ResumeQueue(self.app.usage_budget, self.app._resumers())
        queue.threaded = False
        queue.resumed(_held(*tasks))
        return queue

    def test_each_wired_feature_calls_its_own_now_path(self) -> None:
        app = self.app
        app.config.set("module_connections_enabled", True)
        app.config.set("side_conversation_id", app.conversations.create(title="Side panel"), internal=True)
        summaries = mock.Mock()
        app.notify_model.summaries = summaries
        # v4-light (2026-11-25): no grouping and no pictures - their kinds held resume nothing.
        with mock.patch.object(app.work_stage, "run_round", return_value={}) as stage, \
                mock.patch.object(app.notify_model, "run_batch", return_value={}) as batch, \
                mock.patch.object(app.society_checker, "again_now", return_value={}) as checker, \
                mock.patch.object(app.list_groups, "look_again") as grouping, \
                mock.patch.object(app.connections_round, "start", return_value=True) as contacts, \
                mock.patch.object(app.linking, "run", return_value={}) as linking, \
                mock.patch.object(app.linking, "look", return_value={}) as linking_look, \
                mock.patch.object(app.chat_writes, "catch_up", return_value=[{}]) as catch_up, \
                mock.patch.object(app.talk_style, "maybe_read") as style, \
                mock.patch.object(app.learning, "running", return_value=False), \
                mock.patch.object(app.learning, "open_update", return_value=None), \
                mock.patch.object(app.learning, "update_now", return_value={}) as learning, \
                mock.patch.object(app.question_agent, "held_back", return_value=""), \
                mock.patch.object(app.question_agent, "run", return_value={}) as question, \
                mock.patch.object(app.play_world, "grow", return_value={}) as play:
            queue = self._resume("state_heartbeat", "project_picture", "work_session", "notify_model",
                                 "society_checker_summary", "list_grouping", "connections",
                                 "hang activity on its matters", "chat_after_answer", "chat_steps_fold", "talk_style",
                                 "learning_read", "judgment_morning_news", "question_agent_look", "play_world_grow",
                                 "heartbeat:step_state", "judgment_look")
        for patched in (stage, batch, checker, grouping, contacts,
                        style, question, play, summaries.recommendations_again):
            self.assertEqual(patched.call_count, 1, patched)
        # THE CHAT'S, NOTHING (2026-12-08): no call after its answers, no background summary - nothing held to catch up.
        catch_up.assert_not_called()
        # THE ACTIVITY HUNG ON ITS MATTERS, OFF (the user, 2026-11-27): its held calls resume nothing.
        self.assertEqual((linking.call_count, linking_look.call_count), (0, 0))
        learning.assert_called_once_with(by="schedule")
        self.assertFalse([one for one in queue.done if one.get("error")], queue.done)

    def test_no_pictures_to_resume_in_v4_light(self) -> None:
        with mock.patch.object(self.app.work_stage, "run_round") as stage:
            queue = self._resume("project_picture")
        stage.assert_not_called()
        self.assertFalse([one for one in queue.done if one.get("error")], queue.done)

    def test_an_open_learning_update_is_carried_on(self) -> None:
        with mock.patch.object(self.app.learning, "running", return_value=False), \
                mock.patch.object(self.app.learning, "open_update", return_value={"id": "u1"}), \
                mock.patch.object(self.app.learning, "look") as look, \
                mock.patch.object(self.app.learning, "update_now") as update:
            self._resume("learning_reasons")
        look.assert_called_once_with()
        update.assert_not_called()

    def test_the_room_back_is_told_to_the_queue_on_the_bus(self) -> None:
        with mock.patch.object(self.app.usage_resume, "resumed") as resumed:
            self.app.bus.publish("usage.resumed", {"held": {}})
        resumed.assert_called_once()
        self.assertEqual(self.app.activity.after_look, self.app.usage_budget.look)


class TheMorningRecommendationsTests(unittest.TestCase):
    def _summaries(self, kept: dict):
        from personalized_agent.agent.notify_model.summaries import DaySummaries
        recommendations = mock.Mock()
        recommendations._kept.return_value = kept
        model = mock.Mock()
        from datetime import datetime, timezone
        summaries = DaySummaries(model, signals=lambda: {"day": "2026-11-23"}, send=lambda *a, **k: None,
                                 recommendations=recommendations, clock=lambda: datetime.now(timezone.utc))
        return summaries, recommendations

    def test_held_today_made_now(self) -> None:
        summaries, recommendations = self._summaries({"day": "2026-11-23", "how": "not written"})
        summaries.recommendations_again()
        recommendations.after_morning.assert_called_once()
        self.assertEqual(recommendations.after_morning.call_args[0][0], "2026-11-23")

    def test_said_already_or_another_day_not_again(self) -> None:
        for kept in ({"day": "2026-11-23", "how": "said"}, {"day": "2026-11-22", "how": "not written"}):
            summaries, recommendations = self._summaries(kept)
            self.assertIn("skipped", summaries.recommendations_again())
            recommendations.after_morning.assert_not_called()


class TheTokenLineTests(_Base):
    def test_it_says_resuming_and_then_goes(self) -> None:
        queue = ResumeQueue(self.budget, {"work_stage": lambda _held: {}})
        queue.threaded = False
        queue.resumed(_held("work_session"))
        shown = self.budget.status()["resumed"]
        self.assertEqual(shown["features"], ["Work sessions"])
        # SAID AT ONCE, in the moment it is marked - whichever way its time is rounded (GitHub's run, 2026-12-10).
        moment = 1796957130.49010755
        self.budget.mark_resumed(["Work sessions"], now=moment)
        for early in (0, 0.000001):
            self.assertEqual(self.budget.resumed(now=moment - early)["features"], ["Work sessions"])
        self.budget.mark_resumed(["Work sessions"])
        self.assertEqual(self.budget.resumed(now=time.time() + RESUMED_SHOWN_SECONDS + 5), {})
        page = (support.ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("said.resumed", page)
        self.assertIn('"Resuming: {0}"', page)
        zh = json.loads((support.ROOT / "personalized_agent" / "api" / "web" / "lang" / "zh.json")
                        .read_text(encoding="utf-8"))
        for words in ("Back to normal", "Resuming: {0}", "The activity hung on its matters", "Work sessions"):
            self.assertIn(words, zh)

    def test_nothing_resumed_nothing_said(self) -> None:
        self.assertEqual(self.budget.status()["resumed"], {})


if __name__ == "__main__":
    unittest.main()
