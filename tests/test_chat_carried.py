"""WHAT THE CHAT USED BEFORE, CARRIED INTO A SESSION BEGUN AGAIN (agent/search/carried.py; the user, 2026-12-20)."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401

from personalized_agent.agent.core.agent_core import AgentCore
from personalized_agent.agent.core.live_chat import NEW
from personalized_agent.agent.search import carried
from personalized_agent.common import used_results as used
from personalized_agent.data_manage.storage.database import Database

LONG = ("The plan for the lab move was agreed on Tuesday. Then the boxes were counted again by the team, and the "
        "list was sent round to everyone who helps.")


class _WithDb(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="pa-carried-"))
        self.db = Database(self.dir / "agent.db")

        def done() -> None:
            self.db.close()
            shutil.rmtree(self.dir, ignore_errors=True)
        self.addCleanup(done)

    def use(self, task: str, *found: dict, at: str = "") -> None:
        """Used in a turn - at the time given (each its own: the clock may give two writes one time)."""
        book = used.RefBook()
        book.tag("search_context", {"found": list(found)})
        used.keep(self.db, "chat", book, [f"r{n + 1}" for n in range(len(found))], task=task)
        self.uses = getattr(self, "uses", 0) + 1
        self.db.execute("UPDATE used_entities SET at = ? WHERE id = ?",
                        (at or f"2026-01-01T00:{self.uses:02d}:00+00:00", f"chat:{task}"))


class CarriedTests(_WithDb):

    def test_what_was_used_is_carried_with_its_start_the_latest_first(self) -> None:
        self.use("task_1", {"id": "event_aa11", "kind": "event", "title": "Lab move", "text": LONG})
        self.use("task_2", {"id": "msg_bb22", "kind": "chat", "text": "Moss said the keys are at the desk."})
        records = carried.carried(self.db, "conv_1")
        self.assertEqual([one["id"] for one in records], ["msg_bb22", "event_aa11"])
        said = carried.block(records)
        self.assertTrue(said.startswith(carried.HEAD))
        self.assertIn("c1 [msg_bb22] chat, used ", said)
        self.assertIn("c2 [event_aa11] event, used ", said)
        # the start of what was seen, at a sentence's end - not the JSON it came in, not the whole
        self.assertIn("used 2026-01-01: Lab move The plan for the lab move was agreed on Tuesday. Then", said)
        self.assertNotIn("sent round", said)
        self.assertNotIn('"kind"', said)
        self.assertLessEqual(len(carried.described(records[1])), len("Lab move - ") + carried.DESCRIBED_CHARS + 40)
        # a title that is the start of its words: said once, ~100 past it, cut at a word
        cut = carried.described({"title": "Ask Moss to open the shared folder for the lab", "seen": "Ask Moss to open the shared folder for the lab " + "word " * 60})
        self.assertTrue(cut.startswith("Ask Moss to open the shared folder for the lab word"))
        self.assertEqual(cut.count("Ask Moss"), 1)
        self.assertTrue(cut.endswith("word…"))

    def test_given_five_sessions_and_not_used_it_is_let_go_used_again_it_comes_back(self) -> None:
        self.use("task_1", {"id": "event_aa11", "kind": "event", "title": "Lab move", "text": LONG})
        for _ in range(carried.LET_GO_AFTER):
            records = carried.carried(self.db, "conv_1")
            self.assertEqual(len(records), 1)
            carried.begun(self.db, "conv_1", records)
        self.assertEqual(carried.carried(self.db, "conv_1"), [])
        self.use("task_9", {"id": "event_aa11", "kind": "event", "title": "Lab move", "text": LONG},
                 at="2999-01-01T00:00:00+00:00")
        back = carried.carried(self.db, "conv_1")
        self.assertEqual([(one["id"], one["unused"]) for one in back], [("event_aa11", 0)])

    def test_at_most_thirty_the_most_lately_used(self) -> None:
        for n in range(carried.CARRIED_MOST + 5):
            self.use(f"task_{n:02d}", {"id": f"event_{n:04d}x", "kind": "event", "title": f"Thing {n}", "text": "x"})
        records = carried.carried(self.db, "conv_1")
        self.assertEqual(len(records), carried.CARRIED_MOST)
        self.assertNotIn("event_0000x", [one["id"] for one in records])

    def test_a_used_line_names_a_carried_one_by_its_number_in_the_session(self) -> None:
        self.assertEqual(used.take_used_line("Here.\nUsed: r1, c2")[1], ["r1", "c2"])
        self.assertEqual(used.take_used_line("Here.\nUsed: c1")[0], "Here.")
        self.use("task_1", {"id": "event_aa11", "kind": "event", "title": "Lab move", "text": LONG},
                 {"id": "msg_bb22", "kind": "chat", "text": "keys"})
        carried.begun(self.db, "conv_1", carried.carried(self.db, "conv_1"))
        self.assertEqual([one["id"] for one in carried.named(self.db, "conv_1", ["c2", "c9"])], ["msg_bb22"])


class _Conversations:
    def __init__(self, db: Database) -> None:
        self.db = db


class SessionOpeningTests(_WithDb):
    def core(self):
        return SimpleNamespace(conversations=_Conversations(self.db))

    def test_a_session_begun_is_given_them_before_the_new_message_and_counts_them(self) -> None:
        self.use("task_1", {"id": "event_aa11", "kind": "event", "title": "Lab move", "text": LONG})
        told = []
        live = {"opening": "[SO FAR]\nUser: hi\n" + NEW, "on_given": told.append, "since": ""}
        gate = {"chat": True, "conversation_id": "conv_1"}
        out = AgentCore._carry(self.core(), live, gate)
        self.assertLess(out["opening"].index("c1 [event_aa11]"), out["opening"].index(NEW))
        out["on_given"](False)                 # taken up again: it held them, nothing counted
        self.assertIsNone(self.db.query_one("SELECT value FROM kv WHERE key = ?", ("chat_carried.conv_1",)))
        out["on_given"](True)                  # begun: counted once
        kept = json.loads(self.db.query_one("SELECT value FROM kv WHERE key = ?", ("chat_carried.conv_1",))["value"])
        self.assertEqual(kept["counts"]["event|event_aa11"]["unused"], 1)
        self.assertEqual(told, [False, True])

    def test_nothing_carried_outside_the_users_chat_or_with_nothing_used(self) -> None:
        live = {"opening": NEW, "on_given": None}
        self.assertIs(AgentCore._carry(self.core(), live, {"chat": True, "conversation_id": "conv_1"}), live)
        self.use("task_1", {"id": "event_aa11", "kind": "event", "title": "Lab move", "text": LONG})
        self.assertIs(AgentCore._carry(self.core(), live, {"chat": False, "conversation_id": "conv_1"}), live)
        self.assertIsNone(AgentCore._carry(self.core(), None, {"chat": True, "conversation_id": "conv_1"}))


if __name__ == "__main__":
    unittest.main()
