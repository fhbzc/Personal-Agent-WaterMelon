"""WHAT THE USER DID, KEPT (heartbeat/lessons/evidence.py; the user, 2026-11-03): every answer to a
notification or a question, its exact content kept; and the chat with no lesson tools. (The lessons
engine and its retrieval, tested here before, were deleted 2026-12-21.) Everything here is made up."""

from __future__ import annotations

import json
import unittest

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.common.words import words_of


class Base(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.agent.cleanup()

    def _examples(self, kind="notifications"):
        return [dict(row) for row in self.app.db.query(
            "SELECT * FROM lesson_evidence WHERE kind = ? ORDER BY at, rowid", (kind,))]

    def _notice(self, title="Water the tomatoes", **more):
        return self.app.notifications.notify(title, "Before the sun is high.", kind="proactive",
                                             metadata=more)


class EveryAnswerTests(Base):

    def test_each_of_a_notifications_own_buttons(self) -> None:
        self.app.remind_later(self._notice("Later one").id)
        self.app.notification_got_it(self._notice("Seen one").id)
        said = {one["action"]: one for one in self._examples()}
        # (No "Add to to-do": the list went - the user, 2026-11-28.)
        self.assertEqual(set(said), {"remind_later", "got_it"})
        self.assertIn("the moment was wrong", said["remind_later"]["summary"])
        self.assertLess(said["got_it"]["weight"], said["remind_later"]["weight"], "a weak sign")
        content = json.loads(said["remind_later"]["content"])
        self.assertEqual(content["notification"]["title"], "Later one", "kept exactly")

    def test_a_question_answered(self) -> None:
        from personalized_agent.agent.feedback.store import TaskQuestion
        asked = self.app.questions.ask(TaskQuestion(
            task_id="", kind="suggestion", question="Take a break?", task_detail="Two hours in.",
            metadata={"options": [{"key": "decline", "label": "Not now", "effect": "complete"}]}))
        self.app.feedback.answer(asked.id, "decline", "not during the review")
        one = self._examples()[-1]
        self.assertEqual((one["action"], one["reason"]), ("decline", "not during the review"))
        self.assertIn("Take a break?", one["summary"])

    def test_a_bad_notification_keeps_why_it_was_made(self) -> None:
        shown = self._notice(monitor={"why": "a stretch of two hours"})
        self.app.bad_notification(shown.id, "never in a meeting")
        one = self._examples()[-1]
        self.assertEqual(one["reason"], "never in a meeting")
        self.assertIn("a stretch of two hours", one["content"])


class WordsTests(Base):

    def test_words_in_any_language(self) -> None:
        self.assertTrue({"读论", "论文"} <= words_of("读论文"))


class FromTheChatTests(Base):

    def test_the_chat_has_no_lesson_tools(self) -> None:
        """The user, 2026-11-22: the main chat keeps its own memory (agent/memory_files.py) and
        neither keeps nor finds lessons with tools of its own."""
        names = {spec.name for spec in self.app.agent.tools.specs}
        self.assertNotIn("lesson_add", names)
        self.assertNotIn("lesson_find", names)
        self.assertIn("memory_write", names)


if __name__ == "__main__":
    unittest.main()
