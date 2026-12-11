"""THE CONTACTS KEPT FROM THE STATES' PEOPLE (the user, 2026-11-25): step_people reads who each state names - not the
screen - keeps two lines for each person (who they are to the user, what has been going on with them), writes no
activity any more, runs on the small model, and is not asked when no state names anyone. Everything here is made
up."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from support import TemporaryAgent

from personalized_agent.heartbeat.connections import people as P
from personalized_agent.heartbeat.core import heartbeat as H


class TheStepIsToldTests(unittest.TestCase):

    def test_it_works_from_the_states_people_on_the_small_model(self) -> None:
        shape = H.STEP_PROMPTS["step_people"]
        self.assertFalse(shape["wants_activity"])
        for words in ("THE PEOPLE IN THE STATES", "relationship_line", '"recent"'):
            self.assertIn(words, shape["instruction"] + shape["returns"])
        self.assertNotIn('"activity": [{"at"', shape["returns"])
        self.assertIn('role="fast_reply" if item.id == "step_people"', open(H.__file__, encoding="utf-8").read())

    def test_the_people_of_the_states_as_it_reads_them(self) -> None:
        said = H.people_in_states([
            SimpleNamespace(id="state_a", title="They are helping Lin Yue with her letter.",
                            metadata={"people": [{"id": "person_lin", "name": "Lin Yue", "did": "asked for a letter",
                                                  "seen": [{"what": "applying to PhD programmes",
                                                            "evidence": ["event_1"]}]},
                                                 {"id": "", "name": "Prof. Hale", "did": "is to be emailed"}]}),
            SimpleNamespace(id="state_b", title="They are reading the news.", metadata={})])
        self.assertIn("[state_a]", said)
        self.assertIn("[person_lin] Lin Yue: asked for a letter", said)
        self.assertIn("(not a listed contact) Prof. Hale", said)
        self.assertIn("seen: applying to PhD programmes (events: event_1)", said)
        self.assertNotIn("state_b", said)
        self.assertEqual(H.people_in_states([SimpleNamespace(id="s", title="t", metadata={})]), "")


class TheAnswerIsKeptTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.store = self.app.connections

    def test_two_lines_kept_and_no_activity_written(self) -> None:
        lin = self.store.add("Lin Yue", by="agent")
        P.apply(self.store, [{"action": "update", "person_id": lin["id"], "name": "Lin Yue",
                              "relationship_line": "A master's student the user advises.",
                              "recent": "Applying to PhD programmes; asked the user for a letter.",
                              "activity": [{"at": "2026-11-23T16:30:00+00:00", "what": "asked for a letter",
                                            "evidence": ["event_1"]}]}])
        got = self.store.get(lin["id"])
        self.assertEqual(got["summary"], "A master's student the user advises.")
        self.assertEqual(got["recent"], "Applying to PhD programmes; asked the user for a letter.")
        self.assertEqual(self.store.activity(lin["id"]), [])

    def test_a_line_the_user_wrote_stays_theirs(self) -> None:
        lin = self.store.add("Lin Yue", by="user", summary="My student from the summer school.")
        P.apply(self.store, [{"action": "update", "person_id": lin["id"], "name": "Lin Yue",
                              "relationship_line": "A student.", "recent": "Asked for a letter."}])
        got = self.store.get(lin["id"])
        self.assertEqual(got["summary"], "My student from the summer school.")
        self.assertEqual(got["recent"], "Asked for a letter.")

    def test_a_name_that_becomes_a_contact_is_linked_on_its_items(self) -> None:
        item = self.app.items.add_for_state("state_a", "2026-11-23T16:30:00+00:00", [{
            "kind": "user_promised", "type": "recommendation letter request", "text": "Draft the letter.",
            "quote": "I'll draft it", "who": [{"id": "", "name": "Prof. Hale"}], "due": "", "condition": ""}])[0]
        self.app.db.execute("UPDATE state_items SET project_id = 'proj_letter' WHERE id = ?", (item,))
        hale = self.store.add("Prof. Hale", by="agent")
        self.assertEqual(self.app.items.relink_names(), 1)
        self.assertEqual(self.app.items.get(item)["who"][0]["id"], hale["id"])
        rows = self.app.db.query("SELECT person_id, project_id FROM person_matters")
        self.assertEqual([(r["person_id"], r["project_id"]) for r in rows], [(hale["id"], "proj_letter")])


class NotAskedWhenNoOneIsInTheStatesTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.hb = self.agent.app.heartbeat

    def _found(self, state_people: str):
        return SimpleNamespace(events=[{"id": "event_1"}], states=[SimpleNamespace(title="t")], state_people=state_people,
                               read_late=None, unread_before=False, events_read=lambda: [{"id": "event_1"}])

    def test_states_naming_no_one_are_nothing_new_to_it(self) -> None:
        self.hb._ran = lambda step: {"asked": "2999-01-01T00:00:00+00:00"}
        said = self.hb._nothing_new("step_people", self._found(""), "interval")
        self.assertIn("no state names anyone", said)
        self.assertEqual(self.hb._nothing_new("step_people", self._found("[state_a] ..."), "interval"), "")


if __name__ == "__main__":
    unittest.main()
