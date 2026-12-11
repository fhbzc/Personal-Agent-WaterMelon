"""THE CHAT'S SEARCHES (the user, 2026-11-07): read-only tools for the full agent - the to-dos,
the projects and tasks, what the user was doing (no lessons: 2026-11-22) - each giving one copy of each
thing, without mechanical lines or the agent's own records, within a cap; the quick voice has
none, and is told in a sentence or two what the full agent can do with its tools."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from support import TemporaryAgent

from personalized_agent.agent.core import memory_tools as mt
from personalized_agent.agent.core.agent_core import SYSTEM_PROMPT
from personalized_agent.agent.two_speed import QUICK_RULES
from personalized_agent.heartbeat.states import task_projects as tp
from personalized_agent.heartbeat.states.tasks import Kept, Task


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


class _WithData(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.db = self.app.db
        self.now = datetime.now(timezone.utc)

    def call(self, name, **args):
        said = self.app.agent.tools.call(name, args)
        self.assertIsInstance(said, str, said)
        return said

    def state(self, ident, title, detail="", hours_ago=2.0, about="user", source="agent",
              kind="work"):
        start = self.now - timedelta(hours=hours_ago)
        self.db.execute(
            "INSERT INTO states (id, title, detail, source, about, starts_at, ends_at, status, "
            "created_at, updated_at, metadata) VALUES (?, ?, ?, ?, ?, ?, ?, 'done', ?, ?, ?)",
            (ident, title, detail, source, about, _iso(start), _iso(start + timedelta(minutes=30)),
             _iso(start), _iso(start), json.dumps({"kind": kind})))

    def project(self, ident, title, line, tasks=(), archived=False):
        row = Task(id=ident, number=abs(hash(ident)) % 1000, seat=1)
        row.profile = {"scheme": tp.SCHEME, "last_seen": _iso(self.now - timedelta(days=1))}
        row.described = {"title": title, "line": line, "summary": line, "minutes": 120.0,
                         "kind": "work"}
        if archived:
            row.archived_at = _iso(self.now)
        Kept(self.db, "live").save([row])
        tp.RunTasks(self.db, "live").add([dict({
            "minutes": 30.0, "states": [], "ends_at": _iso(self.now - timedelta(days=2)),
            "project_id": ident, "kind": "work"}, **one) for one in tasks])

    def snapshot(self):
        tables = [one["name"] for one in self.db.query(
            "SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {name: self.db.query_one(f"SELECT COUNT(*) AS n FROM \"{name}\"")["n"]
                for name in tables}


class TheToolsAreOfferedToTheFullAgentAlone(_WithData):

    def test_the_full_agent_is_offered_every_search(self) -> None:
        offered = []
        invoke = self.app.models.invoke

        def watching(request, *args, **kwargs):
            if request.task == "agent_instruction":
                offered.append({spec.name for spec in request.tools or []})
            return invoke(request, *args, **kwargs)
        self.app.models.invoke = watching
        self.app.agent.run_instruction("what was I doing this morning?")
        self.assertTrue(offered)
        for name in mt.NAMES:
            self.assertIn(name, offered[0])
        for spec in mt.SPECS:
            self.assertTrue(spec.read_only)
            self.assertIn("Use it", spec.description, "each says when to use it")

    def test_the_quick_voice_has_no_tools_and_a_sentence_or_two_on_them(self) -> None:
        asked = []
        answer = SimpleNamespace(text='{"reply": "Looking.", "full_agent": "run"}',
                                 stop_reason="end_turn", tool_calls=[], raw_content=None)

        def invoke(request, role=None):
            asked.append(request)
            return answer
        self.app.two_speed.models = SimpleNamespace(invoke=invoke)
        self.app.two_speed._quick("what is on my list?", [], [])
        request, = asked
        self.assertEqual(request.tools, [])
        self.assertIn("With its tools the full agent can search the user's to-dos", request.system)
        # Summed up, not a line for each tool.
        for name in mt.NAMES:
            self.assertNotIn(name, QUICK_RULES)
        summary = QUICK_RULES[QUICK_RULES.index("With its tools"):QUICK_RULES.index(
            "Answer with JSON")]
        self.assertLessEqual(summary.count(". "), 2)
        # EVERY TOOL KNOWN, NONE CALLED (2026-11-18: "快速回复也要知道他有这个能力（快速回复会知道所有的能力和
        # description，只是不能调用)"): the quick voice had said the screen could not be controlled. By its name and its
        # first words, not its whole description (the user, 2026-11-24: the quick voice lean - agent/two_speed.py).
        from personalized_agent.agent.two_speed import tool_head
        for spec in self.app.agent.tools.specs:
            self.assertIn(f"- {spec.name}: {tool_head(spec.description)}", request.system)
        self.assertIn("- screen_control_start: ", request.system)
        self.assertIn("You cannot call any of them", request.system)
        self.assertIn("Never say the agent cannot do what one of the full agent's tools below does", request.system)
        # 2026-11-18: "你填这个job application" answered "我现在没法直接操作你的浏览器".
        self.assertIn("that is the user's word to take it", request.system)
        # 2026-11-18: "快速agent对自己不能handle, 但是完整agent可以handle的事情，要说等完整agent做".
        self.assertIn("say the full agent is doing it and to wait for it below", request.system)
        self.assertIn("never that they must first allow it", request.system)

    def test_the_prompt_no_longer_says_there_is_no_memory(self) -> None:
        self.assertNotIn("no memory", SYSTEM_PROMPT)
        for name in mt.NAMES:
            self.assertIn(name, SYSTEM_PROMPT)


class NoLessons(_WithData):
    """The user, 2026-11-22: the main chat gets no lesson search - it keeps its own memory
    (agent/memory_files.py) - and no lesson tools of its own."""

    def test_no_lesson_search_nor_lesson_tools_and_the_memory_kept(self) -> None:
        names = {spec.name for spec in self.app.agent.tools.specs}
        for gone in ("search_lessons", "lesson_add", "lesson_find"):
            self.assertNotIn(gone, names)
            self.assertNotIn(gone, SYSTEM_PROMPT)
        self.assertNotIn("search_lessons", mt.NAMES)
        self.assertIn("memory_write", names)
        self.assertNotIn("lesson_add", next(spec for spec in self.app.agent.tools.specs
                                            if spec.name == "memory_write").description)
        self.assertNotIn("what was learned", QUICK_RULES)
        self.assertIsNone(getattr(self.app.agent, "lesson_retriever", None))
        self.assertNotIn("lesson_find", self.app.RULES_USED_NOTE)


class TheLookBack(_WithData):
    """THE LOOK-BACK (the user, 2026-11-22): the full text of this conversation and the others, by words
    and a time - the exact words a long conversation's summary no longer holds."""

    def say(self, conversation_id, role, text, days_ago=0.0, origin=None):
        said = self.app.conversations.add_message(conversation_id, role, text,
                                                  metadata={"origin": origin} if origin else None)
        self.db.execute("UPDATE messages SET created_at = ? WHERE id = ?",
                        (_iso(self.now - timedelta(days=days_ago)), said["id"]))
        return said["id"]

    def setUp(self) -> None:
        super().setUp()
        self.trip = self.app.conversations.create("Lundy trip")
        self.other = self.app.conversations.create()
        self.say(self.trip, "user", "Book the ferry for the survey weekend.", 30)
        self.code = self.say(self.trip, "assistant",
                             "Booked: the ferry code is K7-4417, leaving Bideford at 08:30.", 29.9)
        self.say(self.trip, "user", "Thanks. Bring the blue tent, the green one leaks.", 29.8)
        for n in range(30):
            self.say(self.trip, "user" if n % 2 == 0 else "assistant", f"Packing list, part {n}.", 20 - n / 2)
        self.say(self.other, "user", "What was the k7-4417 code for again?", 2)
        self.say(self.other, "assistant", "It was the Lundy ferry booking.", 2)
        self.say(self.other, "user", "周二的种子俱乐部改到下午三点了。", 1.5)
        tests = self.app.conversations.create()
        self.say(tests, "user", "K7-4417 in a debugger run", 1, origin="chat_debugger")

    def look(self, **args):
        said = self.app.agent.tools.call("search_conversations", dict(args, _here=self.trip))
        self.assertIsInstance(said, str, said)
        return said

    def test_a_word_said_long_ago_found_in_this_conversation_and_another(self) -> None:
        said = self.look(query="K7-4417")
        self.assertIn(f"[{self.code}]", said)
        self.assertIn("Booked: the ferry code is K7-4417, leaving Bideford at 08:30.", said)
        self.assertIn('you (the agent), in "Lundy trip" - this conversation', said)
        # The other, untitled, named by the first thing the user said in it; letters of any case.
        self.assertIn('the user, in "What was the k7-4417 code for again?"', said)
        self.assertNotIn("debugger run", said, "the debugger's tests are not the user's words")
        self.assertIn("around=", said)
        self.assertNotIn("What was the", self.look(query="K7-4417", scope="this"))
        self.assertNotIn("Booked:", self.look(query="K7-4417", who="user"))
        from personalized_agent.scheduler.core import zones
        since = zones.wall_of(self.now - timedelta(days=3), zones.here()).strftime("%Y-%m-%d %H:%M")
        recent = self.look(query="K7-4417", from_local=since)
        self.assertIn("What was the", recent)
        self.assertNotIn("Booked:", recent)
        self.assertIn("Nothing found", self.look(query="a word never said"))
        self.assertIn("error", self.app.agent.tools.call("search_conversations", {}))
        # Half the words are enough; Chinese by its pairs of characters, not the phrase as asked.
        self.assertIn("leaving Bideford", self.look(query="Bideford ferry timetable"))
        self.assertIn("种子俱乐部改到下午三点", self.look(query="种子俱乐部时间"))

    def test_the_messages_around_one_found(self) -> None:
        said = self.look(around=self.code, before=1, after=1)
        self.assertLess(said.index("Book the ferry"), said.index("K7-4417"))
        self.assertLess(said.index("K7-4417"), said.index("blue tent"))
        self.assertIn("- the one asked for", said)
        self.assertIn("More after these", said)
        self.assertNotIn("More before these", said)
        self.assertNotIn("Packing list", said)
        self.assertIn("error", self.app.agent.tools.call("search_conversations", {"around": "msg_none"}))

    def test_asked_by_the_chat_it_tells_its_own_conversation_apart(self) -> None:
        from personalized_agent.models.base import ModelResponse, ToolCall
        asked = []

        def invoke(request, role="primary"):
            asked.append(request)
            if len(asked) == 1:
                return ModelResponse(tool_calls=[ToolCall(id="c1", name="search_conversations",
                                                          arguments={"query": "K7-4417"})])
            return ModelResponse(text="It was K7-4417.")
        self.app.models.invoke = invoke
        self.app.agent.handle_message("What was the ferry code?", self.trip)
        result = asked[1].messages[-1]["content"][0]["content"]
        self.assertIn('"Lundy trip" - this conversation', result)
        self.assertIn("Booked: the ferry code is K7-4417", result)


class NothingIsWritten(_WithData):

    def test_every_search_only_reads(self) -> None:
        self.state("s1", "The user is plotting the spring tides")
        self.project("proj_tide", "Tide tables", "A study", tasks=[{"id": "t1", "title": "Plot"}])
        before = self.snapshot()
        for name in mt.NAMES:
            self.app.agent.tools.call(name, {"query": "tide"})
            self.app.agent.tools.call(name, {})
        after = self.snapshot()
        # Nothing at all: no lesson retrieval to record either (search_lessons went, 2026-11-22).
        self.assertEqual(after, before)
        with self.assertRaises(PermissionError):
            mt.ReadOnly(self.db).execute("DELETE FROM states")
        with self.assertRaises(PermissionError):
            mt.ReadOnly(self.db).query("DELETE FROM states")


class TheNoise(unittest.TestCase):

    def test_what_counts_as_mechanical(self) -> None:
        for line in ("1886 files edited", "16 pages on www.amazon.com", "firefox.exe - 13:39",
                     "Slack — 09:02", "chrome.exe", ""):
            self.assertTrue(mt.noise(line), line)
        for line in ("Meeting with the harbour office at 13:30", "Edited 3 chapters of the thesis",
                     "The user is plotting the spring tides"):
            self.assertFalse(mt.noise(line), line)


if __name__ == "__main__":
    unittest.main()
