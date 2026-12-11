"""COLLECTIONS (the user, 2026-11-04): a panel of its own, kept from what the agent said -
what the model recommends, and what was kept from the Newspaper before it was taken out
(2026-11-22) - grouped as To do is and searched; every choice a lesson, found by the next
recommendation. The store is agent/collection.py. Everything here is made up."""

from __future__ import annotations

import json
import urllib.request
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent, keyed
from test_agent_and_api import _free_port

from personalized_agent.agent import collection


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.story = {"title": "Tides at the new moon", "detail": "Higher than usual.",
                      "sources": ["https://example.org/tides"]}

    def lessons(self):
        return self.app.db.query("SELECT kind, action, summary FROM lesson_evidence ORDER BY at")


class TheCollectionTests(_Base):

    def test_a_story_kept_is_an_item_of_the_list(self) -> None:
        collection.keep(self.app.db, "s1", self.story)
        one = self.app.collection_items()[0]
        self.assertEqual((one["id"], one["text"], one["from"]),
                         ("s1", "Tides at the new moon", "recommended"))
        self.assertEqual(one["url"], "https://example.org/tides")

    def test_kept_once_taken_out_kept_as_taken_out(self) -> None:
        first = collection.keep(self.app.db, "s1", self.story)
        self.assertEqual(collection.keep(self.app.db, "s1", {"title": "else"}),
                         {"ok": True, "id": first["id"], "again": True})
        self.assertEqual(collection.kept_item(self.app.db, "s1")["title"], "Tides at the new moon")
        collection.take_out(self.app.db, "s1")
        self.assertEqual(collection.items(self.app.db), [])
        # Its copy stays, as it was said.
        self.assertEqual(collection.kept_item(self.app.db, "s1")["id"], "s1")
        with self.assertRaises(ValueError):
            collection.keep(self.app.db, "", self.story)

    def test_one_kept_from_an_old_issue_is_shown_as_it_was_printed(self) -> None:
        self.app.db.execute(
            "INSERT INTO rec_collection (id, collected_at, issue_id, story_id, story) VALUES "
            "(?, ?, ?, ?, ?)", ("reccol_1", datetime.now(timezone.utc).isoformat(), "i1", "s9",
                                json.dumps(dict(self.story, page_title="Coast", issue_no=3))))
        one = self.app.collection_items()[0]
        self.assertEqual((one["id"], one["from"], one["page"], one["issue_no"]),
                         ("s9", "newspaper", "Coast", 3))

    def test_it_is_grouped_as_to_do_is(self) -> None:
        self.assertIn("collection", __import__(
            "personalized_agent.agent.feedback.list_groups", fromlist=["LISTS"]).LISTS)
        collection.keep(self.app.db, "s1", self.story)
        self.app.list_groups.add_group("collection", "Coast")
        moved = self.app.list_groups.move("collection", "s1", "Coast")
        self.assertEqual(next(one for one in moved["groups"] if one["name"] == "Coast")["items"],
                         ["s1"])

    def test_a_change_groups_it_again(self) -> None:
        # (A Monitor recommendation's "Add to collection" went with the Monitor, 2026-11-23: a change told so.)
        with mock.patch.object(self.app.list_groups, "notice") as noticed:
            collection.keep(self.app.db, "n1", {"title": "A fact"})
            self.app.collection_changed()
        self.assertEqual(noticed.call_args[0][0], "collection")


class TheRouteTests(_Base):

    def setUp(self) -> None:
        super().setUp()
        from personalized_agent.api.server import ApiServer
        self.port = _free_port()
        self.app.config.set("api_port", self.port)
        self.server = ApiServer(self.app)
        self.server.start()
        self.addCleanup(self.server.stop)

    def call(self, path, payload=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={
            "Content-Type": "application/json"}) if payload is not None else url
        with urllib.request.urlopen(keyed(self.app, request), timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))

    def test_kept_taken_out_and_each_a_lesson(self) -> None:
        self.call("/api/recommend/collection", {"story": "s1", "title": "Tides at the new moon",
                                                 "url": "https://example.org/tides"})
        self.assertEqual([one["id"] for one in self.call("/api/collection")["items"]], ["s1"])
        rows = self.lessons()
        self.assertEqual([(one["kind"], one["action"]) for one in rows], [("recommendations", "add_to_collection")])
        self.assertIn("Tides at the new moon", rows[0]["summary"])
        # KEPT A WHILE, THEN TAKEN OUT: both learned from.
        self.app.db.execute("UPDATE lesson_evidence SET at = '2020-01-01T00:00:00+00:00'")
        self.call("/api/recommend/collection", {"story": "s1", "keep": False})
        self.assertEqual(self.call("/api/collection")["items"], [])
        self.assertEqual([(one["kind"], one["action"]) for one in self.lessons()],
                         [("recommendations", "add_to_collection"),
                          ("recommendations", "taken_out")])

    def test_added_by_mistake_and_taken_out_at_once_learned_from_neither(self) -> None:
        """The user, 2026-11-25: a bookmark added and taken out within two minutes is no choice either way."""
        self.call("/api/recommend/collection", {"story": "s1", "title": "Tides at the new moon"})
        self.call("/api/recommend/collection", {"story": "s1", "keep": False})
        self.assertEqual(self.lessons(), [])

    def test_one_kept_before_is_kept_again_as_it_was(self) -> None:
        collection.keep(self.app.db, "s1", self.story)
        collection.take_out(self.app.db, "s1")
        said = self.call("/api/recommend/collection", {"story": "s1"})
        self.assertTrue(said["ok"])
        self.assertEqual(self.call("/api/collection")["items"][0]["text"], "Tides at the new moon")

    def test_nothing_to_keep_is_no_such_story(self) -> None:
        import urllib.error
        with self.assertRaises(urllib.error.HTTPError) as said:
            self.call("/api/recommend/collection", {"story": "nowhere"})
        self.assertEqual(said.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
