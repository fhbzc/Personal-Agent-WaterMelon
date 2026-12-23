"""THE QUICK VOICE MADE FAST (the user, 2026-11-24: "1+2=?" answered "3。" in "Took 10 s" - "为什么这个也花了10秒"; then
"都做"):

1. its system text THE SAME EVERY TURN - what changes (the screen, the time, how the user talks) goes with the message,
   after it - so that the provider's prompt cache holds it; no date or time in a tool's words;
2. its system text LEAN - who it is, its rules and each tool in its first words, not the full agent's whole prompt and
   every tool's whole description;
3. THE CHAT FIRST - while a chat turn is in flight, a call that is not foreground does not start (models/usage_budget.py
   `wait_for_chat`, models/manager.py), at most a minute; the foreground never waits;
4. A CLAUDE CODE PROCESS KEPT READY for it (models/providers/claude_warm.py): started beforehand with the very command
   of the one-time call, used once, the next made ready after; any trouble, the one-time call.

No real model and never the real client: models stood in by the tests, and the stand-in for Claude Code that speaks its
stream (tests/claude_stream_fake.py). Everything here is made up.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from support import TemporaryAgent

from personalized_agent.agent import two_speed
from personalized_agent.common.observability import started
from personalized_agent.models import usage_budget
from personalized_agent.models.base import ModelAvailability, ModelRequest, ModelResponse, ModelUsage, ToolSpec
from personalized_agent.models.providers import claude_code_provider as cc
from personalized_agent.models.providers import claude_warm

FAKE = Path(__file__).resolve().parent / "claude_stream_fake.py"
#: The quick voice's system text, at most this long for the tools the test application has (it was 34,600 characters
#: in the call log of 2026-11-24 - the full agent's prompt and every tool's whole description).
MOST_SYSTEM_CHARS = 9_000


def _wait(until, seconds: float = 10.0, every: float = 0.02) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if until():
            return True
        time.sleep(every)
    return bool(until())


def _answer(text: str) -> SimpleNamespace:
    return SimpleNamespace(text=text, stop_reason="end_turn", tool_calls=[], raw_content=None)


# -- 1 and 2: the system text, stable and lean -------------------------------------------------------------------------
class TheQuickSystemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.asked = []

        def invoke(request, role=None):
            self.asked.append(request)
            return _answer('{"reply": "3.", "full_agent": "stop"}')
        self.app.two_speed.models = SimpleNamespace(invoke=invoke)

    def test_the_same_system_text_every_turn_what_changes_after_it(self) -> None:
        first = "\n\n[What the user has in front of them now: Program: notes.exe; It is 09:14 on 2026-11-24.]"
        second = "\n\n[What the user has in front of them now: Program: mail.exe; It is 17:52 on 2026-11-25.]"
        self.app.two_speed._quick("1+2=?", [], [], first + two_speed.QUICK_SCREEN_NOTE)
        self.app.two_speed._quick("and 2+2?", [{"role": "user", "content": "1+2=?"},
                                               {"role": "assistant", "content": "3."}], [], second)
        one, two = self.asked
        self.assertEqual(one.system, two.system, "identical turn to turn: the provider's cache holds it")
        for request, front in ((one, first), (two, second)):
            last = request.messages[-1]
            self.assertEqual(last["role"], "user")
            self.assertIn(front, last["content"], "what changes goes with the message, after the stable part")
            self.assertNotIn(front.strip(), request.system)
        for changing in ("notes.exe", "mail.exe", "09:14", "17:52", "2026-11-2"):
            self.assertNotIn(changing, one.system)
        self.assertEqual(one.task, "chat_fast")
        self.assertEqual(one.metadata.get("warm"), "chat_fast", "asks for the process kept ready for it")
        self.assertEqual(one.tools, [])

    def test_lean_who_it_is_its_rules_and_each_tool_in_its_first_words(self) -> None:
        self.app.two_speed._quick("1+2=?", [], [])
        system = self.asked[0].system
        self.assertLess(len(system), MOST_SYSTEM_CHARS, len(system))
        # Not the full agent's prompt: its rules for tools the quick voice cannot call.
        self.assertNotIn("Decide whether the task is IMMEDIATE", system)
        self.assertNotIn("Putting something on the calendar:", system)
        # What makes it right is kept: who it is, its rules, what it hands to the full agent.
        self.assertIn("a personal desktop agent for one user", system)
        self.assertIn("RIGHT NOW YOU ARE THE QUICK VOICE", system)
        self.assertIn('{"reply": "...", "full_agent": "run" or "stop"}', system)
        # (since 2026-12-17 the page says what is being done, the quick words shown meanwhile: nothing to say, none)
        self.assertIn('with "reply" empty: the page itself says that it is being done', system)
        tools = self.app.two_speed._full_tools()
        self.assertTrue(tools)
        for spec in tools:
            line = f"- {spec.name}: {two_speed.tool_head(spec.description)}"
            self.assertIn(line, system)
            self.assertLessEqual(len(line), len(spec.name) + 4 + two_speed.TOOL_WORDS + 3)
        print(f"\n[the quick voice's system text: {len(system)} characters, {len(tools)} tools]")

    def test_a_tools_words_hold_no_date_or_time(self) -> None:
        said = ("THE USER'S CONTACTS on the Agents Society (this key's permissions, as the site gave them, read "
                "{when}): send messages - to anyone.")
        early = two_speed.tool_head(said.format(when="2026-11-24 04:03 UTC"))
        later = two_speed.tool_head(said.format(when="2026-11-24 04:13 UTC"))
        self.assertEqual(early, later)
        self.assertNotIn("04:", early)
        self.assertEqual(two_speed.tool_head("List scheduled tasks."), "List scheduled tasks")
        long = two_speed.tool_head("Read - or, ONLY when the user asks for it, change - the times of day when the user "
                                   "gets one summary of everything waiting (default 08:00, 12:00).")
        self.assertLessEqual(len(long), two_speed.TOOL_WORDS + 3)
        self.assertTrue(long.startswith("Read - or, ONLY when the user asks for it, change"))


# -- 3: the chat first -------------------------------------------------------------------------------------------------
class TheChatFirstTests(unittest.TestCase):
    def setUp(self) -> None:
        self.first = usage_budget.ChatFirst()

    def _call_in_thread(self, task: str, most=None):
        went = threading.Event()
        waited = []

        def call():
            waited.append(self.first.wait(task, most=most))
            went.set()
        threading.Thread(target=call, daemon=True).start()
        return went, waited

    def test_a_background_call_waits_while_the_chat_answers_and_starts_after(self) -> None:
        self.first.begun("turn_1")
        for task in ("play_world_keepsake_paint:large", "judgment_look", "chat_after_answer"):
            with self.subTest(task):
                self.assertTrue(usage_budget.chat_holds(task), task)
        went, waited = self._call_in_thread("play_world_keepsake_paint:large")
        self.assertFalse(went.wait(0.5), "held while the turn is in flight")
        self.first.done("turn_1")
        self.assertTrue(went.wait(5.0), "started once the answer is out")
        self.assertGreaterEqual(waited[0], 0.4)

    def test_the_foreground_is_never_held(self) -> None:
        self.first.begun("turn_2")
        for task in ("chat_fast", "agent_instruction", "work_run", "chat_history_summary"):
            with self.subTest(task):
                began = time.monotonic()
                self.assertEqual(self.first.wait(task), 0.0)
                self.assertLess(time.monotonic() - began, 0.2)
        # What the user started from the chat, and what the chat's own turn asks of a model.
        self.assertEqual(self.first.wait("summary_document", from_chat=True), 0.0)
        with usage_budget.serving_chat():
            self.assertEqual(self.first.wait("chat_picture_summary"), 0.0)
        with started.from_chat():
            self.assertEqual(self.first.wait("chat_picture_summary"), 0.0)

    def test_nothing_in_flight_nothing_waits_and_never_past_its_most(self) -> None:
        self.assertEqual(self.first.wait("judgment_look"), 0.0)
        self.first.begun("turn_3")
        began = time.monotonic()
        waited = self.first.wait("judgment_look", most=0.3)
        self.assertGreaterEqual(waited, 0.25)
        self.assertLess(time.monotonic() - began, 2.0, "at most its most, the turn still in flight")
        self.assertEqual(usage_budget.CHAT_FIRST_SECONDS, 60.0)

    def test_a_turn_never_marked_done_holds_nothing_for_long(self) -> None:
        self.first.begun("turn_4")
        later = time.monotonic() + usage_budget.CHAT_TURN_STALE_SECONDS + 1
        self.assertFalse(self.first.in_flight(now=later))


class TheChatFirstInTheManagerTests(unittest.TestCase):
    """models/manager.py: the hold at the call - with the test application's model stood in."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.models = self.agent.app.models
        provider = self.models.provider(self.models.resolve().provider_id)
        self.called = []

        def invoke(request, model):
            self.called.append(request.task)
            return ModelResponse(text="made up", usage=ModelUsage(input_tokens=1, output_tokens=1))
        patched = mock.patch.object(provider, "invoke", side_effect=invoke)
        patched.start()
        self.addCleanup(patched.stop)

    def _invoke_in_thread(self, task: str) -> threading.Event:
        went = threading.Event()

        def call():
            self.models.invoke(ModelRequest(messages=[{"role": "user", "content": "made up"}], task=task))
            went.set()
        threading.Thread(target=call, daemon=True).start()
        return went

    def test_a_background_call_does_not_start_till_the_answer_is_out(self) -> None:
        self.models.chat_first.begun("turn_m")
        went = self._invoke_in_thread("play_world_keepsake_pixels:small")
        self.assertFalse(went.wait(0.6))
        self.assertEqual(self.called, [], "not started while the chat answers")
        # The foreground meanwhile: at once.
        self.assertTrue(self._invoke_in_thread("agent_instruction").wait(5.0))
        self.assertEqual(self.called, ["agent_instruction"])
        self.models.chat_first.done("turn_m")
        self.assertTrue(went.wait(5.0))
        self.assertEqual(self.called, ["agent_instruction", "play_world_keepsake_pixels:small"])

    def test_a_chat_turn_is_in_flight_from_the_message_to_its_answer(self) -> None:
        app = self.agent.app
        seen = []
        gate = threading.Event()

        def slow(text, conversation_id=None, **kwargs):
            seen.append(self.models.chat_first.in_flight())
            gate.wait(5.0)
            return {"answer": "four", "message_id": "", "tool_calls": []}
        app.two_speed.models = SimpleNamespace(chat_first=self.models.chat_first, invoke=lambda request, role=None: _answer(
            '{"reply": "", "full_agent": "run"}'))
        with mock.patch.object(app.agent, "handle_message", side_effect=slow):
            said = app.two_speed.send("2+2?", quick=True)
            self.assertTrue(_wait(lambda: seen))
            self.assertTrue(seen[0], "in flight while the full agent answers")
            gate.set()
            self.assertTrue(_wait(lambda: app.two_speed.state(said["turn"]).get("state") == "done"))
            self.assertTrue(_wait(lambda: not self.models.chat_first.in_flight()), "its answer out: nothing held")

    def test_the_full_answer_written_is_shown_whatever_the_quick_voice_is_doing(self) -> None:
        """The user, 2026-11-25: "Thinking... 141s" over an answer written in 17 s - the quick voice stuck, the full
        agent's kept answer waited for it."""
        app = self.agent.app
        stuck = threading.Event()
        app.two_speed.models = SimpleNamespace(chat_first=self.models.chat_first, invoke=lambda request, role=None: (
            stuck.wait(10.0), _answer('{"reply": "", "full_agent": "run"}'))[1])

        def full(text, conversation_id=None, **kwargs):
            kwargs["control"].settle()                    # its answer being kept, as agent_core does
            return {"answer": "Your screen shows the orchard sheet.", "message_id": "", "tool_calls": []}
        said: dict = {}
        with mock.patch.object(app.agent, "handle_message", side_effect=full):
            threading.Thread(target=lambda: said.update(app.two_speed.send("What is on my screen?", quick=True)),
                             daemon=True).start()
            self.assertTrue(_wait(lambda: any(one.get("state") == "done" and not one.get("hidden")
                                              for one in app.two_speed._turns.values())),
                            "shown while the quick voice is still out")
            stuck.set()
            self.assertTrue(_wait(lambda: bool(said)))

    def test_the_screen_needed_the_full_agent_answers_the_quick_voice_asked_once(self) -> None:
        """The user, 2026-11-25 ("可以的"): the quick voice asking to see the screen is not asked a second time with the
        picture - the full agent, looking at it itself, answers."""
        app = self.agent.app
        asked = []
        app.two_speed.models = SimpleNamespace(chat_first=self.models.chat_first, invoke=lambda request, role=None: (
            asked.append(request), _answer('{"look": true}'))[1])

        def full(text, conversation_id=None, **kwargs):
            kwargs["control"].settle()
            return {"answer": "The orchard sheet is open.", "message_id": "", "tool_calls": []}
        with mock.patch.object(app.agent, "handle_message", side_effect=full):
            said = app.two_speed.send("What is on my screen?", quick=True,
                                      offered={"pictures": [{"media_type": "image/png", "data": "AAAA"}], "shown": {}})
            self.assertTrue(_wait(lambda: app.two_speed.state(said["turn"]).get("state") == "done"))
        self.assertEqual(len(asked), 1, "the quick voice asked once")
        self.assertEqual(app.two_speed.state(said["turn"]).get("answer"), "The orchard sheet is open.")

    def test_the_quick_voice_alone_its_answer_out_nothing_held(self) -> None:
        app = self.agent.app
        app.two_speed.models = SimpleNamespace(chat_first=self.models.chat_first, invoke=lambda request, role=None: _answer(
            '{"reply": "4.", "full_agent": "stop"}'))
        with mock.patch.object(app.agent, "handle_message",
                               side_effect=lambda *a, **k: time.sleep(0.3) or {"answer": "", "message_id": ""}):
            said = app.two_speed.send("2+2?", quick=True)
        self.assertEqual(said["answer"], "4.")
        self.assertFalse(self.models.chat_first.in_flight())


# -- 4: a Claude Code process kept ready -------------------------------------------------------------------------------
class _StandIn:
    """The stand-in Claude Code: a launcher for it, its log, and a home of its own."""

    def __init__(self, test: unittest.TestCase) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="pa-warm-")).resolve()
        test.addCleanup(shutil.rmtree, self.dir, True)
        if os.name == "nt":
            self.cli = self.dir / "claude.bat"
            self.cli.write_text(f'@echo off\r\n"{sys.executable}" "{FAKE}" %*\r\n', encoding="utf-8")
        else:
            self.cli = self.dir / "claude"
            self.cli.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n', encoding="utf-8")
            self.cli.chmod(0o755)
        self.log = self.dir / "said.jsonl"
        self.home = self.dir / "home"
        self.home.mkdir()
        patched = mock.patch.dict(os.environ, {"PA_FAKE_CLAUDE_LOG": str(self.log), "USERPROFILE": str(self.home),
                                               "HOME": str(self.home)})
        patched.start()
        test.addCleanup(patched.stop)

    def events(self, kind: str = "") -> list:
        if not self.log.exists():
            return []
        said = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines() if line.strip()]
        return [one for one in said if not kind or one["kind"] == kind]


class _Settings(dict):
    def get(self, key, default=None):
        return super().get(key, default)

    def set(self, key, value, internal=False):
        self[key] = value


class TheReadyProcessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.stand_in = _StandIn(self)
        self.provider = cc.ClaudeCodeProvider(settings=_Settings(local_client_path=str(self.stand_in.cli)))
        self.addCleanup(lambda: claude_warm.pool_of(self.provider).close_all("the test is over"))

    def request(self, text: str, system: str = "be brief") -> ModelRequest:
        return ModelRequest(messages=[{"role": "user", "content": text}], system=system, task="chat_fast",
                            reasoning_effort="low", metadata={"warm": "chat_fast"})

    def pool(self) -> claude_warm.WarmPool:
        return claude_warm.pool_of(self.provider)

    def ready(self) -> bool:
        return bool(self.pool().held("chat_fast").get("alive"))

    def test_started_beforehand_used_once_the_next_made_ready_reused_across_turns(self) -> None:
        self.assertTrue(self.provider.prepare(self.request("(ready)"), "claude-haiku-5-5"))
        self.assertTrue(_wait(self.ready), "a process started and waiting before any message")
        self.assertTrue(_wait(lambda: len(self.stand_in.events("start")) == 1), "it has begun, by itself")
        self.assertEqual(self.stand_in.events("turn"), [], "started with no message")
        first_pid = self.pool().held("chat_fast")["pid"]
        first = self.provider.invoke(self.request("What is 1+2?"), "claude-haiku-5-5")
        self.assertTrue(first.text.startswith("echo 1:"), first.text)
        self.assertEqual(self.stand_in.events("once"), [], "never the one-time call")
        self.assertTrue(_wait(lambda: self.ready() and self.pool().held("chat_fast")["pid"] != first_pid),
                        "the next made ready once the call was over")
        second = self.provider.invoke(self.request("And 2+2?"), "claude-haiku-5-5")
        self.assertTrue(second.text.startswith("echo 1:"), "a fresh process: nothing of the earlier call in it")
        self.assertEqual(self.pool().counts["used"], 2)
        self.assertEqual(self.stand_in.events("once"), [])
        turns = self.stand_in.events("turn")
        self.assertEqual(len({one["pid"] for one in turns}), 2, "each call its own process, used once")
        self.assertTrue(_wait(lambda: len(self.stand_in.events("eof")) >= 2), "each ended after its one answer")
        self.assertEqual(second.usage.output_tokens, 7, "its usage counted as a one-time call's")
        self.assertAlmostEqual(second.usage.cost_usd, 0.01)
        self.assertFalse((self.stand_in.home / ".claude").exists(), "no session in the user's ~/.claude")

    def test_the_same_confinement_as_the_one_time_call(self) -> None:
        self.provider.invoke(self.request("once, cold"), "claude-haiku-5-5")      # nothing ready: the one-time call
        self.assertEqual(len(self.stand_in.events("once")), 1)
        self.assertTrue(_wait(self.ready))
        self.assertTrue(_wait(lambda: any(one["live"] for one in self.stand_in.events("start"))))
        once = next(one["args"] for one in self.stand_in.events("start") if not one["live"])
        ready = next(one["args"] for one in self.stand_in.events("start") if one["live"])

        def without(args):
            kept, skip = [], False
            for one in args:
                if skip:
                    skip = False
                    continue
                if one in ("--session-id", "--input-format", "--system-prompt-file"):
                    skip = True
                    continue
                kept.append(one)
            return kept
        self.assertEqual(without(once), without(ready), "the very command, only its input a stream")
        self.assertEqual(ready[ready.index("--input-format") + 1], "stream-json")
        for flag in ("--tools=", "--setting-sources=", "--strict-mcp-config", "--no-session-persistence"):
            self.assertIn(flag, ready)
        self.assertNotIn("--mcp-config", ready)

    def test_a_process_that_died_the_one_time_call_and_one_made_ready_again(self) -> None:
        self.pool().prepare(self.provider, self.request("(ready)"), "claude-haiku-5-5", str(self.stand_in.cli),
                            "chat_fast", wait=True)
        self.assertTrue(self.ready())
        from personalized_agent.common import children
        children.end_tree(self.pool()._ready["chat_fast"].process)
        self.assertTrue(_wait(lambda: not self.ready()))
        answer = self.provider.invoke(self.request("What is 1+2?"), "claude-haiku-5-5")
        self.assertEqual(answer.text, "A summary, made up.", "answered by the one-time call")
        self.assertEqual(len(self.stand_in.events("once")), 1)
        self.assertEqual(self.pool().counts["fallback"], 1)
        self.assertTrue(_wait(self.ready), "made ready again after it")

    def test_one_dying_mid_answer_the_one_time_call(self) -> None:
        self.pool().prepare(self.provider, self.request("(ready)"), "claude-haiku-5-5", str(self.stand_in.cli),
                            "chat_fast", wait=True)
        answer = self.provider.invoke(self.request("[[exit]] gone"), "claude-haiku-5-5")
        self.assertEqual(answer.text, "A summary, made up.")
        self.assertEqual(self.pool().counts["fallback"], 1)

    def test_another_command_is_never_answered_by_it(self) -> None:
        self.pool().prepare(self.provider, self.request("(ready)", system="be brief"), "claude-haiku-5-5",
                            str(self.stand_in.cli), "chat_fast", wait=True)
        answer = self.provider.invoke(self.request("hi", system="be very brief"), "claude-haiku-5-5")
        self.assertEqual(answer.text, "A summary, made up.", "its system text changed: the one-time call")
        self.assertTrue(_wait(self.ready))
        again = self.provider.invoke(self.request("hi again", system="be very brief"), "claude-haiku-5-5")
        self.assertTrue(again.text.startswith("echo 1:"), "made ready with the new one")

    def test_never_for_a_call_with_tools_or_not_asking_for_one(self) -> None:
        spec = ToolSpec("run_python", "Run Python code", {"type": "object", "properties": {}})
        with_tools = ModelRequest(messages=[{"role": "user", "content": "hi"}], system="be brief", tools=[spec],
                                  metadata={"warm": "chat_fast"})
        self.assertFalse(self.provider.prepare(with_tools, "claude-haiku-5-5"))
        plain = ModelRequest(messages=[{"role": "user", "content": "hi"}], system="be brief")
        self.assertFalse(self.provider.prepare(plain, "claude-haiku-5-5"))
        self.provider.invoke(plain, "claude-haiku-5-5")
        self.assertFalse(self.ready(), "nothing made ready for a call that did not ask")

    def test_the_manager_makes_it_ready_with_the_request_as_the_call_would_have_it(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        # A MODEL ADDED (since 2026-12-16 there is no stand-in model of the app's own: with none, nothing is made ready).
        agent.app.config.set("primary_provider", "claude_code")
        agent.app.config.set("primary_model", "claude-opus-5-5")
        models = agent.app.models
        provider = models.provider(models.resolve("fast_reply").provider_id)
        handed = []
        usable = ModelAvailability(available=True, authentication_valid=True)    # (no client signed in under the tests)
        with mock.patch.object(models, "check_availability", return_value=usable), \
                mock.patch.object(models, "_check", return_value=usable), \
                mock.patch.object(provider, "prepare", create=True,
                               side_effect=lambda request, model: handed.append(request) or True), \
                mock.patch.object(provider, "invoke", side_effect=lambda request, model: handed.append(request) or
                                  ModelResponse(text='{"reply": "3.", "full_agent": "stop"}', usage=ModelUsage())):
            two = agent.app.two_speed
            two.models = models
            self.assertTrue(two.prepare_quick())
            two._quick("1+2=?", [], [])
        ready, judging, called = handed
        self.assertEqual((judging.task, judging.metadata), ("chat_goes_on", {"warm": "chat_goes_on"}),
                         "and one for whether a message goes on with the one above it (2026-12-11)")
        self.assertEqual(judging.reasoning_effort or "", models.lowest_effort(provider.provider_id, models.resolve(
            "fast_reply").model_id), "one word: the least thinking, whatever was chosen")
        self.assertEqual(ready.system, called.system, "the same system text, its language said, as the call's")
        self.assertEqual(ready.reasoning_effort, called.reasoning_effort)
        self.assertEqual(ready.metadata, called.metadata)


if __name__ == "__main__":
    unittest.main()
