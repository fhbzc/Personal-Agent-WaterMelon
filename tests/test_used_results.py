"""WHAT A TASK USED OF WHAT ITS SEARCHES FOUND (common/used_results.py; the user, 2026-12-14): each result numbered
for its task, the model's "used" kept as one row of entities, and every place told to say it."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import support  # noqa: F401

from personalized_agent.common import used_results as used
from personalized_agent.data_manage.storage.database import Database


class NumberingTests(unittest.TestCase):
    def test_one_entity_one_ref_whichever_tool_brings_it_back(self) -> None:
        book = used.RefBook()
        found = book.tag("search_context", {"found": [{"id": "msg_abc1", "kind": "wechat", "text": "lunch at noon"},
                                                      {"id": "th_new123", "kind": "thing", "title": "abcitem"}]})
        self.assertEqual([one["ref"] for one in found["found"]], ["r1", "r2"])
        again = book.tag("search_messages", {"found": [{"id": "wechat:msg_abc1", "with": "someone"}]})
        self.assertEqual(again["found"][0]["ref"], "r1")
        self.assertEqual([(one["type"], one["id"], one["title"]) for one in book.entities(["r1"])],
                         [("wechat", "msg_abc1", "lunch at noon")])

    def test_the_fullest_it_was_given_is_what_it_saw(self) -> None:
        book = used.RefBook()
        book.tag("search_context", {"found": [{"id": "msg_abc1", "kind": "wechat", "snippet": "…at [noon]…"}]})
        self.assertIn("…at [noon]…", book.entities(["r1"])[0]["seen"])
        book.tag("read_found", {"doc_id": "msg_abc1", "kind": "wechat", "text": "newitem: lunch at noon by the lake"},
                 {"id": "msg_abc1"})
        one = book.entities(["r1"])[0]
        self.assertIn("lunch at noon by the lake", one["seen"])
        self.assertNotIn("\"ref\"", one["seen"])
        self.assertEqual(one["title"], "newitem: lunch at noon by the lake", "the title from the fullest too")
        book.tag("search_context", {"found": [{"id": "msg_abc1", "kind": "wechat", "snippet": "[lunch]"}]})
        self.assertIn("by the lake", book.entities(["r1"])[0]["seen"], "a shorter one later does not take its place")

    def test_lines_files_and_readers_by_id_are_numbered_too(self) -> None:
        book = used.RefBook()
        listed = book.tag("list_items", {"items": ["[item_aa11bb] ask - newitem"], "more": "narrow it"})
        self.assertEqual(listed["items"][0], "(r1) [item_aa11bb] ask - newitem")
        read = book.tag("read_items", {"found": {"item_aa11bb": {"text": "newitem"}, "item_gone1": {"error": "x"}}})
        self.assertEqual(read["found"]["item_aa11bb"]["ref"], "r1")
        self.assertNotIn("ref", read["found"]["item_gone1"])
        thing = book.tag("read_thing", {"thing": "abcitem whole", "items": []}, {"id": "th_new123"})
        self.assertEqual((thing["ref"], thing["id"]), ("r2", "th_new123"))
        files = book.tag("find_files", {"root": "C:/work", "files": ["C:\\work\\a.md"]})
        self.assertEqual(files["files"][0], {"path": "C:\\work\\a.md", "ref": "r3"})
        hits = book.tag("find_in_files", {"files": [{"path": "C:/work/a.md", "lines": ["1: hi"]}]})
        self.assertEqual(hits["files"][0]["ref"], "r3")
        self.assertEqual([one["type"] for one in book.entities(["r1", "r2", "r3"])], ["item", "thing", "file"])
        found = book.tag("search_context", {"found": [{"id": "msg_abc123", "kind": "chat", "snippet": "newitem"}]})
        opened = book.tag("read_found", {"doc_id": "msg_abc123", "kind": "chat", "text": "newitem"}, {"id": "msg_abc123"})
        self.assertEqual((found["found"][0]["ref"], opened["ref"]), ("r4", "r4"), "opened by its id: the same one")

    def test_other_tools_and_failures_are_left_as_they_were(self) -> None:
        book = used.RefBook()
        self.assertEqual(book.tag("read_file", {"id": "x_1234", "text": "t"}), {"id": "x_1234", "text": "t"})
        self.assertEqual(book.tag("search_context", {"error": "say what"}), {"error": "say what"})
        self.assertEqual(len(book), 0)

    def test_refs_read_as_the_model_wrote_them(self) -> None:
        self.assertEqual(used.refs_of(["r3", 7, "R2"]), ["r3", "r7", "r2"])
        self.assertEqual(used.refs_of("r1, r12"), ["r1", "r12"])
        self.assertEqual(used.refs_of(None), [])


class ChatLineTests(unittest.TestCase):
    def test_the_used_line_is_taken_off_the_answer(self) -> None:
        answer, refs = used.take_used_line("Here it is.\nUsed: r1, r3\nQuick replies: yes | no")
        self.assertEqual((answer, refs), ("Here it is.\nQuick replies: yes | no", ["r1", "r3"]))
        self.assertEqual(used.take_used_line("No line."), ("No line.", []))
        self.assertEqual(used.take_used_line("Used tools: many"), ("Used tools: many", []))

    def test_an_empty_used_line_is_taken_off_too(self) -> None:
        """None helped: "Used:" with nothing after it (the user, 2026-12-15: "没用上也要写，只是是空的内容而已") - never
        shown."""
        self.assertEqual(used.take_used_line("Nothing bears on it.\nUsed:\nQuick replies: ok | thanks"),
                         ("Nothing bears on it.\nQuick replies: ok | thanks", []))
        self.assertEqual(used.take_used_line("Done.\n  Used:  "), ("Done.", []))
        self.assertEqual(used.take_used_line("Done.\nUsed: none"), ("Done.", []))
        for rule in (used.CHAT_RULE, used.REPORT_RULE):
            self.assertIn('"Used:" with nothing after it', rule)


class KeptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="pa-used-"))
        self.db = Database(self.dir / "agent.db")

        def done() -> None:
            self.db.close()
            shutil.rmtree(self.dir, ignore_errors=True)
        self.addCleanup(done)

    def rows(self):
        return self.db.query("SELECT * FROM used_entities ORDER BY id")

    def test_a_task_one_row_of_all_it_used_one_alone_too(self) -> None:
        book = used.RefBook()
        book.tag("search_context", {"found": [{"id": "msg_abc1", "kind": "chat", "text": "a"},
                                              {"id": "person_x1y2", "kind": "person", "name": "Abc Newperson"}]})
        self.assertTrue(used.keep(self.db, "chat", book, "r2, r1, r9", task="task_1"))
        self.assertTrue(used.keep(self.db, "chat", book, ["r1"], task="task_2"))
        rows = self.rows()
        self.assertEqual([(row["place"], row["task"]) for row in rows], [("chat", "task_1"), ("chat", "task_2")])
        self.assertEqual([one["id"] for one in json.loads(rows[0]["entities"])], ["person_x1y2", "msg_abc1"])
        self.assertEqual(len(json.loads(rows[1]["entities"])), 1)

    def test_nothing_used_nothing_kept_and_a_run_grows_turn_by_turn(self) -> None:
        book = used.RefBook()
        book.tag("find_files", {"files": ["C:/w/a.md", "C:/w/b.md"]})
        self.assertFalse(used.keep(self.db, "work_session", book, [], task="run_1"))
        used.keep(self.db, "work_session", book, ["r1"], task="run_1", merge=True)
        used.keep(self.db, "work_session", book, ["r2", "r1"], task="run_1", merge=True)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual([one["id"] for one in json.loads(rows[0]["entities"])], ["C:/w/a.md", "C:/w/b.md"])

    def test_searched_and_nothing_used_the_searches_logged_no_row(self) -> None:
        """USED OR NOT (the user, 2026-12-15): the searches logged, the row of what it used none."""
        book = used.RefBook()
        book.tag("find_files", {"files": ["C:/w/a.md"]}, {"pattern": "*.md"})
        self.assertFalse(used.keep(self.db, "screen", book, [], task="look_1"))
        self.assertEqual([row["tool"] for row in self.db.query("SELECT tool FROM search_log WHERE task = ?",
                                                               ("screen:look_1",))], ["find_files"])
        self.assertEqual(self.rows(), [])
        self.assertFalse(used.keep(self.db, "screen", used.RefBook(), [], task="look_2"), "nothing searched")
        self.assertEqual(self.db.query("SELECT id FROM search_log WHERE task = ?", ("screen:look_2",)), [])

    def test_every_work_call_logs_its_searches_when_it_ends_in_any_mode(self) -> None:
        """A work's model call (runner `_ask` - alone, contract, cards, stages, reviewer, helper, monitor): its searches
        logged as it ends, used or not, each once - even when the call fails."""
        from types import SimpleNamespace
        from personalized_agent.agent.work.runner import Run
        tools = SimpleNamespace(refs=used.RefBook())

        def once(system, messages, tools_given, *args, **kwargs):
            tools_given.refs.tag("find_files", {"files": ["C:/w/a.md"]}, {"pattern": "*.md"})
            if kwargs.get("fail"):
                raise RuntimeError("stopped")
            return {"done": True}
        run = SimpleNamespace(_ask_once=once, owner=SimpleNamespace(db=self.db), id="run_9")
        self.assertEqual(Run._ask(run, "s", [], tools, False), {"done": True})
        with self.assertRaises(RuntimeError):
            Run._ask(run, "s", [], tools, False, fail=True)
        rows = self.db.query("SELECT n, tool FROM search_log WHERE task = ? ORDER BY n", ("work_session:run_9",))
        self.assertEqual([(row["n"], row["tool"]) for row in rows], [(1, "find_files"), (2, "find_files")])
        self.assertEqual(self.rows(), [], "nothing named used: no row")

    def test_searches_no_row_took_are_logged_once(self) -> None:
        """As the work step and the small batch log theirs after each item's row (2026-12-15)."""
        book = used.RefBook()
        book.tag("find_files", {"files": ["C:/w/a.md"]}, {"pattern": "*.md"})
        self.assertEqual(used.log_searches(self.db, "work_step", "call_1", book), 1)
        self.assertEqual(used.log_searches(self.db, "work_step", "call_1", book), 0, "once")

    def test_a_row_keeps_the_fullest_seen_turn_after_turn(self) -> None:
        book = used.RefBook()
        book.tag("search_context", {"found": [{"id": "msg_abc1", "kind": "chat", "snippet": "[abc]"}]})
        used.keep(self.db, "work_session", book, ["r1"], task="run_1", merge=True)
        book.tag("read_found", {"doc_id": "msg_abc1", "kind": "chat", "text": "abcitem said in full"}, {"id": "msg_abc1"})
        used.keep(self.db, "work_session", book, ["r1"], task="run_1", merge=True)
        kept = json.loads(self.rows()[0]["entities"])
        self.assertEqual(len(kept), 1)
        self.assertIn("abcitem said in full", kept[0]["seen"])


class PlacesToldTests(unittest.TestCase):
    def test_each_place_asks_for_used(self) -> None:
        from personalized_agent.agent import screen_worker
        from personalized_agent.agent.things import work_step
        from personalized_agent.agent.work import runner
        from personalized_agent.agent.work_stage import small
        from personalized_agent.society import interactive
        for text in (runner.ALONE_SYSTEM, runner.HELPER_SYSTEM):
            self.assertIn('"used": ["r3"]', text)
            self.assertIn("{used_rule}", text)
        for text in (small.SYSTEM, work_step.SYSTEM, interactive.SYSTEM):
            self.assertIn(used.USED_FIELD, text)
        self.assertIn("{used_rule}", screen_worker.SYSTEM)


if __name__ == "__main__":
    unittest.main()
