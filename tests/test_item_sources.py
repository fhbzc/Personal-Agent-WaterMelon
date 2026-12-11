"""WHERE AN ITEM'S WORDS WERE READ, AND WHAT ACTING ON IT TAKES (the user, 2026-12-01: "item 不知道自己的出处 ... open_by_id
找不到原始事件时，应该退回去读 state_materials 里存的副本 ... 这两个都可以"; "心跳·状态把可行动的细节都写进 items ... 这个我觉得也要做"):
an item keeps its `details` and the event ids it rests on; those events are kept as the state's materials; and once
the raw activity is let go, they are read from what was kept. All people here are made up."""
from __future__ import annotations

import unittest
from datetime import timedelta

from support import TemporaryAgent

from personalized_agent.agent.states import items as I
from personalized_agent.agent.states import lookups as L
from personalized_agent.agent.states.people_cards import item_line
from personalized_agent.common.events.models import ListenerEvent, utcnow


class ReadTests(unittest.TestCase):

    def test_details_and_event_ids_are_kept_from_what_the_model_gave(self) -> None:
        [one] = I.read_items([{"kind": "deadline", "text": "A visit with Dr. Moss.", "quote": "Arrive by 10:25",
                               "details": "5500 Elm Ave, room 2; call 555-0100", "evidence": ["event_a", "", 7]}])
        self.assertEqual(one["details"], "5500 Elm Ave, room 2; call 555-0100")
        self.assertEqual(one["evidence"], ["event_a", "7"])
        line = item_line({"id": "item_1", **one})
        self.assertIn("details: 5500 Elm Ave", line)
        self.assertIn("(from: event_a, 7)", line)

    def test_the_state_step_is_told(self) -> None:
        from personalized_agent.heartbeat.core.heartbeat import STEP_PROMPTS
        asked = " ".join((STEP_PROMPTS["step_state"]["instruction"] + STEP_PROMPTS["step_state"]["returns"]).split())
        for words in ("EVERYTHING ACTING ON IT TAKES, IN THE ITEM", '"details"', '"evidence"',
                      "WHAT THE USER SAYS THERE ABOUT THEMSELVES", "remind me in a week"):
            self.assertIn(words, asked)


class WholeStateTests(unittest.TestCase):
    """The user, 2026-12-01: the steps after step one "只拿状态（完整内容，不是summary), 不拿原始数据"."""

    def test_a_state_is_given_whole(self) -> None:
        from types import SimpleNamespace
        from personalized_agent.heartbeat.core.heartbeat import _state_whole_lines
        state = SimpleNamespace(id="state_1", title="They book a clinic visit.", detail="By email.", reason="The mail.",
                                metadata={"kind": "routine", "minutes": 4, "evidence": ["the clinic's email"],
                                          "sources": ["https://mail.example.org/1"],
                                          "people": [{"id": "person_moss", "name": "Dr. Moss", "did": "booked it",
                                                      "seen": [{"what": "the clinic's doctor", "evidence": ["event_a"]}],
                                                      "user_wrote": ["Thanks, see you then"]}]})
        parts = {"items": [{"id": "item_1", "kind": "deadline", "type": "medical appointment",
                            "text": "A visit with Dr. Moss.", "quote": "arrive by 10:25", "details": "room 2",
                            "evidence": ["event_a"], "who": [{"id": "person_moss", "name": "Dr. Moss"}],
                            "due": "", "condition": ""}], "materials": ["event_a", "event_b"]}
        lines = "\n".join(_state_whole_lines(state, parts))
        for words in ("kind: routine · minutes: 4", "item [item_1] deadline · medical appointment",
                      "“arrive by 10:25”", "details: room 2", "(from: event_a)",
                      "person [person_moss] Dr. Moss: booked it", "seen: the clinic's doctor (event_a)",
                      "the user wrote: “Thanks, see you then”", "evidence: the clinic's email",
                      "sources: https://mail.example.org/1", "materials: event_a, event_b", "reasoning: The mail."):
            self.assertIn(words, lines)
        self.assertNotIn("person [", "\n".join(_state_whole_lines(state, parts, people=False)),
                         "the people step has them in a section of their own")


class KeptTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_an_items_event_is_kept_and_read_back_once_the_raw_record_is_gone(self) -> None:
        now = utcnow()
        event = ListenerEvent(event_type="screen.text", source="test", timestamp=now - timedelta(minutes=3),
                              data={"window_title": "Clinic - Mail", "text": "Your visit: arrive by 10:25, room 2"})
        self.app.raw_store.add_event(event)
        written = self.app.heartbeat._write_states("task_1", [{
            "title": "They are reading a clinic's email about a visit.", "detail": "A booked visit.",
            "minutes": 2, "starts_at": (now - timedelta(minutes=4)).isoformat(), "ends_at": now.isoformat(),
            "items": [{"kind": "deadline", "type": "medical appointment", "text": "A visit with Dr. Moss.",
                       "quote": "arrive by 10:25", "details": "room 2", "evidence": [event.id]}]}])
        [kept] = I.Items(self.app.db).of_state(written[0]["id"])
        self.assertEqual((kept["details"], kept["evidence"]), ("room 2", [event.id]))
        linked = self.app.db.query("SELECT event_id FROM state_materials WHERE state_id = ?", (written[0]["id"],))
        self.assertIn(event.id, [row["event_id"] for row in linked], "its event kept as the state's material")
        # The raw activity let go (about a week later): read from what was kept.
        self.app.db.execute("DELETE FROM raw_events WHERE id = ?", (event.id,))
        found = self.app.heartbeat._open_by_ids([event.id])[event.id]
        self.assertTrue(found.get("kept_copy"), found)
        self.assertIn("arrive by 10:25", found.get("text", ""))
        looks = L.Lookups(self.app.items, self.app.people_cards, self.app.states)
        self.assertIn("read_events", [spec.name for spec in looks.specs()])
        read = looks.run("read_events", {"ids": [event.id, "event_none"]})["found"]
        self.assertIn("arrive by 10:25", read[event.id].get("text", ""))
        self.assertIn("error", read["event_none"])
        self.assertEqual(looks.run("read_items", {"ids": [kept["id"]]})["found"][kept["id"]]["details"], "room 2")


if __name__ == "__main__":
    unittest.main()
