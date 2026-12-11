"""The subscription's room kept (the user, 2026-11-22: "订阅用量方案开始做" - "不要让用户自己选套餐，不是根据5h, weekly limit
dynamical adjust吗"). Everything here is made up."""

from __future__ import annotations

import json
import time
import unittest
from datetime import datetime
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.models import usage_budget
from personalized_agent.models.usage_budget import UsageBudget, _reset_time, tier_of

HOUR = 3600


def _said(five=None, week=None, five_gone=0.5, week_gone=0.5, status="allowed"):
    """A rate_limit_event's info as the client sends it: each window's utilization (0-1) and its reset."""
    now = time.time()
    windows = {}
    if five is not None:
        windows["five_hour"] = {"utilization": five, "resetsAt": int(now + (1 - five_gone) * 5 * HOUR), "status": status}
    if week is not None:
        windows["seven_day"] = {"utilization": week, "resetsAt": int(now + (1 - week_gone) * 7 * 24 * HOUR),
                                "status": status}
    return {"status": status, "rateLimitType": "five_hour", "unifiedWindows": windows}


class UsageBudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.budget = self.app.usage_budget
        self.app.config.set("usage_keep_for_me", 30)          # PAUSE at 70% of a window, SAVE from 52.5%

    def test_calls_by_how_much_they_matter(self) -> None:
        self.assertEqual(tier_of("agent_instruction"), "foreground")
        self.assertEqual(tier_of("check a deadline's thing is done already"), "important")
        self.assertEqual(tier_of("project_round_review"), "important")
        self.assertEqual(tier_of("newspaper"), "optional")
        self.assertEqual(tier_of("judge whether to brief"), "optional")
        self.assertEqual(tier_of("list grouping"), "background")
        # 2026-11-22: "heartbeat 的每步都是重要（包括stateheartbeat)".
        for task in ("heartbeat:step_state", "heartbeat:step_people", "heartbeat:step_notify", "heartbeat:step_monitor",
                     "heartbeat:same_notification", "state_heartbeat", "state_heartbeat_english"):
            self.assertEqual(tier_of(task), "important", task)

    def test_the_reset_time_read_from_the_clients_sentence(self) -> None:
        now = datetime(2026, 11, 22, 14, 0).astimezone()
        at = _reset_time("3:45pm (Europe/Lisbon)", now).astimezone()
        self.assertEqual((at.hour, at.minute, at.day), (15, 45, 22))
        monday = _reset_time("Mon 12:00am", now).astimezone()
        self.assertEqual((monday.weekday(), monday.hour), (0, 0))

    def test_nothing_said_yet_nothing_held_and_no_plan_asked(self) -> None:
        self.assertEqual(self.budget.level(), "normal")
        self.assertEqual(self.budget.check("newspaper"), "")
        self.assertFalse(self.budget.status()["known"])
        self.assertNotIn("plan", self.budget.status())

    def test_paced_by_the_windows_as_the_client_says_them(self) -> None:
        self.budget.rate_limit(_said(five=0.3, week=0.2, five_gone=0.6))
        self.assertEqual(self.budget.level(), "normal")
        # WHAT IS KEPT FOR THE USER AS MUCH AS THE TIME LEFT NEEDS (2026-12-01): 60% used with half an hour of the five
        # left - normal; the same early in it - saving.
        self.budget.rate_limit(_said(five=0.6, week=0.2, five_gone=0.9))
        self.assertEqual(self.budget.level(), "normal", "its reset close: little kept, nothing held")
        self.budget.rate_limit(_said(five=0.6, week=0.2, five_gone=0.3))   # 30% kept x 0.7 left: past 59%
        self.assertEqual(self.budget.level(), "save")
        self.assertIn("optional", self.budget.check("newspaper"))
        self.assertEqual(self.budget.check("list grouping"), "", "plain background still goes at SAVE")
        self.budget.rate_limit(_said(five=0.8, week=0.3, five_gone=0.3))
        self.assertEqual(self.budget.level(), "pause")
        self.assertIn("background", self.budget.check("list grouping"))
        self.assertEqual(self.budget.check("agenda_triage"), "", "what matters still goes")
        self.assertEqual(self.budget.check("agent_instruction"), "", "the user's own always goes")

    def test_a_window_used_faster_than_its_time_goes_saves_early(self) -> None:
        # The week a third used with a quarter of it gone: on as it is, past 70% before it resets.
        self.budget.rate_limit(_said(five=0.1, week=0.33, week_gone=0.25))
        self.assertEqual(self.budget.level(), "save")
        # The same share with half the week gone: in pace.
        self.budget.rate_limit(_said(five=0.1, week=0.33, week_gone=0.5))
        self.assertEqual(self.budget.level(), "normal")
        # At a window's very start, its pace is not read yet.
        self.budget.rate_limit(_said(five=0.15, week=0.33, five_gone=0.05, week_gone=0.5))
        self.assertEqual(self.budget.level(), "normal")

    def test_the_weekly_window_is_the_most_used_of_the_weekly_ones(self) -> None:
        info = _said(five=0.1, week=0.2)
        info["unifiedWindows"]["seven_day_opus"] = {"utilization": 0.9, "resetsAt": int(time.time() + 3 * 24 * HOUR)}
        self.budget.rate_limit(info)
        self.assertAlmostEqual(self.budget.share()["7d"], 0.9)
        self.assertEqual(self.budget.level(), "pause")

    def test_a_reset_window_is_known_no_more(self) -> None:
        self.budget.rate_limit(_said(five=0.9, five_gone=0.5))
        self.assertEqual(self.budget.level(), "pause")
        later = time.time() + 3 * HOUR
        self.assertEqual(self.budget.windows(later), {})

    def test_kept_over_a_restart(self) -> None:
        self.budget.rate_limit(_said(five=0.75))
        again = UsageBudget(self.app.db, self.app.config)
        self.assertAlmostEqual(again.share()["5h"], 0.75)

    def test_a_limit_hit_closes_till_it_resets(self) -> None:
        self.budget.limit_hit("You've hit your session limit · resets 11:50pm (Europe/Lisbon)")
        self.assertEqual(self.budget.level(), "blocked")
        self.assertIn("until", self.budget.check("agenda_triage"))
        self.assertEqual(self.budget.check("chat_fast"), "")
        self.assertEqual(self.budget.share()["5h"], 1.0)

    def test_the_clients_event_line_is_read_from_its_stream(self) -> None:
        from personalized_agent.models.providers import claude_code_provider as cc
        usage_budget.BUDGET = self.budget
        line = json.dumps({"type": "rate_limit_event", "rate_limit_info": _said(five=0.9)})
        cc._result_of(line + "\n" + json.dumps({"type": "result", "result": "ok"}))
        self.assertEqual(self.budget.level(), "pause")
        line = json.dumps({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected",
                                                                           "resetsAt": 4102444800}})
        cc._result_of(line + "\n" + json.dumps({"type": "result", "result": "ok"}))
        self.assertEqual(self.budget.level(), "blocked")

    def test_a_held_call_is_refused_as_a_limit_is(self) -> None:
        from personalized_agent.models.base import ModelRequest
        from personalized_agent.models.manager import ModelUnavailable
        usage_budget.BUDGET = self.budget
        self.budget.limit_hit("You've hit your weekly limit · resets Mon 12:00am")
        resolved = mock.Mock(provider_id="claude_code", is_override=True)
        with mock.patch.object(self.app.models, "resolve", return_value=resolved):
            with self.assertRaises(ModelUnavailable):
                self.app.models.invoke(ModelRequest(messages=[{"role": "user", "content": "x"}], task="newspaper"),
                                       role="heartbeat")

    def test_the_settings_page_reads_and_sets_what_is_kept(self) -> None:
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)

        class Request(dict):
            def require(self, key):
                return self[key]
        said = routes[("POST", "/api/usage/budget")](Request(keep_for_me=40))
        self.assertEqual(said["keep_for_me"], 40)
        self.assertIn("level", routes[("GET", "/api/usage/budget")](Request()))
        page = (support.ROOT / "personalized_agent" / "api" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("usage-plan", page, "no plan to choose")


class _Weighed:
    """Any models of the tests' own, each call weighed first as the models' manager weighs it before it is made
    through Claude Code (`_held`): what would have gone and what would have been held, by task."""

    def __init__(self, inner, manager):
        self.inner, self.manager = inner, manager
        self.went, self.held = [], []

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def invoke(self, request, role=""):
        from personalized_agent.models.manager import _from_chat
        why = self.manager._held(request.task, [mock.Mock(provider_id="claude_code")], _from_chat(request))
        (self.held if why else self.went).append((request.task, request.system or ""))
        return self.inner.invoke(request, role)


class StartedFromTheChatTests(unittest.TestCase):
    """WHAT THE USER STARTS FROM THE CHAT IS FOREGROUND (the user, 2026-11-23: "是的，通过chat启动的事情，都算前台"): never held
    at save or pause - a run handed over from the chat, its every call, its checks and its reviewer; a summary document
    asked for; a chat turn's tools on the client's own threads. The chat's own background still waits."""

    def setUp(self) -> None:
        from personalized_agent.common.observability import started
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.addCleanup(started.clear)
        self.app = self.agent.app
        self.budget = self.app.usage_budget
        self.app.config.set("usage_keep_for_me", 30)
        usage_budget.BUDGET = self.budget
        self.budget.rate_limit(_said(five=0.8, week=0.3, five_gone=0.3))   # early in the five: 30% x 0.7 kept (2026-12-01)
        self.assertEqual(self.budget.level(), "pause")
        self.app.work.final_checks = True
        self.unit = {"id": "task-chat-tide", "name": "Tide notes", "kind": "task", "why": ""}

    def _run(self, models, **kw):
        self.app.work.models = models
        started = self.app.work.start(self.unit, "write the tide notes", **kw)
        self.assertNotIn("error", started, started)
        for _ in range(900):
            runs = self.app.work.runs(self.unit["id"])
            if runs and not runs[0]["alive"] and runs[0]["status"] != "running":
                return runs[0]
            time.sleep(0.1)
        self.fail("the run did not end")

    def _claude(self):
        return mock.patch.object(self.app.models, "resolve", return_value=mock.Mock(
            provider_id="claude_code", is_override=True, label="Claude Code"))

    def test_the_tiers(self) -> None:
        self.assertEqual(tier_of("work_quality_check"), "background")
        self.assertEqual(tier_of("work_quality_check", from_chat=True), "foreground")
        self.assertEqual(tier_of("lessons", from_chat=True), "foreground", "a chat draft's lessons")
        for task in ("chat_after_answer", "chat_steps_fold", "chat_steps_promote", "chat_digest"):
            self.assertEqual(tier_of(task, from_chat=True), "background", task)
        self.assertEqual(self.budget.check("work_privacy_check", True), "")
        self.assertIn("background", self.budget.check("work_privacy_check"))

    def test_a_run_handed_over_from_the_chat_goes_at_pause_its_checks_too(self) -> None:
        from test_final_checks import _Checked
        from test_work_quick import _Quick
        from personalized_agent.agent.work.runner import DONE
        models = _Weighed(_Checked(_Quick()), self.app.models)
        run = self._run(models, way="quick", from_chat=True)
        self.assertEqual(run["status"], DONE, run["log"][-6:])
        self.assertEqual(run["plan"].get("started_from"), "chat")
        went = {task for task, _ in models.went}
        # The quick way: its privacy check and its monitor.
        self.assertTrue({"work_run", "work_privacy_check", "work_monitor"} <= went, went)
        self.assertEqual(models.held, [])

    def test_the_same_run_not_from_the_chat_has_its_checks_held(self) -> None:
        from test_final_checks import _Checked
        from test_work_quick import _Quick
        models = _Weighed(_Checked(_Quick()), self.app.models)
        run = self._run(models, way="quick")
        self.assertNotIn("started_from", run["plan"])
        held = {task.split(":")[0] for task, _ in models.held}
        self.assertTrue({"work_privacy_check", "work_monitor"} <= held, held)
        self.assertNotIn("work_run", held, "the worker is foreground as before")

    def test_its_reviewer_goes_at_pause_too(self) -> None:
        from test_final_checks import _Checked
        from test_work_runs import _TwoAgents
        models = _Weighed(_Checked(_TwoAgents()), self.app.models)
        self._run(models, from_chat=True)
        self.assertTrue(any("You review a work agent" in system for _, system in models.went), "a reviewer asked")
        self.assertIn("work_quality_check", {task for task, _ in models.went}, "the full way's quality check")
        self.assertEqual(models.held, [])

    def test_a_chat_drafts_context_and_plan_from_the_chat(self) -> None:
        from personalized_agent.agent.work import delegate
        from personalized_agent.common.observability import started
        seen = []
        for source in ("chat", "delegate"):
            draft = self.app.drafts.create(text="Write the tide notes", source=source, collect=False)
            self.assertEqual(delegate.from_the_chat(draft), source == "chat")
            with mock.patch.object(self.app.drafts, "_collect_and_plan", lambda ident: seen.append(started.chat_now())):
                self.app.drafts.collect_and_plan(draft["id"])
        self.assertEqual(seen, [True, False])
        self.assertFalse(started.chat_now())

    def test_a_summary_document_asked_for_goes_at_pause(self) -> None:
        from personalized_agent.agent.chat_summary import summarise
        from personalized_agent.models.base import ModelResponse
        with self._claude(), mock.patch.object(self.app.models, "_invoke_one",
                                               return_value=ModelResponse(text="Tides\n\nHigh water at noon.")):
            said = summarise(self.app.models, ["High water is at noon."], style="plain")
        self.assertIn("High water at noon.", said["summary"])

    def test_the_chats_own_post_answer_write_still_waits_at_pause(self) -> None:
        from personalized_agent.agent import chat_writes
        from personalized_agent.common.observability import started
        from personalized_agent.models.base import ModelRequest
        from personalized_agent.models.manager import ModelUnavailable
        for task in (chat_writes.TASK, chat_writes.TASK_FOLD, chat_writes.TASK_PROMOTE):
            with self._claude(), started.from_chat():       # even on the chat's own thread
                with self.assertRaises(ModelUnavailable) as caught:
                    self.app.models.invoke(ModelRequest(messages=[{"role": "user", "content": "x"}], task=task))
            self.assertIn(usage_budget.HELD, caught.exception.availability.reason, task)

    def test_a_chat_turns_tools_are_from_the_chat_on_the_clients_own_threads(self) -> None:
        import threading
        from personalized_agent.common.observability import started
        from personalized_agent.models.base import ModelResponse, ToolSpec
        seen, asked = [], []
        self.app.agent.tools.add(ToolSpec("probe_room", "A probe for the test.", {"type": "object", "properties": {}}),
                                 lambda args: seen.append(started.chat_now()) or {"ok": True})

        def invoke(request, role="primary"):
            asked.append((request.task, started.started_from_chat(request)))
            if request.task == "agent_instruction" and not seen:
                # As the client's bridge runs a tool: on a thread of its own.
                worker = threading.Thread(target=lambda: request.tool_runner("probe_room", {}))
                worker.start()
                worker.join()
            return ModelResponse(text="Done.")
        self.app.models.invoke = invoke
        self.app.agent.handle_message("Probe the room, please.", None)
        self.assertEqual(seen, [True])
        self.assertIn(("agent_instruction", True), asked)
        self.assertFalse(started.chat_now(), "only while the turn is")

    def test_the_bars_lists_name_nothing_the_chat_starts(self) -> None:
        from personalized_agent.common import modules
        for level in ("save", "pause", "blocked"):
            waits = self.budget.waits(level)
            named = waits["all"] + waits["some"]
            for key in usage_budget.CHAT_STARTS:
                self.assertNotIn(modules.NAMES.get(key, key), named, (level, key))
        self.assertNotIn(modules.NAMES["manual_chat"], self.budget.waits("pause")["some"], "never named: the chat goes on (2026-11-23)")
        self.assertIn(modules.NAMES["manual_scheduled"], self.budget.waits("blocked")["all"], "by its own clock")


if __name__ == "__main__":
    unittest.main()
