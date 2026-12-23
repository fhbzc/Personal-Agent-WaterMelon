"""NOT ENOUGH TOKENS IS NOT "NO MODEL" (the user, 2026-11-22: "我刚刚是token不够的时候，claude一直在提醒我连不上。token不够的
时候和没有subscription处理的情况应该分开（包括play什么的暂停，也要让他知道是token不够而不是没有subscription)"; "pause的时候
sidebar上面可以有一个条显示当前token比较低，所以什么什么暂停（根据不同的level显示的内容不一样)").

The states apart, as the clients say them; the chat's words for each; no warning for a pause; what each level of the
subscription's room holds; the side panel's bar; Play's calls held. Everything here is made up."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.models import usage_budget
from personalized_agent.models.base import (PLAN, SIGN_IN, TOKENS, AvailabilityState, FailureClass,
                                            ModelAvailability, trouble_of)
from personalized_agent.models.manager import ModelUnavailable, ResolvedModel, switches

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"
WEB = ROOT / "api" / "web"
HOUR = 3600
SESSION = "You've hit your session limit · resets 11:50pm (Europe/Lisbon)"
HOLD = "held to keep the subscription's room (pause): a background call waits for the room to come back"


def _claude(said: str) -> ModelAvailability:
    from personalized_agent.models.providers.claude_code_provider import ClaudeCodeProvider
    envelope = json.dumps({"is_error": True, "result": said})
    done = subprocess.CompletedProcess(args=[], returncode=1, stdout=envelope, stderr="")
    with mock.patch.object(usage_budget, "BUDGET", None):        # the room of no real installation learned
        return ClaudeCodeProvider._translate(done, ClaudeCodeProvider._envelope(envelope))


def _codex(said: str) -> ModelAvailability:
    from personalized_agent.models.providers.codex_provider import CodexProvider
    return CodexProvider._translate(subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr=said))


def _refused(state: AvailabilityState, reason: str, failure=FailureClass.TEMPORARY, **more) -> ModelAvailability:
    return ModelAvailability(available=False, state=state, reason=reason, failure_class=failure, **more)


class TheStatesApartTests(unittest.TestCase):
    """Classification: a limit or the hold waits; no subscription is the user's; a sign-in as before."""

    def test_claude_codes_limits_wait_and_ask_nothing_of_the_user(self) -> None:
        for said in (SESSION, "You've hit your weekly limit · resets Sep 18 at 3am (America/Los_Angeles)",
                     "You've hit your limit · resets 11am (America/Chicago)",
                     "You're out of extra usage · resets 5:50pm (Asia/Calcutta)",
                     "Claude AI usage limit reached|1700000000", "Your usage limit has been reached",
                     # a limit that offers an upgrade beside is still a limit
                     "You've hit your limit · resets 3pm · /upgrade to increase your usage limit"):
            verdict = _claude(said)
            self.assertEqual(verdict.state, AvailabilityState.RATE_LIMITED, said)
            self.assertEqual(verdict.failure_class, FailureClass.TEMPORARY, said)
            self.assertFalse(verdict.requires_user_action(), said)
            self.assertEqual(trouble_of(verdict), TOKENS, said)

    def test_claude_codes_no_subscription_is_its_own_state(self) -> None:
        for said in ("Claude Max or Pro is required to connect to Claude Code",
                     "Your account does not have access to Claude Code. Please run /login.",
                     "Your organization does not have access to Claude. Please login again or contact your administrator.",
                     "This organization has been disabled.", "Credit balance is too low",
                     "Claude Code requires a subscription"):
            verdict = _claude(said)
            self.assertEqual(verdict.state, AvailabilityState.SUBSCRIPTION_REQUIRED, said)
            self.assertTrue(verdict.requires_user_action(), said)
            self.assertEqual(trouble_of(verdict), PLAN, said)

    def test_claude_codes_sign_in_as_before(self) -> None:
        for said in ("Invalid API key · Please run /login", "Not logged in · Please run /login",
                     "Failed to authenticate: OAuth session expired and could not be refreshed"):
            verdict = _claude(said)
            self.assertEqual(verdict.state, AvailabilityState.AUTHENTICATION_REQUIRED, said)
            self.assertEqual(trouble_of(verdict), SIGN_IN, said)

    def test_codexs_own_sentences(self) -> None:
        # codex-rs protocol/src/error.rs, as of 2026-11.
        limit = _codex("You’ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro), visit "
                       "https://chatgpt.com/settings/usage to purchase more credits or try again at 3:45 PM.")
        self.assertEqual((limit.state, limit.failure_class), (AvailabilityState.RATE_LIMITED, FailureClass.TEMPORARY))
        self.assertEqual(limit.rate_limit_status, "3:45 PM")
        free = _codex("You’ve hit your usage limit. Upgrade to Plus to continue using Codex "
                      "(https://chatgpt.com/explore/plus), or try again later.")
        self.assertEqual(free.state, AvailabilityState.RATE_LIMITED)
        for said in ("To use Codex with your ChatGPT plan, upgrade to Plus: https://chatgpt.com/explore/plus.",
                     "Quota exceeded. Check your plan and billing details.",
                     "Your workspace is out of credits. Add credits to continue.",
                     "You hit your spend cap set in your workspace. Increase your spend cap to continue.",
                     "Your API key has reached its spend limit."):
            self.assertEqual(_codex(said).state, AvailabilityState.SUBSCRIPTION_REQUIRED, said)
        self.assertEqual(_codex("Not logged in. Run codex login.").state, AvailabilityState.AUTHENTICATION_REQUIRED)

    def test_the_troubles_and_what_follows_from_them(self) -> None:
        plan = _refused(AvailabilityState.SUBSCRIPTION_REQUIRED, "no plan", FailureClass.USER_ACTION_REQUIRED)
        self.assertEqual(trouble_of(_refused(AvailabilityState.QUOTA_EXHAUSTED, "credit")), PLAN)
        self.assertEqual(trouble_of(_refused(AvailabilityState.MODEL_UNAVAILABLE, "not offered")), "")
        self.assertTrue(switches(plan), "the next model on the list answers meanwhile")
        from personalized_agent.agent.work.runner import MODEL_LIMIT, MODEL_YOURS, model_trouble
        resolved = ResolvedModel("primary", "claude_code", "opus", False)
        self.assertEqual(model_trouble(ModelUnavailable(resolved, plan)), MODEL_YOURS)
        self.assertEqual(model_trouble(ModelUnavailable(resolved, _claude("Your usage limit has been reached"))),
                         MODEL_LIMIT, "a run waits for the reset, not for the user")

    def test_a_plan_refusal_is_kept_for_the_panel_till_it_answers(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        models = agent.app.models
        # A model on the list (since 2026-12-16 none is there until one is chosen): the offline one, as a model.
        models.set_chain([{"provider": "offline", "model": "offline-1"}])
        first = models.chain()[0]
        models.plan_refused[first.label] = (time.time(), _refused(
            AvailabilityState.SUBSCRIPTION_REQUIRED, "Credit balance is too low", FailureClass.USER_ACTION_REQUIRED))
        said = models.plan_trouble()
        self.assertEqual((said["provider"], said["reason"]), (first.provider_id, "Credit balance is too low"))
        from personalized_agent.api.routes import build_routes
        attention = build_routes(agent.app)[("GET", "/api/models/attention")]({})
        self.assertEqual(attention["plan"]["reason"], "Credit balance is too low")
        from personalized_agent.models.base import ModelRequest
        models.invoke(ModelRequest(messages=[{"role": "user", "content": "hello"}]))     # the offline one answers
        if models.answered.get("primary") == first.label:
            self.assertIsNone(models.plan_trouble(), "gone once it answers")


class TheChatSaysWhichTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        usage_budget.BUDGET = self.app.usage_budget

    def _fails(self, availability: ModelAvailability, provider: str = "claude_code") -> str:
        def invoke(request, role="primary"):
            raise ModelUnavailable(ResolvedModel(role, provider, "opus", False), availability)
        self.app.models.invoke = invoke
        return self.app.agent.handle_message("hello")["answer"]

    def _titles(self):
        return [row["title"] for row in self.app.notifications.recent(50)]

    def test_a_usage_window_used_up_says_not_enough_tokens_and_when(self) -> None:
        answer = self._fails(_refused(AvailabilityState.RATE_LIMITED, SESSION, rate_limit_status="11:50pm (Europe/Lisbon)"))
        self.assertTrue(answer.startswith("Not enough tokens right now: the 5-hour limit is used up - back about "), answer)
        self.assertNotIn("configuration", answer)
        self.assertNotIn("Settings", answer)
        weekly = self._fails(_refused(AvailabilityState.RATE_LIMITED, "You've hit your weekly limit · resets Mon 12:00am"))
        self.assertTrue(weekly.startswith("Not enough tokens right now: the weekly limit is used up - back about "), weekly)
        bare = self._fails(_refused(AvailabilityState.RATE_LIMITED, "the provider is rate limiting this credential"))
        self.assertEqual(bare, "Not enough tokens right now: the usage limit is reached - it comes back by itself.")
        self.assertNotIn("Model unavailable", self._titles(), "no warning for a pause")

    def test_the_rooms_own_hold_says_so(self) -> None:
        self.app.usage_budget.rate_limit({"unifiedWindows": {"five_hour": {
            "utilization": 0.8, "resetsAt": int(time.time() + 2 * HOUR), "status": "allowed"}}})
        answer = self._fails(_refused(AvailabilityState.RATE_LIMITED, HOLD))
        self.assertTrue(answer.startswith("Not enough tokens right now: paused to keep the subscription's room - back "
                                          "about "), answer)
        self.assertNotIn("Model unavailable", self._titles())

    def test_in_the_display_language(self) -> None:
        self.app.config.set("display_language", "zh")
        answer = self._fails(_refused(AvailabilityState.RATE_LIMITED, SESSION))
        self.assertTrue(answer.startswith("现在 token 不够：5 小时额度用完了，大约 "), answer)
        plan = self._fails(_refused(AvailabilityState.SUBSCRIPTION_REQUIRED, "Credit balance is too low",
                                    FailureClass.USER_ACTION_REQUIRED))
        self.assertIn("套餐不包含", plan)
        self.assertIn("设置 > 通用 > 模型", plan)

    def test_no_subscription_says_so_and_where(self) -> None:
        answer = self._fails(_refused(AvailabilityState.SUBSCRIPTION_REQUIRED,
                                      "Claude Max or Pro is required to connect to Claude Code",
                                      FailureClass.USER_ACTION_REQUIRED))
        self.assertIn("Claude Code CLI says its plan does not include it, or there is no credit left", answer)
        self.assertIn("Claude Max or Pro is required", answer)
        self.assertIn("Settings > General > Models", answer)
        self.assertNotIn("Not enough tokens", answer)
        self.assertIn("Model unavailable", self._titles(), "the user's to mend: told")

    def test_a_sign_in_and_the_rest_as_before(self) -> None:
        answer = self._fails(_refused(AvailabilityState.AUTHENTICATION_REQUIRED, "Not logged in",
                                      FailureClass.USER_ACTION_REQUIRED))
        self.assertEqual(answer, "I cannot reason about this right now: the configured model is unavailable "
                                 "(Not logged in). Open Settings > General > Models to fix the configuration.")
        self.assertNotIn("Model unavailable", self._titles(), "the application asks for the sign-in itself")


class TheHeartbeatWarnsOnlyForTheUsersTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def _run(self, availability: ModelAvailability):
        resolved = self.app.models.resolve("heartbeat")

        def refuse(request, role=""):
            raise ModelUnavailable(resolved, availability)
        original = self.app.models.invoke
        self.app.models.invoke = refuse
        try:
            report = self.app.heartbeat.run_once(trigger="manual_debug")
        finally:
            self.app.models.invoke = original
        self.assertTrue(report.get("blocked"))
        return [row for row in self.app.notifications.recent(50) if row["title"] == "Heartbeat paused"]

    def test_no_warning_for_a_token_pause(self) -> None:
        with mock.patch.object(usage_budget, "BUDGET", None):
            self.assertEqual(self._run(_claude("Your usage limit has been reached")), [])
        self.assertEqual(self._run(_refused(AvailabilityState.RATE_LIMITED, HOLD)), [])

    def test_no_subscription_is_told_as_such(self) -> None:
        told = self._run(_refused(AvailabilityState.SUBSCRIPTION_REQUIRED, "Credit balance is too low",
                                  FailureClass.USER_ACTION_REQUIRED))
        self.assertEqual(len(told), 1)
        self.assertIn("no subscription", str(told[0].get("message") or told[0]))


class WhatEachLevelHoldsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.budget = self.app.usage_budget
        self.app.config.set("usage_keep_for_me", 30)          # PAUSE at 70% of a window, SAVE from 52.5%

    def _windows(self, five, week, five_left=2 * HOUR, week_left=3 * 24 * HOUR):
        now = time.time()
        self.budget.rate_limit({"unifiedWindows": {
            "five_hour": {"utilization": five, "resetsAt": int(now + five_left), "status": "allowed"},
            "seven_day": {"utilization": week, "resetsAt": int(now + week_left), "status": "allowed"}}})
        return now

    def test_the_lists_come_from_the_tiers_by_the_features_their_calls_are_in(self) -> None:
        from personalized_agent.common.modules import TASK_MODULE
        save, pause = self.budget.waits("save"), self.budget.waits("pause")
        self.assertEqual(save["tiers"], ["optional"])
        self.assertEqual(pause["tiers"], ["background", "optional"])
        # BY THE CLASSES OF THE NEW PIPELINE (common/modules.py CLASSES; the user, 2026-11-22, the redesign's
        # sections 39-40), each by its own name.
        # PLAY IN PART (its keepsakes are background work, held only from PAUSE - models/usage_budget.py BACKGROUND):
        # its growing waits at SAVE, its keepsakes go on.
        self.assertIn("Play", save["some"])
        self.assertIn("Play", pause["all"])
        self.assertIn("Question agent", save["all"])
        self.assertIn("Learning from your work and feedback", save["some"], "its lessons wait; its reading goes on")
        self.assertNotIn("Monitor (retired)", save["all"] + save["some"], "deleted with its calls (2026-11-23)")
        for named in ("Project pictures", "Work scheduler", "Notification model", "Main chat",
                      "Started by you: Work runs"):
            self.assertNotIn(named, save["all"] + save["some"], named)
        # NEVER NAMED (the user, 2026-11-23: "为什么retired也有，其次main chat不slow呀"): the bar says the chat and the
        # heartbeat go on - only their own housekeeping waits; nor anything retired.
        for level in ("save", "pause", "blocked"):
            said = self.budget.waits(level)
            for never in ("Main chat", "When to tell you (retired)"):
                self.assertNotIn(never, said["all"] + said["some"], (level, never))
            self.assertFalse([n for n in said["all"] + said["some"] if "(retired)" in n], level)
        self.assertIn("Work sessions", pause["some"], "an urgent session's run goes on")
        self.assertIn("Learning from your work and feedback", pause["all"])
        self.assertNotIn("Notification model", pause["all"] + pause["some"], "important: held only at a limit")
        for gone in ("Features taken out", "Other", "The day's plan (retired)"):
            self.assertNotIn(gone, save["all"] + save["some"] + pause["all"] + pause["some"],
                             "nothing taken out, nor what no longer runs by itself, is named")
        # Every name is a feature's own, never one made up for the bar.
        from personalized_agent.common import modules
        known = set(modules.NAMES.values()) | {name for _key, name in modules.MANUAL_GROUPS}
        for level in ("save", "pause", "blocked"):
            for name in self.budget.waits(level)["all"] + self.budget.waits(level)["some"]:
                self.assertIn(name, known, name)
        self.assertGreater(len(TASK_MODULE), 50)

    def test_a_feature_switched_off_is_not_named(self) -> None:
        self.assertIn("Play", self.budget.waits("save")["some"])
        self.app.config.set("module_play_world_enabled", False)
        said = self.budget.waits("save")
        self.assertNotIn("Play", said["all"] + said["some"])

    def test_each_level_says_its_window_and_when_it_comes_back(self) -> None:
        self.assertEqual(self.budget.standing(), {"level": "normal", "window": "", "back": None})
        now = self._windows(0.6, 0.2)
        said = self.budget.status()
        self.assertEqual((said["level"], said["window"]), ("save", "5h"))
        self.assertAlmostEqual(datetime.fromisoformat(said["back_at"]).timestamp(), now + 2 * HOUR, delta=2)
        self.assertEqual(set(said["levels"]), {"save", "pause", "blocked"})
        now = self._windows(0.3, 0.9)                 # 3 days of the week left: about 13% kept for the user
        said = self.budget.status()
        self.assertEqual((said["level"], said["window"]), ("pause", "7d"))
        self.assertAlmostEqual(datetime.fromisoformat(said["back_at"]).timestamp(), now + 3 * 24 * HOUR, delta=2)
        self.budget.limit_hit(SESSION)
        said = self.budget.status()
        self.assertEqual((said["level"], said["window"]), ("blocked", "5h"))
        self.assertEqual(said["back_at"][:16], self.budget._kv("usage.blocked_until")[:16])

    def test_a_refusal_read_as_a_token_pause(self) -> None:
        usage_budget.BUDGET = self.budget
        self._windows(0.8, 0.2)
        held = usage_budget.token_pause(_refused(AvailabilityState.RATE_LIMITED, HOLD))
        self.assertEqual((held["held"], held["level"], held["window"]), (True, "pause", "5h"))
        self.assertEqual(usage_budget.window_words(held), "paused to keep the subscription's room")
        limit = usage_budget.token_pause(_refused(AvailabilityState.RATE_LIMITED, SESSION))
        self.assertEqual((limit["held"], limit["window"]), (False, "5h"))
        self.assertIsNotNone(limit["back"])
        self.assertEqual(usage_budget.window_words(limit), "the 5-hour limit is used up")
        self.assertIsNone(usage_budget.token_pause(_refused(AvailabilityState.SUBSCRIPTION_REQUIRED, "no plan")))

    def test_the_time_said_on_this_computers_clock(self) -> None:
        now = datetime(2026, 11, 23, 9, 0).astimezone()
        self.assertEqual(usage_budget.said_time(now.replace(hour=15, minute=45), "en", now), "15:45")
        self.assertEqual(usage_budget.said_time(now + timedelta(days=1, hours=6), "zh", now)[:2], "周" "二")
        self.assertEqual(usage_budget.said_time(now + timedelta(days=10), "en", now)[:5], "12-03")
        self.assertEqual(usage_budget.said_time(None), "")

    def test_the_route_says_whether_it_holds_anything_here(self) -> None:
        from personalized_agent.api.routes import build_routes
        route = build_routes(self.app)[("GET", "/api/usage/budget")]
        said = route({})
        self.assertIn("applies", said)
        # No model on the list (since 2026-12-16 none until one is chosen): nothing held here.
        self.assertEqual(self.app.models.chain(), [])
        self.assertFalse(said["applies"])
        self.assertIn("levels", said)
        # Claude Code first: its plan's room is kept.
        self.app.models.set_chain([{"provider": "claude_code", "model": "opus"}])
        self.assertTrue(route({})["applies"])


def _node():
    return shutil.which("node")


def _run_js(source: str) -> str:
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "probe.js"
        script.write_text(source, encoding="utf-8")
        done = subprocess.run([_node(), str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return done.stdout


def _between(text: str, start: str, end: str) -> str:
    at = text.index(start)
    return text[at:text.index(end, at)]


class TheSidePanelsBarTests(unittest.TestCase):
    def test_the_solo_panel_does_not_hide_the_bars_at_its_top(self) -> None:
        """2026-11-23: in a token pause the side panel's top said nothing - `body.notes-solo > :not(...)` hid every
        direct child of the page not named in it, the bars (.side-macperm) among them."""
        import re
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        rule = re.search(r"body\.notes-solo > ((?::not\([^)]*\))+) \{ display: none !important; \}", css)
        self.assertIsNotNone(rule, "the solo panel's hiding rule")
        self.assertIn(":not(.side-macperm)", rule.group(1), "the top bars must stay out of the hiding rule")

    def test_a_thin_half_transparent_line_under_your_agent(self) -> None:
        """2026-11-23: "在your agents下面有一个有些透明的bar显示现在是low effort什么的"."""
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        # Under private mode's line when there is one (the user, 2026-11-23: "一个在上一个在下").
        self.assertIn('(($("#side-private") || head)).insertAdjacentHTML("afterend", \'<div id="side-usage-line"', notes)
        self.assertIn('document.querySelector("#notes-page .side-head")', notes)
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-usage-line {", css)
        self.assertIn("opacity: .88", css)
        self.assertIn(".side-usage-line { flex: 0 0 auto;", css, "never squeezed to nothing by the list below it")

    def test_the_bar_sits_beside_the_models_line_with_its_look(self) -> None:
        page = (WEB / "notes.html").read_text(encoding="utf-8")
        self.assertIn('<div id="side-model" class="side-macperm" hidden></div>', page)
        self.assertIn('<div id="side-usage" class="side-macperm side-usage" hidden></div>', page)
        self.assertLess(page.index('id="side-model"'), page.index('id="side-usage"'))
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('said = await api.get("/api/usage/budget")', notes)
        self.assertIn("sideEvery(() => { if (!document.hidden) sideUsageBar(); }, 60000, true);", notes)
        self.assertIn("sideModelAttention(); sideUsageBar(); } });", notes, "again as the panel comes back")
        # Apart: the model's own line never says tokens, the token bar never says sign in.
        bar = _between(notes, "async function sideUsageBar()", "sideEvery(")
        self.assertNotIn("sign", bar.lower())
        self.assertIn('"No subscription for the model"', notes)

    @unittest.skipUnless(_node(), "no node here")
    def test_the_bars_words_per_level(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        code = _between(notes, "const SIDE_USAGE_LEVELS", "async function sideUsageBar()")
        later = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        lists = {"all": ["Play world", "Co-play"], "some": ["Monitor"]}
        out = _run_js("const document = { documentElement: { lang: 'en' } };\nconst sideWords = (t) => t;\n" + code + f"""
const said = (level, window, back) => sideUsageWords({{ level, window, back_at: back, levels: {{ save: {json.dumps(lists)},
  pause: {json.dumps(lists)}, blocked: {{ all: [], some: [] }} }} }});
console.log(JSON.stringify([said("save", "5h", "{later}"), said("pause", "7d", ""), said("blocked", "5h", "{later}"),
  said("blocked", "", ""), said("save", "7d", "")]));""")
        save, pause, blocked, unknown, weekly = json.loads(out)
        # SAVE IS A PACE, NOT A SHORTAGE (the user, 2026-11-28): said by its window, back by its reset at the latest.
        self.assertEqual(save["title"], "Used fast in these 5 hours")
        self.assertTrue(save["line"].startswith("Optional features wait; chat, the heartbeat and work go on. "
                                                "Back to normal by "), save["line"])
        self.assertTrue(save["line"].endswith(" at the latest."), save["line"])
        self.assertEqual(weekly["title"], "Used fast this week")
        self.assertNotIn("token", (weekly["title"] + weekly["line"]).lower())
        self.assertEqual(save["lists"], ["Waiting: Play world, Co-play", "Partly waiting: Monitor"])
        self.assertEqual(pause["title"], "Tokens low")
        self.assertEqual(pause["line"], "Background work waits too; chat and the heartbeat go on.")
        self.assertEqual(blocked["title"], "Not enough tokens")
        self.assertTrue(blocked["line"].startswith("The 5-hour limit is reached - everything waits, back at "),
                        blocked["line"])
        self.assertEqual(blocked["lists"], [], "everything waits: no list")
        self.assertEqual(unknown["line"], "The usage limit is reached - everything waits till it resets.")

    def test_every_word_of_the_bar_is_in_the_tables(self) -> None:
        table = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        for words in ("Used fast", "Used fast in these 5 hours", "Used fast this week", "The balance is getting low",
                      "Back to normal by {0} at the latest.", "paused - used fast this week, optional features wait",
                      "paused - used fast in these 5 hours, optional features wait",
                      "paused - used fast, optional features wait", "{0} - back by {1} at the latest",
                      "Optional features wait; chat, the heartbeat and work go on.", "Tokens low",
                      "Background work waits too; chat and the heartbeat go on.", "Not enough tokens",
                      "The 5-hour limit is reached", "The weekly limit is reached", "The usage limit is reached",
                      "{0} - everything waits, back at {1}.", "{0} - everything waits till it resets.",
                      "Back to normal about {0}.", "Waiting: {0}", "Partly waiting: {0}", "No subscription for the model",
                      "{0} says this account's plan does not include it, or there is no credit left.",
                      "paused - not enough tokens", "paused - not enough tokens, back about {0}",
                      *usage_budget.WINDOW_WORDS.values()):
            self.assertIn(words, table, words)
        from personalized_agent.common import modules
        for name in ([one["name"] for one in modules.MODULES] + [name for _key, name in modules.MANUAL_GROUPS]
                     + [one["name"] for one in modules.CLASSES]):
            self.assertIn(name, table, name)


class PlaySaysItTests(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.object(usage_budget, "BUDGET", None)       # no other test's room
        patcher.start()
        self.addCleanup(patcher.stop)

    def _world(self, folder: str, held: str = ""):
        from personalized_agent.agent.playworld import PlayWorld
        asked = []

        class Config(dict):
            def get(self, key, default=None):
                return dict.get(self, key, default)

            def set(self, key, value, **_k):
                self[key] = value
        models = SimpleNamespace(held=lambda task, role: held, invoke=lambda *a, **k: asked.append(a) or 1 / 0)
        return PlayWorld(Path(folder), models, Config()), asked

    def test_held_for_the_room_it_waits_without_asking(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            world, asked = self._world(folder, held=HOLD)
            said = world.grow()
            self.assertEqual(said["error"], "not enough tokens")
            self.assertEqual(said["held"]["level"], "pause")
            self.assertEqual(asked, [], "nothing asked while it waits")

    def test_saving_for_the_pace_is_said_as_such(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            world, asked = self._world(folder, held=HOLD.replace("(pause)", "(save)"))
            said = world.grow()
            self.assertEqual(said["error"], "used fast: optional features wait", "a pace, not a shortage (2026-11-28)")
            self.assertEqual(said["held"]["level"], "save")
            self.assertEqual(asked, [])

    def test_a_hold_is_told_once_as_it_starts_and_once_as_it_ends(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            world, _asked = self._world(folder)
            held = {"error": "used fast: optional features wait", "held": {"level": "save", "window": "7d", "back": ""}}
            with self.assertLogs("personalized_agent.agent.playworld", "INFO") as told:
                for _ in range(5):
                    world._told(held)
                world._told({"zones": 1, "items": 2})
                world._told({"zones": 0, "items": 1})
            lines = [one.getMessage() for one in told.records]
            self.assertEqual(len([one for one in lines if "waits" in one]), 1, lines)
            self.assertEqual(len([one for one in lines if "goes on" in one]), 1, lines)
            self.assertEqual(len([one for one in lines if "grew" in one]), 2, lines)

    def test_a_limit_met_is_said_till_it_resets(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            world, _asked = self._world(folder)
            self.assertEqual(world.held(), {})
            soon = datetime.now(timezone.utc) + timedelta(hours=1)
            limit = _refused(AvailabilityState.RATE_LIMITED, "You’ve hit your usage limit. Try again at "
                             + soon.astimezone().strftime("%I:%M %p").lstrip("0") + ".")
            world._met_limit(ModelUnavailable(ResolvedModel("primary", "codex", "gpt", False), limit))
            held = world.held()
            self.assertTrue(held["back"], held)
            self.assertAlmostEqual(datetime.fromisoformat(held["back"]).timestamp(), soon.timestamp(), delta=90)
            world._met_limit(ModelUnavailable(ResolvedModel("primary", "codex", "gpt", False),
                                              _refused(AvailabilityState.SUBSCRIPTION_REQUIRED, "no plan")))
            self.assertTrue(world.held(), "no subscription is not a pause: the pause it met stays")

    def test_the_route_and_the_view_say_it_where_it_says_it_is_working(self) -> None:
        routes = (ROOT / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('"held": held,', _between(routes, '@route("GET", "/api/play/world")', '@route("GET", "/api/play/picture")'))
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("play.held ? playHeldWords(play.held) : play.growing ? playWords(\"adding more...\")", play)

    @unittest.skipUnless(_node(), "no node here")
    def test_the_views_words(self) -> None:
        play = (WEB / "play.js").read_text(encoding="utf-8")
        code = _between(play, "const PLAY_USED_FAST", "function playStatus()")
        later = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        out = _run_js("const playWords = (t) => t;\nconst playLanguage = () => 'en';\n" + code
                      + f"\nconsole.log(JSON.stringify([playHeldWords({{ back: '{later}' }}), playHeldWords({{ back: '' }}),"
                      + f" playHeldWords({{ back: '{later}', level: 'save', window: '7d' }}),"
                      + " playHeldWords({ back: '', level: 'save', window: '' })]));")
        timed, untimed, fast, fast_untimed = json.loads(out)
        self.assertTrue(timed.startswith("paused - not enough tokens, back about "), timed)
        self.assertEqual(untimed, "paused - not enough tokens")
        # A PACE, NOT A SHORTAGE (the user, 2026-11-28: "本周用得偏快，可选功能暂停").
        self.assertTrue(fast.startswith("paused - used fast this week, optional features wait - back by "), fast)
        self.assertTrue(fast.endswith(" at the latest"), fast)
        self.assertEqual(fast_untimed, "paused - used fast, optional features wait")


if __name__ == "__main__":
    unittest.main()
