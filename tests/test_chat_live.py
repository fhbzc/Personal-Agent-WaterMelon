"""THE MAIN CHAT, STEP 7a (the user, 2026-11-22): the quick voice and the full agent begun at once and ONE answer shown
("快慢两个同时开始"); every answer with the time it took ("每个回答都显示总用时"); and the side panel's conversation in
ONE LIVE CLAUDE CODE SESSION ("这些都可以") - begun at its first message, the new message alone each turn after, ended
when idle, when its model changes, past its window, and begun again from the store.

No real model and never the real client: models stood in by the tests, and a stand-in for Claude Code that speaks its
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

from personalized_agent.agent.core import agent_core
from personalized_agent.agent.core.turn_control import TurnControl
from personalized_agent.models.base import AvailabilityState, ModelInvocationError, ModelRequest, ModelUsage, ToolSpec
from personalized_agent.models.providers import claude_code_provider as cc
from personalized_agent.models.providers import claude_live

FAKE = Path(__file__).resolve().parent / "claude_stream_fake.py"
SPEC = ToolSpec("run_python", "Run Python code", {"type": "object", "properties": {"code": {"type": "string"}}})


def _answer(text: str) -> SimpleNamespace:
    return SimpleNamespace(text=text, tool_calls=[], usage=ModelUsage(), stop_reason="end_turn", raw_content=None,
                           model="", provider="", session={})


def _wait(until, seconds: float = 10.0, every: float = 0.02) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if until():
            return True
        time.sleep(every)
    return bool(until())


# -- 1. both at once, one answer, its time ---------------------------------------------------------------------------
def _two_speeds(test: unittest.TestCase) -> None:
    """A chat at two speeds whose quick voice and full agent the test answers (`test.quick`, `test.slow`)."""
    test.agent = TemporaryAgent()
    test.addCleanup(test.agent.cleanup)
    test.app = test.agent.app
    test.two = test.app.two_speed
    test.asked = []
    test.told = []
    test.two.on_change = test.told.append

    class Models:
        def __init__(self, real):
            self.real = real

        def __getattr__(self, name):
            return getattr(self.real, name)

        def invoke(self, request, role="primary"):
            test.asked.append(role)
            return test.quick(request) if role == "fast_reply" else test.slow(request)
    test.app.agent.models = test.two.models = Models(test.app.agent.models)
    test.slow_began = threading.Event()


class BothAtOnceTests(unittest.TestCase):
    """The user, 2026-11-22: "快慢两个同时开始" - fast enough, the slow one called off; not enough, the fast one never
    shown; the slow one never called off once it acted."""

    def setUp(self) -> None:
        _two_speeds(self)
        # BOTH AT ONCE while the full agent's cache is warm (2026-11-29) - these are that case; ColdCacheTests the other.
        warm = mock.patch.object(type(self.two), "_warm", return_value=True)
        warm.start()
        self.addCleanup(warm.stop)

    def _done(self, turn):
        self.assertTrue(_wait(lambda: self.two.state(turn)["state"] != "running"), "the full agent never finished")
        return self.two.state(turn)

    def _quiet(self, conversation):
        self.assertTrue(_wait(lambda: not self.two.working(conversation)), "the full agent's turn never ended")

    def _messages(self, conversation):
        return [(one["role"], (one.get("metadata") or {}).get("layer"), one["content"])
                for one in self.app.conversations.messages(conversation, limit=None)]

    def test_both_begin_at_once_and_not_enough_the_quick_one_is_never_shown(self) -> None:
        def slow(request):
            self.slow_began.set()
            return _answer("Two meetings today: at ten and at four.")

        def quick(request):
            self.assertTrue(self.slow_began.wait(10), "the full agent began while the quick voice still thought")
            return _answer(json.dumps({"reply": "Let me look.", "full_agent": "run"}))
        self.slow, self.quick = slow, quick
        said = self.two.send("What is on today?")
        self.assertEqual(said["answer"], "", "the quick reply never shown")
        self.assertTrue(said["turn"])
        self.assertGreater(said["started"], 0)
        state = self._done(said["turn"])
        self.assertEqual(state["answer"], "Two meetings today: at ten and at four.")
        self.assertIsInstance(state["took_seconds"], float)
        kept = self._messages(said["conversation_id"])
        self.assertEqual([(role, layer) for role, layer, _ in kept], [("user", None), ("assistant", "full")],
                         "one answer, the full agent's - its own, not folded under anything")
        self.assertFalse(any("Let me look." in words for _, _, words in kept))
        self.assertIn(said["turn"], self.told, "its answer is told to the page")

    def test_its_x_while_it_thinks_takes_the_message_back_as_if_never_said(self) -> None:
        """The user, 2026-11-29: "每次模型在think的时候，你都可以有一个按钮（比如叉叉），可以停止模型的思考（等于没说话）"."""
        stopped, heard = threading.Event(), []

        def slow(request):
            heard.append(json.dumps(request.messages, ensure_ascii=False, default=str))
            if len(heard) == 1:
                self.slow_began.set()
                self.assertTrue(_wait(lambda: request.cancelled is not None and request.cancelled(), 10))
                stopped.set()
                return _answer("Never kept.")
            return _answer("Lunch is at one.")

        def quick(request):
            self.slow_began.wait(10)
            said = self.two.stop(key="stop_k1")             # pressed while both think
            self.assertTrue(said["stopped"])
            return _answer(json.dumps({"reply": "Hello!", "full_agent": "stop"}))
        self.slow, self.quick = slow, quick
        said = self.two.send("Book the harbour room for Wren", stop_key="stop_k1")
        self.assertEqual((said.get("stopped"), said["answer"], said["turn"]), (True, "", ""))
        self.assertTrue(stopped.wait(10))
        self._quiet(said["conversation_id"])
        self.assertEqual(self._messages(said["conversation_id"]), [], "as if never said - nor answered")
        self.assertEqual(self.two.stop(key="stop_k1")["stopped"], True, "pressed twice: still stopped")
        self.assertFalse(self.two.stop(key="stop_none")["stopped"])
        # Its session heard it: told at the next turn, once.
        self.quick = lambda request: _answer(json.dumps({"reply": "", "full_agent": "run"}))
        again = self.two.send("When is lunch?", said["conversation_id"])
        self.assertEqual(self._done(again["turn"])["answer"], "Lunch is at one.")
        self.assertIn("THE USER TOOK BACK", heard[-1])
        self.assertIn("Book the harbour room for Wren", heard[-1])

    def test_its_x_once_it_acted_does_not_stop_it(self) -> None:
        said_stop = {}

        def slow(request):
            control = request.cancelled
            control.acting("send_message")
            said_stop.update(self.two.stop(turn=self.turn_now()))
            return _answer("Sent.")
        self.turn_now = lambda: next(iter(k for k, v in self.two._stoppable.items() if k.startswith("turn")))
        self.slow = slow
        self.quick = lambda request: _answer(json.dumps({"reply": "", "full_agent": "run"}))
        said = self.two.send("Send it")
        self.assertEqual(self._done(said["turn"])["answer"], "Sent.")
        self.assertEqual(said_stop, {"stopped": False, "why": "it has already begun to act (send_message)"})
        self.assertEqual([role for role, _, _ in self._messages(said["conversation_id"])], ["user", "assistant"])

    def test_fast_enough_the_full_agent_is_called_off_and_nothing_of_it_kept(self) -> None:
        stopped = threading.Event()

        def slow(request):
            self.slow_began.set()
            self.assertTrue(_wait(lambda: request.cancelled is not None and request.cancelled(), 10),
                            "the call under way is told it is called off")
            stopped.set()
            return _answer("Too late: this is never kept.")

        def quick(request):
            self.slow_began.wait(10)
            return _answer(json.dumps({"reply": "Hello!", "full_agent": "stop"}))
        self.slow, self.quick = slow, quick
        said = self.two.send("hi")
        self.assertEqual((said["answer"], said["layer"], said["turn"]), ("Hello!", "fast", ""))
        self.assertIsInstance(said["took_seconds"], float)
        self.assertTrue(stopped.wait(10))
        self._quiet(said["conversation_id"])
        kept = self._messages(said["conversation_id"])
        self.assertEqual(kept, [("user", None, "hi"), ("assistant", "fast", "Hello!")], "no half turn in the store")
        meta = self.app.conversations.messages(said["conversation_id"], limit=None)[-1]["metadata"]
        self.assertEqual(meta["took_seconds"], said["took_seconds"])
        self.assertEqual(self.told, [], "a turn called off is never told to the page")

    def test_called_off_while_it_waited_it_never_begins(self) -> None:
        self.quick = lambda request: _answer(json.dumps({"reply": "Hello!", "full_agent": "stop"}))
        self.slow = lambda request: _answer("never")
        held = threading.Event()
        real = self.app.agent.handle_message
        began = []

        def first(text, *args, **kwargs):
            began.append(text)
            if text == "Book the room":
                held.wait(10)
            return real(text, *args, **kwargs)
        self.app.agent.handle_message = first
        self.quick = lambda request: _answer(json.dumps({"reply": "On it.", "full_agent": "run"}))
        one = self.two.send("Book the room")
        self.assertTrue(_wait(lambda: began == ["Book the room"]))
        self.quick = lambda request: _answer(json.dumps({"reply": "Hello!", "full_agent": "stop"}))
        two = self.two.send("hi", one["conversation_id"])
        self.assertTrue(two["queued"], "what is above it first (the user, 2026-12-11: agent/chat_queue.py)")
        held.set()
        self._done(one["turn"])
        self.assertEqual(self._done(two["turn"])["answer"], "Hello!", "the quick voice's, after it")
        self._quiet(one["conversation_id"])
        self.assertEqual(began, ["Book the room"], "the turn called off while it waited never began")

    def test_a_full_agent_that_acted_is_never_called_off_and_its_answer_is_the_one(self) -> None:
        acted = threading.Event()

        def slow(request):
            request.tool_runner("todo_add", {"text": "Buy loose-leaf tea"})       # it acts
            acted.set()
            return _answer("Added: buy loose-leaf tea.")

        def quick(request):
            self.assertTrue(acted.wait(10))
            return _answer(json.dumps({"reply": "Hi!", "full_agent": "stop"}))
        self.slow, self.quick = slow, quick
        said = self.two.send("Add tea to my list, thanks")
        self.assertEqual(said["answer"], "", "the quick reply is not shown once the full agent acted")
        self.assertEqual(self._done(said["turn"])["answer"], "Added: buy loose-leaf tea.")
        kept = self._messages(said["conversation_id"])
        self.assertEqual([(role, layer) for role, layer, _ in kept], [("user", None), ("assistant", "full")])

    def test_one_that_only_read_is_still_called_off(self) -> None:
        read = threading.Event()

        def slow(request):
            request.tool_runner("search_conversations", {"query": "tea"})         # it only reads
            read.set()
            _wait(lambda: request.cancelled(), 10)
            return _answer("never kept")

        def quick(request):
            self.assertTrue(read.wait(10))
            return _answer(json.dumps({"reply": "Hi!", "full_agent": "stop"}))
        self.slow, self.quick = slow, quick
        said = self.two.send("thanks")
        self.assertEqual(said["answer"], "Hi!")
        self._quiet(said["conversation_id"])
        self.assertEqual([layer for _, layer, _ in self._messages(said["conversation_id"])], [None, "fast"])

    def test_with_a_file_or_in_slow_mode_the_quick_voice_is_not_asked(self) -> None:
        self.quick = lambda request: self.fail("never asked")
        self.slow = lambda request: _answer("Read it: plant in spring.")
        one = self.app.chat_files.save("notes.txt", b"plant in spring")
        said = self.two.send("Look", attachments=[one["id"]])
        self.assertEqual(said["answer"], "")
        self.assertEqual(self._done(said["turn"])["answer"], "Read it: plant in spring.")
        slow = self.two.send("And again", said["conversation_id"], quick=False)
        self.assertEqual(self._done(slow["turn"])["answer"], "Read it: plant in spring.")
        self.assertNotIn("fast_reply", self.asked)

    def test_what_it_writes_is_held_till_it_is_the_answer(self) -> None:
        written = threading.Event()
        shown = []

        def slow(request):
            request.on_text("Two meetings")
            written.set()
            return _answer("Two meetings today.")

        def quick(request):
            self.assertTrue(written.wait(10))
            self.assertEqual(shown, [], "nothing of it shown while it may still be called off")
            return _answer(json.dumps({"reply": "Looking.", "full_agent": "run"}))
        self.slow, self.quick = slow, quick
        real = self.app.agent._reply_so_far

        def seen(task_id, text, told, control=None):
            def heard(words):
                shown.append(words)
                if callable(told):
                    told(words)
            return real(task_id, text, heard, control)
        self.app.agent._reply_so_far = seen
        said = self.two.send("What is on?")
        self._done(said["turn"])
        self.assertEqual(shown[:1], ["Two meetings"], "shown at once when it is the answer")

    def test_the_turn_control_is_one_decision(self) -> None:
        control = TurnControl()
        self.assertTrue(control.acting("todo_add"))
        self.assertFalse(control.cancel(), "acted: never called off")
        other = TurnControl()
        self.assertTrue(other.cancel())
        self.assertFalse(other.acting("todo_add"), "called off: the tool never runs")
        self.assertFalse(other.settle(), "called off: its answer never kept")
        settled = TurnControl()
        self.assertTrue(settled.settle())
        self.assertFalse(settled.cancel())


class ColdCacheTests(unittest.TestCase):
    """The user, 2026-11-29: "可以的" - the full agent's last turn over five minutes ago (its cache cold): the quick voice
    first, the full agent begun only when it must; within five minutes, both at once as before."""

    _done = BothAtOnceTests._done
    _messages = BothAtOnceTests._messages

    def setUp(self) -> None:
        _two_speeds(self)

    def test_cold_the_quick_voice_alone_and_the_full_agent_never_begun(self) -> None:
        self.slow = lambda request: (self.slow_began.set(), _answer("never"))[1]
        self.quick = lambda request: _answer(json.dumps({"reply": "Hello!", "full_agent": "stop"}))
        said = self.two.send("hi")
        self.assertEqual((said["answer"], said["layer"], said["turn"]), ("Hello!", "fast", ""))
        self.assertFalse(self.slow_began.wait(1.0), "nothing begun, nothing spent")
        self.assertEqual(self.asked, ["fast_reply"])
        self.assertEqual(self._messages(said["conversation_id"]), [("user", None, "hi"), ("assistant", "fast", "Hello!")])

    def test_cold_the_full_agent_after_the_quick_voice_then_warm_both_at_once(self) -> None:
        order = []

        def slow(request):
            order.append("full")
            self.slow_began.set()
            return _answer("Two meetings today.")

        def quick(request):
            order.append("quick")
            return _answer(json.dumps({"reply": "Let me look.", "full_agent": "run"}))
        self.slow, self.quick = slow, quick
        said = self.two.send("What is on today?")
        self.assertEqual(self._done(said["turn"])["answer"], "Two meetings today.")
        self.assertEqual(order, ["quick", "full"], "cold: the full agent begun after the quick voice said it must")
        self.assertTrue(self.two._warm(said["conversation_id"]), "warm now")
        began_first = threading.Event()

        def quick_after(request):
            began_first.set() if self.slow_began.wait(10) else None
            return _answer(json.dumps({"reply": "Let me look.", "full_agent": "run"}))
        self.slow_began.clear()
        self.quick = quick_after
        again = self.two.send("And tomorrow?", said["conversation_id"])
        self._done(again["turn"])
        self.assertTrue(began_first.is_set(), "warm: the full agent began beside the quick voice")
        with mock.patch.object(type(self.two), "WARM_SECONDS", 0.0):
            self.assertFalse(self.two._warm(said["conversation_id"]))


# -- 2. the stand-in client --------------------------------------------------------------------------------------------
class _StandIn:
    """The stand-in Claude Code: a launcher for it, its log, and a home of its own."""

    def __init__(self, test: unittest.TestCase) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="pa-live-")).resolve()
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

    def live_starts(self) -> list:
        return [one for one in self.events("start") if one.get("live")]


class _Settings(dict):
    def get(self, key, default=None):
        return super().get(key, default)

    def set(self, key, value, internal=False):
        self[key] = value


class TheLiveSessionTests(unittest.TestCase):
    """models/providers/claude_live.py, with the stand-in."""

    def setUp(self) -> None:
        self.stand_in = _StandIn(self)
        self.provider = cc.ClaudeCodeProvider(settings=_Settings(local_client_path=str(self.stand_in.cli)))
        self.addCleanup(lambda: claude_live.pool_of(self.provider).close_all("the test is over"))
        self.ran = []

    def ask(self, text, model="claude-opus-5-5", cancelled=None, runner=None, **live):
        request = ModelRequest(
            messages=[{"role": "user", "content": text}], system="be brief", tools=[SPEC],
            tool_runner=runner or (lambda name, arguments: (self.ran.append(name), {"stdout": "42"})[1]),
            cancelled=cancelled,
            live={"key": "chat:c1", "system": "be brief", "opening": "[THE CONVERSATION SO FAR: made up]\n",
                  "since": "", "message": text, "window": 100_000, **live})
        return self.provider.invoke(request, model)

    def pool(self):
        return claude_live.pool_of(self.provider)

    def test_one_process_the_new_message_alone_and_the_cache_read_grows(self) -> None:
        first = self.ask("Say the word apple.")
        second = self.ask("And now pear.")
        third = self.ask("And plum.")
        self.assertEqual(len(self.stand_in.live_starts()), 1, "one process for all three")
        self.assertEqual([one.session["fresh"] for one in (first, second, third)], [True, False, False])
        turns = [one["text"] for one in self.stand_in.events("turn")]
        self.assertIn("[THE CONVERSATION SO FAR", turns[0], "the conversation so far, once, at its start")
        self.assertEqual(turns[1:], ["And now pear.", "And plum."], "then each new message alone")
        reads = [one.usage.cached_input_tokens for one in (first, second, third)]
        self.assertEqual(reads[0], 0)
        self.assertLess(reads[1], reads[2], "what it held read from the cache, more each turn")
        self.assertEqual(third.text, "echo 3: And plum.")
        start = self.stand_in.live_starts()[0]["args"]
        for flag in ("--strict-mcp-config", "--mcp-config", "--session-id"):
            self.assertIn(flag, start)
        # ITS SESSION KEPT, TO BE RESUMED (2026-11-29) - under an id that says it is the agent's.
        self.assertNotIn("--no-session-persistence", start)
        from personalized_agent.common.agent_sessions import is_agent_session
        self.assertTrue(is_agent_session(start[start.index("--session-id") + 1]))
        self.assertEqual(start[start.index("--input-format") + 1], "stream-json")
        self.assertIsNone(third.usage.cost_usd, "estimated from its tokens: a session's own sum is not the turn's")

    def test_one_file_kept_under_claude_projects_and_let_go_when_ended_for_good(self) -> None:
        """The user, 2026-11-29: "意聊天的会话文件存在 ~/.claude/projects 可以的" - one a conversation; ended for good, gone."""
        records = []
        self.ask("one", on_session=records.append)
        self.ask("two", on_session=records.append)
        kept = list((self.stand_in.home / ".claude" / "projects").glob("*/*.jsonl"))
        self.assertEqual(len(kept), 1, "one file for the conversation")
        self.assertEqual(kept[0].stem, records[-1]["id"])
        self.assertEqual((records[-1]["provider"], records[-1]["turns"]), ("claude_code", 2))
        # Its command changed: ended for good - its file let go, its record too.
        self.ask("three", model="claude-sonnet-5-5", on_session=records.append)
        self.assertFalse(kept[0].exists(), "the old session's file let go")
        self.assertIn(None, records)

    def test_resumed_after_the_application_stopped_given_only_what_is_new(self) -> None:
        """2026-11-29: begun again after a restart it wrote its opening to the cache again (~$1); resumed, it reads it."""
        records = []
        self.ask("Say the word apple.", on_session=records.append)
        self.ask("And now pear.", on_session=records.append)
        self.pool().close_all("the application stopped")
        said = self.ask("And plum.", resume=records[-1], on_session=records.append,
                        since="[SAID IN THIS CONVERSATION THAT YOU HAVE NOT BEEN GIVEN - a notice]\n")
        starts = self.stand_in.live_starts()
        self.assertEqual(len(starts), 2)
        self.assertEqual(starts[1]["resumed"], records[0]["id"], "taken up by its id")
        self.assertNotIn("--session-id", starts[1]["args"])
        self.assertFalse(said.session["fresh"])
        last = self.stand_in.events("turn")[-1]["text"]
        self.assertNotIn("[THE CONVERSATION SO FAR", last, "not given the opening again")
        self.assertIn("a notice", last, "what it had not heard")
        self.assertTrue(last.endswith("And plum."))
        self.assertEqual(records[-1]["turns"], 3, "its turns counted on")

    def test_not_resumed_when_too_old_changed_or_ended_for_good_and_a_refused_resume_begun_anew(self) -> None:
        records = []
        self.ask("one", on_session=records.append)
        self.pool().close_all("the application stopped")
        old = dict(records[-1], at=records[-1]["at"] - claude_live.IDLE_SECONDS - 5)
        said = self.ask("two", resume=old, on_session=records.append)
        self.assertTrue(said.session["fresh"], "past the hour: begun anew")
        self.assertFalse(any((self.stand_in.home / ".claude" / "projects").glob(f"*/{old['id']}.jsonl")),
                         "and the old file let go")
        self.pool().close_all("the application stopped")
        gone = dict(records[-1], id=records[-1]["id"][:-4] + "beef")       # its file not there: refused by the client
        said = self.ask("three", resume=gone, on_session=records.append)
        self.assertTrue(said.session["fresh"], "a resume refused: begun anew, the turn answered")
        self.assertEqual(said.text, "echo 1: three")
        live = records[-1]
        self.pool().close(  # its command changed meanwhile: ended for good, never taken up again
            "chat:c1", "its model, tools or instructions changed")
        said = self.ask("four", resume=live, on_session=records.append)
        self.assertTrue(said.session["fresh"])

    def test_each_turns_tools_run_by_that_turn_through_the_server_kept_with_it(self) -> None:
        mine, theirs = [], []
        said = self.ask("first [[tool:run_python]]", runner=lambda name, arguments: (mine.append(name), {"a": 1})[1])
        self.assertIn('run_python said {"a": 1}', said.text)
        self.assertEqual([one["name"] for one in said.tool_exchanges], ["run_python"])
        again = self.ask("second [[tool:run_python]]",
                         runner=lambda name, arguments: (theirs.append(name), {"b": 2})[1])
        self.assertIn('run_python said {"b": 2}', again.text)
        self.assertEqual((mine, theirs), (["run_python"], ["run_python"]), "each turn's own runner")
        self.assertEqual(len(self.stand_in.live_starts()), 1)

    def test_ended_when_idle_and_begun_again_from_the_opening(self) -> None:
        self.assertEqual(claude_live.IDLE_SECONDS, 300, "five minutes, as the cache keeps it (2026-12-02)")
        self.pool().idle_seconds = 0.6
        self.ask("one")
        self.assertTrue(_wait(lambda: not self.pool().held("chat:c1")["alive"], 15), "ended once idle")
        self.assertTrue(_wait(lambda: bool(self.stand_in.events("eof")), 10), "its input closed: it ended")
        again = self.ask("two")                          # no record given: begun again
        self.assertTrue(again.session["fresh"])
        self.assertEqual(len(self.stand_in.live_starts()), 2)
        self.assertIn("[THE CONVERSATION SO FAR", self.stand_in.events("turn")[-1]["text"],
                      "begun again from the conversation as the store has it")

    def test_begun_again_when_its_model_changes(self) -> None:
        self.ask("one")
        again = self.ask("two", model="claude-sonnet-5-5")
        self.assertTrue(again.session["fresh"])
        starts = self.stand_in.live_starts()
        self.assertEqual(len(starts), 2)
        self.assertEqual(starts[1]["args"][starts[1]["args"].index("--model") + 1], "claude-sonnet-5-5")
        self.assertTrue(_wait(lambda: len(self.stand_in.events("eof")) == 1), "the first one ended")
        # And its system text, the same.
        self.assertTrue(self.ask("three", system="be very brief").session["fresh"])

    def test_begun_again_past_its_window(self) -> None:
        self.ask("x" * 300, window=400)
        self.assertFalse(self.ask("y" * 300, window=400).session["fresh"], "still within it")
        self.assertTrue(self.ask("z", window=400).session["fresh"], "past it: begun again from the opening")
        self.assertEqual(len(self.stand_in.live_starts()), 2)

    def test_called_off_it_is_told_to_stop_and_goes_on(self) -> None:
        stop = {"now": False}
        threading.Timer(0.8, lambda: stop.update(now=True)).start()
        with self.assertRaises(ModelInvocationError) as said:
            self.ask("think long [[wait]]", cancelled=lambda: stop["now"])
        self.assertIn("stopped", str(said.exception))
        self.assertEqual(len(self.stand_in.events("interrupted")), 1, "told to stop, as the client's SDK tells it")
        self.assertTrue(self.pool().held("chat:c1")["alive"], "stopped as told: kept")
        self.assertFalse(self.ask("and now?").session["fresh"])
        self.assertEqual(len(self.stand_in.live_starts()), 1)

    def test_called_off_and_deaf_it_is_ended_and_begun_again(self) -> None:
        stop = {"now": False}
        threading.Timer(0.5, lambda: stop.update(now=True)).start()
        with mock.patch.object(claude_live, "INTERRUPT_SECONDS", 1.0):
            with self.assertRaises(ModelInvocationError):
                self.ask("think long [[deaf]]", cancelled=lambda: stop["now"])
        self.assertFalse(self.pool().held("chat:c1")["alive"], "it did not stop: ended")
        self.assertTrue(self.ask("and now?").session["fresh"], "the next turn begins it again")

    def test_a_failed_turn_ends_it_and_is_said_as_a_call_says_it(self) -> None:
        self.ask("one")
        with self.assertRaises(ModelInvocationError) as said:
            self.ask("[[limit]]")
        self.assertIs(said.exception.availability.state, AvailabilityState.RATE_LIMITED)
        self.assertTrue(self.ask("two").session["fresh"])
        with self.assertRaises(ModelInvocationError):
            self.ask("[[exit]]")
        self.assertTrue(self.ask("three").session["fresh"])

    def test_gone_while_it_waited_it_is_begun_again(self) -> None:
        self.ask("one")
        session = self.pool()._sessions["chat:c1"]
        from personalized_agent.common import children
        children.end_tree(session.process)
        self.assertTrue(_wait(lambda: session.process.poll() is not None))
        self.assertTrue(self.ask("two").session["fresh"])

    def test_without_its_tools_no_session(self) -> None:
        request = ModelRequest(messages=[{"role": "user", "content": "hi"}], system="be brief",
                               live={"key": "chat:c1", "message": "hi"})
        self.provider.invoke(request, "claude-opus-5-5")
        self.assertEqual(self.stand_in.live_starts(), [], "no tools run by the agent: a call of its own, as ever")
        self.assertEqual(len(self.stand_in.events("once")), 1)


# -- 3. the agent's side panel conversation ----------------------------------------------------------------------------
class TheSidePanelInOneSessionTests(unittest.TestCase):
    """agent/core/live_chat.py with the real model manager, Claude Code first on the list - the stand-in."""

    def setUp(self) -> None:
        self.stand_in = _StandIn(self)
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("local_client_path", str(self.stand_in.cli))
        self.app.config.set("model_chain", [{"provider": "claude_code", "model": "claude-opus-5-5"}])
        self.side = self.app.side_conversation()
        provider = self.app.agent.models.provider("claude_code")
        self.addCleanup(lambda: claude_live.pool_of(provider).close_all("the test is over"))
        self.provider = provider

    def say(self, text, conversation=None):
        return self.app.agent.handle_message(text, conversation or self.side, chat=True)

    def test_the_side_panels_conversation_one_process_the_new_message_alone(self) -> None:
        first = self.say("Remember the fig tree by the gate.")
        second = self.say("And the plum?")
        self.assertEqual(len(self.stand_in.live_starts()), 1)
        turns = [one["text"] for one in self.stand_in.events("turn")]
        self.assertIn("Remember the fig tree", turns[0])
        self.assertIn("And the plum?", turns[1])
        self.assertNotIn("fig tree", turns[1], "the earlier turn is not sent again")
        self.assertNotIn("YOUR MEMORY AND NOTES", turns[1], "the notes again only when they change")
        self.assertTrue(first["live"]["fresh"])
        self.assertFalse(second["live"]["fresh"])
        kept = self.app.conversations.messages(self.side, limit=None)
        self.assertEqual([one["role"] for one in kept], ["user", "assistant", "user", "assistant"],
                         "the store is the truth: every turn kept there")
        self.assertIsInstance(kept[-1]["metadata"]["took_seconds"], float)
        calls = [one for one in list(self.app.agent.models.observability._model_calls)
                 if one["task"] == "agent_instruction"]
        self.assertEqual(len(calls), 2)
        self.assertGreater(calls[1]["cached_input_tokens"], 0, "each turn's cache read recorded")

    def test_after_a_restart_the_side_panels_session_resumed_from_what_was_kept(self) -> None:
        """The user, 2026-11-29: "这个都可以的" - what the session heard and its record kept in the database; the
        application started again, the next message resumes it and gives it only that message."""
        self.say("Remember the fig tree by the gate.")
        self.say("And the plum?")
        claude_live.pool_of(self.provider).close_all("the application stopped")
        self.app.agent.live_chat._states.clear()           # nothing of it left in memory, as after a restart
        third = self.say("And the pear?")
        starts = self.stand_in.live_starts()
        self.assertEqual(len(starts), 2)
        self.assertTrue(starts[1]["resumed"], "resumed by its id")
        last = self.stand_in.events("turn")[-1]["text"]
        self.assertNotIn("THIS CONVERSATION SO FAR", last)
        self.assertNotIn("fig tree", last, "what it heard before is not sent again")
        self.assertIn("And the pear?", last)
        self.assertFalse(third["live"]["fresh"])

    def test_another_conversation_or_another_provider_has_no_session(self) -> None:
        other = self.app.conversations.ensure(None)
        self.assertEqual(agent_core.budgets(other), (agent_core.CLI_HISTORY_BUDGET_CHARS,
                                                     agent_core.CLI_RECENT_BUDGET_CHARS))
        self.assertEqual(agent_core.budgets(self.side), (agent_core.CLI_HISTORY_BUDGET_CHARS,
                                                         agent_core.CLI_RECENT_BUDGET_CHARS),
                         "its live session's opening, the smaller window too (2026-12-02)")
        self.say("Hello there", other)
        self.assertEqual(self.stand_in.live_starts(), [], "a call of its own, as ever")
        self.assertEqual(len(self.stand_in.events("once")), 1)
        self.app.config.set("model_chain", [{"provider": "offline", "model": "offline"},
                                            {"provider": "claude_code", "model": "claude-opus-5-5"}])
        self.assertFalse(self.app.agent.live_chat.applies(self.side), "Claude Code not first: no session")
        self.app.config.set("model_chain", [{"provider": "claude_code", "model": "claude-opus-5-5"}])
        self.app.config.set("chat_live_session", False)
        self.assertFalse(self.app.agent.live_chat.applies(self.side))

    def test_what_it_has_not_heard_goes_with_the_next_message(self) -> None:
        self.say("Good morning")
        self.app.conversations.add_message(self.side, "assistant", "Your train to Bath leaves at 9:40.",
                                           metadata={"origin": "notification"})
        self.say("Thanks - and the return?")
        last = self.stand_in.events("turn")[-1]["text"]
        self.assertIn("THAT YOU HAVE NOT BEEN GIVEN", last)
        self.assertIn("Your train to Bath leaves at 9:40.", last)
        self.assertNotIn("Good morning", last, "only what it has not heard")
        self.say("And Sunday?")
        self.assertNotIn("train to Bath", self.stand_in.events("turn")[-1]["text"], "given once")

    def test_past_its_window_begun_again_from_the_summary_and_the_recent_turns(self) -> None:
        with mock.patch.object(agent_core, "HISTORY_BUDGET_CHARS", 3000), \
                mock.patch.object(agent_core, "RECENT_BUDGET_CHARS", 1500), \
                mock.patch.object(agent_core, "CLI_HISTORY_BUDGET_CHARS", 3000), \
                mock.patch.object(agent_core, "CLI_RECENT_BUDGET_CHARS", 1500):
            for n in range(6):
                self.say(f"Note {n}: " + "the hedge by the orchard wants cutting back " * 20)
        starts = self.stand_in.live_starts()
        self.assertGreaterEqual(len(starts), 2, "past its window: begun again")
        openings = [one["text"] for one in self.stand_in.events("turn") if "THIS CONVERSATION SO FAR" in one["text"]]
        self.assertGreaterEqual(len(openings), 2)
        self.assertIn("Earlier, summarised", openings[-1], "from the summary")
        self.assertIn("A summary, made up.", openings[-1])
        self.assertIn("The messages since, word for word", openings[-1], "and the recent turns")

    def test_a_turn_called_off_in_it_is_stopped_and_told_with_the_next(self) -> None:
        two = self.app.two_speed
        real = self.app.agent.models
        stand_in = self.stand_in
        warm = mock.patch.object(type(two), "_warm", return_value=True)   # both at once (2026-11-29)
        warm.start()
        self.addCleanup(warm.stop)

        class Models:
            def __getattr__(self, name):
                return getattr(real, name)

            def invoke(self, request, role="primary"):
                if role == "fast_reply":
                    # The full agent's turn under way in its session first.
                    _wait(lambda: any("[[wait]]" in one["text"] for one in stand_in.events("turn")), 20)
                    return _answer(json.dumps({"reply": "Hello there!", "full_agent": "stop"}))
                return real.invoke(request, role)
        self.app.agent.models = two.models = Models()
        said = two.send("hi [[wait]]", self.side)
        self.assertEqual((said["answer"], said["turn"]), ("Hello there!", ""))
        self.assertTrue(_wait(lambda: not two.working(self.side), 15))
        self.assertTrue(_wait(lambda: bool(self.stand_in.events("interrupted")), 10), "told to stop")
        kept = [(one["role"], one["content"]) for one in self.app.conversations.messages(self.side, limit=None)]
        self.assertEqual(kept, [("user", "hi [[wait]]"), ("assistant", "Hello there!")], "no half turn kept")
        self.app.agent.models = two.models = real
        self.say("What time is it in Lisbon?")
        self.assertEqual(len(self.stand_in.live_starts()), 1, "the session went on")
        last = self.stand_in.events("turn")[-1]["text"]
        self.assertIn("WAS STOPPED", last)
        self.assertIn("Hello there!", last, "the answer the user saw, given to it")


if __name__ == "__main__":
    unittest.main()
