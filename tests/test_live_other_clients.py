"""THE SIDE PANEL'S CONVERSATION CARRIED ON IN CODEX AND ANTIGRAVITY TOO (the user, 2026-11-29: "可以，你继续吧"; "修").
Measured that day with the real clients on made-up text: a conversation sent whole to a new process read nothing of
itself from the cache, carried on it did - Codex keyed by its thread (`exec resume`), agy by its conversation
(`--conversation`). And a resumed Codex turn reports the THREAD's usage so far: counted as the turn's own. No real
client here: Codex's runs stood in for, a fake agy (tests/test_antigravity_sessions.py)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401

from personalized_agent.models.base import ModelRequest, ModelUsage, ToolSpec
from personalized_agent.models.providers import antigravity_provider as ag
from personalized_agent.models.providers import codex_provider as cp
from test_antigravity_sessions import TOOLS, _FakeAgy

SPEC = ToolSpec("current_time", "The time now", {"type": "object", "properties": {}}, read_only=True)


def _live(records, given, message, resume=None, since="", window=400_000):
    return {"key": "chat:c1", "system": "be brief", "opening": "[THIS CONVERSATION SO FAR: made up]\n",
            "since": since, "message": message, "window": window, "resume": resume,
            "on_given": given.append, "on_session": records.append}


def _codex_events(thread, whole, cached, out=5, text="ok"):
    return "\n".join(json.dumps(one) for one in (
        {"type": "thread.started", "thread_id": thread},
        {"type": "item.completed", "item": {"type": "agent_message", "text": text}},
        {"type": "turn.completed", "usage": {"input_tokens": whole, "cached_input_tokens": cached,
                                             "output_tokens": out}}))


class CodexThreadTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="pa-codex-home-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        env = mock.patch.dict(os.environ, {"USERPROFILE": str(self.home), "HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        self.provider = cp.CodexProvider(workspace=self.home)
        for name, value in (("executable", lambda: "codex"), ("_takes", lambda flag: True),
                            ("_read_plan_later", lambda force=False: None)):
            patcher = mock.patch.object(self.provider, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.runs = []
        self.answers = []

        def run(command, input=None, **kwargs):
            self.runs.append((list(command), input))
            return self.answers.pop(0)
        patcher = mock.patch.object(cp.children, "run", side_effect=run)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _ask(self, message, records, given, resume=None, since=""):
        request = ModelRequest(messages=[{"role": "user", "content": message}], system="be brief", tools=[SPEC],
                               tool_runner=lambda name, args: {"now": "12:00"},
                               live=_live(records, given, message, resume, since), task="agent_instruction")
        return self.provider.invoke(request, "gpt-5.5")

    def _done(self, out, code=0, err=""):
        self.answers.append(subprocess.CompletedProcess(["codex"], code, out, err))

    def test_begun_kept_then_resumed_with_only_what_is_new_counted_as_the_turn_alone(self) -> None:
        records, given = [], []
        thread = "01a22941-efb8-7732-a466-3cf983ffc3d3"
        self._done(_codex_events(thread, 27020, 16384))
        first = self._ask("How many lines?", records, given)
        command, prompt = self.runs[0]
        self.assertNotIn("--ephemeral", command, "kept, to be resumed")
        self.assertIn("[THIS CONVERSATION SO FAR", prompt)
        self.assertEqual((first.usage.input_tokens, first.usage.cached_input_tokens), (10636, 16384))
        self.assertEqual((given, records[-1]["id"], records[-1]["provider"]), ([True], thread, "codex"))
        # The thread's usage so far, as `codex exec resume` reports it: both turns together (measured 2026-11-29).
        self._done(_codex_events(thread, 27020 + 27037, 16384 + 26880, out=10))
        second = self._ask("Say two.", records, given, since="[SAID SINCE: a notice]\n")
        command, prompt = self.runs[1]
        at = command.index("exec")
        self.assertEqual(command[at + 1], "resume")
        self.assertEqual(command[-2:], [thread, "-"], "the thread, then the prompt from stdin")
        self.assertNotIn("--sandbox", command)
        self.assertIn('sandbox_mode="read-only"', command, "its sandbox set the way resume takes it")
        self.assertEqual(prompt, "[SAID SINCE: a notice]\nSay two.", "only what it has not heard")
        self.assertEqual((second.usage.input_tokens, second.usage.cached_input_tokens, second.usage.output_tokens),
                         (157, 26880, 5), "the turn's own, not the thread's so far")
        self.assertEqual(given, [True, False])
        self.assertEqual(records[-1]["turns"], 2)

    def test_after_a_restart_resumed_by_the_agents_record_and_anew_when_it_does_not_fit(self) -> None:
        records, given = [], []
        thread = "01a22941-efb8-7732-a466-3cf983ffc3d3"
        self._done(_codex_events(thread, 20000, 8000))
        self._ask("one", records, given)
        self.provider._live_threads.clear()                  # as after a restart
        self._done(_codex_events(thread, 40100, 27900))
        said = self._ask("two", records, given, resume=records[-1])
        self.assertIn("resume", self.runs[-1][0])
        self.assertEqual(said.usage.cached_input_tokens, 19900)
        # Its instructions changed: begun anew, the old thread's file let go.
        stored = self.home / ".codex" / "sessions" / "2026" / "11" / "29"
        stored.mkdir(parents=True)
        old = stored / f"rollout-2026-11-29T15-41-57-{thread}.jsonl"
        old.write_text("{}\n", encoding="utf-8")
        self.provider._live_threads.clear()
        changed = dict(records[-1], fingerprint="another")
        self._done(_codex_events("01a22999-0000-7000-8000-000000000001", 20000, 8000))
        self._ask("three", records, given, resume=changed)
        self.assertNotIn("resume", self.runs[-1][0])
        self.assertFalse(old.exists())
        # An hour gone: begun anew too.
        self.provider._live_threads.clear()
        stale = dict(records[-1], at=time.time() - cp.CodexProvider.LIVE_IDLE_SECONDS - 5)
        self._done(_codex_events("01a22999-0000-7000-8000-000000000002", 20000, 8000))
        self._ask("four", records, given, resume=stale)
        self.assertNotIn("resume", self.runs[-1][0])

    def test_a_resume_refused_begun_anew_and_answered(self) -> None:
        records, given = [], []
        thread = "01a22941-efb8-7732-a466-3cf983ffc3d3"
        self._done(_codex_events(thread, 20000, 8000))
        self._ask("one", records, given)
        self._done("", code=1, err="Error: no rollout found for thread id")
        self._done(_codex_events("01a22999-0000-7000-8000-000000000003", 20000, 8000, text="anew"))
        said = self._ask("two", records, given)
        self.assertEqual(said.text, "anew")
        self.assertIn("resume", self.runs[-2][0])
        self.assertNotIn("resume", self.runs[-1][0])
        self.assertIn("[THIS CONVERSATION SO FAR", self.runs[-1][1])
        self.assertEqual(given[-1], True)

    def test_an_ordinary_call_stays_ephemeral(self) -> None:
        self._done(_codex_events("01a22999-0000-7000-8000-000000000004", 100, 0))
        self.provider.invoke(ModelRequest(messages=[{"role": "user", "content": "hi"}], system="x"), "gpt-5.5")
        self.assertIn("--ephemeral", self.runs[-1][0])

    def test_a_codex_that_says_the_turns_own_usage_left_as_it_is(self) -> None:
        plan = {"fresh": False, "so_far": {"whole": 20000, "cached": 8000, "out": 5}, "last": 20000}
        usage, _now, mine = cp.CodexProvider._turn_usage(ModelUsage(input_tokens=1000, cached_input_tokens=19500,
                                                                    output_tokens=5), plan)
        self.assertEqual((usage.input_tokens, usage.cached_input_tokens, mine), (1000, 19500, 20500))

    def test_only_a_threads_own_file_let_go(self) -> None:
        stored = self.home / ".codex" / "sessions"
        stored.mkdir(parents=True)
        mine = stored / "rollout-x-01a22941-efb8-7732-a466-3cf983ffc3d3.jsonl"
        theirs = stored / "rollout-x-01a22941-efb8-7732-a466-000000000000.jsonl"
        for one in (mine, theirs):
            one.write_text("{}", encoding="utf-8")
        cp._forget_thread("../*")
        cp._forget_thread("01a22941-efb8-7732-a466-3cf983ffc3d3")
        self.assertEqual((mine.exists(), theirs.exists()), (False, True))


class AgyConversationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = _FakeAgy()
        self.addCleanup(self.fake.close)
        self.data = Path(tempfile.mkdtemp(prefix="pa-agy-live-data-"))
        self.addCleanup(shutil.rmtree, self.data, True)
        self.provider = self.fake.provider(self.data)
        for name, value in (("_read_plan_later", lambda force=False: None),
                            ("_probe", lambda *a, **k: {"logged_in": True})):
            patcher = mock.patch.object(ag.AntigravityProvider, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _ask(self, message, records, given, resume=None, since=""):
        request = ModelRequest(messages=[{"role": "user", "content": message}], system="be brief", tools=TOOLS,
                               tool_runner=lambda name, args: {"ok": True},
                               live=_live(records, given, message, resume, since), task="agent_instruction")
        return self.provider.invoke(request, "default")

    def test_begun_with_the_opening_carried_on_with_what_is_new_and_after_a_restart(self) -> None:
        records, given = [], []
        self._ask("Remember the fig tree.", records, given)
        self.assertIn("[THIS CONVERSATION SO FAR", self.fake.state()["prompts"][-1])
        self.assertEqual((given, records[-1]["provider"], records[-1]["id"]), ([True], "antigravity", "conv-1"))
        self._ask("And the plum?", records, given, since="[SAID SINCE: a notice]\n")
        last = self.fake.calls()[-1]["args"]
        self.assertEqual(last[last.index("--conversation") + 1], "conv-1")
        self.assertEqual(self.fake.state()["prompts"][-1], "[SAID SINCE: a notice]\nAnd the plum?")
        self.provider._sessions.clear()                     # as after a restart: the agent's record alone
        self._ask("And the pear?", records, given, resume=records[-1])
        last = self.fake.calls()[-1]["args"]
        self.assertEqual(last[last.index("--conversation") + 1], "conv-1")
        self.assertEqual(self.fake.state()["prompts"][-1], "And the pear?")
        self.assertEqual((given, records[-1]["turns"]), ([True, False, False], 3))

    def test_its_conversation_gone_begun_anew_from_the_opening(self) -> None:
        records, given = [], []
        gone = {"provider": "antigravity", "id": "conv-9", "fingerprint": None, "held": 10, "opening": 10, "turns": 1,
                "at": time.time()}
        self._ask("one", records, given)
        gone["fingerprint"] = records[-1]["fingerprint"]
        self.provider._sessions.clear()
        said = self._ask("two", records, given, resume=gone)
        self.assertTrue(said.session["antigravity"]["fresh"])
        self.assertIn("[THIS CONVERSATION SO FAR", self.fake.state()["prompts"][-1])
        self.assertEqual(given[-1], True)

    def test_agy_1_5_events_whose_fields_are_under_their_kind(self) -> None:
        """Measured 2026-11-29, agy 1.5.16: {"event": "result", "result": {...}} - read, not taken as a failure."""
        output = "\n".join(json.dumps(one) for one in (
            {"event": "init", "conversation_id": "c-1", "init": {"tools": ["read_file"]}},
            {"event": "step_update", "step_update": {"conversation_id": "c-1", "step_index": 1, "text_delta": "37"}},
            {"event": "result", "result": {"conversation_id": "c-1", "status": "SUCCESS", "response": "379\n",
                                           "usage": {"input_tokens": 20167, "output_tokens": 7}}}))
        envelope = ag.parse_stream(output)
        self.assertEqual((envelope["status"], envelope["response"], envelope["conversation_id"]),
                         ("SUCCESS", "379\n", "c-1"))
        flat = ag.parse_stream(json.dumps({"type": "result", "status": "SUCCESS", "response": "ok"}))
        self.assertEqual(flat["response"], "ok", "the older form read as before")


if __name__ == "__main__":
    unittest.main()
