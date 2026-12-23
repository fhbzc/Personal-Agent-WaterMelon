"""THE THINGS (v4-light, the user, 2026-11-25: no grouping - the screen read once, then work, notifications and
people): the work step after each heartbeat puts each new item to its thing - among the things of the same type and
the same people - or makes a new one, gives each its status and class, and the work stage carries them out as it did
the scheduler's to-dos; a thing woken by code is taken up at once; the chat closes one. Everything here is made up."""
from __future__ import annotations

import inspect
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from support import ROOT, TemporaryAgent


def _usage():
    return SimpleNamespace(input_tokens=100, output_tokens=10)


class _Model:
    def __init__(self, turns):
        self.turns, self.asked = list(turns), []

    def invoke(self, request, role=None):
        self.asked.append(request)
        said = self.turns.pop(0) if self.turns else ""
        if callable(said):
            said = said(request)
        if isinstance(said, list):
            return SimpleNamespace(tool_calls=[SimpleNamespace(id=f"c{n}", name=name, arguments=args)
                                               for n, (name, args) in enumerate(said)],
                                   text="", raw_content=[], usage=_usage(), stop_reason="tool_use")
        return SimpleNamespace(tool_calls=[], text=said, raw_content=None, usage=_usage(), stop_reason="end_turn")


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        self.lin = self.app.connections.add("Lin Yue", by="user")
        self.items, self.things, self.step = self.app.items, self.app.things, self.app.work_step

    def item(self, kind, text, quote, label="recommendation letter request", condition=""):
        return self.items.add_for_state(f"state_{abs(hash(text)) % 10**8}", "2026-11-23T16:30:00+00:00", [{
            "kind": kind, "type": label, "text": text, "quote": quote,
            "who": [{"id": self.lin["id"], "name": "Lin Yue"}], "due": "", "condition": condition}])[0]

    def answer(self, *turns):
        self.step.models = _Model(list(turns))
        return self.step.models


class TheWorkStepTests(_Base):

    def test_a_new_item_is_a_new_thing_classed(self) -> None:
        promise = self.item("user_promised", "The user will draft Lin Yue's letter.", "I'll draft it",
                            condition="Lin Yue has emailed the professor")

        def first(request):
            prompt = request.messages[0]["content"]
            self.assertIn(promise, prompt)
            self.assertIn("NEW ITEMS, 1", prompt)
            self.assertEqual(request.task, "work_step")
            return json.dumps({"items": [{"item": promise, "thing": "new:1", "why": "a new letter"}],
                               "new": [{"key": "new:1", "title": "Lin Yue's recommendation letter",
                                        "type": "recommendation letter request", "who": [self.lin["id"]]}],
                               "things": [{"thing": "new:1", "status": "waiting", "prepare": True,
                                           "waiting": {"for": "Lin Yue's email to the professor", "from": "Lin Yue"},
                                           "class": "session", "why": "a draft the user promised",
                                           "instruction": "Draft the letter"}]})

        self.answer(first)
        record = self.step.classify()
        [thing] = self.things.active()
        self.assertEqual((thing["status"], thing["class"], thing["prepare"]), ("waiting", "session", True))
        self.assertEqual(self.items.get(promise)["thing_id"], thing["id"])
        # A prepared one is given to the work stage, as a to-do of its own.
        self.assertEqual([one["todo"] for one in record["items"]], [thing["id"]])
        self.assertEqual(record["items"][0]["class"], "session")
        # Its log says so, and who is in it.
        log = [one["what"] for one in self.app.things_board.context(thing["id"])["recent"]]
        self.assertTrue(any("A new thing" in one for one in log), log)
        self.assertEqual(self.app.people_cards.of_project(thing["id"]), [self.lin["id"]])

    def test_news_of_a_thing_goes_to_it_found_by_type_and_person(self) -> None:
        thing = self.things.add("Lin Yue's recommendation letter", type_="recommendation letter request",
                                who=[{"id": self.lin["id"], "name": "Lin Yue"}], status="waiting",
                                waiting={"for": "her email to the professor"})
        self.things.update(thing["id"], **{"class": "session"})
        other = self.things.add("The orchard survey", type_="review a paper draft")
        self.things.update(other["id"], **{"class": "mine"})     # classed: not given again
        news = self.item("waiting_on", "Lin Yue has emailed the professor.", "I've sent it, you're cc'd",
                         label="reply arrived")

        def first(request):
            prompt = request.messages[0]["content"]
            self.assertIn(thing["id"], prompt, "a candidate: the same person")
            self.assertNotIn(other["id"], prompt, "not of the type nor the people")
            return json.dumps({"items": [{"item": news, "thing": thing["id"]}],
                               "things": [{"thing": thing["id"], "status": "open", "class": "session",
                                           "urgent": True, "why": "her email came: draft it now",
                                           "instruction": "Draft the letter"}]})

        self.answer(first)
        record = self.step.classify()
        got = self.things.get(thing["id"])
        self.assertEqual((got["status"], got["urgent"]), ("open", True))
        self.assertTrue(got["word_at"])
        self.assertEqual(self.items.get(news)["thing_id"], thing["id"])
        self.assertEqual(record["items"][0]["todo"], thing["id"])

    def test_named_anew_its_task_takes_the_name_and_its_short_one(self) -> None:
        """The user, 2026-12-01: the work step named the thing "Publish ... 0.0.12", its task's button stayed "扩展
        0.0.11 上架和更新" - "1 就行了": one name - with a new title, its short name; none given, the old let go."""
        thing = self.things.add("Upload the harbour extension 0.0.11", type_="release")
        self.things.update(thing["id"], **{"class": "session"})
        self.app.db.execute("INSERT INTO chat_works (id, draft_id, thing, title, label, created_at) VALUES (?, '', ?, ?, ?, ?)",
                            ("cw_harbour", thing["id"], "用户说：发布 0.0.11", "扩展 0.0.11", "2026-12-01T10:00:00+00:00"))
        news = self.item("asked_of_user", "The user asked for 0.0.12 to be published.", "publish 0.0.12",
                         label="release")
        self.assertIn('"label": "with a title, always: its 2-6 word name', __import__(
            "personalized_agent.agent.things.work_step", fromlist=["SYSTEM"]).SYSTEM)

        def first(request):
            return json.dumps({"items": [{"item": news, "thing": thing["id"]}],
                               "things": [{"thing": thing["id"], "title": "Publish the harbour extension 0.0.12",
                                           "label": "扩展 0.0.12 发布", "status": "open", "class": "session"}]})
        self.answer(first)
        self.step.classify()
        row = self.app.db.query_one("SELECT label, title, project_title FROM chat_works WHERE id = 'cw_harbour'")
        self.assertEqual(dict(row), {"label": "扩展 0.0.12 发布", "title": "Publish the harbour extension 0.0.12",
                                     "project_title": "Publish the harbour extension 0.0.12"})
        # A NEW TITLE WITHOUT A SHORT NAME IS NOT TAKEN (the user, 2026-12-01: "我记得当时说过要变了才改标题" - "改"):
        # the thing, the task and its button as they were, said in the thing's record
        news2 = self.item("asked_of_user", "The user asked about 0.0.13.", "0.0.13?", label="release")
        self.answer(lambda request: json.dumps({"items": [{"item": news2, "thing": thing["id"]}], "things": [
            {"thing": thing["id"], "title": "Publish the harbour extension 0.0.13", "status": "open",
             "class": "session"}]}))
        self.step.classify()
        self.assertEqual(self.things.get(thing["id"])["title"], "Publish the harbour extension 0.0.12")
        row = self.app.db.query_one("SELECT label, title FROM chat_works WHERE id = 'cw_harbour'")
        self.assertEqual((row["label"], row["title"]), ("扩展 0.0.12 发布", "Publish the harbour extension 0.0.12"))
        from personalized_agent.agent.things.work_step import SYSTEM
        self.assertIn("never to reword it", SYSTEM)
        self.assertIn("with a title, always", SYSTEM)
        # the same title said again: nothing changes
        news3 = self.item("asked_of_user", "The user asked again about 0.0.12.", "0.0.12 again?", label="release")
        self.answer(lambda request: json.dumps({"items": [{"item": news3, "thing": thing["id"]}], "things": [
            {"thing": thing["id"], "title": "Publish the harbour extension 0.0.12", "label": "别的名字",
             "status": "open", "class": "session"}]}))
        self.step.classify()
        self.assertEqual(self.app.db.query_one("SELECT label FROM chat_works WHERE id = 'cw_harbour'")["label"],
                         "扩展 0.0.12 发布")

    def _waiting_as_its_session_set(self):
        thing = self.things.add("Publish the harbour extension 0.0.12", type_="release", status="waiting",
                                waiting={"for": "the user to upload 0.0.12", "from": "you", "on": "you",
                                         "label": "上传 0.0.12", "seen_by": "its page shows 0.0.12",
                                         "parts": [{"label": "上传 0.0.12", "for": "the user to upload 0.0.12",
                                                    "from": "you", "on": "you"}],
                                         "until": "2026-12-09T00:00:00+00:00", "check_every_hours": 1.0,
                                         "wait": "wt_harbour"})
        self.things.update(thing["id"], **{"class": "session"})
        return thing

    def test_a_wait_the_same_is_left_out_and_kept_whole(self) -> None:
        """2026-12-02 ("本质是一个新的等待"): a wait said again lost its session's how often (12-01) and, merged, its
        name - it is shown in full, and left out when the same: nothing of it changed."""
        thing = self._waiting_as_its_session_set()
        before = self.things.get(thing["id"])["waiting"]
        news = self.item("waiting_on", "The user has the upload page open.", "upload", label="release")
        rewaited = []
        self.step.on_rewaited = lambda ident, why: rewaited.append(ident)

        def judge(request):
            prompt = request.messages[0]["content"]
            self.assertIn("its wait (set by its work session): “上传 0.0.12” - for the user to upload 0.0.12 "
                          "from you · on you · seen by its page shows 0.0.12", prompt)
            self.assertIn("looked at every 1.0 h", prompt)
            return json.dumps({"items": [{"item": news, "thing": thing["id"]}], "things": [
                {"thing": thing["id"], "status": "waiting", "class": "session", "why": "not uploaded yet"}]})
        self.answer(judge)
        self.step.classify()
        self.assertEqual(self.things.get(thing["id"])["waiting"], before, "kept whole")
        self.assertEqual(rewaited, [])

    def test_a_new_wait_is_written_whole_and_the_old_ended(self) -> None:
        """2026-12-02: the user sent it; now the store's turn - merged, the card still said "Waiting for you"."""
        thing = self._waiting_as_its_session_set()
        news = self.item("came", "The user uploaded 0.0.12.", "uploaded", label="release")
        rewaited = []
        self.step.on_rewaited = lambda ident, why: rewaited.append((ident, why))
        self.answer(lambda request: json.dumps({"items": [{"item": news, "thing": thing["id"]}], "things": [
            {"thing": thing["id"], "status": "waiting", "class": "mine", "why": "uploaded; the store reviews it",
             "waiting": {"label": "商店审核", "for": "the store's review of 0.0.12", "from": "the store",
                         "on": "someone else", "seen_by": "its page shows 0.0.12 published",
                         "until": "2026-12-12", "check_every_hours": 12}}]}))
        self.step.classify()
        waiting = self.things.get(thing["id"])["waiting"]
        self.assertEqual({k: v for k, v in waiting.items() if k != "until"},
                         {"label": "商店审核", "for": "the store's review of 0.0.12", "from": "the store",
                          "on": "someone else", "seen_by": "its page shows 0.0.12 published", "check_every_hours": 12.0},
                         "the new one alone - no parts, no session's wait, nothing of the old")
        self.assertTrue(waiting["until"].startswith("2026-12-1"))
        from personalized_agent.agent.work_stage.waits import on_now, parts_of
        self.assertEqual((on_now(waiting), [one["label"] for one in parts_of(waiting)]), ("someone else", ["商店审核"]))
        self.assertEqual([one[0] for one in rewaited], [thing["id"]])
        self.assertIn("the store's review of 0.0.12", rewaited[0][1])

    def _closed_yesterday(self):
        thing = self.things.add("Lin Yue's recommendation letter", type_="recommendation letter request",
                                who=[{"id": self.lin["id"], "name": "Lin Yue"}])
        self.things.close(thing["id"], "the user said it is not needed", by="the user, in the chat")
        self.db_set(thing["id"], closed_at="2026-11-26T15:00:00+00:00")
        return thing

    def db_set(self, ident, **fields):
        for key, value in fields.items():
            self.app.db.execute(f"UPDATE things SET {key} = ? WHERE id = ?", (value, ident))

    def test_an_ended_thing_is_a_candidate_and_older_news_does_not_open_it(self) -> None:
        """The user, 2026-11-27: closed on their word the day before, opened again by an older email read that day -
        "你要reopen必须要是后面的信息发送时间大于之前的才行"."""
        thing = self._closed_yesterday()
        old = self.item("asked_of_user", "Lin Yue asked for a letter.", "Could you write me a letter?")

        def first(request):
            prompt = request.messages[0]["content"]
            self.assertIn(thing["id"], prompt, "an ended one of the same type is a candidate")
            self.assertIn("closed at", prompt)
            return json.dumps({"items": [{"item": old, "thing": thing["id"], "said_at": "2026-11-23 10:00"}],
                               "things": [{"thing": thing["id"], "status": "open", "class": "session",
                                           "why": "she asked"}]})

        self.answer(first)
        out = self.step.classify()
        got = self.things.get(thing["id"])
        self.assertEqual((got["status"], got["closed_at"]), ("closed", "2026-11-26T15:00:00+00:00"))
        self.assertEqual(self.items.get(old)["thing_id"], thing["id"], "kept on it as a record")
        self.assertEqual(out["applied"]["kept_ended"], 1)
        log = [one["what"] for one in self.app.things_board.context(thing["id"])["recent"]]
        self.assertTrue(any("Kept closed" in one for one in log), log)

    def test_news_written_after_it_was_closed_opens_it_again(self) -> None:
        thing = self._closed_yesterday()
        new = self.item("asked_of_user", "Lin Yue asked again for the letter.", "Could you still write it?")
        self.answer(json.dumps({"items": [{"item": new, "thing": thing["id"], "said_at": "2026-11-27T09:00:00-06:00"}],
                                "things": [{"thing": thing["id"], "status": "open", "class": "session",
                                            "why": "she asked again"}]}))
        self.step.classify()
        self.assertEqual(self.things.get(thing["id"])["status"], "open")
        log = [one["what"] for one in self.app.things_board.context(thing["id"])["recent"]]
        self.assertTrue(any("Status: closed -> open, by the work step" in one for one in log), log)

    def test_with_no_time_said_it_stays_closed(self) -> None:
        thing = self._closed_yesterday()
        new = self.item("asked_of_user", "Lin Yue asked for a letter.", "a letter?")
        self.answer(json.dumps({"items": [{"item": new, "thing": thing["id"]}],
                                "things": [{"thing": thing["id"], "status": "open", "class": "session"}]}))
        self.step.classify()
        self.assertEqual(self.things.get(thing["id"])["status"], "closed")

    def test_every_change_of_status_is_in_its_log_whoever_made_it(self) -> None:
        """The user, 2026-11-27: "补上这些状态" - a wait that came, the Work panel's buttons were never in the log."""
        thing = self.things.add("Lin Yue's recommendation letter", status="waiting")
        self.things.wake(thing["id"], "her email came")
        self.things.close(thing["id"], "the user took what was made", status="done", by="the user, in the Work panel")
        log = [one["what"] for one in self.app.things_board.context(thing["id"])["recent"]]
        self.assertIn("Status: waiting -> open, by code: what it waited for came", log)
        self.assertIn("Status: open -> done, by the user, in the Work panel", log)
        self.assertNotIn("working", __import__("personalized_agent.agent.things.store", fromlist=["x"]).STATUSES)

    def test_nothing_new_no_call(self) -> None:
        thing = self.things.add("Lin Yue's recommendation letter")
        self.things.update(thing["id"], **{"class": "mine"})
        model = self.answer()
        record = self.step.classify()
        self.assertEqual(model.asked, [])
        self.assertFalse(record["called"])
        self.assertEqual(record["items"][0]["class"], "mine")

    def test_an_item_never_accounted_for_is_let_go_after_two_looks(self) -> None:
        lone = self.item("decision", "Whether to go to the dinner.", "dinner?")
        self.answer(json.dumps({"items": [], "things": []}), json.dumps({"items": [], "things": []}))
        self.step.classify()
        self.assertEqual(self.items.get(lone)["status"], "open")
        self.step.classify()
        self.assertEqual(self.items.get(lone)["status"], "handled")
        self.assertIn("never accounted for", self.items.get(lone)["became"])


class WokenAndClosedTests(_Base):

    def test_a_woken_thing_is_taken_up_and_the_chat_closes_one(self) -> None:
        thing = self.things.add("Lin Yue's recommendation letter", status="waiting",
                                waiting={"for": "her email to the professor"})
        self.things.update(thing["id"], **{"class": "session"})
        self.things.wake(thing["id"], "what it waited for came: her email")

        def first(request):
            prompt = request.messages[0]["content"]
            self.assertIn("THINGS WOKEN", prompt)
            self.assertIn("her email", prompt)
            return json.dumps({"things": [{"thing": thing["id"], "status": "open", "class": "session",
                                           "why": "it came", "instruction": "Draft the letter"}]})

        self.answer(first)
        self.step.classify()
        self.assertEqual(self.things.get(thing["id"])["status"], "open")
        self.assertEqual(self.things.woken(), [])
        said = self.app.agent.tools.call("close_thing", {"id": thing["id"], "why": "she found another referee"})
        self.assertEqual(said.get("status") if isinstance(said, dict) else said, "closed")
        self.assertEqual(self.things.get(thing["id"])["status"], "closed")

    def test_a_carried_over_to_do_waits_till_something_new_comes(self) -> None:
        """The user, 2026-11-25: "上面这个message 都好早以前的了，查一下为什么会现在弹出来" - and "还是继承旧待办好了": kept,
        not taken on till something new comes about it."""
        old = self.things.add("Merge the orchard logo into the next version",
                              source="imported from project p-1, to-do td-1")

        def classed(request):
            return json.dumps({"things": [{"thing": old["id"], "status": "open", "class": "session",
                                           "why": "a small change", "instruction": "Merge it"}]})
        self.answer(classed)
        self.step.classify()
        kept = self.things.get(old["id"])
        self.assertEqual((kept["status"], kept["class"]), ("open", "skip"), "kept, not taken on")
        self.assertIn("Carried over", kept["why"])
        self.things.wake(old["id"], "the user asked about the logo in the chat")
        self.answer(classed)
        self.step.classify()
        self.assertEqual(self.things.get(old["id"])["class"], "session", "something new came: taken on")

    def test_the_old_versions_decision_is_kept(self) -> None:
        """The user, 2026-11-25, asked: "沿用旧版的决定" - one the old version had taken on goes on as before."""
        taken = self.things.add("Draft the orchard grant report", source="imported from project p-2, to-do td-0a1b2c3d4e")
        self.step.old_worked = lambda: {"td-0a1b2c3d4e"}
        self.answer(lambda request: json.dumps({"things": [{"thing": taken["id"], "status": "open",
                                                            "class": "session", "why": "the old work goes on"}]}))
        self.step.classify()
        self.assertEqual(self.things.get(taken["id"])["class"], "session")

    def test_the_board_reads_a_thing_as_a_project(self) -> None:
        thing = self.things.add("Lin Yue's recommendation letter", status="waiting",
                                waiting={"for": "her email"}, prepare=True)
        board = self.app.project_pictures
        self.assertIs(board, self.app.things_board)
        self.assertIn(thing["id"], [one["id"] for one in board.projects()])
        todo = board.picture(thing["id"])["structured"]["todos"][0]
        self.assertEqual((todo["id"], todo["state"], todo.get("prepare")), (thing["id"], "waiting", True))

    def test_its_people_are_shown_by_name_never_by_id(self) -> None:
        # The user, 2026-11-27: "with XX, 给的是person id, 这个要给name, 都不要给id(用户读不了id)".
        thing = self.things.add("The harbour survey", status="waiting", who=[
            {"id": self.lin["id"], "name": ""}, {"id": "person_gone0000", "name": ""}],
            waiting={"for": "the map", "from": self.lin["id"]})
        board = self.app.things_board
        for md in (board.picture(thing["id"])["md"], board.view(thing["id"])["md"]):
            self.assertIn("With: Lin Yue", md)
            self.assertIn("from Lin Yue", md)
            self.assertNotIn("person_", md, "no id the user cannot read")


if __name__ == "__main__":
    unittest.main()


class WhatCameReachesItsWaitTests(_Base):
    """The user, 2026-12-01: Mozilla's approval read at 15:27, the session woken by nothing - "可以": the work step
    finds things by their words too; a waiting thing it opens is its wait's arrival; the waiting check reads the items
    put to things; a wait is taken the moment it is set; the agent's own words are no item."""

    def test_a_thing_found_by_its_words_when_its_type_and_people_say_nothing(self) -> None:
        release = self.things.add("Publish the harbour extension 0.0.12 to the Firefox and Chrome stores")
        self.things.add("Lin Yue's recommendation letter", type_="recommendation letter request")
        news = self.item("waiting_on", "The Firefox store approved the harbour extension 0.0.12.",
                         "approved 0.0.12", label="store listing review")
        found = self.step.by_words([self.items.get(news)])
        self.assertEqual([one["id"] for one in found], [release["id"]])

        def first(request):
            self.assertIn(release["id"], request.messages[0]["content"], "listed to it - no search asked")
            # NUMBERED, AS CODE GAVE IT (the user, 2026-12-16: "就直接都让模型标注"): its "used" can name it.
            self.assertIn(f"(r1) [{release['id']}]", request.messages[0]["content"])
            self.assertIn("What code gave you - the candidate things", request.system)
            return json.dumps({"items": [{"item": news, "thing": release["id"]}], "things": [
                {"thing": release["id"], "status": "open", "class": "session", "why": "approved", "used": ["r1"]}]})
        self.answer(first)
        self.step.classify()
        logged = self.app.db.query_one("SELECT args FROM search_log WHERE place = 'work_step' AND tool = 'heuristic'")
        self.assertEqual(json.loads(logged["args"])["place"], "work_step_candidates")
        used = self.app.db.query_one("SELECT entities FROM used_entities WHERE place = 'work_step'")
        self.assertIn(release["id"], used["entities"])

    def test_a_waiting_thing_the_work_step_opens_is_its_waits_arrival(self) -> None:
        thing = self.things.add("Publish the harbour extension 0.0.12", type_="release", status="waiting",
                                waiting={"for": "the store's review"})
        self.things.update(thing["id"], **{"class": "session"})
        news = self.item("waiting_on", "The store approved 0.0.12.", "approved", label="release")
        stage = self.app.work_stage
        arrived = []
        opened = lambda thing_id, why: arrived.append((thing_id, why)) or True   # noqa: E731
        with mock.patch.object(stage.wait_scheduler, "opened", side_effect=opened):
            self.answer(lambda request: json.dumps({"items": [{"item": news, "thing": thing["id"]}], "things": [
                {"thing": thing["id"], "status": "open", "class": "session", "why": "the store approved 0.0.12"}]}))
            self.step.classify()
        self.assertEqual(arrived, [(thing["id"], "the work step: the store approved 0.0.12")])
        # kept waiting: no arrival
        arrived.clear()
        self.things.update(thing["id"], status="waiting")
        news2 = self.item("waiting_on", "Still in review.", "in review", label="release")
        with mock.patch.object(stage.wait_scheduler, "opened", side_effect=opened):
            self.answer(lambda request: json.dumps({"items": [{"item": news2, "thing": thing["id"]}], "things": [
                {"thing": thing["id"], "status": "waiting", "class": "session"}]}))
            self.step.classify()
        self.assertEqual(arrived, [])

    def test_the_waiting_check_reads_the_items_put_to_things(self) -> None:
        thing = self.things.add("Publish the harbour extension 0.0.12", type_="release", status="waiting",
                                waiting={"for": "the store's review"})
        news = self.item("waiting_on", "The store approved 0.0.12.", "approved", label="release")
        self.app.db.execute("UPDATE state_items SET thing_id = ? WHERE id = ?", (thing["id"], news))
        found = [one for one in self.app.waiting_check.news("2000-01-01T00:00:00+00:00") if one["id"] == f"it:{news}"]
        self.assertEqual(len(found), 1)
        self.assertIn("The store approved 0.0.12.", found[0]["summary"])
        self.assertIn(thing["id"], found[0]["summary"])
        opened = self.app.waiting_check.opened([f"it:{news}"])
        self.assertIn("In their words: approved", opened)
        from personalized_agent.agent.things.hanging import SYSTEM
        self.assertIn("each ITEM just put to a thing", SYSTEM)

    def test_the_agents_own_words_are_no_item_and_a_wait_is_taken_when_set(self) -> None:
        from personalized_agent.heartbeat.core import heartbeat
        source = inspect.getsource(heartbeat)
        self.assertIn("THE USER'S OWN PERSONAL AGENT IS THE SAME", source)
        stage = self.app.work_stage
        wait = {"todo": "th_harbour", "for": "the store's review", "label": "store review", "from": "the store",
                "how": "other", "until": "2026-12-09T00:00:00+00:00", "set_at": "2026-12-01T21:26:25+00:00",
                "check_every_hours": 1.0, "words": [], "names": []}
        with mock.patch.object(stage.wait_scheduler, "_thing_waiting"), mock.patch.object(stage, "_log"):
            self.assertEqual(stage.wait_scheduler.take_now(wait, "th_harbour", "Harbour release", "run_h"), 1)
            self.assertIsNotNone(stage.waits.of_todo("th_harbour"), "waiting from the moment it was set")
            report = {"project": "th_harbour", "run": "run_h", "waits": [wait], "items": []}
            self.assertEqual(stage.wait_scheduler.take_waits(report), 0, "its report takes it no second time")
        from personalized_agent.agent.work import runner
        self.assertIn("scheduler.take_now(wait,", inspect.getsource(runner.WorkRun._session_wait)
                      if hasattr(runner, "WorkRun") else inspect.getsource(runner))


class WhatCameAndTheChatsTypeTests(_Base):
    """The user, 2026-12-01: "came 事项：外面来的结果单独写成一条事项" - "聊天派事时直接给出类型和相关的人" - "这两个要做"."""

    def test_what_came_is_an_item_the_work_step_is_given(self) -> None:
        from personalized_agent.agent.states.items import ITEM_KINDS
        self.assertIn("came", ITEM_KINDS)
        came = self.item("came", "Mozilla approved the harbour extension 0.0.12 on Firefox Add-ons.",
                         "tentatively approved", label="store listing review")
        self.assertTrue(came, "kept as an item")
        self.assertIn(came, [one["id"] for one in self.step.new_items()])
        from personalized_agent.heartbeat.core import heartbeat
        from personalized_agent.agent.things.work_step import SYSTEM
        self.assertIn('- "came": something the user', inspect.getsource(heartbeat))
        self.assertIn('A "came" ITEM is what someone was waiting on, come', SYSTEM)

    def test_a_thing_from_the_chat_takes_its_type_and_people(self) -> None:
        works = self.app.chat_work
        works.begin = lambda: None
        works._stage_takes = lambda: False
        side = self.app.side_conversation()
        said = works.start({"instruction": "Publish the harbour extension 0.0.12", "title": "Harbour extension 0.0.12",
                            "label": "扩展 0.0.12", "type": "browser extension release", "people": ["Lin Yue", "Ada"]},
                           from_chat=side)
        thing = self.things.get(said["thing"])
        self.assertEqual(thing["type"], self.items.canonical("browser extension release"))
        self.assertEqual(thing["who"][0], {"id": self.lin["id"], "name": "Lin Yue"}, "by their contact")
        self.assertEqual(thing["who"][1], {"id": "", "name": "Ada"}, "no contact: by name")
        # one found by the people now: an item of Lin Yue's lists it
        news = self.item("came", "Lin Yue sent the store's answer.", "here it is", label="something else")
        self.assertIn(thing["id"], [one["id"] for one in self.things.candidates([self.items.get(news)])])
        source = (ROOT / "personalized_agent" / "app.py").read_text(encoding="utf-8")
        self.assertIn('"people": {"type": "array"', source)


class TheWaitingCheckAfterTheStatesTests(_Base):
    """The user, 2026-12-01: "改成心跳状态写好之后跑等待检查 ... society来信之后如果等待检查已经在跑就queue, 跑完之后马上触发新的
    （但是society来信的只会把来信作为input)"."""

    def test_no_clock_run_after_the_states_and_the_letters(self) -> None:
        check = self.app.waiting_check
        check.begin()
        self.assertIsNone(check._thread, "no clock of its own")
        self.assertEqual(self.app.heartbeat.on_states_written, check.after_states)
        self.assertEqual(self.app.society_loop.on_letters, check.letters_came)
        from personalized_agent.heartbeat.core import heartbeat
        self.assertIn("self.on_states_written(list(written or []))", inspect.getsource(heartbeat))

    def test_one_at_a_time_the_rest_queued_and_run_at_once_after(self) -> None:
        import threading
        check = self.app.waiting_check
        ran, gate, first = [], threading.Event(), threading.Event()

        def run(everyone=False, letters=None):
            ran.append(("letters", tuple(letters)) if letters is not None else ("states",))
            if len(ran) == 1:
                first.set()
                gate.wait(5)
            return {}
        with mock.patch.object(check, "run", side_effect=run):
            check.after_states()
            self.assertTrue(first.wait(5))
            check.letters_came(["sm_a"])                      # while one runs: queued
            check.letters_came(["sm_b", "sm_a"])
            check.after_states()
            gate.set()
            for _ in range(100):
                if not check._busy:
                    break
                threading.Event().wait(0.05)
        self.assertFalse(check._busy)
        self.assertEqual(ran, [("states",), ("states",), ("letters", ("sm_a", "sm_b"))],
                         "the asks meanwhile gathered, run the moment it ended")

    def test_letters_alone_are_its_news_and_no_look_is_counted(self) -> None:
        check = self.app.waiting_check
        thing = self.things.add("The harbour letter", status="waiting", waiting={"for": "the keeper's reply"})
        now = "2999-01-01T00:00:00+00:00"
        self.app.db.execute("INSERT INTO society_messages (id, direction, status, peer_id, peer_name, subject, text, "
                            "created_at, updated_at) VALUES ('sm_k', 'in', 'received', 'pa-K', 'Keeper', 'Readings', "
                            "'attached', ?, ?)", (now, now))
        self.app.db.execute("INSERT INTO states (id, title, detail, source, about, starts_at, status, created_at, "
                            "updated_at) VALUES ('st_k', 'The user read the harbour news', '', 'agent', 'user', ?, "
                            "'active', ?, ?)", (now, now, now))
        asked = []

        def answer(request):
            asked.append(request.messages[0]["content"])
            return json.dumps({"things": [{"thing": thing["id"], "do": "wait", "why": "not it"}]})
        check.models = _Model([answer])
        before = dict(check._kept())
        said = check.run(everyone=True, letters=["sm_k"])
        self.assertEqual(said["news"], 1, "the letter alone")
        self.assertIn("sm:sm_k", asked[0])
        self.assertNotIn("st_k", asked[0], "no state given")
        self.assertEqual(check._kept(), before, "no look counted")

    def test_the_society_loop_tells_its_letters(self) -> None:
        loop = self.app.society_loop
        told = []
        loop.on_letters = told.append
        from personalized_agent.agent.things import society_step
        self.assertIn("self.on_letters([str(one.get(\"id\") or \"\") for one in letters if one.get(\"id\")])",
                      inspect.getsource(society_step))


class TheWaitingCheckTests(_Base):

    def test_what_waited_long_is_followed_up_reminded_or_asked(self) -> None:
        letter = self.things.add("Lin Yue's recommendation letter", status="waiting",
                                 who=[{"id": self.lin["id"], "name": "Lin Yue"}],
                                 waiting={"for": "the professor's answer", "from": "Prof. Hale"})
        trip = self.things.add("The orchard visit", status="waiting", waiting={"for": "the booking"})
        quiet = self.things.add("The journal's reply", status="waiting", waiting={"for": "the editor's reply"})
        check = self.app.waiting_check
        check.models = _Model([lambda request: json.dumps({"things": [
            {"thing": letter["id"], "do": "follow_up", "why": "a week with no answer",
             "words": "a short nudge to Prof. Hale"},
            {"thing": trip["id"], "do": "remind", "why": "the visit is Friday", "words": "the booking is not in"},
            {"thing": quiet["id"], "do": "ask", "words": "Wait on for the editor?", "choices": ["Wait", "Drop it"]}]})])
        check.stage.after_pictures_round = lambda report=None: True
        self.app.db.execute("INSERT INTO states (id, title, detail, source, about, starts_at, status, created_at, "
                            "updated_at) VALUES ('st_n1', 'The user read the orchard newsletter', '', 'agent', 'user', "
                            "?, 'active', ?, ?)", ("2999-01-01T00:00:00+00:00",) * 3)
        said = check.run(everyone=True)
        self.assertEqual(said["done"], {"follow_up": 1, "remind": 1, "ask": 1})
        got = self.things.get(letter["id"])
        self.assertEqual((got["status"], got["class"]), ("open", "session"))
        self.assertIn("nudge", got["instruction"])
        self.assertEqual(self.things.get(quiet["id"])["class"], "unsure")
        handed = self.app.work_stage.handoff.entries(("item",))
        self.assertEqual([one.get("todo") for one in handed], [trip["id"]])

    def test_each_as_often_as_its_nature_everything_new_opened_and_came(self) -> None:
        """2026-11-26: "全部等待让模型根据事情的性质，自己做一个regular check" - "有上限是不是可以不要 ... 让模型自己可以
        expand"."""
        from datetime import datetime, timedelta, timezone
        check = self.app.waiting_check
        now = [datetime.now(timezone.utc)]
        check.clock = lambda: now[0]
        letter = self.things.add("Lin Yue's recommendation letter", status="waiting",
                                 waiting={"for": "Prof. Hale's letter", "from": "Prof. Hale", "check_every_hours": 6})
        build = self.things.add("The nightly build", status="waiting",
                                waiting={"for": "the build's result", "check_every_hours": 0.5})
        self.assertEqual(check.due_things(), [], "not yet: each its own gap")
        now[0] += timedelta(hours=1)
        self.assertEqual([one["id"] for one in check.due_things()], [build["id"]])
        # Nothing new since: no call, and its gap grows.
        check.models = _Model([])
        said = check.run()
        self.assertEqual((said["no_call"], check.models.asked), ("nothing new since it was looked at", []))
        self.assertEqual(check.gap(build, check._kept()[build["id"]]), 1.0, "doubled")
        # Everything new, none left out; the model opens one, then says the letter came.
        now[0] += timedelta(hours=6)
        for n in range(60):
            at = (now[0] - timedelta(minutes=n + 1)).isoformat()
            self.app.db.execute("INSERT INTO states (id, title, detail, source, about, starts_at, status, metadata, "
                                "created_at, updated_at) VALUES (?, ?, ?, 'agent', 'user', ?, 'active', ?, ?, ?)",
                                (f"st_x{n}", f"Record {n}", f"Detail {n}", at,
                                 '{"sources": ["mail window"], "evidence": ["Prof. Hale: attached"]}', at, at))

        def first(request):
            prompt = request.messages[0]["content"]
            self.assertIn("EVERYTHING NEW SINCE", prompt)
            self.assertEqual(sum(f"[st_x{n}]" in prompt for n in range(60)), 60, "none left out")
            self.assertIn("in: mail window", prompt)
            return json.dumps({"expand": ["st_x3"]})

        def second(request):
            self.assertIn("Detail 3", request.messages[-1]["content"])
            self.assertIn("Prof. Hale: attached", request.messages[-1]["content"])
            return json.dumps({"things": [
                {"thing": letter["id"], "do": "came", "why": "Prof. Hale sent the letter", "shown_by": ["st_x3"]},
                {"thing": build["id"], "do": "wait", "check_every_hours": 2}]})
        check.models = _Model([first, second])
        said = check.run()
        self.assertEqual((said["news"], said["opened"], said["done"]), (60, 1, {"came": 1, "wait": 1}))
        got = self.things.get(letter["id"])
        # MARKED, KEPT WAITING - the work step judges (the user, 2026-12-01): it opens it, or keeps it waiting
        self.assertEqual(got["status"], "waiting", "the waiting check never opens it itself")
        self.assertTrue(got["woken_at"], "woken: the work step takes it up")
        self.assertIn("Prof. Hale sent the letter", got["woken_why"])
        self.assertEqual(self.things.get(build["id"])["waiting"]["check_every_hours"], 2.0, "its nature said anew")

    def test_from_when_it_was_first_said_then_only_what_is_new_on_one_clock(self) -> None:
        """2026-11-28: a window done three minutes before its wait was set was never seen done - its wait shown in UTC
        beside records in local time; "这次检查是1点14，上次是1点08，那就查这6min"."""
        from datetime import datetime, timedelta, timezone
        check = self.app.waiting_check
        now = [datetime.now(timezone.utc).replace(microsecond=0)]
        check.clock = lambda: now[0]

        def state(ident, title, written):
            at = written.isoformat()
            self.app.db.execute("INSERT INTO states (id, title, detail, source, about, starts_at, status, created_at, "
                                "updated_at) VALUES (?, ?, '', 'agent', 'user', ?, 'active', ?, ?)",
                                (ident, title, at, at, at))
        said = (now[0] - timedelta(minutes=20)).astimezone()          # first said - kept with its own offset
        item = self.items.add_for_state("state_win", said.isoformat(), [{
            "kind": "waiting_on", "type": "file to come", "text": "The survey file is coming from Ada", "quote": "x",
            "who": [], "due": "", "condition": ""}])[0]
        state("st_before", "Ada sent the survey file", now[0] - timedelta(minutes=5))   # before the wait was set
        thing = self.things.add("The survey file", status="waiting",
                                waiting={"for": "the survey file", "from": "Ada", "check_every_hours": 0.1})
        self.app.db.execute("UPDATE state_items SET thing_id = ? WHERE id = ?", (thing["id"], item))
        self.assertEqual(check.began(self.things.get(thing["id"])), datetime.fromisoformat(said.isoformat()))

        def first(request):
            prompt = request.messages[0]["content"]
            self.assertIn("[st_before]", prompt, "what came before the wait was set is looked at")
            self.assertIn(f"first said {said:%Y-%m-%d %H:%M}", prompt, "on this computer's clock")
            self.assertIn(f"NEW FOR IT: what was written after {said:%Y-%m-%d %H:%M}", prompt)
            return json.dumps({"things": [{"thing": thing["id"], "do": "wait"}]})
        check.models = _Model([first])
        check.run(everyone=True)
        # The next look: only what was written since the last.
        looked = now[0]
        now[0] += timedelta(minutes=6)
        state("st_after", "Ada said the file is on its way", now[0] - timedelta(minutes=2))

        def second(request):
            prompt = request.messages[0]["content"]
            self.assertIn("[st_after]", prompt)
            self.assertNotIn("[st_before]", prompt, "looked at already")
            self.assertIn(f"NEW FOR IT: what was written after {looked.astimezone():%Y-%m-%d %H:%M}", prompt)
            return json.dumps({"things": [{"thing": thing["id"], "do": "wait"}]})
        check.models = _Model([second])
        check.run(everyone=True)
        self.assertEqual(check.models.asked and len(check.models.asked), 1)

    def test_waiting_again_it_looks_from_when_it_began_waiting_again(self) -> None:
        """2026-12-02: "他从什么时候由开着改回再等，就只看这个点之后的" - one waiting again was given every record since its
        first word six days before."""
        from datetime import datetime, timedelta, timezone
        from personalized_agent.agent.things import hanging
        check = self.app.waiting_check
        now = datetime.now(timezone.utc).replace(microsecond=0)
        check.clock = lambda: now + timedelta(minutes=5)

        def state(ident, title, written):
            at = written.isoformat()
            self.app.db.execute("INSERT INTO states (id, title, detail, source, about, starts_at, status, created_at, "
                                "updated_at) VALUES (?, ?, '', 'agent', 'user', ?, 'active', ?, ?)",
                                (ident, title, at, at, at))
        first = (now - timedelta(days=6)).isoformat()
        item = self.items.add_for_state("state_first", first, [{
            "kind": "waiting_on", "type": "file to come", "text": "The survey file is coming from Ada", "quote": "x",
            "who": [], "due": "", "condition": ""}])[0]
        thing = self.things.add("The survey file", status="open")
        self.app.db.execute("UPDATE state_items SET thing_id = ? WHERE id = ?", (thing["id"], item))
        state("st_days_ago", "The user worked on the survey with Ada", now - timedelta(days=3))
        state("st_just_before", "Ada said she would send it within the hour", now - timedelta(minutes=10))
        self.things.update(thing["id"], by="the work step", status="waiting",
                           waiting={"for": "the survey file", "from": "Ada", "check_every_hours": 0.1})
        got = self.things.get(thing["id"])
        again = check.waiting_since(got)
        self.assertIsNotNone(again, "its log says when it began waiting")
        self.assertEqual(check.window(got), again - timedelta(minutes=hanging.WAITING_AGAIN_BEFORE_MINUTES))

        def look(request):
            prompt = request.messages[0]["content"]
            self.assertIn("[st_just_before]", prompt, "written just before it began waiting again")
            self.assertNotIn("[st_days_ago]", prompt, "what came while it was open, its work took up")
            return json.dumps({"things": [{"thing": thing["id"], "do": "wait"}]})
        check.models = _Model([look])
        check.run(everyone=True)
        self.assertEqual(len(check.models.asked), 1)


class ACodingAgentIsTheirOwnToolTests(unittest.TestCase):

    def test_the_state_step_makes_no_item_of_what_a_coding_agent_does_for_them(self) -> None:
        """2026-11-28: "Claude Code is making the panel draggable" was kept as a wait on someone - reminded, asked,
        and its own answer read back as a new thing to do."""
        from personalized_agent.heartbeat.core import heartbeat as hb
        said = open(hb.__file__, encoding="utf-8").read()
        self.assertIn("A CODING AGENT THE USER DIRECTS IS THEIR OWN TOOL, NOT SOMEONE", said)
        self.assertIn('item: not "waiting_on" what it is building', said)


class TheSocietyLoopTests(_Base):

    def test_queued_letters_are_read_as_states_with_items_and_given_to_the_work(self) -> None:
        checker = self.app.society_checker
        self.assertTrue(checker.light)
        record = {"id": "msg_1", "thread": "thr_1", "peer": "pa-1111-2222", "name": "Lin Yue's agent",
                  "subject": "Letter", "text": "Lin Yue has emailed Prof. Hale and copied the user.",
                  "at": "2026-11-25T10:00:00+00:00", "state": "for the society loop", "came": "2026-11-25T10:00:00+00:00"}
        checker._save(record)
        self.assertEqual(checker.owner("msg_1"), "wait", "the loop reads it first")
        loop = self.app.society_loop
        loop.models = _Model([json.dumps({"states": [{
            "title": "The user is told by Lin Yue's agent that she has emailed the professor.", "detail": "A letter.",
            "starts_at": "2026-11-25T10:00:00+00:00", "ends_at": "2026-11-25T10:00:00+00:00",
            "sources": ["society thread thr_1"], "kind": "work",
            "items": [{"kind": "waiting_on", "type": "reply arrived", "text": "Lin Yue has emailed Prof. Hale.",
                       "quote": "Lin Yue has emailed Prof. Hale", "who": [self.lin["id"]]}]}],
            "letters": [{"id": "msg_1", "for": "work"}]})])
        loop.stage.after_pictures_round = lambda report=None: True
        loop.society = None
        said = loop.run()
        self.assertEqual((said["letters"], said["states"], said["for_work"]), (1, 1, 1))
        self.assertEqual(checker.owner("msg_1"), "work")
        self.assertEqual([one["text"] for one in self.step.new_items()], ["Lin Yue has emailed Prof. Hale."])


class AQuestionAboutTheApprovalsQueueTests(_Base):
    """The user, 2026-11-27: "你一答'拒掉'，代码直接按你的回答去拒那一条，等于你本人按了，不经过 work ... 可以的" - they
    answered "decline it" about a reminder held for their yes, the work had no way to the queue and handed it back:
    "press Decline yourself"."""

    def setUp(self) -> None:
        super().setUp()
        self.carried = []
        self.app.approvals.carriers["project_set_reminder"] = lambda payload: self.carried.append(payload)
        self.held = self.app.approvals.hold("project_round", "project_set_reminder",
                                            "Harbour walk: remind of it at 17:15", {"args": {"at_local": "2099-01-01"}})
        self.thing = self.things.add("Approve or decline the 17:15 harbour walk reminder", status="open")
        self.woken = []
        self.app.work_stage._woken = lambda project, why: self.woken.append((project, why))

    def ask(self):
        from datetime import datetime, timezone
        state = {"asked": {}}
        self.app.work_stage._ask({"project": self.thing["id"], "todo": self.thing["id"], "text": self.thing["title"],
                                  "question": "Decline the 17:15 reminder? It repeats the one you have.",
                                  "choices": ["Yes", "No"], "approval": self.held}, state,
                                 datetime.now(timezone.utc))
        return state["asked"][self.thing["id"]]["held"]

    def test_an_answer_naming_an_approval_is_kept_whole(self) -> None:
        """2026-11-29: the approval's words took the answer's own name - and every round that named one failed after it
        ("'str' object has no attribute 'get'")."""
        item = self.item("asked_of_user", "Lin Yue asks about the harbour walk reminder.", "the reminder?")
        new = [self.items.get(item)]
        out = self.step.apply({"items": [{"item": item, "thing": self.thing["id"], "why": "about it"}],
                               "things": [{"thing": self.thing["id"], "status": "open", "class": "small",
                                           "approval": self.held, "why": "its reminder waits"}]}, new, [], [])
        self.assertEqual(out["updated"], 1)
        self.assertEqual(self.things.get(self.thing["id"]).get("approval"), self.held)

    def test_the_work_step_shown_the_queue_keeps_only_one_that_waits(self) -> None:
        prompt = self.step.prompt([], [], [], __import__("datetime").datetime.now())
        self.assertIn(f"[{self.held}] Harbour walk: remind of it at 17:15", prompt)
        self.assertEqual([one["id"] for one in self.step.approvals_open()], [self.held])

    def test_its_answers_are_the_items_own(self) -> None:
        question = self.ask()
        payload = json.loads(self.app.db.query_one("SELECT payload FROM approvals_held WHERE id = ?",
                                                   (question,))["payload"])
        self.assertEqual(payload["choices"], ["Approve it", "Decline it"])
        self.assertEqual(payload["work_stage"]["approval"], self.held)

    def test_declined_in_the_answer_settles_the_item_and_its_thing(self) -> None:
        question = self.ask()
        self.assertTrue(self.app.approvals.decide(f"held:{question}", True, "Decline it")["done"])
        row = self.app.db.query_one("SELECT status FROM approvals_held WHERE id = ?", (self.held,))
        self.assertEqual(row["status"], "declined", "as the user's own Decline")
        self.assertEqual(self.carried, [], "nothing set")
        self.assertEqual(self.things.get(self.thing["id"])["status"], "done")
        self.assertEqual(self.woken, [], "not handed to its work again")

    def test_approved_in_the_answer_carries_it_out(self) -> None:
        question = self.ask()
        self.assertTrue(self.app.approvals.decide(f"held:{question}", True, "Approve it")["done"])
        self.assertEqual(len(self.carried), 1)
        self.assertEqual(self.things.get(self.thing["id"])["status"], "done")

    def test_other_words_go_to_its_work_as_before(self) -> None:
        question = self.ask()
        self.assertTrue(self.app.approvals.decide(f"held:{question}", True, "Ask me again tomorrow")["done"])
        row = self.app.db.query_one("SELECT status FROM approvals_held WHERE id = ?", (self.held,))
        self.assertEqual(row["status"], "open")
        self.assertEqual([one[0] for one in self.woken], [self.thing["id"]])
