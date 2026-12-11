"""What arranging work needs, kept apart from a state's words (the user, 2026-11-25): the items -
promises, requests, waits, deadlines, decisions - and the people of each state, written by
step_state and kept whole by code (agent/states/items.py). All people here are made up."""
from __future__ import annotations

import unittest

from support import TemporaryAgent

from personalized_agent.agent.states import items as I


class ReadTests(unittest.TestCase):

    def test_items_are_held_to_their_kinds(self) -> None:
        got = I.read_items([
            {"kind": "user_promised", "type": "Recommendation Letter Request.",
             "text": "The user will draft the letter for Lin Yue.", "quote": "I'll draft the letter",
             "who": ["person_abc", "Prof. Hale"], "condition": "she has emailed the professor"},
            {"kind": "something else", "text": "dropped"},
            {"kind": "deadline", "text": ""},
            "not a dict"])
        self.assertEqual(len(got), 1)
        one = got[0]
        self.assertEqual(one["type"], "recommendation letter request")
        self.assertEqual(one["who"], [{"id": "person_abc", "name": ""}, {"id": "", "name": "Prof. Hale"}])
        self.assertEqual(one["condition"], "she has emailed the professor")

    def test_a_name_is_matched_to_a_contact_by_code(self) -> None:
        got = I.read_people([{"name": "Lin Yue", "did": "asked for a letter",
                              "seen": [{"what": "a PhD applicant", "evidence": ["e1"]}, "a student"]}],
                            ids=lambda name: "person_lin" if name == "Lin Yue" else "")
        self.assertEqual(got[0]["id"], "person_lin")
        self.assertEqual([one["what"] for one in got[0]["seen"]], ["a PhD applicant", "a student"])

    def test_at_most_so_many(self) -> None:
        many = [{"kind": "decision", "text": f"choice {n}"} for n in range(20)]
        self.assertEqual(len(I.read_items(many)), I.MOST_ITEMS)


class KeptTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_a_types_is_reused_counted_and_followed_once_merged(self) -> None:
        store = I.Items(self.app.db)
        self.assertEqual(store.use_type("Recommendation letter request", "first one"),
                         "recommendation letter request")
        store.use_type("recommendation letter request")
        store.use_type("reference letter request", "none fit")
        rows = {row["label"]: row["count"] for row in store.types()}
        self.assertEqual(rows, {"recommendation letter request": 2, "reference letter request": 1})
        self.app.db.execute("UPDATE item_types SET merged_into = ? WHERE label = ?",
                            ("recommendation letter request", "reference letter request"))
        self.assertEqual(store.use_type("Reference letter request"), "recommendation letter request")
        self.assertNotIn("reference letter request", store.types_text())
        self.assertIn("recommendation letter request (3)", store.types_text())

    def test_the_state_step_keeps_items_people_and_the_whole_detail(self) -> None:
        person = self.app.connections.add("Lin Yue", by="user")
        long_detail = "They talked through the scoring of the shared experiment. " * 40 + \
            "At the end the user wrote: email the professor and copy me, I'll draft the letter."
        written = self.app.heartbeat._write_states("task_1", [{
            "title": "They are helping Lin Yue get a recommendation letter.",
            "detail": long_detail, "minutes": 5,
            "starts_at": "2026-11-23T16:30:00+00:00", "ends_at": "2026-11-23T16:35:00+00:00",
            "items": [{"kind": "user_promised", "type": "recommendation letter request",
                       "text": "The user will draft Lin Yue's letter for the professor.",
                       "quote": "email the professor and copy me, I'll draft the letter",
                       "who": [person["id"], "Prof. Hale"],
                       "condition": "Lin Yue has emailed the professor"}],
            "people": [{"name": "Lin Yue", "did": "asked for a letter",
                        "seen": [{"what": "applying to PhD programmes", "evidence": ["e1"]}]}]}])
        state = self.app.states.get(written[0]["id"])
        self.assertGreater(len(long_detail), 1000)
        self.assertEqual(state.detail, long_detail)
        self.assertEqual(state.metadata["people"][0]["id"], person["id"])
        kept = I.Items(self.app.db).of_state(state.id)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["kind"], "user_promised")
        self.assertEqual(kept[0]["status"], "open")
        self.assertEqual(kept[0]["who"][0]["id"], person["id"])
        self.assertEqual(kept[0]["condition"], "Lin Yue has emailed the professor")
        self.assertTrue(kept[0]["seen_at"].startswith("2026-11-23T16:30"))
        self.assertEqual(I.Items(self.app.db).types()[0]["label"], "recommendation letter request")

    def _state_with(self, quote: str, starts: str, person_id: str) -> str:
        written = self.app.heartbeat._write_states("task_1", [{
            "title": "They are helping Lin Yue get a recommendation letter.",
            "detail": "A chat about her letter.", "minutes": 3,
            "starts_at": starts, "ends_at": starts,
            "items": [{"kind": "user_promised", "type": "recommendation letter request",
                       "text": "The user will draft Lin Yue's letter.", "quote": quote,
                       "who": [person_id]}],
            "people": [{"id": person_id, "did": "asked for a letter"},
                       {"name": "Prof. Hale", "did": "is to be emailed"}]}])
        return written[0]["id"]

    def test_items_and_people_are_carried_to_the_tasks_project(self) -> None:
        lin = self.app.connections.add("Lin Yue", by="user")
        hale = self.app.connections.add("Prof. Hale", by="user")
        self.app.items.forget_names()
        first = self._state_with("I'll draft the letter", "2026-11-23T16:30:00+00:00", lin["id"])
        again = self._state_with("I'll  draft the letter", "2026-11-23T18:00:00+00:00", lin["id"])
        other = self._state_with("I'll send the slides", "2026-11-23T19:00:00+00:00", lin["id"])
        tasks = [{"id": "t-1", "kind": "work", "project_id": "p-letter", "states": [first, again],
                  "ends_at": "2026-11-23T18:05:00+00:00"},
                 {"id": "t-2", "kind": "routine", "project_id": "", "states": [other]}]

        def people_of(sid: str):
            return self.app.states.get(sid).metadata.get("people") or []

        said = self.app.items.sync_tasks(tasks, people_of)
        self.assertEqual(said["merged"], 1)
        open_ = self.app.items.of_project("p-letter")
        self.assertEqual(len(open_), 1)
        self.assertEqual(len(open_[0]["seen"]), 2)                     # both sightings on the one kept
        self.assertEqual(self.app.items.of_state(other)[0]["project_id"], "")   # routine: no project
        rows = self.app.db.query("SELECT person_id, project_id FROM person_matters ORDER BY person_id")
        self.assertEqual({(r["person_id"], r["project_id"]) for r in rows},
                         {(lin["id"], "p-letter"), (hale["id"], "p-letter")})
        # Again over the same tasks: nothing more.
        self.assertEqual(self.app.items.sync_tasks(tasks, people_of)["merged"], 0)
        self.assertEqual(len(self.app.db.query("SELECT * FROM person_matters")), len(rows))

    def test_the_state_step_is_told_of_items_people_and_the_types(self) -> None:
        from personalized_agent.heartbeat.core.heartbeat import STEP_PROMPTS
        asked = STEP_PROMPTS["step_state"]["instruction"] + STEP_PROMPTS["step_state"]["returns"]
        for words in ("ITEMS: WHAT ARRANGING THE USER'S WORK NEEDS", "ITEM TYPES IN USE",
                      "PEOPLE: WHO IS IN EACH STATE", '"items":', '"people":', '"type_new_why"'):
            self.assertIn(words, asked)


if __name__ == "__main__":
    unittest.main()
