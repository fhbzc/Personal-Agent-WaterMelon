"""EVERY LESSON LEARNED FROM, ACROSS CONTEXTS (learning/from_lessons.py), with the moment it came at. Made-up
answers. (The reasons found across them - learning/reasons.py - went with the old learning, 2026-12-15.)"""

from __future__ import annotations

import json
import unittest

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.heartbeat.lessons.moment import line_of, moment_of
from personalized_agent.learning import from_lessons as fl
from personalized_agent.learning.store import LearningStore
from personalized_agent.learning.vocab import term_id

SIGNALS = {"mode": "working", "depth": "focused", "application": "Editor", "title": "tides.py - Editor",
           "project": "Harbour survey", "task": "Tide tables", "hour": 14.5, "weekday": 3, "mood": "x",
           "since_break_minutes": 40.0}


class TheMomentTests(unittest.TestCase):
    def test_what_they_were_at_by_name(self) -> None:
        said = line_of(moment_of(SIGNALS, 2))
        for words in ("working (focused)", "in Editor", "Thursday 14:30", "40 min since a break",
                      "2 recommended today"):
            self.assertIn(words, said)
        # Its project and task went with the old task grouping (2026-12-15): never said.
        self.assertNotIn("Harbour survey", said)

    def test_nothing_read_says_nothing(self) -> None:
        self.assertEqual(moment_of({}, 3), {})
        self.assertEqual(line_of({}), "")

    def test_a_window_by_its_name_not_its_words(self) -> None:
        self.assertEqual(len(moment_of({"title": "x" * 500})["title"]), 120)
        self.assertNotIn("mood", moment_of(SIGNALS))


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.db = self.app.db
        self.store = LearningStore(self.db)
        self.app.activity.latest = dict(SIGNALS)

    def _answered(self, action="bad_notification", title="The build should be done", said="",
                  kind="notifications", category="background job"):
        ident = self.app.lessons.record(kind, f"s{title}{action}",
                                        f'The agent said "{title}": words - the user answered '
                                        f'"{action}": what it means.', action=action, reason=said)
        self.db.execute("UPDATE lesson_evidence SET category = ? WHERE id = ?", (category, ident))
        return ident


class TheLessonKeepsItTests(_Base):
    def test_a_lesson_says_what_they_were_doing(self) -> None:
        ident = self._answered()
        row = self.db.query_one("SELECT summary, moment FROM lesson_evidence WHERE id = ?", (ident,))
        self.assertIn("in Editor", row["summary"])
        self.assertEqual(json.loads(row["moment"])["application"], "Editor")

    def test_from_another_time_it_says_nothing_of_now(self) -> None:
        ident = self.app.lessons.record("general", "s", "Something", at="2026-10-01T00:00:00+00:00")
        self.assertNotIn("At the time", self.db.query_one(
            "SELECT summary FROM lesson_evidence WHERE id = ?", (ident,))["summary"])

    def test_the_works_own_lessons_keep_none(self) -> None:
        ident = self.app.lessons.record("work", "s", "A stage")
        self.assertNotIn("At the time", self.db.query_one(
            "SELECT summary FROM lesson_evidence WHERE id = ?", (ident,))["summary"])

    def test_what_is_shown_keeps_the_moment_it_was_shown_at(self) -> None:
        said = self.app.notifications.notify("Title", "Words")
        self.assertEqual(said.metadata["moment"]["application"], "Editor")

    def test_an_answer_says_the_moment_it_was_shown_at_not_now(self) -> None:
        shown = self.app.notifications.notify("Tide tables", "New ones", kind="proactive")
        self.app.activity.latest = {"mode": "resting", "application": "Something else"}
        self.app.learn_answer(self.app.notifications.get(shown.id), "got_it")
        row = self.db.query_one("SELECT summary FROM lesson_evidence ORDER BY at DESC LIMIT 1")
        self.assertIn("in Editor", row["summary"])


class TakenIntoTheLearningTests(_Base):
    def test_each_answer_is_a_judgment_of_its_own_case(self) -> None:
        self._answered(said="I can see it myself")
        self._answered("remind_later", "Talk to them")
        taken = fl.take(self.db)
        self.assertEqual(len(taken), 2)
        judgments = self.store.judgments("state = 'new' ORDER BY at")
        first, second = judgments
        self.assertEqual((first["aspect"], first["direction"], first["said"]),
                         ("attention", "not worth telling them", "I can see it myself"))
        self.assertEqual(second["aspect"], "timing")
        self.assertIn("At the time", first["why"], "the moment goes with it")
        self.assertNotIn("the user answered", first["why"], "what they did is the judgment")
        case = self.store.case(first["case_id"])
        self.assertEqual(case["unit_id"], fl.UNIT)
        self.assertEqual(case["facets"]["deliverable"], [term_id("deliverable", "notification")])
        self.assertEqual(first["case_id"], second["case_id"], "one kind of thing told")

    def test_taken_once(self) -> None:
        self._answered()
        fl.take(self.db)
        self.assertEqual(fl.take(self.db), [])

    def test_the_works_own_are_not_taken_one_by_one(self) -> None:
        self.app.lessons.record("work", "s", "A stage", action="stage")
        self.assertEqual(fl.take(self.db), [])

    def test_turned_off_nothing_is_taken(self) -> None:
        fl.take(self.db)
        unit = self.store.unit(fl.UNIT)
        unit["state"] = "inactive"
        self.store.save_unit(unit)
        self._answered()
        self.assertEqual(fl.take(self.db), [])

    def test_from_before_answers_were_kept_it_says_so(self) -> None:
        ident = self._answered()
        self.db.execute("UPDATE lesson_evidence SET at = '2026-10-24T17:40:00+00:00' WHERE id = ?",
                        (ident,))
        fl.take(self.db)
        self.assertIn("only deleting or calling it bad left a mark",
                      self.store.judgments("state = 'new'")[0]["why"])

    def test_before_the_answer_hides_it_and_keeps_the_moment(self) -> None:
        said = fl.before_the_answer({"summary": 'The agent said "T": w - the user answered "got_it": '
                                                'saw it. At the time: working.'})
        self.assertNotIn("got_it", said)
        self.assertIn("At the time: working.", said)


if __name__ == "__main__":
    unittest.main()
