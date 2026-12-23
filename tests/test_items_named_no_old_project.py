"""AN ITEM'S PEOPLE NAMED FROM THEIR CONTACT, AND NO PROJECT OF THE OLD GROUPING (the user, 2026-12-13: "如果有id没有名字就
自动补全（如果能补的话)"; of read_items' project_id: "这个应该删掉"). All people here are made up."""
from __future__ import annotations

import unittest

from support import TemporaryAgent

from personalized_agent.agent.states import lookups as L
from personalized_agent.agent.states.people_cards import item_line

NOW = "2026-12-13T10:00:00+00:00"


class NamedTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        db = self.app.db
        for ident, name, deleted in (("person_abcitem", "Mira Calloway", ""), ("person_gone", "Old Name", NOW)):
            db.execute("INSERT INTO connection_people (id, name, created_at, updated_at, deleted_at) "
                       "VALUES (?, ?, ?, ?, ?)", (ident, name, NOW, NOW, deleted))

    def tearDown(self) -> None:
        self.agent.cleanup()

    def _item(self, who):
        [ident] = self.app.items.add_for_state("state_newitem", NOW, [{"kind": "waiting_on", "text": "A letter.",
                                                                       "who": who}])
        return ident

    def test_an_id_alone_is_named_as_it_is_kept(self) -> None:
        ident = self._item([{"id": "person_abcitem", "name": ""}])
        stored = self.app.db.query_one("SELECT who FROM state_items WHERE id = ?", (ident,))["who"]
        self.assertIn("Mira Calloway", stored)
        self.assertEqual(self.app.items.get(ident)["who"], [{"id": "person_abcitem", "name": "Mira Calloway"}])

    def test_one_kept_before_is_named_as_it_is_read(self) -> None:
        ident = self._item([])
        self.app.db.execute("UPDATE state_items SET who = ? WHERE id = ?",
                            ('[{"id": "person_abcitem", "name": ""}]', ident))
        item = self.app.items.get(ident)
        self.assertEqual(item["who"][0]["name"], "Mira Calloway")
        self.assertIn("who: Mira Calloway", item_line(item))
        looks = L.Lookups(self.app.items, self.app.people_cards, self.app.states)
        read = looks.run("read_items", {"ids": [ident]})["found"][ident]
        self.assertEqual(read["who"], [{"id": "person_abcitem", "name": "Mira Calloway"}])

    def test_a_name_given_an_unknown_id_and_a_deleted_contact_left_as_they_are(self) -> None:
        ident = self._item([{"id": "person_abcitem", "name": "Mira C."}, {"id": "person_nobody", "name": ""},
                            {"id": "person_gone", "name": ""}])
        self.assertEqual(self.app.items.get(ident)["who"],
                         [{"id": "person_abcitem", "name": "Mira C."}, {"id": "person_nobody", "name": ""},
                          {"id": "person_gone", "name": ""}])


class NoOldProjectTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        [self.old] = self.app.items.add_for_state("state_newitem", NOW, [{"kind": "deadline", "text": "Old one."}])
        [self.new] = self.app.items.add_for_state("state_newitem", NOW, [{"kind": "deadline", "text": "New one."}])
        self.app.db.execute("UPDATE state_items SET project_id = 'p-oldgroup' WHERE id = ?", (self.old,))

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_read_items_has_no_project_and_a_works_list_is_not_held_to_one(self) -> None:
        # a work's run: its thing's id given as the project - no item ever had it
        looks = L.Lookups(self.app.items, self.app.people_cards, self.app.states, project="th_abcitem",
                          names=(*L.READING, "mark_items"))
        read = looks.run("read_items", {"ids": [self.old]})["found"][self.old]
        self.assertNotIn("project_id", read)
        listed = "\n".join(looks.run("list_items", {"kind": "deadline"})["items"])
        self.assertIn(self.old, listed)
        self.assertIn(self.new, listed)
        self.assertNotIn("project", L.TOOLS["list_items"].input_schema["properties"])
        self.assertNotIn("project", L.TOOLS["list_items"].description)
        marked = looks.run("mark_items", {"ids": [self.old, self.new], "became": "none: nothing to do"})
        self.assertEqual(marked["marked"], [self.old, self.new])

    def test_handled_ones_listed_unless_open_is_asked(self) -> None:
        # the user, 2026-12-13: "可以" - each item is handed to a thing within a minute, so "open" alone listed nothing
        self.app.items.mark({self.old: "thing:th_abcitem"})
        looks = L.Lookups(self.app.items, self.app.people_cards, self.app.states)
        listed = "\n".join(looks.run("list_items", {"kind": "deadline"})["items"])
        self.assertIn(self.old, listed)
        self.assertIn(self.new, listed)
        only_open = "\n".join(looks.run("list_items", {"kind": "deadline", "status": "open"})["items"])
        self.assertNotIn(self.old, only_open)
        self.assertIn(self.new, only_open)
        said = L.TOOLS["list_items"].description
        self.assertIn("all by default", said)
        self.assertIn("handed to a thing", said)


if __name__ == "__main__":
    unittest.main()
