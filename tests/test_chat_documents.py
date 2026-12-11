"""FROM THE CHAT (the user, 2026-11-03, from PR #8): a SUMMARY DOCUMENT of
answers ticked, from them alone. (The newspaper SPECIAL ISSUE handed over from
the chat went with the Newspaper, 2026-11-22.) Everything here is made up."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent import chat_summary


class _Model:
    def __init__(self, text):
        self.text, self.asked = text, []

    def invoke(self, request, role="primary"):
        self.asked.append(request)
        return SimpleNamespace(text=self.text if isinstance(self.text, str) else json.dumps(self.text),
                               usage=None)


class SummaryTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.store = self.agent.app.conversations
        chat = self.store.create()
        self.store.add_message(chat, "user", "How do I water tomatoes?")
        self.answer = self.store.add_message(chat, "assistant", "Water at the roots, in the morning.")
        self.question = self.store.messages(chat)[0]["id"]

    def tearDown(self) -> None:
        self.agent.cleanup()

    def _id(self, added):
        return added["id"] if isinstance(added, dict) else added

    def test_from_the_answers_ticked_alone_nothing_looked_up(self) -> None:
        model = _Model("Watering\n\nAt the roots, in the morning.")
        answers = chat_summary.answers_of(self.store, [self._id(self.answer)])
        said = chat_summary.summarise(model, answers, "Watering", "plain")
        self.assertEqual((said["answer_count"], said["style"]), (1, "plain"))
        request = model.asked[0]
        self.assertFalse(request.builtin_web, "nothing looked up")
        self.assertEqual(request.task, chat_summary.TASK)
        self.assertIn("ONLY the chat answers", request.system)
        self.assertIn("Water at the roots", request.messages[0]["content"])

    def test_only_the_agents_answers(self) -> None:
        with self.assertRaises(ValueError):
            chat_summary.answers_of(self.store, [self.question])

    def test_enriched_held_to_its_form(self) -> None:
        good = {"title": "Watering", "blocks": [
            {"type": "highlight", "text": "Mornings are best."},
            {"type": "diagram", "text": "Each day", "items": ["Check the soil", "Water the roots"]}]}
        said = chat_summary.summarise(_Model(good), ["x"], "", "enriched")
        self.assertEqual(said["document"]["title"], "Watering")
        self.assertIn("Check the soil → Water the roots", said["summary"])
        bad = {"title": "Watering", "blocks": [{"type": "diagram", "text": "One", "items": ["only one"]}]}
        with self.assertRaises(ValueError):
            chat_summary.summarise(_Model(bad), ["x"], "", "enriched")

    def test_bounds(self) -> None:
        with self.assertRaises(ValueError):
            chat_summary.summarise(_Model("x"), [], "", "plain")
        with self.assertRaises(ValueError):
            chat_summary.summarise(_Model("x"), ["a"], "", "fancy")
        with self.assertRaises(ValueError):
            chat_summary.summarise(_Model("x"), ["a" * (chat_summary.MOST_CHARACTERS + 1)], "", "plain")


class NoSpecialIssueTests(unittest.TestCase):
    """THE NEWSPAPER TAKEN OUT (the user, 2026-11-22): and with it the special issue the chat
    handed over to it."""

    def test_the_chat_hands_no_special_issue_over(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        self.assertFalse(agent.app.agent.tools.has("make_special_issue"))
        self.assertFalse(hasattr(agent.app.connections_round, "start_special"))


if __name__ == "__main__":
    unittest.main()
