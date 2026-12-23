"""THE LOCAL SEARCH (v4-light, the user, 2026-11-25: "相当于一个local google search"): everything kept - the screen's
events, states, items, things, contacts, chats, WeChat, the Society's letters - found by words in any language (TF-IDF's
BM25), by time and by fields; the screen's events kept 30 days from when they happened unless used or touched by the
reflection, the rest for good; for the models only, as tools. Everything here is made up."""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from support import TemporaryAgent

from personalized_agent.agent.search.index import KEEP_DAYS, SearchIndex
from personalized_agent.common.events.models import ListenerEvent, utcnow


def _ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


class TheIndexTests(unittest.TestCase):

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="pa-search-"))
        self.index = SearchIndex(self.folder / "index.db")
        self.addCleanup(self.index.close)

    def test_words_in_any_language_fields_and_time(self) -> None:
        self.index.add([
            {"id": "e1", "kind": "wechat", "at": _ago(1), "source": "WeChat Lin Yue other",
             "tags": {"sender": "other"}, "text": "老师说推荐信这周能写好 果园项目12月1日截止"},
            {"id": "s1", "kind": "state", "at": _ago(40), "text": "They are reading about recommendation systems."}])
        # THE ITEMS, THINGS AND CONTACTS READ FROM THEIR OWN TABLES (the user, 2026-11-28), never kept here.
        self.assertEqual(self.index.add([{"id": "x", "kind": "item", "at": _ago(1), "text": "never kept"}]), 0)
        live = [{"id": "i1", "kind": "item", "at": _ago(2), "source": "user_promised recommendation letter request",
                 "tags": {"item_kind": "user_promised", "type": "recommendation letter request"},
                 "people": ["person_lin"], "text": "The user will draft Lin Yue's recommendation letter."}]

        def ids(words, **kw):
            return [one["id"] for one in self.index.search(words, live=lambda: live, **kw)]
        self.assertEqual(ids("推荐信"), ["e1"])
        self.assertEqual(set(ids("recommendation")), {"i1", "s1"})
        self.assertEqual(ids("recommendation", since=_ago(10)), ["i1"])
        self.assertEqual(ids("", tags={"item_kind": "user_promised"}), ["i1"])
        self.assertEqual(ids("letter", person="person_lin"), ["i1"])
        self.assertEqual(ids("letter", kinds=["state"]), [])
        self.assertIn("推荐信", self.index.search("推荐信")[0]["snippet"])

    def test_chinese_cut_in_pairs_and_scored_by_the_match_alone(self) -> None:
        """The user, 2026-11-28: "中文全部都是要切开再匹配的"; more keywords found is higher; no score by how recent."""
        self.index.add([
            {"id": "a", "kind": "state", "at": _ago(50), "text": "给王老师写推荐信\n推荐信周五交"},
            {"id": "b", "kind": "state", "at": _ago(0), "text": "推荐信模板整理\n推荐信 推荐信 推荐信 推荐信"},
            {"id": "c", "kind": "state", "at": _ago(0), "text": "李老师推荐的书"},
            {"id": "d", "kind": "chat", "at": _ago(0), "text": "今天去买菜"}])
        found = [one["id"] for one in self.index.search("王老师 推荐信")]
        self.assertEqual(found, ["a", "b"], "two keywords above one many times, an old one too; 老师 alone finds nothing")
        self.assertEqual([one["id"] for one in self.index.search("王老师 推荐信", words_mode="all")], ["a"])
        self.assertEqual([one["id"] for one in self.index.search("王老师推荐信")][:1], ["a"],
                         "written as one: found by its pairs, the most of them first")

    def test_a_state_by_its_whole_span(self) -> None:
        """The user, 2026-11-28: "你让search_context 也可以search_activity类，然后按照这个时间匹配"."""
        day = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)
        self.index.add([{"id": "w", "kind": "state", "at": day.isoformat(),
                         "ends": (day + timedelta(hours=6)).isoformat(), "text": "Writing the paper"},
                        {"id": "e", "kind": "event", "at": day.isoformat(), "text": "Writing the paper's notes"}])
        noon = dict(since=(day + timedelta(hours=3)).isoformat(), until=(day + timedelta(hours=4)).isoformat())
        self.assertEqual([one["id"] for one in self.index.search("writing", **noon)], ["w"])
        self.assertEqual(self.index.search("writing", **noon)[0]["until"], (day + timedelta(hours=6)).isoformat())

    def test_several_filters_each_any_or_all(self) -> None:
        """The user, 2026-11-25: "要支持多种filter"; "允许模型设置or 或者and"."""
        self.index.add([
            {"id": "s1", "kind": "state", "at": _ago(1), "people": ["person_lin"], "text": "Lin Yue's letter chat"}])
        live = [
            {"id": "p1", "kind": "item", "at": _ago(1), "people": ["person_lin", "person_hale"],
             "tags": {"item_kind": "user_promised", "type": "recommendation letter request"},
             "text": "Draft Lin Yue's letter for Prof. Hale"},
            {"id": "p2", "kind": "item", "at": _ago(2), "people": ["person_ana"],
             "tags": {"item_kind": "asked_of_user", "type": "recommendation letter request"},
             "text": "Ana asked for a reference letter"},
            {"id": "p3", "kind": "item", "at": _ago(3), "people": ["person_lin"],
             "tags": {"item_kind": "deadline", "type": "application deadline"}, "text": "Applications close Dec 1"},
            {"id": "c1", "kind": "person", "at": _ago(1), "people": ["person_lin"], "text": "Lin Yue, a student"}]

        def ids(**kw):
            return sorted(one["id"] for one in self.index.search(live=lambda: live, **kw))
        # Only the kinds asked for.
        self.assertEqual(ids(words="Lin Yue", kinds=["state"]), ["s1"])
        self.assertEqual(ids(words="Lin Yue", kinds=["person", "state"]), ["c1", "s1"])
        # One key's values: any, or all.
        self.assertEqual(ids(tags={"item_kind": ["user_promised", "asked_of_user"]}), ["p1", "p2"])
        self.assertEqual(ids(tags={"item_kind": ["user_promised", "asked_of_user"]}, tag_values_mode="all"), [])
        # Between keys: all, or any.
        self.assertEqual(ids(tags={"item_kind": "deadline", "type": "recommendation letter request"}), [])
        self.assertEqual(ids(tags={"item_kind": "deadline", "type": "recommendation letter request"},
                             tags_mode="any"), ["p1", "p2", "p3"])
        # People: any, or all.
        self.assertEqual(ids(people=["person_hale", "person_ana"], kinds=["item"]), ["p1", "p2"])
        self.assertEqual(ids(people=["person_lin", "person_hale"], people_mode="all"), ["p1"])
        # Words: any (by default), or all.
        self.assertEqual(ids(words="Hale reference"), ["p1", "p2"])
        self.assertEqual(ids(words="Hale reference", words_mode="all"), [])
        # Everything at once.
        self.assertEqual(ids(words="letter", kinds=["item"], people=["person_lin"],
                             tags={"type": "recommendation letter request"}, since=_ago(5)), ["p1"])

    def test_only_the_screens_events_go_from_when_they_happened_but_the_kept(self) -> None:
        # 2026-12-15 ("都从记录产生算，统一一个判断"; "否则就删掉，没有续期"; "另外state 什么的都是永久保存的").
        old = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS + 5)).isoformat()
        self.index.add([{"id": "a", "kind": "event", "at": old, "text": "The orchard survey's soil model"},
                        {"id": "b", "kind": "event", "at": old, "text": "An evening of chess videos"},
                        {"id": "c", "kind": "event", "at": old, "text": "The orchard's ledger, used"},
                        {"id": "s", "kind": "state", "at": old, "text": "They were planning the orchard survey"},
                        {"id": "m", "kind": "chat", "at": old, "text": "How deep is the orchard's soil?"},
                        {"id": "w", "kind": "wechat", "at": old, "text": "果园的土壤报告"}])
        self.assertIn("a", [one["id"] for one in self.index.search("orchard")])      # found: no longer kept by it
        self.assertEqual(self.index.forget_older(kept={"c"}), 2)
        self.assertIsNone(self.index.read("a"))
        self.assertIsNone(self.index.read("b"))
        for kept in ("c", "s", "m", "w"):
            self.assertIsNotNone(self.index.read(kept), kept)

    def test_what_was_going_on_around_it(self) -> None:
        at = datetime.now(timezone.utc)
        self.index.add([{"id": "x", "kind": "event", "at": at.isoformat(), "text": "the letter draft"},
                        {"id": "y", "kind": "event", "at": (at + timedelta(minutes=5)).isoformat(), "text": "her email"},
                        {"id": "z", "kind": "event", "at": (at + timedelta(hours=3)).isoformat(), "text": "dinner"}])
        self.assertEqual([one["doc_id"] for one in self.index.around("x", minutes=15)["around"]], ["x", "y"])

    def test_a_key_is_never_kept(self) -> None:
        self.index.add([{"id": "k", "kind": "event", "at": _ago(0), "text": "export API_KEY=sk-abcdefghijklmnopqrstuv"}])
        self.assertNotIn("sk-abcdefghijklmnopqrstuv", self.index.read("k")["text"])


class TheIndexerAndToolsTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_what_the_application_keeps_is_found_by_the_tools(self) -> None:
        self.app.raw_store.add_event(ListenerEvent(
            event_type="screen.text", source="screen", timestamp=utcnow() - timedelta(minutes=3),
            application="WeChat.exe", data={"window_title": "Lin Yue", "text": "她说推荐信12月1日截止"}))
        lin = self.app.connections.add("Lin Yue", by="user", summary="A student the user advises.")
        self.app.heartbeat._write_states("task_1", [{
            "title": "They are helping Lin Yue with her recommendation letter.", "detail": "A chat.", "minutes": 3,
            "items": [{"kind": "user_promised", "type": "recommendation letter request",
                       "text": "The user will draft Lin Yue's letter.", "quote": "我来起草", "who": [lin["id"]]}]}])
        said = self.app.search_indexer.run()
        self.assertGreaterEqual(said["event"], 1)
        self.assertGreaterEqual(said["state"], 1)
        self.assertNotIn("item", said, "read from its own table at each search")
        found = self.app.agent.tools.call("search_context", {"words": "推荐信"})
        self.assertIn("event", [one["kind"] for one in found["found"]])
        promised = self.app.agent.tools.call("search_context", {"words": "",
                                                                "tags": {"item_kind": "user_promised"}})
        self.assertEqual([one["kind"] for one in promised["found"]], ["item"])
        whole = self.app.agent.tools.call("read_found", {"id": promised["found"][0]["id"]})
        self.assertIn("我来起草", whole["text"])
        # A thing, found at once - and what is asked to be shown of it.
        thing = self.app.things.add("Lin Yue's recommendation letter", source="chat")
        self.app.things_board.append(thing["id"], "user's word", "The user said of it in the chat", words="due Friday")
        found = self.app.agent.tools.call("search_context", {"words": "recommendation letter", "kinds": ["thing"],
                                                             "show": ["log", "works"]})
        self.assertEqual([one["id"] for one in found["found"]], [thing["id"]])
        self.assertIn("due Friday", " ".join(found["found"][0]["log"]))
        self.assertIn("log", self.app.agent.tools.call("read_found", {"id": thing["id"]}))
        # A work session's lookups offer it too.
        lookups = self.app.work_stage.lookups_for("th_x")
        self.assertIn("search_context", [one.name for one in lookups.specs()])
        said = lookups.run("search_context", {"words": "Lin Yue", "kinds": ["person"]})
        self.assertEqual([one["kind"] for one in said["found"]], ["person"])
        self.assertIn("Lin Yue", said["found"][0]["snippet"])

    def test_states_chats_and_wechat_read_from_the_first_and_the_used_spared(self) -> None:
        """2026-12-15: a state or a chat older than KEEP_DAYS is still read in, and kept; an old event is let go
        from the search as from the database, but one a task used."""
        from personalized_agent.common import used_results
        old = (utcnow() - timedelta(days=KEEP_DAYS + 30)).isoformat()
        self.app.db.execute("INSERT INTO states (id, title, detail, starts_at, ends_at, status, created_at, updated_at, "
                            "about, metadata) VALUES ('state_orchard', 'They were planning the orchard survey', '', "
                            "?, ?, 'active', ?, ?, 'user', '{}')", (old, old, old, old))
        self.app.search_indexer.run()
        self.assertIsNotNone(self.app.search_index.read("state_orchard"))
        self.app.search_index.add([{"id": "event_used", "kind": "event", "at": old, "text": "the orchard ledger"},
                                   {"id": "event_left", "kind": "event", "at": old, "text": "chess videos"},
                                   {"id": "event_material", "kind": "event", "at": old, "text": "the orchard map"}])
        # A STATE'S MATERIAL, kept for good in the search (2026-12-15).
        self.app.db.execute("INSERT INTO state_materials (state_id, event_id, kind, title, location, copies, "
                            "linked_by, created_at) VALUES ('state_orchard', 'event_material', 'screen', 'map', '', "
                            "'{}', 'model', ?)", (old,))
        used_results.record(self.app.db, "work_session", "task_orchard",
                            [{"type": "event", "id": "event_used", "title": "the orchard ledger"}])
        said = self.app.search_indexer.run()
        self.assertEqual(said["let_go"], 1)
        self.assertIsNotNone(self.app.search_index.read("event_used"))
        self.assertIsNotNone(self.app.search_index.read("event_material"))
        self.assertIsNone(self.app.search_index.read("event_left"))
        self.assertIsNotNone(self.app.search_index.read("state_orchard"))

    def test_a_calendar_reminder_found_as_it_is_now(self) -> None:
        """2026-12-15: "日历提醒不进索引； 这个可以做进去" - read from the calendar at each search like a thing: found at once
        (one kept before too), changed, closed and deleted as it is now; a background task is no reminder."""
        from personalized_agent.common.events.models import ScheduledTask
        scheduler = self.app.scheduler
        task = scheduler.create_task(ScheduledTask(
            title="Lighthouse keepers' meeting", scheduled_at=utcnow() + timedelta(days=2),
            description="Bring the lamp survey", task_payload={"notify_user": True, "message": "At the north pier"},
            metadata={"details": {"place": "North pier hall", "people": "Tess Marlow"}}))
        scheduler.store.create(ScheduledTask(title="Lighthouse logbook look", scheduled_at=utcnow() + timedelta(days=1),
                                             execution_type="model_task"))

        def search(words: str, **more):
            return self.app.agent.tools.call("search_context", {"words": words, **more})["found"]
        found = search("lighthouse", kinds=["reminder"])
        self.assertEqual([(one["id"], one["kind"], one["tags"], one["source"]) for one in found],
                         [(task.id, "reminder", "status:open", "calendar")])
        self.assertEqual([one["id"] for one in search("", kinds=["reminder"], tags={"status": "open"})], [task.id])
        whole = self.app.agent.tools.call("read_found", {"id": task.id})
        for words in ("Lighthouse keepers' meeting", "Bring the lamp survey", "At the north pier", "When: ",
                      "North pier hall", "Tess Marlow", "State: open"):
            self.assertIn(words, whole["text"])
        # CHANGED, then CLOSED: found as it is now.
        scheduler.store.update(task.id, title="Lantern keepers' meeting")
        self.assertEqual([one["id"] for one in search("lantern", kinds=["reminder"])], [task.id])
        self.assertNotIn("Lighthouse", self.app.agent.tools.call("read_found", {"id": task.id})["text"])
        scheduler.close(task.id, how="cancelled", why="the pier hall is shut", by="the agent")
        closed = search("lantern", kinds=["reminder"])
        self.assertEqual(closed[0]["tags"], "status:closed")
        self.assertIn("the pier hall is shut", self.app.agent.tools.call("read_found", {"id": task.id})["text"])
        # DELETED: gone.
        scheduler.store.delete(task.id)
        self.assertEqual(search("lantern", kinds=["reminder"]), [])
        self.assertIn("error", self.app.agent.tools.call("read_found", {"id": task.id}))


if __name__ == "__main__":
    unittest.main()
