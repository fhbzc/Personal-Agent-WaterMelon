"""AN ANSWER CUT OFF IS NOT AN ANSWER, AND IS NOT ASKED AGAIN THE SAME WAY (the user, 2026-11-07:
"完整计划开始"; and then: never the same thing asked again the same way).

A model's answer stopped at its output limit - by its word (`stop_reason`), or with its JSON left
open - an empty one, or one that cannot be read, was read as {} and taken as "nothing to do":
what it was about was marked read, done, seen or judged, with nothing said. Here, at each place
of the heartbeat that learns from an answer: a batch cut off is asked again in halves; a part still
not answered at its smallest is recorded as failed - in the report and on the item - and moved
past; nothing is taken from it, and nothing good is overwritten by it. All data is made up.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.models.base import ModelResponse, ModelUsage

CUT = "max_tokens"


def _content(request) -> str:
    content = request.messages[0]["content"]
    return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)


class _Fake:
    """A model whose answer is a function of what it is asked: text, or (text, stop_reason)."""

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def invoke(self, request, role=""):
        self.asked.append(request)
        said = self.answer(request)
        text, stop = said if isinstance(said, tuple) else (said, "end_turn")
        if not isinstance(text, str):
            text = json.dumps(text)
        return ModelResponse(text=text, stop_reason=stop, usage=ModelUsage(1, 1),
                             model="test-model", provider="test")

    def asked_for(self, words: str) -> int:
        return sum(1 for one in self.asked
                   if words in _content(one) or words in str(getattr(one, "system", "")))


# -- the Monitor's step ----------------------------------------------------------------------
# -- the Monitor's single calls ----------------------------------------------------------------
# -- the lessons ----------------------------------------------------------------------------------
class TheLessonsTests(unittest.TestCase):

    def test_records_cut_off_are_halved_and_one_unread_at_its_smallest_is_kept_failed(self) -> None:
        from personalized_agent.heartbeat.lessons.engine import LessonEngine
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        first = {}

        def answer(request):
            prompt = _content(request)
            if "give each one the features" not in prompt:
                return "{}"
            ids = re.findall(r"\[(evi_[0-9a-f]+)\]", prompt)
            if len(ids) > 1:
                return '{"features": {"' + ids[0] + '": {"source": "wech', CUT
            if ids[0] == first["id"]:
                return {"features": {ids[0]: {"source": "wechat", "keywords": ["meeting"]}}}
            return "I would rather not."
        engine = LessonEngine(app.db, _Fake(answer), app.config)
        first["id"] = engine.record("notifications", "calact_1", "The user deleted a made-up "
                                    "talk arranged in chat", action="delete")
        second = engine.record("notifications", "calact_2", "The user deleted another made-up "
                               "talk", action="delete")
        rows = [dict(row) for row in app.db.query(
            "SELECT * FROM lesson_evidence WHERE kind = 'notifications' ORDER BY at, rowid")]
        engine._ingest("notifications", rows)
        features = {row["id"]: json.loads(row["features"]) for row in app.db.query(
            "SELECT id, features FROM lesson_evidence WHERE kind = 'notifications'")}
        self.assertEqual(features[first["id"]]["keywords"], ["meeting"])
        self.assertEqual(features[second]["failed"], "the answer could not be read")
        asked = engine.models.asked_for("give each one the features")
        self.assertEqual(asked, 3)
        engine.learn("notifications")
        self.assertEqual(engine.models.asked_for("give each one the features"), asked,
                         "moved past: not asked again")


# -- the experience: natures, joins, principles -----------------------------------------------------
class TheExperienceTests(unittest.TestCase):

    def setUp(self) -> None:
        from personalized_agent.heartbeat.experience.store import ExperienceStore
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.store = ExperienceStore(self.app.db)

    def _stage(self, task, summary, day):
        return self.store.add_stage({
            "task_id": task, "kind": "evaluation", "summary": summary, "states": [],
            "began": f"2026-09-{day:02d}T10:00:00+00:00",
            "ended": f"2026-09-{day:02d}T11:00:00+00:00",
            "evaluation": {"verdict": "rejected", "words": ["shorter"]}, "work": {}})

    def test_stages_cut_off_are_halved_and_marked_failed_at_their_smallest(self) -> None:
        from personalized_agent.heartbeat.experience.stage_natures import StageNatures
        stages = [self._stage("task-a", "the user cut the made-up abstract", 1),
                  self._stage("task-a", "the user cut the made-up summary", 2)]
        model = _Fake(lambda request: ('{"natures": [{"stages": ["', CUT))
        report = StageNatures(self.app.db, self.app.library, model, "live").write(stages, 10)
        self.assertEqual(len(model.asked), 3, "the pair, then each one")
        self.assertEqual(len(report["failed"]), 2)
        self.assertEqual(report["natures"], 0)
        self.assertEqual(self.store.stages_without_natures(), [], "moved past")

    def test_a_join_cut_off_makes_no_edge_is_marked_and_is_not_asked_again(self) -> None:
        from personalized_agent.heartbeat.states.tasks import Project, Projects
        self._stage("task-a", "the made-up first part", 1)
        self._stage("task-b", "the made-up second part", 2)
        project = Project(id="project-1", name="P", tasks=["task-a", "task-b"])
        Projects(self.app.db).save(project)
        writer = self.app.experience.stages_writer()
        writer.models = model = _Fake(lambda request: ('{"edges": [{"from": "', CUT))
        done = writer.joins([project])
        self.assertTrue(all(one.get("failed") for one in done))
        self.assertEqual(self.store.edges(), [])
        asked = len(model.asked)
        self.assertGreater(asked, 0)
        writer.joins([project])
        self.assertEqual(len(model.asked), asked)

    def test_new_patterns_whose_placing_failed_are_not_put_under_by_vector(self) -> None:
        from personalized_agent.heartbeat.experience.patterns import PatternBuilder
        model = _Fake(lambda request: ('{"placed": {"', CUT)
                      if "THE NEW PATTERNS" in _content(request) else "{}")
        builder = PatternBuilder(self.app.db, self.app.library, None, model)
        made = [builder.store.save_pattern({"layer": "pattern", "members": [f"rec-{n}"],
                                            "nature_kind": "work",
                                            "statement": f"made-up pattern {n}"})
                for n in range(3)]
        builder.store.save_pattern({"layer": "principle", "members": [made[0]["id"]],
                                    "nature_kind": "work", "statement": "a made-up principle"})
        report = {"calls": 0}
        builder._principles(made, {}, 10, report)
        self.assertEqual(model.asked_for("THE NEW PATTERNS"), 3, "the pair, then each one")
        self.assertEqual(sorted(one for part in report["failed"] for one in part["patterns"]),
                         sorted(one["id"] for one in made[1:]))
        principle, = builder.store.patterns("principle", kind="work")
        self.assertEqual(principle["members"], [made[0]["id"]], "nothing placed by vector")
        again = {"calls": 0}
        builder._principles(made, {}, 10, again)
        self.assertEqual(model.asked_for("THE NEW PATTERNS"), 3, "not asked again the same way")
        self.assertEqual(sorted(again["held_back"]), sorted(one["id"] for one in made[1:]))


# -- Connections and the newspaper ----------------------------------------------------------------
class TheConnectionsTests(unittest.TestCase):

    def setUp(self) -> None:
        from personalized_agent.runtime.web_guard import WebGuard
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.store = self.app.connections
        self.WebGuard = WebGuard

    def _round(self, model):
        from personalized_agent.heartbeat.connections.round import ConnectionsRound
        return ConnectionsRound(self.store, model, self.app.db)

    @staticmethod
    def _used():
        return dict(calls=0, web=0, tokens_in=0, tokens_out=0)

    def test_names_tidied_from_a_cut_answer_merge_nothing_and_are_not_asked_again(self) -> None:
        self.store.add("A", by="user", org="NFU")
        self.store.add("B", by="agent", org="Northfield University")
        model = _Fake(lambda request: ('{"groups": [{"kind": "org", "keep": "NF', CUT))
        round_ = self._round(model)
        said = round_._tidy_names(self._used())
        self.assertEqual(said, {"failed": "the answer was cut off at the output limit"})
        self.assertEqual(sorted(one["name"] for one in self.store.names_in_use("org")
                                if one["name"] in ("NFU", "Northfield University")),
                         ["NFU", "Northfield University"], "nothing merged")
        self.assertIn("skipped", round_._tidy_names(self._used()))
        self.assertEqual(len(model.asked), 1)


# -- a lesson package's summary of a file -------------------------------------------------------------
class ALessonPackageSummaryTests(unittest.TestCase):

    def test_a_summary_cut_off_is_not_kept_as_the_files_summary(self) -> None:
        from personalized_agent.heartbeat import lessons_package as lp
        folder = Path(tempfile.mkdtemp(prefix="pa-test-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(folder, ignore_errors=True))
        source = folder / "made_up_notes.txt"
        source.write_text("Made-up notes about an orchard survey.\n" * 20, encoding="utf-8")
        packing = object.__new__(lp._Packing)
        packing.folder = folder / "package"
        packing.used = {"calls": 0, "tokens_in": 0, "tokens_out": 0}
        packing.refs_stats = {"reused": 0}
        packing.owner = SimpleNamespace(models=_Fake(
            lambda request: ("# The notes\nThey are about an orch", CUT)), _check=lambda: None)
        stored = {"sha256": "ab" * 32, "path": str(source), "size": source.stat().st_size,
                  "mtime_ns": 0}
        said = packing._summary(stored, {"location": str(source)},
                                [{"owner": "stage", "id": "s1", "summary": "made up"}])
        self.assertIsNone(said)
        self.assertEqual(packing.refs_stats["summary_failed"], 1)
        self.assertFalse((packing.folder / "summaries").exists(), "nothing written for good")


# -- the learning's calls -------------------------------------------------------------------------------
class TheLearningsCallsTests(unittest.TestCase):

    def test_a_cut_or_unreadable_answer_says_it_failed(self) -> None:
        from personalized_agent.learning.ask import Asker
        for text, stop, said in (
                ('{"items": [{"a": 1}', "end_turn",
                 {"_failed": "the answer was cut off at the output limit", "_cut": True}),
                ('{"items": []}', CUT,
                 {"_failed": "the answer was cut off at the output limit", "_cut": True}),
                ("Nothing here.", "end_turn", {"_failed": "the answer could not be read"}),
                ("", "end_turn", {"_failed": "the answer was empty"}),
                ('{"items": []}', "end_turn", {"items": []}),
                ("{}", "end_turn", {})):
            with self.subTest(text=text, stop=stop):
                asker = Asker(_Fake(lambda request, t=text, s=stop: (t, s)))
                self.assertEqual(asker("read", "system", "made-up content"), said)


if __name__ == "__main__":
    unittest.main()
