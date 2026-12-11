"""THE SAME CARD WAS GIVEN THE SAME LEARNED PACKAGE - NO MORE (the user, 2026-11-24: "我觉得是不是只需要留着example
library和learning from my feedback就行了，reviewer和builder都不需要其它learning的lesson。"): what a run's reviewer was
given for its questions about a card (`Run._what_to_know`, kept under "criteria:<card>" by a run begun before) is
given again neither when the card is reviewed again, nor opened again, nor carried on after the application closed:
the reviewer asks its questions afresh and answers them itself. Still kept in the application's database, never in
the run's plan, which goes with its versions into the work's own folder."""

from __future__ import annotations

import json
import unittest

from support import TemporaryAgent

from personalized_agent.agent.work.runner import SELF_ANSWER, Review, Run


class _Run:
    """What `Review` and `_what_to_know` ask of a run - its record kept by
    the real methods. No finder: what the learning read is given to no run."""
    experience_given = Run.experience_given
    keep_experience_given = Run.keep_experience_given
    learned_given = Run.learned_given
    _what_to_know = Run._what_to_know
    _log_questions = Run._log_questions

    def __init__(self, app, run_id="run_one"):
        self.owner = app.work
        self.id = run_id
        self._facets = {}
        self.finder = None
        self.review_tools = None

    def _keep(self, key, text, facets=None):
        self.keep_experience_given(key, {"text": text, "found": {},
                                         "facets": facets or {}})


class _Asked:
    """A reviewer asked its questions: one question, its terms none."""

    def __init__(self, attached=False):
        self.attached = attached
        self.plain = False
        self.asked = []

    def once(self, text, after):
        return text

    def forget(self, text, instead):
        pass

    def ask(self, content, tools=None, rounds=1):
        self.asked.append(content)
        return {"terms": {}, "questions": [{"q": "How long is the form?", "kind": "output"}]}


class AKeptPackageIsGivenNoMoreTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_not_given_again_to_its_card(self) -> None:
        run = _Run(self.app)
        run._keep("criteria:card_1", "PACKAGE ONE", {"deliverable": ["deliverable:report"]})
        review = Review(run, {"text": "the pledge form"}, "the work",
                        same_as="criteria:card_1")
        self.assertFalse(review.attached)
        self.assertNotIn("PACKAGE ONE", review.messages[0]["content"])
        self.assertEqual(review.messages[0]["content"], "the work")
        self.assertEqual(run._facets, {}, "nor the job's terms it was asked with")

    def test_neither_a_cards_nor_the_contracts_to_a_round(self) -> None:
        run = _Run(self.app)
        run._keep("contract", "THE CONTRACT'S")
        run._keep("criteria:card_1", "CARD ONE'S")
        for key in ("round:card_1", "criteria:card_1", "round:card_2", "criteria:card_2", ""):
            self.assertEqual(run.learned_given(key), "", key)

    def test_nor_after_the_application_closed(self) -> None:
        _Run(self.app)._keep("criteria:card_2", "LEDGER ROWS' PACKAGE")
        later = _Run(self.app)
        review = Review(later, {"text": "ledger rows"}, "the work", same_as="round:card_2")
        self.assertNotIn("LEDGER ROWS' PACKAGE", review.messages[0]["content"])

    def test_the_questions_asked_afresh_and_answered_by_itself(self) -> None:
        run = _Run(self.app)
        run._keep("criteria:card_1", "CARD ONE'S", {"purpose": ["purpose:teach"]})
        card = {"id": "card_1", "title": "The pledge form"}
        review = _Asked()
        said = run._what_to_know(review, "THIS CARD", "{}", card)
        self.assertEqual(len(review.asked), 1, "its questions asked")
        self.assertNotIn("CARD ONE'S", said)
        self.assertIn("How long is the form?", said)
        self.assertIn(SELF_ANSWER.split("\n", 1)[0], said)
        self.assertEqual(run._facets, {})
        rows = self.app.db.query("SELECT question, found FROM work_run_questions WHERE run_id = ?",
                                 ("run_one",))
        self.assertEqual([(row["question"], json.loads(row["found"])) for row in rows],
                         [("How long is the form?", {"given": "nothing"})])

    def test_kept_in_the_database_not_in_the_plan(self) -> None:
        run = _Run(self.app)
        run._keep("criteria:card_1", "a")
        rows = self.app.db.query("SELECT key FROM work_run_experience WHERE run_id = ?",
                                 ("run_one",))
        self.assertEqual([row["key"] for row in rows], ["criteria:card_1"])
        self.assertFalse(hasattr(run, "plan"))


if __name__ == "__main__":
    unittest.main()
