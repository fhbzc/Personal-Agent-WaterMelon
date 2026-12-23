"""RECORDS PICKED BY CODE INTO A PROMPT (agent/search/related.py; the user, 2026-12-15: "给3个排的最高的直接放在prompt里
（不需要直接搜索)"; "heuristics 取top 3, 但是要取threashold > 一个阈值的"): the relevance, each place's own threshold, the rules,
the block in each prompt, its refs and what was used, and its line in the search log. Every
record, page and name here is made up; the models are fakes."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from support import TemporaryAgent

from personalized_agent.agent.search import related
from personalized_agent.agent.search.index import SearchIndex
from personalized_agent.agent.search.tools import Searcher
from personalized_agent.common import used_results as used
from personalized_agent.data_manage.storage.database import Database
from personalized_agent.models.base import ModelResponse


def _ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


#: Made-up records: a state of soaking beans, a raw screen record of the same, chats of two conversations, and others.
DOCS = [
    {"id": "st_beans1", "kind": "state", "at": _ago(40),
     "text": "Soaking pinto beans overnight\nThey read on the Bean Club page how long soaking pinto beans overnight "
             "takes."},
    {"id": "ev_beans1", "kind": "event", "at": _ago(1), "source": "firefox.exe",
     "text": "Soaking pinto beans overnight - Bean Club - how long: soaking pinto beans for twelve hours"},
    {"id": "msg_here1", "kind": "chat", "at": _ago(2), "source": "chat conv_here user",
     "text": "soaking pinto beans overnight, for how long"},
    {"id": "msg_there1", "kind": "chat", "at": _ago(3), "source": "chat conv_there user",
     "text": "How long for soaking pinto beans overnight"},
    {"id": "st_garden", "kind": "state", "at": _ago(5), "text": "Planting tomatoes\nThey planted tomatoes in the garden."},
    {"id": "st_bike", "kind": "state", "at": _ago(6), "text": "Fixing a bike\nThey fixed the chain of a bike."},
    {"id": "st_cake", "kind": "state", "at": _ago(7), "text": "Baking a cake\nThey baked a lemon cake for a party."},
    {"id": "st_trip", "kind": "state", "at": _ago(8), "text": "Planning a trip\nThey planned a train trip to the coast."},
]
ASKED = "how long for soaking pinto beans overnight"


class _Index(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="pa-related-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.index = SearchIndex(self.folder / "index.db")
        self.addCleanup(self.index.close)
        self.index.add(DOCS)
        self.searcher = Searcher(self.index, live=lambda: [])
        related.use(self.searcher)
        self.addCleanup(related.use, None)
        related.use_writer(None)
        self.addCleanup(related.use_writer, None)


class HowItPicksTests(_Index):
    def test_relevance_is_the_score_over_the_most_any_record_could_score(self) -> None:
        top = related.ideal(self.index, ASKED)
        self.assertGreater(top, 0)
        found = related.candidates(ASKED)["found"]
        self.assertTrue(found)
        for one in found:
            self.assertTrue(0 < one["relevance"] <= 1.0, one)
            self.assertAlmostEqual(one["relevance"], round(one["score"] / top, 3), places=3)
        self.assertEqual([one["relevance"] for one in found], sorted((one["relevance"] for one in found), reverse=True))

    def test_at_most_three_at_or_above_each_places_own_threshold(self) -> None:
        # (The chat the agent starts picks none of its own; the minute's look none since 2026-12-20.)
        # (The quick voice none since 2026-12-21: it cannot wait for the words to be written.)
        self.assertEqual(set(related.THRESHOLDS), {"chat"})
        many = [{"id": f"st_more{n}", "kind": "state", "at": _ago(10 + n),
                 "text": f"Soaking pinto beans overnight\nNote {n}: how long soaking pinto beans overnight takes."}
                for n in range(5)]
        self.index.add(many)
        picked = related.pick(ASKED, "chat")
        self.assertLessEqual(len(picked["found"]), related.MOST)
        self.assertEqual(len(picked["found"]), 3)
        self.assertTrue(all(one["relevance"] >= related.THRESHOLDS["chat"] for one in picked["found"]))
        self.assertEqual(picked["threshold"], related.THRESHOLDS["chat"])
        with mock.patch.dict(related.THRESHOLDS, {"chat": 0.999}):
            self.assertEqual(related.pick(ASKED, "chat")["found"], [])
        with self.assertRaises(ValueError):
            related.pick(ASKED, "work")

    def test_no_look_up_for_fewer_than_three_pieces(self) -> None:
        calls = []
        searcher = SimpleNamespace(search=lambda *a, **k: calls.append(a) or [], index=self.index)
        said = related.candidates("ok beans", searcher=searcher)
        self.assertEqual((said["found"], calls), ([], []))
        self.assertIn("fewer than 3 pieces", said["why"])
        related.candidates("soaking pinto beans", searcher=searcher)
        self.assertEqual(len(calls), 1)

    def test_never_its_own_conversation_nor_its_own_words(self) -> None:
        ids = [one["id"] for one in related.candidates(ASKED, conversation="conv_here")["found"]]
        self.assertNotIn("msg_here1", ids, "a message of its own conversation")
        self.assertNotIn("msg_there1", ids, "a record whose words are the message's own")
        self.assertIn("st_beans1", ids)
        self.assertIn("msg_here1", [one["id"] for one in related.candidates(ASKED, conversation="conv_else")["found"]])
        self.assertNotIn("st_beans1", [one["id"] for one in related.candidates(ASKED, leave_out=["st_beans1"])["found"]])

    def test_one_look_up_begun_as_the_message_comes_its_words_written_from_what_came_before(self) -> None:
        """The user, 2026-12-21: "所有的自动search都用小模型根据context生成" - a short message that leans on what came
        before is looked up by the words written from both; nothing to look for, nothing looked up."""
        calls, written = [], []

        def search(words, **kwargs):
            calls.append(words)
            return self.searcher.search(words, **kwargs)
        related.use(SimpleNamespace(search=search, index=self.index))
        related.use_writer(lambda asked, before: written.append((asked, before)) or
                           ("soaking pinto beans overnight" if "beans" in before else ""))
        related.begin("try again", "chat", conversation="conv_here", before="Them: how long to soak pinto beans")
        full = related.pick("try again", "chat", conversation="conv_here", wait=5)
        self.assertEqual(written, [("try again", "Them: how long to soak pinto beans")])
        self.assertEqual(calls, ["soaking pinto beans overnight"], "one look-up, by the words written")
        self.assertEqual((full["query"], full["asked"]), ("soaking pinto beans overnight", "try again"))
        self.assertIn("st_beans1", [one["id"] for one in full["found"]])
        nothing = related.pick("thanks", "chat", conversation="conv_here")
        self.assertEqual((nothing["found"], nothing["why"]), ([], "no words to look for"))
        self.assertEqual(len(calls), 1)


class RefsLogAndUsedTests(_Index):
    def setUp(self) -> None:
        super().setUp()
        self.db = Database(self.folder / "agent.db")

    def test_numbered_logged_as_its_own_search_and_used_kept(self) -> None:
        book = used.RefBook()
        picked = related.pick(ASKED, "chat")
        records = related.numbered(book, picked)
        self.assertEqual([one["ref"] for one in records], [f"r{n + 1}" for n in range(len(records))])
        self.assertTrue(records)
        self.assertTrue(used.keep(self.db, "chat", book, ["r1"], task="turn_one"))
        row = self.db.query_one("SELECT * FROM search_log WHERE task = ?", ("chat:turn_one",))
        self.assertEqual(row["tool"], "heuristic")
        args = json.loads(row["args"])
        self.assertEqual((args["place"], args["threshold"]), ("chat", related.THRESHOLDS["chat"]))
        self.assertEqual(args["query"], ASKED)
        results = json.loads(row["results"])
        self.assertEqual(len(results), len(records))
        self.assertTrue(all(isinstance(one.get("score"), float) for one in results), "with each relevance")
        kept = json.loads(self.db.query_one("SELECT entities FROM used_entities WHERE id = ?",
                                            ("chat:turn_one",))["entities"])
        self.assertEqual([(one["type"], one["id"]) for one in kept], [(records[0]["kind"], records[0]["id"])])
        from personalized_agent.common.kept_for_good import ids
        self.assertIn(records[0]["id"], ids(self.db), "used: kept for good")

    def test_nothing_picked_nothing_numbered_but_the_look_up_logged(self) -> None:
        """A look-up that picked nothing is a search too (the user, 2026-12-15: "包括代码给的搜索"): logged, its results
        []; none looked up - nothing."""
        book = used.RefBook()
        self.assertEqual(related.numbered(book, {"found": [], "why": "fewer than 3 pieces"}), [])
        self.assertEqual((len(book), book.searched()), (0, 0))
        with mock.patch.dict(related.THRESHOLDS, {"chat": 0.999}):
            picked = related.pick(ASKED, "chat")
        self.assertEqual(picked["found"], [])
        self.assertEqual(related.numbered(book, picked), [])
        self.assertEqual((len(book), book.searched()), (0, 1))
        self.assertFalse(used.keep(self.db, "chat", book, [], task="turn_none"))
        row = self.db.query_one("SELECT * FROM search_log WHERE task = ?", ("chat:turn_none",))
        self.assertEqual((row["tool"], json.loads(row["results"])), ("heuristic", []))
        self.assertEqual(json.loads(row["args"])["threshold"], 0.999)
        self.assertEqual(related.block([], {}), "")

    def test_the_block_says_how_they_were_picked(self) -> None:
        picked = related.pick(ASKED, "chat")
        records = related.numbered(used.RefBook(), picked)
        block = related.block(records, picked)
        self.assertIn("RELATED RECORDS - picked by code", block)
        self.assertIn(f'("{ASKED}")', block, "the words it was looked up by")
        self.assertIn("may be unrelated", block)
        self.assertIn("- r1 ", block)
        self.assertIn(" state st_beans1 (", block)


class InEachPromptTests(unittest.TestCase):
    """The chat's full agent, the minute's look and the chat the agent starts."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.addCleanup(related.use, None)
        self.app.search_index.add(DOCS)
        related.use(self.app.searcher)

    def test_the_full_agent_gets_them_with_the_message_and_its_used_is_kept(self) -> None:
        sent = []

        def invoke(request, role="primary"):
            if request.task == "search_query":
                return ModelResponse(text="soaking pinto beans overnight")
            sent.append(request)
            return ModelResponse(text="About twelve hours.\nUsed: r1, r2, r3")
        self.app.models.invoke = invoke
        conversation = self.app.conversations.ensure(None)
        result = self.app.agent.handle_message(ASKED, conversation, chat=True)
        content = sent[-1].messages[-1]["content"]
        self.assertIn("RELATED RECORDS - picked by code", content)
        self.assertIn(" state st_beans1 (", content)
        self.assertNotIn("Used:", result["answer"])
        rows = self.app.db.query("SELECT id, entities FROM used_entities WHERE place = 'chat'")
        self.assertEqual(len(rows), 1)
        self.assertIn("st_beans1", rows[0]["entities"])
        logged = self.app.db.query("SELECT tool, args FROM search_log WHERE place = 'chat'")
        self.assertEqual([one["tool"] for one in logged], ["heuristic"])
        self.assertEqual(json.loads(logged[0]["args"])["place"], "chat")

    def test_none_outside_the_users_own_chat(self) -> None:
        sent = []
        self.app.models.invoke = lambda request, role="primary": sent.append(request) or ModelResponse(text="ok")
        self.app.agent.handle_message(ASKED)
        self.assertNotIn("RELATED RECORDS", json.dumps(sent[-1].messages, ensure_ascii=False))

    def test_a_turn_that_searched_and_used_nothing_is_logged_its_empty_line_taken_off(self) -> None:
        """USED OR NOT (the user, 2026-12-15: "没用上也要写，只是是空的内容而已"): a turn's own search logged though it
        used nothing - no row of what it used - and its "Used:" with nothing after it never shown."""
        def invoke(request, role="primary"):
            if request.tool_runner is not None and request.tools:
                request.tool_runner("search_context", {"words": "tomatoes garden"})
            return ModelResponse(text="Nothing of yours bears on it.\nUsed:")
        self.app.models.invoke = invoke
        result = self.app.agent.handle_message("what about the garden")
        self.assertNotIn("Used", result["answer"])
        logged = self.app.db.query("SELECT tool FROM search_log WHERE place = 'chat'")
        self.assertIn("search_context", [one["tool"] for one in logged])
        self.assertEqual(self.app.db.query("SELECT id FROM used_entities WHERE place = 'chat'"), [])

    def test_the_look_gets_none_and_the_chat_it_starts_searches_the_users_record_itself(self) -> None:
        """The user, 2026-12-20: "好的" - no records picked by code for the minute's look; the large one searches the
        user's own record itself ("local 搜索", 2026-12-16)."""
        from personalized_agent.heartbeat.judgment import agent_chat as jc
        from personalized_agent.heartbeat.judgment import look as jl
        screen = {"application": "firefox.exe", "title": "Soaking pinto beans overnight",
                  "text": "How long soaking pinto beans overnight takes"}
        asked = []

        def invoke(request, role=None):
            asked.append(request)
            if request.task == jl.TASK_LOOK:
                return SimpleNamespace(text=json.dumps({"heads_up": {"say": False}, "chat": {
                    "start": True, "look_for": "bean soaking chart", "why": "a chart would help"},
                    "scam": {"risk": False}}), stop_reason="end_turn", tool_calls=[])
            if not any(isinstance(m.get("content"), list) for m in request.messages):
                return SimpleNamespace(text="", stop_reason="tool_use", raw_content=[], tool_calls=[
                    SimpleNamespace(id="t1", name="search_context", arguments={"words": "soaking pinto beans"})])
            return SimpleNamespace(text=json.dumps({"say": False, "used": ["r1"]}), stop_reason="end_turn",
                                   tool_calls=[])
        models = SimpleNamespace(invoke=invoke)
        judge = jl.Judgment(self.app.db, models, self.app.config, self.app.paths.data_dir, screen=lambda: dict(screen),
                            search=lambda q: {"results": []}, fetch=lambda u: {}, later=lambda job: job())
        judge.look(screen, datetime.now(timezone.utc))
        look = next(one for one in asked if one.task == jl.TASK_LOOK)
        self.assertNotIn("related_records", json.loads(look.messages[0]["content"]))
        self.assertNotIn("related_records", look.system)
        self.assertIsNone(self.app.db.query_one("SELECT id FROM search_log WHERE place = 'glance'"), "no look-up")
        chats = [one for one in asked if one.task == jc.TASK_CHAT]
        self.assertTrue(chats, "the look's yes started it")
        self.assertNotIn("useful_records", json.loads(chats[0].messages[0]["content"]))
        self.assertIn("search_context", [spec.name for spec in chats[0].tools])
        self.assertIn("search_context", [one["tool"] for one in self.app.db.query(
            "SELECT tool FROM search_log WHERE place = 'agent_chat'")], "its own search logged")

if __name__ == "__main__":
    unittest.main()
