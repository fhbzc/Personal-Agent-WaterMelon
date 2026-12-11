"""EACH CALL'S CACHE AND COST, WRITTEN DOWN IN THE DEBUGGER'S MODE (the user, 2026-11-24: "为了之后做debugger方便，所有
prompt调用在debugger模式运行的情况下都记录cache cost, 真实cost, 是否hit cache之类。这样之后就不用replay, 可以直接看到cost").

One row a call in `model_call_cache`, keyed to its `model_calls` row: the lifetime asked, what was sent by hash and
size (never its words), the cache read and written - by lifetime where the provider said - its own cost beside the
app's estimate, whether the system prompt and the message were read back, and how long since the same system prompt
was last sent. Nothing while the Debugger is not there or not collecting. All of it fictional."""

from __future__ import annotations

import hashlib
import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from support import TemporaryAgent

from personalized_agent.models import prices
from personalized_agent.models.base import (AuthMethod, AuthStatus, AvailabilityState, CredentialState,
                                            ModelAvailability, ModelDescriptor, ModelProvider, ModelRequest,
                                            ModelResponse, ModelUsage)
from personalized_agent.models.call_cache import KEEP_DAYS, CallCache, read_back, sent_of
from personalized_agent.models.providers.claude_code_provider import ClaudeCodeProvider, cache_setting_of

SYSTEM = "You keep the tide tables of a small fictional harbour and answer in one line."
#: A Claude Code envelope, cut down and made up: the write split by lifetime, its own cost, its turns.
ENVELOPE = {
    "type": "result", "result": "ok", "total_cost_usd": 0.0123, "num_turns": 1,
    "duration_ms": 2100, "duration_api_ms": 1800,
    "usage": {"input_tokens": 3, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 5000,
              "output_tokens": 40,
              "cache_creation": {"ephemeral_5m_input_tokens": 1200, "ephemeral_1h_input_tokens": 3800}},
}


class _Ask(dict):
    """A request as a route reads one."""

    def int_param(self, key, default=0):
        return int(self.get(key, default))

    def require(self, key):
        return self[key]


class _Answering(ModelProvider):
    provider_id = "answering"
    display_name = "Answering"
    kind = "api"

    def __init__(self):
        self.usage_next = ClaudeCodeProvider._usage_of(ENVELOPE)

    def list_models(self):
        return [ModelDescriptor("m1", "M1")]

    def get_auth_methods(self):
        return [AuthMethod.API_KEY]

    def get_auth_status(self):
        return AuthStatus(CredentialState.AUTHENTICATED, AuthMethod.API_KEY)

    def authenticate(self, config):
        return self.get_auth_status()

    def logout(self):
        return self.get_auth_status()

    def check_availability(self, model):
        return ModelAvailability(True, AvailabilityState.AVAILABLE)

    def invoke(self, request, model):
        return ModelResponse(text="High water at noon.", model="claude-sonnet-5-5", provider=self.provider_id,
                             usage=self.usage_next)


def _request(task="heartbeat:step_state", message="When is high water at the north pier?"):
    return ModelRequest(messages=[{"role": "user", "content": message}], system=SYSTEM, task=task)


class TheEnvelopeTests(unittest.TestCase):

    def test_the_write_by_its_lifetime_the_turns_and_the_lifetime_asked(self) -> None:
        usage = ClaudeCodeProvider._usage_of(ENVELOPE)
        self.assertAlmostEqual(usage.cost_usd, 0.0123)
        self.assertEqual((usage.details["cache_5m"], usage.details["cache_1h"]), (1200, 3800))
        self.assertEqual((usage.details["turns"], usage.details["duration_api_ms"]), (1, 1800))
        self.assertEqual(cache_setting_of({"DISABLE_PROMPT_CACHING": "1"}), "off")
        self.assertEqual(cache_setting_of({"CLAUDE_CODE_PROMPT_CACHE_TTL": "5m"}), "5m")
        self.assertEqual(cache_setting_of({}), "default")
        # Never part of the usage's identity.
        self.assertEqual(usage, ModelUsage(3, 40, 0, 5000, 0.0123))

    def test_an_envelope_without_the_split_says_none(self) -> None:
        usage = ClaudeCodeProvider._usage_of({"usage": {"input_tokens": 5, "output_tokens": 1}})
        self.assertNotIn("cache_5m", usage.details)
        self.assertNotIn("turns", usage.details)


class RecordedTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.provider = _Answering()
        self.app.models.register(self.provider)
        self.app.models.set_chain([{"provider": "answering", "model": "m1"}])
        self.cache = self.app.models.call_cache
        self.cache._available = lambda: True

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_a_call_is_recorded_with_the_split_and_its_real_cost(self) -> None:
        self.provider.usage_next.details["cache_setting"] = "5m"
        self.app.models.invoke(_request())
        rows = self.cache.rows()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["call_id"], self.app.model_calls.recent(1)[-1]["id"], "keyed to the model_calls row")
        self.assertEqual((row["provider"], row["model"], row["task"], row["cache_setting"]),
                         ("answering", "claude-sonnet-5-5", "heartbeat:step_state", "5m"))
        self.assertEqual((row["uncached_tokens"], row["cache_read_tokens"], row["cache_written_tokens"]),
                         (3, 0, 5000))
        self.assertEqual((row["cache_5m_tokens"], row["cache_1h_tokens"], row["output_tokens"], row["turns"]),
                         (1200, 3800, 40, 1))
        self.assertAlmostEqual(row["real_cost"], 0.0123)
        self.assertAlmostEqual(row["estimated_cost"], prices.estimate(
            "claude-sonnet-5-5", 3, 40, 0, 5000,
            # priced by what it wrote for each lifetime (2026-12-02)
            write_times=prices.cache_write_times("answering", {"cache_5m": 1200, "cache_1h": 3800})))
        self.assertEqual(row["system_sha"], hashlib.sha256(SYSTEM.encode("utf-8")).hexdigest())
        self.assertEqual(row["system_chars"], len(SYSTEM))
        self.assertGreater(row["user_tokens"], 0)
        self.assertEqual((row["system_read"], row["user_read"]), (0, 0), "nothing read from the cache")
        self.assertIsNone(row["same_system_seen_seconds_ago"], "the first with this system prompt")
        # Hashes and sizes only - never the words.
        said = json.dumps(row, ensure_ascii=False)
        self.assertNotIn("tide tables", said)
        self.assertNotIn("north pier", said)

    def test_the_same_system_prompt_again_within_five_minutes(self) -> None:
        self.app.models.invoke(_request())
        # Read back this time: all of it from the cache, next to nothing new.
        self.provider.usage_next = ClaudeCodeProvider._usage_of(
            {**ENVELOPE, "usage": {"input_tokens": 3, "cache_read_input_tokens": 5000,
                                   "cache_creation_input_tokens": 0, "output_tokens": 12}})
        self.app.models.invoke(_request(task="heartbeat:step_notify"))
        latest = self.cache.rows()[0]
        self.assertEqual(latest["task"], "heartbeat:step_notify", "any kind of call")
        self.assertIsNotNone(latest["same_system_seen_seconds_ago"])
        self.assertLess(latest["same_system_seen_seconds_ago"], 300)
        self.assertEqual((latest["system_read"], latest["user_read"]), (1, 1))
        # And by the clock, exactly.
        now = datetime.now(timezone.utc) + timedelta(seconds=120)
        row = self.cache.record(call_id="call_fictional", request=_request(), response=SimpleNamespace(
            usage=ModelUsage(3, 12, 5000, 0)), provider="answering", model="claude-sonnet-5-5",
            latency_ms=10, now=now)
        self.assertAlmostEqual(row["same_system_seen_seconds_ago"], 120.0, delta=2.0)

    def test_nothing_recorded_while_the_debugger_is_off(self) -> None:
        self.cache._available = lambda: False
        self.app.models.invoke(_request())
        self.assertEqual(self.cache.rows(), [])
        # Built in but not collecting ("Collect debugger data" off).
        off = CallCache(self.app.db, SimpleNamespace(get=lambda key, default=None:
                                                     False if key == "debugger_enabled" else default),
                        available=lambda: True)
        self.assertIsNone(off.record(call_id="call_off", request=_request(), response=SimpleNamespace(
            usage=ModelUsage(1, 1)), provider="answering", model="m1", latency_ms=1))
        self.assertEqual(self.cache.rows(), [])
        self.assertEqual(self.app.db.query("SELECT * FROM model_call_cache"), [])

    def test_the_route_sums_each_kind(self) -> None:
        from personalized_agent.api.routes import build_routes
        route = build_routes(self.app).get(("GET", "/api/debugger/call_cache"))
        if route is None:
            self.skipTest("a build without the Debugger serves no such route")
        record = self.cache.record
        read = lambda written, reads, real: SimpleNamespace(usage=ModelUsage(  # noqa: E731
            10, 20, reads, written, real, details={"cache_5m": written, "cache_1h": 0, "cache_setting": "5m"}))
        record(call_id="c1", request=_request(), response=read(4000, 0, 0.02), provider="claude_code",
               model="claude-haiku-5-5", latency_ms=100, estimated_cost=0.018)
        record(call_id="c2", request=_request(), response=read(0, 4000, 0.004), provider="claude_code",
               model="claude-haiku-5-5", latency_ms=100, estimated_cost=0.003)
        record(call_id="c3", request=_request(), response=read(0, 4000, 0.004), provider="claude_code",
               model="claude-haiku-5-5", latency_ms=100, estimated_cost=0.003)
        record(call_id="c4", request=_request(task="chat"), response=read(900, 0, None), provider="codex",
               model="gpt-6-sol", latency_ms=100, estimated_cost=None)
        said = route(_Ask(hours=24))
        self.assertTrue(said["on"])
        self.assertEqual(said["kept_days"], KEEP_DAYS)
        kinds = {one["task"]: one for one in said["by_task"]}
        beat = kinds["heartbeat:step_state"]
        self.assertEqual((beat["calls"], beat["system_reads"]), (3, 2))
        self.assertAlmostEqual(beat["system_hit_rate"], 0.667, places=3)
        self.assertEqual((beat["cache_read_tokens"], beat["cache_written_tokens"], beat["cache_5m_tokens"],
                          beat["cache_1h_tokens"], beat["output_tokens"]), (8000, 4000, 4000, 0, 60))
        self.assertAlmostEqual(beat["real_cost"], 0.028)
        self.assertAlmostEqual(beat["estimated_cost"], 0.024)
        self.assertEqual(beat["settings"], ["5m"])
        self.assertIsNone(kinds["chat"]["real_cost"], "no cost said is none, not nothing")
        self.assertEqual(list(kinds), ["heartbeat:step_state", "chat"], "the dearest first")
        # One kind - its causes with it - and the rows newest first.
        alone = route(_Ask(task="heartbeat", hours=24, limit=2))
        self.assertEqual([one["task"] for one in alone["by_task"]], ["heartbeat:step_state"])
        self.assertEqual(route(_Ask(task="heart", hours=24))["by_task"], [], "a kind by its whole name")
        alone = route(_Ask(task="heartbeat:step_state", hours=24, limit=2))
        self.assertEqual([one["task"] for one in alone["by_task"]], ["heartbeat:step_state"])
        self.assertEqual(len(alone["rows"]), 2)

    def test_thirty_days_kept(self) -> None:
        now = datetime.now(timezone.utc)
        self.cache.record(call_id="old", request=_request(), response=SimpleNamespace(usage=ModelUsage(1, 1)),
                          provider="answering", model="m1", latency_ms=1, now=now - timedelta(days=KEEP_DAYS + 5))
        self.cache.record(call_id="new", request=_request(), response=SimpleNamespace(usage=ModelUsage(1, 1)),
                          provider="answering", model="m1", latency_ms=1, now=now)
        self.assertEqual(self.cache.prune(now), 0, "let go already, as the day's first row was written")
        self.assertEqual([one["call_id"] for one in self.cache.rows()], ["new"])


class ReadBackTests(unittest.TestCase):

    def test_what_the_read_covers(self) -> None:
        sent = {"system_tokens": 4000, "user_tokens": 1000}
        self.assertEqual(read_back(sent, 0, 5000, 1), {"system_read": False, "user_read": False})
        self.assertEqual(read_back(sent, 4000, 1003, 1), {"system_read": True, "user_read": False})
        self.assertEqual(read_back(sent, 5000, 3, 1), {"system_read": True, "user_read": True})
        # Claude Code's own words before ours read back, ours not: the read is large, so is what was new.
        self.assertEqual(read_back(sent, 20000, 5000, 1)["system_read"], False)

    def test_a_live_turn_by_its_own_system_and_message(self) -> None:
        request = ModelRequest(messages=[], system="ignored", live={"system": SYSTEM, "message": "And tomorrow?"})
        sent = sent_of(request)
        self.assertEqual(sent["system_sha"], hashlib.sha256(SYSTEM.encode("utf-8")).hexdigest())
        self.assertEqual(sent["user_chars"], len("And tomorrow?"))
        self.assertTrue(sent["live"])


#: Long enough to be cached (cache_check.MIN_CACHED tokens and more).
LONG_SYSTEM = "You keep the tide tables of a small fictional harbour. " * 120


class TheCacheCheckTests(unittest.TestCase):
    """THE CACHE CHECK (models/cache_check.py; the user, 2026-11-25: "加1个基于新代码的cache检测，debugger模式记录cache
    的情况(hit, 花费)"; "所有有model call的地方都检查")."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.provider = _Answering()
        self.app.models.register(self.provider)
        self.app.models.set_chain([{"provider": "answering", "model": "m1"}])
        self.cache = self.app.models.call_cache
        self.cache._available = lambda: True

    def _call(self, messages, uncached, read, written, system=LONG_SYSTEM, task="work_step", turns=None):
        self.provider.usage_next = ModelUsage(uncached, 30, read, written,
                                              details={"cache_setting": "5m", **({"per_turn": turns} if turns else {})})
        self.app.models.invoke(ModelRequest(messages=list(messages), system=system, task=task))
        return self.cache.rows(limit=1)[0]

    def test_a_tool_loop_turn_by_turn(self) -> None:
        first = [{"role": "user", "content": "Which tides need a warning this week?"}]
        one = self._call(first, 20, 0, 1500)
        self.assertEqual((one["verdict"], one["broke_at"]), ("new", "new"))
        # The second turn: the first sent again with a tool's answer after it - read back.
        second = first + [{"role": "assistant", "content": "Looking."}, {"role": "user", "content": "[tool] 3 tides"}]
        two = self._call(second, 40, 1500, 60)
        self.assertEqual(two["verdict"], "hit")
        self.assertEqual(two["shared_with"], one["call_id"])
        self.assertEqual(two["broke_at"], "message 2")       # all the first turn sent, then this one goes on
        self.assertEqual(two["thread"], one["thread"])
        self.assertGreater(two["saved_cost"], 0)
        # The read is counted on the call that wrote it.
        self.assertEqual([r["read_after"] for r in self.cache.rows() if r["call_id"] == one["call_id"]], [1])
        # The third: the same again, but written in place of read - paid twice.
        three = self._call(second + [{"role": "assistant", "content": "Done."}], 30, 0, 1600)
        self.assertEqual(three["verdict"], "rewritten")
        self.assertGreater(three["missed_saving"], 0)
        said = self.cache.report(task="work_step")
        self.assertEqual(said["verdicts"]["work_step"], {"new": 1, "hit": 1, "rewritten": 1})
        thread = [t for t in said["threads"] if t["thread"] == one["thread"]][0]
        self.assertEqual((thread["calls"], thread["verdicts"]), (3, "new hit rewritten"))

    def test_where_a_system_prompt_that_changes_parts(self) -> None:
        message = [{"role": "user", "content": "Any news?"}]
        self._call(message, 20, 0, 1500, system=LONG_SYSTEM + "It is 09:00.")
        later = self._call(message, 1520, 0, 0, system=LONG_SYSTEM + "It is 09:15.")
        self.assertEqual(later["verdict"], "missed")
        self.assertTrue(later["broke_at"].startswith("system @"), later["broke_at"])
        at = int(later["broke_at"].split("@")[1])
        self.assertLessEqual(len(LONG_SYSTEM) - 512, at)
        self.assertEqual(self.cache.report()["parted"]["work_step"], {"new": 1, "system": 1})

    def test_whose_tools_the_model_used(self) -> None:
        """Claude Code's own tools (Read, Grep ...) apart from the agent's ("mcp__..."): whether a kind needs them."""
        from personalized_agent.models.providers.claude_code_provider import _Stream
        stream = _Stream(ModelRequest(messages=[], task="work_run"), None, 60)
        for one in ({"id": "m1", "content": [{"type": "tool_use", "id": "u1", "name": "Read"}]},
                    {"id": "m1", "content": [{"type": "tool_use", "id": "u1", "name": "Read"}]},      # said again
                    {"id": "m2", "content": [{"type": "tool_use", "id": "u2", "name": "mcp__agent__read_file"},
                                             {"type": "tool_use", "id": "u3", "name": "Grep"}]}):
            stream.line(json.dumps({"type": "assistant", "message": {**one, "usage": {"input_tokens": 1}}}))
        self.assertEqual((stream.client_tools(), stream.agent_tools()), ({"Read": 1, "Grep": 1}, 1))
        self.provider.usage_next = ModelUsage(5, 30, 0, 1500, details={"client_tools": {"Read": 1}, "agent_tools": 2,
                                                                         "lean": False})
        self.app.models.invoke(ModelRequest(messages=[{"role": "user", "content": "x"}], system=LONG_SYSTEM,
                                            task="work_run"))
        row = self.cache.rows(limit=1)[0]
        self.assertEqual((json.loads(row["client_tools"]), row["agent_tools"], row["lean"]), ({"Read": 1}, 2, 0))
        kind = [k for k in self.cache.by_task() if k["task"] == "work_run"][0]
        self.assertEqual((kind["with_client_tools"], kind["agent_tool_uses"], kind["lean_calls"]), (1, 2, 0))

    def test_too_long_ago_and_each_turn_kept(self) -> None:
        message = [{"role": "user", "content": "Any news?"}]
        self._call(message, 20, 0, 1500)
        self.app.db.execute("UPDATE model_call_cache SET created_at = ?",
                            ((datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat(),))
        again = self._call(message, 20, 0, 1500, turns=[{"input": 20, "read": 0, "written": 1500, "output": 30}])
        self.assertEqual(again["verdict"], "expired")
        self.assertEqual(json.loads(again["per_turn"])[0]["written"], 1500)
        # The first write, never read in its five minutes: wasted.
        wasted = [k for k in self.cache.by_task() if k["task"] == "work_step"][0]
        self.assertEqual(wasted["wasted_written_tokens"], 1500)
        self.assertGreater(wasted["wasted_write_cost"], 0)


if __name__ == "__main__":
    unittest.main()
