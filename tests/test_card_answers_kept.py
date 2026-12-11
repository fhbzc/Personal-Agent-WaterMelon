"""A card's own answers kept when it is drawn again from the chat (the user, 2026-11-24: "这里怎么又变成got it 而不是之前
的downloaded" - a work's question offered "Downloaded" when told, then "Got it / Remind me later / Not needed" once the
side panel drew it again from the conversation, which had not kept them). Everything here is made up."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from support import TemporaryAgent

from personalized_agent.api.routes import build_routes

ANSWERS = [{"label": "Downloaded", "path": "/api/approvals/decide",
            "body": {"key": "held:ap_example", "yes": True, "text": "Downloaded"}},
           {"label": "Skip it", "path": "/api/approvals/decide",
            "body": {"key": "held:ap_example", "yes": True, "text": "Skip it"}}]


def _asked(**said):
    return SimpleNamespace(get=lambda name, default=None: said.get(name, default), body=said, query={})


class CardAnswersKeptTest(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.side = self.app.side_conversation()

    def told(self):
        # (said in the notifications' own conversation - two views, 2026-11-30)
        return [one for one in self.app.conversations.messages(self.app.notes_conversation(), limit=None)
                if (one.get("metadata") or {}).get("origin") == "notification"]

    def test_told_in_the_chat_its_answers_go_with_it(self) -> None:
        self.app._side_said_notification({
            "id": "notif_example", "title": "Open the file in the chat app", "message": "Then press Downloaded.",
            "metadata": {"quick": ANSWERS, "work_question": "ap_example", "reason": "The review waits for it."}})
        [card] = self.told()
        self.assertEqual(card["metadata"]["quick"], ANSWERS)
        self.assertEqual(card["metadata"]["work_question"], "ap_example")

    def test_one_told_before_reads_them_from_its_notification(self) -> None:
        made = self.app.notifications.notify("Open the file in the chat app", "Then press Downloaded.",
                                             metadata={"quick": ANSWERS, "work_question": "ap_example"}, force=True)
        self.app.conversations.add_message(self.side, "assistant", "(Sent to the user as a notification: Other)",
                                           metadata={"origin": "notification", "notification_id": made.id,
                                                     "title": "Open the file in the chat app"})
        said = build_routes(self.app)[("GET", "/api/side/conversation")](_asked())
        # The one kept without them (as before 2026-11-24) and the one the notification itself told: both offer them.
        cards = [one for one in said["messages"] if (one.get("metadata") or {}).get("notification_id") == made.id]
        self.assertTrue(cards)
        for card in cards:
            self.assertEqual(card["metadata"]["quick"], ANSWERS)
            self.assertEqual(card["metadata"]["work_question"], "ap_example")

    def test_a_card_with_no_answers_of_its_own_is_left_as_it_was(self) -> None:
        made = self.app.notifications.notify("A plain note", "Nothing to answer.", force=True)
        self.app.conversations.add_message(self.side, "assistant", "(Sent to the user as a notification: Other)",
                                           metadata={"origin": "notification", "notification_id": made.id})
        said = build_routes(self.app)[("GET", "/api/side/conversation")](_asked())
        cards = [one for one in said["messages"] if (one.get("metadata") or {}).get("notification_id") == made.id]
        self.assertTrue(cards)
        for card in cards:
            self.assertNotIn("quick", card["metadata"])


if __name__ == "__main__":
    unittest.main()
