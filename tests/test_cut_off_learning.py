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
import unittest
from datetime import datetime, timezone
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
# -- the lessons - deleted with the lessons engine, 2026-12-21 -----------------------------------


# -- the experience: natures, joins, principles -----------------------------------------------------
class TheExperienceTests(unittest.TestCase):

    def setUp(self) -> None:
        from personalized_agent.heartbeat.experience.store import ExperienceStore
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.store = ExperienceStore(self.app.db)

    # (Stages cut off halved and marked failed for their natures went with the writing of natures from stages,
    # 2026-12-15: "删掉吧，work 运行也别读这个了".)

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
