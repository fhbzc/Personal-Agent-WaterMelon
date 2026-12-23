"""LEARNING FROM THE CHAT (the user, 2026-11-16: "agent现在主要的learning来自chat"): the agent's memory as Markdown files
with an index, as Claude keeps it (agent/memory_files.py); the chat summarised and learned from while quiet
(agent/chat_digest.py); every conversation given what was said before (app._more_context)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from support import TemporaryAgent

from personalized_agent.agent import chat_digest as cd
from personalized_agent.agent.memory_files import INDEX, MemoryFiles, add_tools


class MemoryFilesTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.memory = MemoryFiles(Path(folder.name) / "memory")

    def test_kept_listed_kept_again_and_forgotten(self) -> None:
        self.assertEqual(self.memory.note(), "", "nothing kept, nothing said")
        made = self.memory.write("Seed club day", "the seed club meets on Mondays", "project",
                                 "The seed club meets Mondays at 3:30pm.\nWhy: they asked.\nHow to apply: remind them.")
        self.assertEqual(made, {"kept": "seed-club-day", "new": True})
        self.assertIn("type: project", self.memory.read("seed-club-day"))
        self.assertIn("- [Seed club day](seed-club-day.md) — the seed club meets on Mondays", self.memory.index())
        again = self.memory.write("seed-club-day", "the seed club meets on Tuesdays", "project", "Tuesdays now.")
        self.assertFalse(again["new"])
        self.assertEqual(self.memory.index().count("seed-club-day.md"), 1, "one line a file")
        self.assertIn("Tuesdays", self.memory.index())
        self.assertIn("seed-club-day.md", self.memory.note())
        self.assertEqual(self.memory.forget("seed-club-day"), {"forgotten": "seed-club-day"})
        self.assertNotIn("seed-club-day", self.memory.index())
        self.assertIsNone(self.memory.read("seed-club-day"))

    def test_the_agents_tools(self) -> None:
        tools = {}
        add_tools(SimpleNamespace(add=lambda spec, run: tools.setdefault(spec.name, (spec, run))), self.memory)
        self.assertEqual(sorted(tools), ["memory_forget", "memory_read", "memory_write"])
        self.assertTrue(tools["memory_read"][0].read_only)
        tools["memory_write"][1]({"name": "likes short answers", "description": "short answers, point first",
                                  "type": "feedback", "content": "Point first."})
        self.assertIn("Point first.", tools["memory_read"][1]({"name": "likes-short-answers"})["content"])
        self.assertIn("error", tools["memory_write"][1]({"name": "x", "description": "y", "type": "user"}))
        self.assertTrue((self.memory.root / INDEX).exists())


class _Agent:
    def __init__(self) -> None:
        self.read = []
        self.cancelled = []
        self.waiting = False

    def turn_waiting(self, conversation_id):
        return self.waiting

    def _summary_read(self, prior, older, task_id, debug=None, cancelled=None):
        self.cancelled.append(cancelled)
        self.read.append((prior, [one["content"] for one in older]))
        return f"summary of {len(older)}", ""


class DigestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.memory = MemoryFiles(Path(folder.name) / "memory")
        self.core = _Agent()
        self.conversation = self.app.conversations.create()
        self.digest = cd.ChatDigest(self.app.conversations, self.core, SimpleNamespace(invoke=lambda *a, **k: None),
                                    self.memory, lambda: self.conversation, lambda: False)
        # Quiet at once, and fewer rounds, for these (the rule itself: test_learned_only_once_quiet_and_enough_said).
        for name, value in (("QUIET_MINUTES", 0), ("LEAST_NEW_ROUNDS", 6)):
            patched = mock.patch.object(cd, name, value)
            patched.start()
            self.addCleanup(patched.stop)

    def say(self, n: int, words: str = "x" * 400) -> None:
        for one in range(n):
            self.app.conversations.add_message(self.conversation, "user" if one % 2 == 0 else "assistant",
                                               f"{one}: {words}")

    def test_ten_actions_learned_from_into_the_steps_md(self) -> None:
        """The user, 2026-11-25: "这些应该一起让chat处理学习" - "新聊天够 3000 字或攒了约 10 个新操作，满足一个就学"."""
        from personalized_agent.common.step_notes import StepNotes
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        acts = [{"at": f"2020-01-01T00:00:{n:02d}+00:00", "kind": "recommendations", "action": "taken_out",
                 "what": f'The agent showed "Tide trailer {n}" - the user took it out of the collection.'}
                for n in range(cd.LEAST_NEW_ACTIONS)]
        self.digest.actions = lambda since: [one for one in acts if one["at"] > since]
        self.digest.step_notes = lambda step: StepNotes(step, folder.name)
        # FROM NOW ON (the user, 2026-11-25: "要从现在开始"): at its first look, none of the actions before it.
        self.assertEqual(self.digest._new_actions(), [])
        self.assertGreater(self.digest._actions_through, acts[-1]["at"])
        self.digest._actions_through = "2019-12-31T00:00:00+00:00"   # as if it began before these
        self.say(2)                                                   # little said
        acts_short = acts[:-1]
        self.digest.actions = lambda since: [one for one in acts_short if one["at"] > since]
        self.assertFalse(self.digest.digest(self.conversation), "nine actions, little said: not yet")
        self.digest.actions = lambda since: [one for one in acts if one["at"] > since]
        asked = []
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)),                 mock.patch.object(self.digest.models, "invoke",
                                  side_effect=lambda request, **k: asked.append(request)):
            self.assertTrue(self.digest.digest(self.conversation))
        given = json.loads(asked[0].messages[0]["content"])
        self.assertEqual(len(given["their_actions"]), cd.LEAST_NEW_ACTIONS)
        self.assertEqual({one["name"] for one in given["steps"]}, set(cd.LEARNED_STEPS))
        self.assertNotIn("md_now", given["steps"][0], "never given cut - read whole with its tool")
        self.assertTrue({"step_md_read", "step_md_edit"} <= {t.name for t in asked[0].tools})
        # READ WHOLE, EDITED IN PLACE (the user, 2026-11-25: "让他能够expand, 或者fetch全文").
        notes = StepNotes("glance", folder.name)
        notes.write_md("- Keep it short.\n" + "x" * 9000 + "\n", "start")
        wrote = {"step_rules": 0}
        tools = {spec.name: run for spec, run in cd.ChatDigest._step_tools({"glance": notes}, wrote)}
        self.assertEqual(tools["step_md_read"]({"step": "glance"})["chars"], 9000 + 18)
        self.assertIn("error", tools["step_md_edit"]({"step": "glance", "new": "- No trailers."}), "a why")
        tools["step_md_edit"]({"step": "glance", "new": "- No film trailers (taken out ten times).",
                               "why": "ten trailers taken out"})
        tools["step_md_edit"]({"step": "glance", "old": "- Keep it short.", "new": "- Keep it very short.",
                               "why": "x"})
        md = notes.md()
        self.assertTrue(md.startswith("- Keep it very short.\n") and md.rstrip().endswith("(taken out ten times)."))
        self.assertIn("x" * 9000, md, "nothing past 6000 characters lost")
        self.assertEqual(wrote["step_rules"], 2)
        self.assertEqual(StepNotes("work", folder.name).md(), "", "only the steps it learns for")
        self.assertFalse(self.digest.digest(self.conversation), "those actions learned from already")

    def test_too_little_said_nothing_done(self) -> None:
        self.say(4)
        self.assertFalse(self.digest.digest(self.conversation))
        self.assertEqual(self.core.read, [])

    def test_learned_from_while_inside_the_window_and_not_summarised(self) -> None:
        """2026-11-22: the word-for-word window is ~60k tokens; learning does not wait for a turn to leave it."""
        self.say(18)
        learned = {"lessons": [{"about": "notifications", "user_said": "this one was useless",
                                "situation": "a recommendation about a trailer", "rule": "When ..., do not ..."}],
                   "memories": [{"name": "seed club", "description": "Mondays", "type": "project", "content": "Mon."}]}
        with mock.patch("personalized_agent.models.answers.read_text", return_value=(json.dumps(learned), False)), \
                mock.patch.object(self.digest, "learn", wraps=self.digest.learn) as learn:
            self.assertTrue(self.digest.digest(self.conversation))
        self.assertEqual(len(learn.call_args[0][0]), 18, "quiet: everything said, to the last turn")
        # NO LESSONS WRITTEN (the user, 2026-12-08: "只停掉写 lessons 那一项"): the memories and the steps' mds alone.
        self.assertNotIn("lessons", cd.LEARN_SYSTEM.split("STEP RULES")[0], "nor asked for")
        self.assertIn("seed-club", self.memory.names())
        self.assertIsNone(self.app.conversations.summary(self.conversation), "inside the window: not summarised")
        self.assertEqual(self.core.read, [])
        # Said again since, not enough: left; enough: only what is new learned from.
        self.assertFalse(self.digest.digest(self.conversation))
        self.say(12)
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)), \
                mock.patch.object(self.digest, "learn", wraps=self.digest.learn) as learn:
            self.assertTrue(self.digest.digest(self.conversation))
        again = learn.call_args[0][0]
        self.assertEqual((len(again), again[0]["content"][:3]), (12, "0: "), "from where it learned to")

    def test_where_it_learned_to_outlasts_a_restart_and_starts_after_an_old_summary(self) -> None:
        self.say(18)
        said = self.app.conversations.messages(self.conversation, limit=None)
        # Before 2026-11-22 the summary marked it: everything it covered had been learned from.
        self.app.conversations.save_summary(self.conversation, said[3]["id"], 4, "an old summary")
        self.core.config = self.app.config
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)), \
                mock.patch.object(self.digest, "learn", wraps=self.digest.learn) as learn:
            self.assertTrue(self.digest.digest(self.conversation))
        self.assertEqual(learn.call_args[0][0][0]["id"], said[4]["id"], "after what the old summary covered")
        self.assertEqual(self.app.config.get(cd.LEARNED_KEY), {self.conversation: said[17]["id"]})
        self.assertEqual(self.app.conversations.summary(self.conversation)["summary"], "an old summary",
                         "the summary is not the digest's to rewrite while the window holds")
        restarted = cd.ChatDigest(self.app.conversations, self.core, SimpleNamespace(invoke=lambda *a, **k: None),
                                  self.memory, lambda: self.conversation, lambda: False)
        self.say(4)
        self.assertFalse(restarted.digest(self.conversation), "nothing learned twice after a restart")

    def test_the_chat_and_the_notifications_each_keep_where_they_learned_to(self) -> None:
        """2026-12-08: one mark for both conversations sent each, after a restart, back to its summary point - the
        same 417 messages learned again nine times on 2026-12-01."""
        notes = self.app.conversations.create()
        self.say(12)
        for one in range(12):
            self.app.conversations.add_message(notes, "user" if one % 2 == 0 else "assistant", f"note {one}: " + "y" * 400)
        self.core.config = self.app.config
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)):
            self.assertTrue(self.digest.digest(self.conversation))
            self.assertTrue(self.digest.digest(notes))
        kept = self.app.config.get(cd.LEARNED_KEY)
        self.assertEqual(set(kept), {self.conversation, notes}, "a mark for each")
        restarted = cd.ChatDigest(self.app.conversations, self.core, SimpleNamespace(invoke=lambda *a, **k: None),
                                  self.memory, lambda: self.conversation, lambda: False)
        with mock.patch.object(restarted, "learn") as learn:
            self.assertFalse(restarted.digest(self.conversation), "the chat: nothing learned again")
            self.assertFalse(restarted.digest(notes), "the notifications: nothing learned again")
        learn.assert_not_called()

    def test_files_pointed_to_as_examples_looked_for_in_what_is_learned(self) -> None:
        """2026-12-08: the background summary that looked for them is gone - the learning looks instead."""
        self.say(12)
        self.digest.examples = mock.Mock(return_value=0)
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)):
            self.assertTrue(self.digest.digest(self.conversation))
        conversation, turns = self.digest.examples.call_args[0]
        self.assertEqual((conversation, len(turns)), (self.conversation, 12))
        self.assertEqual(self.agent.app.example_library.from_chat, self.agent.app.chat_digest.examples)

    def test_the_one_mark_of_before_still_found(self) -> None:
        self.say(8)
        said = self.app.conversations.messages(self.conversation, limit=None)
        self.core.config = self.app.config
        self.app.config.set(cd.LEARNED_KEY, said[7]["id"], internal=True)
        self.assertEqual(self.digest._learned_from(self.conversation, said), 8, "the string of before, looked for")

    def test_folded_only_past_the_window_and_only_the_new_turns_merged(self) -> None:
        from personalized_agent.agent.core import agent_core
        with mock.patch.multiple(agent_core, HISTORY_BUDGET_CHARS=6000, RECENT_BUDGET_CHARS=4000), \
                mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)):
            self.say(12)
            self.digest.digest(self.conversation)
            self.assertEqual(self.core.read, [], "inside the window: nothing folded")
            self.say(6)
            self.assertTrue(self.digest.digest(self.conversation))
            [(prior, older)] = self.core.read
            self.assertEqual((prior, len(older)), ("", 10), "what no longer fits, up to where the user speaks")
            kept = self.app.conversations.summary(self.conversation)
            self.assertEqual((kept["summary"], kept["covered"]), ("summary of 10", 10))
            self.say(12)
            self.assertTrue(self.digest.digest(self.conversation))
            prior, older = self.core.read[-1]
            self.assertEqual(prior, "summary of 10", "merged into the summary so far, never rebuilt")
            self.assertEqual(older[0], self.app.conversations.messages(self.conversation, limit=None)[10]["content"],
                             "only the turns pushed out since")

    def test_a_message_that_comes_calls_the_quiet_summary_off(self) -> None:
        # The user, 2026-12-14: a message waited ten minutes on the quiet-time summary, whose call hung - "你一发新消息，
        # 后台摘要就立刻被叫停，这一轮自己接着做".
        from personalized_agent.agent.core import agent_core
        with mock.patch.multiple(agent_core, HISTORY_BUDGET_CHARS=6000, RECENT_BUDGET_CHARS=4000), \
                mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)):
            self.say(18)
            self.assertTrue(self.digest.digest(self.conversation))
        [stop] = self.core.cancelled
        self.assertFalse(stop(), "no turn waiting: it goes on")
        self.core.waiting = True
        self.assertTrue(stop(), "a turn waits for the conversation: called off")

    def test_a_turn_says_it_waits_while_the_conversation_is_held(self) -> None:
        import threading
        from personalized_agent.agent.core.agent_core import AgentCore
        core = SimpleNamespace(_lock=threading.RLock(), _conversation_locks={}, _turns_waiting={})
        core._conversation_lock = lambda cid: AgentCore._conversation_lock(core, cid)
        held = core._conversation_lock("conv")
        held.acquire()                                   # the quiet-time summary has it
        took = threading.Event()

        def turn() -> None:
            with AgentCore._turn_holds(core, "conv"):
                took.set()
        one = threading.Thread(target=turn)
        one.start()
        for _ in range(200):
            if AgentCore.turn_waiting(core, "conv"):
                break
            took.wait(0.01)
        self.assertTrue(AgentCore.turn_waiting(core, "conv"), "waiting, it says so")
        self.assertFalse(AgentCore.turn_waiting(core, "other"))
        held.release()
        one.join(5)
        self.assertTrue(took.is_set())
        self.assertFalse(AgentCore.turn_waiting(core, "conv"), "taken: no longer waiting")

    def test_learned_only_once_quiet_and_enough_said(self) -> None:
        """The user, 2026-12-01: "聊天摘要按'安静 45 分钟 + 至少 20 轮'改" - none at each minute's pause."""
        from datetime import datetime, timedelta, timezone
        self.say(10)
        with mock.patch.object(cd, "QUIET_MINUTES", 45), mock.patch.object(cd, "LEAST_NEW_ROUNDS", 5), \
                mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)), \
                mock.patch.object(self.digest, "learn", wraps=self.digest.learn) as learn:
            later = datetime.now(timezone.utc) + timedelta(minutes=44)
            with mock.patch.object(cd, "_now", return_value=later):
                self.assertFalse(self.digest.digest(self.conversation), "44 minutes quiet: not yet")
            later = datetime.now(timezone.utc) + timedelta(minutes=46)
            with mock.patch.object(cd, "LEAST_NEW_ROUNDS", 6), mock.patch.object(cd, "_now", return_value=later):
                self.assertFalse(self.digest.digest(self.conversation), "quiet, five rounds of six: not yet")
            with mock.patch.object(cd, "_now", return_value=later):
                self.assertTrue(self.digest.digest(self.conversation))
        self.assertEqual(len(learn.call_args[0][0]), 10, "everything said, to the last turn")

    def test_never_while_the_user_is_talking(self) -> None:
        busy = cd.ChatDigest(self.app.conversations, self.core, None, None, lambda: self.conversation,
                             lambda: True)
        self.say(18)
        with mock.patch.object(busy, "digest") as digest, mock.patch.object(cd, "LOOK_EVERY_SECONDS", 0.01):
            busy.start()
            import time
            time.sleep(0.1)
            busy.stop()
        digest.assert_not_called()


class EveryConversationTests(unittest.TestCase):
    def test_another_conversation_is_given_what_was_said_before(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        side = app.side_conversation()
        app.conversations.add_message(side, "user", "the seed club moved to Tuesday")
        app.conversations.save_summary(side, "m0", 0, "They garden; the seed club matters to them.")
        app.memory_files.write("seed club", "meets Tuesdays", "project", "Tuesdays.")
        other = app.conversations.create()
        given = app._more_context(other)
        self.assertIn("seed-club.md", given, "the memory's index, everywhere")
        self.assertIn("They garden", given)
        self.assertIn("the seed club moved to Tuesday", given)
        own = app._more_context(side)
        self.assertIn("seed-club.md", own)
        self.assertNotIn("WHAT WAS SAID BEFORE", own, "its own conversation is its context already")
        prompt = app.agent._system_prompt("", "", given)
        self.assertIn("YOUR MEMORY", prompt)
        # 2026-12-23: "这种能不说吗" - no "Rules used" block asked for any more.
        self.assertNotIn("Rules used:", prompt)

    def test_the_main_chats_md_given_to_the_chat_not_to_a_messages_thread(self) -> None:
        """The user, 2026-11-25: "这个chat保存，然后chat用呀 ... 在message内部的chat不用这个md"."""
        from personalized_agent.common.step_notes import StepNotes, steps_root
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        StepNotes("main_chat", steps_root(app.paths.data_dir)).write_md("- Answer in three lines at most.", "asked")
        side = app.side_conversation()
        self.assertIn("Answer in three lines at most", app._more_context(side))
        thread = app.conversations.create()
        app.conversations.add_message(thread, "system", "a card", metadata={"origin": "thread_of", "of": "n1"})
        given = app._more_context(thread)
        self.assertNotIn("Answer in three lines at most", given)
        self.assertIn("THREAD ABOUT ONE MESSAGE ALONE", given)


class LearningUpdatesItsFilesTests(unittest.TestCase):
    """2026-11-17: "学习可以和cluade cli一样更新自己的md" - "后台学习改成能读写记忆文件的多轮调用"; and the answer reads
    the files itself, from the index: "记忆检索现在和claude的检索方式一样"."""

    def test_read_then_written_again_whole_in_rounds(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        memory = MemoryFiles(Path(folder.name) / "memory")
        memory.write("seed club", "when the club meets", "project", "The seed club meets Tuesdays.")
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        from personalized_agent.models.base import ToolCall
        rounds = [
            [ToolCall(id="c1", name="memory_read", arguments={"name": "seed-club"})],
            [ToolCall(id="c2", name="memory_write", arguments={
                "name": "seed-club", "description": "when the club meets", "type": "project",
                "content": "The seed club meets Thursdays now (Tuesdays before)."})],
            []]
        asked = []

        def invoke(request, role=None):
            asked.append(request)
            return SimpleNamespace(tool_calls=rounds[len(asked) - 1], raw_content="", text="{}")
        digest = cd.ChatDigest(agent.app.conversations, _Agent(), SimpleNamespace(invoke=invoke),
                               memory, lambda: "", lambda: False)
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)):
            done = digest.learn([{"role": "user", "content": "the seed club meets on Thursday now"}])
        self.assertEqual(len(asked), 3, "read, written, answered")
        self.assertEqual(sorted(spec.name for spec in asked[0].tools),
                         ["memory_forget", "memory_read", "memory_write"])
        self.assertIn("The seed club meets Tuesdays.", json.dumps(asked[1].messages[2]["content"]),
                      "what was kept, read back to it")
        self.assertIn("Thursdays now", memory.read("seed-club"))
        self.assertEqual(memory.index().count("seed-club.md"), 1, "updated, not kept twice")
        self.assertEqual(done["memories"], 1)
        self.assertIn("memory_read", cd.LEARN_SYSTEM)

    def test_the_answer_reads_them_itself(self) -> None:
        from personalized_agent.agent import memory_files
        self.assertIn("BEFORE YOU ANSWER, read (memory_read)", memory_files.NOTE)
        self.assertFalse(hasattr(memory_files.MemoryFiles, "relevant"), "no search by likeness")


class SummarisedMarkTests(unittest.TestCase):
    def test_the_chat_is_told_and_shows_a_mark_the_model_never_reads(self) -> None:
        """2026-11-17: "做好总结之后要在chat里说明总结已经做好了（总结这个用claude cli 一样的显示)"."""
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        side = app.side_conversation()
        for one in range(18):
            app.conversations.add_message(side, "user" if one % 2 == 0 else "assistant", f"{one}: " + "x" * 400)
        digest = cd.ChatDigest(app.conversations, _Agent(), SimpleNamespace(invoke=lambda *a, **k: None),
                               None, lambda: side, lambda: False)
        digest.on_summarised = app._side_compacted
        told = []
        from personalized_agent.agent.core import agent_core
        # Summarised once it has outgrown its word-for-word window (2026-11-22) - a small one here.
        with mock.patch.object(app.side_events, "tell", lambda kind, **data: told.append(kind)), \
                mock.patch.multiple(agent_core, HISTORY_BUDGET_CHARS=6000, RECENT_BUDGET_CHARS=4000), \
                mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)):
            self.assertTrue(digest.digest(side))
        [mark] = [one for one in app.conversations.messages(side, limit=None)
                  if (one["metadata"] or {}).get("origin") == "compacted"]
        self.assertEqual((mark["role"], mark["metadata"]["count"], mark["metadata"]["summary"]),
                         ("system", 10, "summary of 10"))
        self.assertIn("compacted", told)


if __name__ == "__main__":
    unittest.main()
