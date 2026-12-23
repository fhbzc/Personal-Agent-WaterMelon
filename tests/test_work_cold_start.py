"""WHAT WAS KEPT OF THE OLD 12-HOUR REFLECTION when it was deleted (the user, 2026-12-20: "旧反思代码也删掉"): a new work's
cold start (agent/work/cold_start.py), what came of a chat the agent started (heartbeat/judgment/topic_outcomes.py),
and the reflection's tokens counted under its own module ("你要注意reflection的token统计放到新的里"). Every name and
answer here is made up; the models are fakes."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from support import TemporaryAgent

from personalized_agent.agent.work import cold_start as cold
from personalized_agent.common import modules
from personalized_agent.heartbeat.judgment import topic_outcomes as topics
from personalized_agent.heartbeat.judgment.chat_notes import ChatNotes


class FakeModels:
    def __init__(self) -> None:
        self.asked = []
        self.cold = {"useful": []}

    def invoke(self, request, role=None):
        self.asked.append((request, role))
        return SimpleNamespace(text=json.dumps(self.cold), stop_reason="end_turn", tool_calls=[],
                               usage=SimpleNamespace(input_tokens=200, cached_input_tokens=500,
                                                     cache_written_tokens=300, output_tokens=100))


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.models = FakeModels()
        # THE WORDS THE EARLIER THINGS ARE SEARCHED BY, as the small model would write them (agent/search/query_words.py).
        from personalized_agent.agent.search import related
        related.use_writer(lambda asked, before: "bake bread bean club" if "bread" in asked else "")
        self.addCleanup(related.use_writer, None)


class ColdStartTests(Base):
    def test_a_new_works_md_given_what_the_model_chose_from_related_ones(self) -> None:
        earlier = self.app.things.add("Bake bread for the bean club stall", status="done")
        self.app.project_pictures.notes(earlier["id"]).write_md("Rye, never white flour.\n", "the user said so")
        self.app.things.add("Renew the harbour permit", status="open")
        new = self.app.things.add("Bake bread for the bean club picnic", status="open")
        self.models.cold = {"useful": [{"from": earlier["id"], "lines": ["They bake with rye, never white flour."]}],
                            "used": ["r1"]}
        starter = cold.ColdStart(self.app.db, self.models, self.app.paths.data_dir, self.app.project_pictures)
        self.assertEqual(starter.ensure(new["id"]), "written")
        request = self.models.asked[-1][0]
        given = json.loads(request.messages[0]["content"])
        self.assertEqual([one["id"] for one in given["earlier"]], [earlier["id"]], "only the related one")
        # NUMBERED AND WHAT IT USED KEPT (the user, 2026-12-16: "就直接都让模型标注").
        self.assertEqual(given["earlier"][0]["ref"], "r1")
        self.assertIn('"used"', request.system)
        used = self.app.db.query_one("SELECT entities FROM used_entities WHERE place = 'cold_start'")
        self.assertIn(earlier["id"], used["entities"])
        logged = self.app.db.query_one("SELECT tool, args FROM search_log WHERE place = 'cold_start'")
        self.assertEqual((logged["tool"], json.loads(logged["args"])["place"]), ("heuristic", "cold_start"))
        self.assertIn("Rye, never white flour.", given["earlier"][0]["its_notes"])
        text = self.app.project_pictures.notes(new["id"]).md()
        self.assertEqual(text, f"{cold.HEAD}\n- They bake with rye, never white flour. "
                               f"(from “Bake bread for the bean club stall”)\n")
        self.assertIsNone(starter.ensure(new["id"]), "once a thing")
        self.assertEqual(len(self.models.asked), 1)
        # Its record where it was kept from the first.
        self.assertTrue(starter.path.exists())
        self.assertEqual((starter.path.parent.name, starter.path.name), ("reflection", cold.TRIED))

    def test_nothing_useful_nothing_written_and_not_asked_again(self) -> None:
        self.app.things.add("Bake bread for the bean club stall", status="done")
        new = self.app.things.add("Bake bread for the bean club picnic", status="open")
        starter = cold.ColdStart(self.app.db, self.models, self.app.paths.data_dir, self.app.project_pictures)
        self.assertEqual(starter.ensure(new["id"]), "nothing useful")
        self.assertEqual(self.app.project_pictures.notes(new["id"]).md(), "")
        self.assertIsNone(starter.ensure(new["id"]))
        self.assertEqual(len(self.models.asked), 1)

    def test_the_application_wires_it_and_the_old_reflection_is_gone(self) -> None:
        self.assertIsInstance(self.app.cold_start, cold.ColdStart)
        self.assertEqual(self.app.work_stage.cold_start, self.app.cold_start.ensure)
        # The reflection the app has is the new one, which writes the portrait.
        from personalized_agent.agent.reflection.run import Reflection
        self.assertIsInstance(self.app.reflection, Reflection)
        self.assertFalse(hasattr(self.app, "search_tuning"))


class TokensCountedTests(unittest.TestCase):
    def test_the_reflections_module_and_tier(self) -> None:
        from personalized_agent.models.call_history import KEPT_FOR_GOOD
        from personalized_agent.models.usage_budget import tier_of
        for task in ("reflection_find", "reflection_edit", cold.TASK_COLD):
            self.assertEqual(modules.module_of(task), "reflection", task)
            self.assertEqual(tier_of(task), "background", task)
            self.assertTrue(task.startswith(KEPT_FOR_GOOD), task)
        self.assertIn("reflection", modules.ALWAYS_ON_KEYS)


class TopicOutcomeTests(unittest.TestCase):
    def test_topics_live_talked_about_and_what_came_of_it(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            notes = ChatNotes(folder)
            notes.write("bean-swap", "The bean swap", "topic", "Ask whether they are going.", when="a quiet moment",
                        until="2099-01-01")
            notes.write("harvest", "Last year's harvest", "topic", "How it went.", until="2000-01-01")
            self.assertEqual([one["id"] for one in notes.live_topics()], ["bean-swap"], "one past its day: not shown")
            self.assertTrue(notes.talked("bean-swap", "2026-12-14 15:02", "Are you going?"))
            self.assertEqual(notes.live_topics(), [])
            self.assertIn("— topic: The bean swap | when: a quiet moment | until: 2099-01-01 | talked: 2026-12-14 15:02",
                          notes.index())
            self.assertEqual(notes.file("bean-swap")["said"], "Are you going?")
            self.assertIn("Ask whether they are going.", notes.read("bean-swap"), "its details stay with it")
            started = [{"at": "2026-12-14T15:02:00+00:00", "topic": "bean-swap"}]
            later = datetime(2026, 12, 14, 18, tzinfo=timezone.utc)
            self.assertEqual(topics.fill_outcomes(notes, started, lambda at: [], now=later), 1)
            self.assertEqual(notes.file("bean-swap")["replied"], "no answer")
            self.assertFalse(notes.outcome("bean-swap", "again"), "once")
            # Written again: the note as it was kept first, apart.
            notes.write("bean-swap", "The bean swap, next year", "topic", "Ask again in spring.")
            self.assertEqual(len(list((notes.root / ".set_aside").glob("bean-swap.*.md"))), 1)
            self.assertEqual([one["id"] for one in notes.live_topics()], ["bean-swap"], "a live topic again")


if __name__ == "__main__":
    unittest.main()
