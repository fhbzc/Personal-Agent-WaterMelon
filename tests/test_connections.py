"""The user's connections (heartbeat/connections/): the people around them,
what they are doing, and what of it the user needs to know.

The user's design: step 2 of the agent heartbeat finds the people in what the
user had in front of them; a round at the times of day the user chose keeps
them up to date - searching the contacts, looking up on the public web one
whose news is old or one important and long unseen - never the calendar (the
Newspaper it was once part of was taken out, 2026-11-22). The user's own changes to their
contacts are the connection lessons: kept word for word up to a hundred,
the older summarised, given dated to every add and update - a person the
user deleted is not added back without strong newer evidence, said why. All
of it goes into the lessons package.
"""

from __future__ import annotations

import json
import unittest
from datetime import datetime
from types import SimpleNamespace

from support import TemporaryAgent

from personalized_agent.heartbeat.connections import people as people_step
from personalized_agent.heartbeat.connections.round import ConnectionsRound
from personalized_agent.heartbeat.connections.store import KEEP_ACTIONS, ConnectionsStore
from personalized_agent.models.base import ModelResponse, ModelUsage, ToolCall


class _Request:
    def __init__(self, body):
        self.body = body

    def get(self, key, default=None):
        return self.body.get(key, default)

    def require(self, key):
        from personalized_agent.api.errors import ApiError
        if self.body.get(key) in (None, ""):
            raise ApiError(f"missing parameter: {key}")
        return self.body[key]


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.store: ConnectionsStore = self.app.connections

    def tearDown(self) -> None:
        self.app.connections_round.wait(10)
        self.agent.cleanup()


class TheStoreAndTheLessonsTests(_Base):

    def test_each_change_is_recorded_by_whom_with_its_reason(self) -> None:
        mei = self.store.add("Mei Tan", by="user", reason="my advisor",
                             relationship="mentor", org="UCLA", tags="research, thesis")
        self.assertEqual(mei["tags"], ["research", "thesis"])
        self.store.edit(mei["id"], by="user", reason="moved", org="Stanford")
        self.store.delete(mei["id"], by="user", reason="not in touch any more")
        actions = self.store.actions("user")
        self.assertEqual([one["action"] for one in actions], ["delete", "edit", "add"])
        self.assertEqual(actions[1]["before"], {"org": "UCLA"})
        self.assertEqual(actions[1]["after"], {"org": "Stanford"})
        self.assertEqual(actions[0]["reason"], "not in touch any more")
        text = self.store.changes_text()
        self.assertIn("delete  Mei Tan", text)
        self.assertIn("the user's reason: not in touch any more", text)
        # on the user's clock - in the evening another day than the UTC one it is kept in
        self.assertIn(datetime.fromisoformat(actions[0]["at"]).astimezone().strftime("%Y-%m-%d"), text)
        # Kept, marked deleted - not gone.
        self.assertTrue(self.store.get(mei["id"])["deleted"])
        self.assertNotIn(mei["id"], [one["id"] for one in self.store.people()])

    def test_on_a_contact_the_agent_may_overwrite_what_the_user_set(self) -> None:
        # The user's decision: on anyone's profile but their own, what the
        # agent found replaces what they wrote; their change stays in history.
        ana = self.store.add("Ana", by="user", relationship="friend")
        self.store.edit(ana["id"], by="agent", relationship="colleague", org="Acme",
                        tags=["climbing"])
        kept = self.store.get(ana["id"])
        self.assertEqual(kept["relationship"], "colleague")
        self.assertEqual(kept["relationships"], ["colleague", "friend"])
        self.assertEqual(kept["org"], "Acme")
        self.assertEqual(kept["tags"], ["climbing"])
        self.store.edit(ana["id"], by="agent", tags=["piano"])
        self.assertEqual(self.store.get(ana["id"])["tags"], ["climbing", "piano"])
        self.assertEqual(self.store.actions("user")[-1]["action"], "add", "kept in history")

    def test_their_own_profile_is_their_society_accounts_alone(self) -> None:
        """The user, 2026-11-12: "现在不允许用户在connections里自己写自己profile了，所有用户自己的profile
        来源于他连的agentsociety账户"."""
        me = self.store.me()
        self.store.edit(me["id"], by=self.store.SOCIETY, profession="researcher", org="UCLA")
        with self.assertRaises(ValueError) as said:
            self.store.edit(me["id"], by="user", profession="engineer")
        self.assertIn("Agents Society account", str(said.exception))
        me = self.store.edit(me["id"], by="agent", profession="engineer", org="Acme")
        self.assertEqual((me["profession"], me["org"]), ("researcher", "UCLA"))
        with self.assertRaises(ValueError):
            self.store.add_profile(me["id"], "https://me.example")
        self.store.add_profile(me["id"], "https://me.example", by=self.store.SOCIETY)
        account = self.store.me()["accounts"][0]
        with self.assertRaises(ValueError):
            self.store.remove_profile(me["id"], account["id"])
        self.assertEqual(account["source"], "your Agents Society account")

    def test_past_a_hundred_the_oldest_are_summarised(self) -> None:
        person = self.store.add("P", by="user")
        for n in range(KEEP_ACTIONS + 4):
            self.store.edit(person["id"], by="user", summary=f"note {n}")
        overflow = self.store.overflowing_actions()
        self.assertEqual(len(overflow), 5)
        self.assertEqual(overflow[0]["action"], "add", "oldest first")
        self.store.fold_actions(overflow, "Early on the user kept notes on P.")
        self.assertEqual(len(self.store.actions("user", 1000)), KEEP_ACTIONS)
        self.assertEqual(self.store.overflowing_actions(), [])
        text = self.store.changes_text()
        self.assertIn("Earlier (5 changes", text)
        self.assertIn("Early on the user kept notes on P.", text)

    def test_merge_and_restore(self) -> None:
        a = self.store.add("Mei Tan", by="user")
        b = self.store.add("谭梅", by="agent")
        self.store.add_account(b["id"], "wechat", "tanmei88")
        self.store.add_activity(b["id"], "Sent the draft", "2026-10-01T10:00:00+08:00")
        kept = self.store.merge(a["id"], b["id"], by="user", reason="same person")
        self.assertIn("谭梅", kept["aliases"])
        self.assertEqual(self.store.accounts(a["id"])[0]["handle"], "tanmei88")
        self.assertEqual(self.store.activity(a["id"])[0]["what"], "Sent the draft")
        self.assertIsNone(self.store.get(b["id"]))
        self.assertEqual(self.store.find("谭梅")["id"], a["id"])
        self.assertEqual(self.store.find("", [{"platform": "WeChat", "handle": "TanMei88"}])["id"],
                         a["id"])


class SeveralJobsAndPlacesTests(_Base):
    """A person may have several jobs and places, as several relationships:
    a list, its first the main one - "profession" and "location" are always
    the main one of "professions" and "locations"."""

    def test_the_users_list_and_the_agents_one_after_it(self) -> None:
        mei = self.store.add("Mei Tan", by="user", professions=["professor", "founder"],
                             locations=["Lisbon", "Beijing"])
        self.assertEqual((mei["profession"], mei["professions"]), ("professor",
                                                                   ["professor", "founder"]))
        self.assertEqual((mei["location"], mei["locations"]), ("Lisbon",
                                                               ["Lisbon", "Beijing"]))
        # The agent finds another: on a contact, the main one now - the
        # user's kept after it.
        found = self.store.edit(mei["id"], by="agent", profession="advisor",
                                location="Shanghai")
        self.assertEqual(found["professions"], ["advisor", "professor", "founder"])
        self.assertEqual(found["profession"], "advisor")
        self.assertEqual(found["locations"], ["Shanghai", "Lisbon", "Beijing"])
        # The user makes another the main one.
        mine = self.store.edit(mei["id"], by="user", professions=["founder", "professor"])
        self.assertEqual(mine["profession"], "founder")
        # Found by any of them.
        self.assertEqual([one["id"] for one in self.store.search("Beijing")], [mei["id"]])

    def test_merged_both_are_kept(self) -> None:
        keep = self.store.add("Mei Tan", by="user", profession="professor", location="Lisbon")
        other = self.store.add("谭梅", by="agent", profession="founder", location="Beijing")
        said = self.store.merge_preview(keep["id"], other["id"])
        self.assertEqual((said["professions"], said["locations"]), (["founder"], ["Beijing"]))
        kept = self.store.merge(keep["id"], other["id"], by="user")
        self.assertEqual(kept["professions"], ["professor", "founder"])
        self.assertEqual(kept["locations"], ["Lisbon", "Beijing"])
        self.assertEqual((kept["profession"], kept["location"]), ("professor", "Lisbon"))

    def test_people_from_before_have_theirs_as_a_list(self) -> None:
        old = self.store.add("Ana", by="user", profession="doctor", location="Lisbon")
        self.app.db.execute("UPDATE connection_people SET professions = '[]', "
                            "locations = '' WHERE id = ?", (old["id"],))
        self.store.ensure()
        again = self.store.get(old["id"])
        self.assertEqual((again["professions"], again["locations"]), (["doctor"], ["Lisbon"]))


class MergingIsPreviewedTests(_Base):

    def test_what_would_come_over_then_it_does(self) -> None:
        keep = self.store.add("Mei Tan", by="user", relationship="mentor", tags=["thesis"])
        other = self.store.add("谭梅", by="agent", aliases=["May"], org="UCLA",
                               relationship="colleague", tags=["thesis", "ml"])
        self.store.add_account(other["id"], "wechat", "tanmei88")
        for n in range(7):
            self.store.add_activity(other["id"], f"thing {n}", f"2026-10-0{n + 1}")
        said = self.store.merge_preview(keep["id"], other["id"])
        self.assertEqual([one["handle"] for one in said["accounts"]], ["tanmei88"])
        self.assertEqual((said["activity_count"], len(said["activity"])), (7, 5))
        self.assertEqual(said["names"], ["谭梅", "May"])
        self.assertEqual(said["tags"], ["ml"])
        # Only what is empty here is filled: the relationship the user set stays.
        self.assertEqual(said["filled"], {"org": "UCLA"})
        self.assertIsNotNone(self.store.get(other["id"]), "a preview changes nothing")
        kept = self.store.merge(keep["id"], other["id"], by="user")
        self.assertEqual((kept["org"], kept["relationship"]), ("UCLA", "mentor"))
        self.assertEqual(self.store.actions("user")[0]["after"]["filled"], {"org": "UCLA"})


PNG = bytes([0x89]) + b"PNG" + bytes([13, 10, 26, 10]) + b"0" * 64


class PicturesTests(_Base):
    """A contact's picture from a public profile of theirs, or initials."""

    def test_where_it_is_looked_for(self) -> None:
        from personalized_agent.heartbeat.connections import avatars
        said = avatars.candidates([
            {"platform": "linkedin", "url": "https://www.linkedin.com/in/ana"},
            {"platform": "GitHub", "handle": "ana-r"},
            {"platform": "", "url": "https://github.com/anar/"}])
        self.assertEqual(said[:2], [("image", "https://github.com/ana-r.png?size=200"),
                                    ("image", "https://github.com/anar.png?size=200")])
        self.assertEqual(said[2], ("page", "https://www.linkedin.com/in/ana"))
        self.assertEqual(avatars.candidates([{"platform": "wechat", "handle": "x"}]), [])
        page = ('<meta content="/me.jpg" property="og:image">'
                '<meta name="twitter:image" content="https://cdn.x/t.png">')
        self.assertEqual(avatars.page_picture(page, "https://ana.example/about"),
                         "https://ana.example/me.jpg")
        self.assertIsNone(avatars.page_picture('<meta property="og:image" '
                                               'content="javascript:alert(1)">', "https://a/"))

    def test_found_kept_served_and_kept_through_a_merge(self) -> None:
        from personalized_agent.api.routes import build_routes
        from personalized_agent.heartbeat.connections import avatars
        ana = self.store.add("Ana", by="user")
        self.store.add_account(ana["id"], "linkedin", url="https://linkedin.com/in/ana")
        self.store.add_account(ana["id"], "github", "ana")
        asked = []

        def get(url):
            asked.append(url)
            if "github" in url:
                raise OSError("unreachable")
            if url == "https://linkedin.com/in/ana":
                return b'<meta property="og:image" content="https://img.example/a.png">',                     "text/html; charset=utf-8"
            return PNG, "image/png"

        said = avatars.fetch_avatar(self.store, ana["id"], get=get)
        self.assertTrue(said["ok"], said)
        self.assertEqual(asked, ["https://github.com/ana.png?size=200",
                                 "https://linkedin.com/in/ana", "https://img.example/a.png"])
        person = self.store.get(ana["id"])
        self.assertEqual(person["avatar_from"], "https://img.example/a.png")
        self.assertEqual(self.store.avatar_path(person).read_bytes(), PNG)
        routes = build_routes(self.app)
        served = routes[("GET", "/api/connections/avatar")](_Request({"id": ana["id"]}))
        self.assertEqual((served.body, served.content_type), (PNG, "image/png"))
        # Looked for once a day, not again at once.
        self.assertEqual(avatars.wanting(self.store), [])
        # Kept by the one a merge keeps, when it had none.
        other = self.store.add("Ana Ruiz", by="user")
        kept = self.store.merge(other["id"], ana["id"])
        self.assertTrue(self.store.avatar_path(kept))

    def test_not_an_image_is_not_kept(self) -> None:
        from personalized_agent.heartbeat.connections import avatars
        bo = self.store.add("Bo", by="user")
        self.store.add_account(bo["id"], "github", "bo")
        said = avatars.fetch_avatar(self.store, bo["id"],
                                    get=lambda url: (b"<html>", "text/html"))
        self.assertFalse(said["ok"])
        self.assertIn("not an image", said["error"])
        self.assertIsNone(self.store.avatar_path(self.store.get(bo["id"])))


class MovingAnAccountTests(_Base):

    def test_an_account_is_moved_to_the_person_it_belongs_to(self) -> None:
        from personalized_agent.api.routes import build_routes
        wrong = self.store.add("Mei Tan", by="agent")
        right = self.store.add("Wei Zhang", by="user")
        account = self.store.add_account(wrong["id"], "github", "weiz")
        routes = build_routes(self.app)
        moved = routes[("POST", "/api/connections/person")](_Request({
            "action": "move_account", "id": right["id"], "account": account["id"],
            "reason": "that GitHub is Wei Zhang's"}))
        self.assertEqual([one["handle"] for one in moved["accounts"]], ["weiz"])
        self.assertEqual(self.store.accounts(wrong["id"]), [])
        lesson = self.store.actions("user")[0]
        self.assertEqual(lesson["action"], "move an account")
        self.assertEqual((lesson["before"]["from"], lesson["after"]["to"]),
                         ("Mei Tan", "Wei Zhang"))
        self.assertIn("the account GitHub weiz moved from Mei Tan to Wei Zhang",
                      self.store.changes_text())
        self.assertIn("that GitHub is Wei Zhang's", self.store.changes_text())
        from personalized_agent.api.errors import ApiError
        with self.assertRaises(ApiError):
            routes[("POST", "/api/connections/person")](_Request({
                "action": "move_account", "id": right["id"], "account": "cacc_none"}))


class TheAgentFillsInTheirPublicProfilesTests(_Base):
    """A contact's public profiles: the agent may fill them in from the web -
    the user's own go to their inbox, and one the user took off stays off."""

    def test_a_profile_found_is_added_once_as_the_agents(self) -> None:
        ana = self.store.add("Ana Ruiz", by="user", org="Acme")
        self.assertTrue(self.store.found_profile(
            ana["id"], "https://www.linkedin.com/in/ana-ruiz", why="links to her Acme page"))
        self.assertFalse(self.store.found_profile(
            ana["id"], "https://linkedin.com/in/ana-ruiz/"), "once")
        self.assertFalse(self.store.found_profile(ana["id"], "not a link"))
        accounts = self.store.accounts(ana["id"])
        self.assertEqual([(one["platform"], one["source"]) for one in accounts],
                         [("LinkedIn", "found on the public web")])
        # Recorded as the agent's: not one of the user's lessons.
        self.assertEqual([one["action"] for one in self.store.actions("agent")],
                         ["add a profile"])
        self.assertNotIn("add a profile", [one["action"] for one in self.store.actions("user")])

    def test_one_the_user_took_off_is_not_added_back(self) -> None:
        ana = self.store.add("Ana Ruiz", by="user")
        account = self.store.add_account(ana["id"], "GitHub", "", "https://github.com/ana")
        self.store.remove_profile(ana["id"], account["id"], by="user", reason="not hers")
        self.assertFalse(self.store.found_profile(ana["id"], "https://github.com/ana"))
        self.assertEqual(self.store.accounts(ana["id"]), [])

    def test_not_the_users_own(self) -> None:
        me = self.store.me()
        self.assertFalse(self.store.found_profile(me["id"], "https://github.com/me-myself"))

class StepTwoTests(_Base):
    """The agent heartbeat's step 2: the people in a window."""

    def test_new_and_known_people_and_their_activity(self) -> None:
        known = self.store.add("Ana Ruiz", by="user", relationship="colleague")
        self.store.add_account(known["id"], "linkedin", url="https://www.linkedin.com/in/anaruiz/")
        said = people_step.apply(self.store, [
            {"person_id": None, "name": "Ana R.",
             "accounts": [{"platform": "linkedin", "url": "https://linkedin.com/in/anaruiz"}],
             "relationship": "friend", "org": "Acme",
             "activity": [{"at": "2026-10-11T09:00:00+01:00", "what": "Shared the Q4 plan",
                           "evidence": ["event_1"]}]},
            {"name": "Bo Chen", "relationship": "recruiter",
             "activity": [{"at": "2026-10-11T10:00:00+01:00", "what": "Asked for a call"}]}])
        self.assertTrue(all(one["ok"] for one in said), said)
        ana = self.store.get(known["id"])
        # On a contact, what the agent saw may replace what the user set.
        self.assertEqual(ana["relationship"], "friend")
        self.assertIn("colleague", ana["relationships"])
        self.assertEqual(ana["org"], "Acme")
        self.assertIn("Ana R.", ana["aliases"])
        # NO ACTIVITY WRITTEN ANY MORE (the user, 2026-11-25): what they did is with the states.
        self.assertEqual(self.store.activity(known["id"]), [])
        bo = self.store.find("Bo Chen")
        self.assertEqual((bo["relationship"], bo["added_by"]), ("recruiter", "agent"))

    def test_one_the_user_deleted_comes_back_only_with_strong_newer_evidence(self) -> None:
        gone = self.store.add("Old Friend", by="user")
        self.store.delete(gone["id"], by="user", reason="we lost touch")
        refused = people_step.apply(self.store, [{"person_id": gone["id"], "name": "Old Friend",
                                                  "activity": [{"what": "liked a post"}]}])
        self.assertFalse(refused[0]["ok"])
        self.assertTrue(self.store.get(gone["id"])["deleted"])
        back = people_step.apply(self.store, [{
            "name": "Old Friend", "add_back_because": "They are co-authoring the user's "
            "paper now: three emails this week and a meeting set for Friday.",
            "activity": [{"what": "Set a meeting for Friday"}]}])
        self.assertTrue(back[0]["ok"], back)
        self.assertFalse(self.store.get(gone["id"])["deleted"])
        action = self.store.actions("agent")[0]
        self.assertEqual(action["action"], "add back")
        self.assertIn("co-authoring", action["reason"])

    def test_its_context_lists_the_known_the_deleted_and_what_the_user_set_no_lessons(self) -> None:
        self.store.add("Ana Ruiz", by="user", relationship="colleague", org="Acme")
        gone = self.store.add("Spam Bot", by="agent")
        self.store.delete(gone["id"], by="user", reason="a newsletter, not a person")
        bo = self.store.add("Bo Lind", by="agent", relationship="acquaintance")
        self.store.edit(bo["id"], by="user", relationships=["colleague"], reason="we work together")
        from unittest import mock
        asked = []
        with mock.patch.object(self.app.lesson_retriever, "text",
                               side_effect=lambda *a, **k: asked.append(a) or ""):
            said = people_step.context(self.store, "an email from Ana Ruiz about the plan, "
                                                   "another newsletter from Spam Bot, and Bo "
                                                   "Lind in copy")
        self.assertIn("Ana Ruiz · relationships: colleague · organisations: Acme · "
                      "added by the user", said)
        self.assertIn("DELETED by the user on", said)
        self.assertIn("a newsletter, not a person", said)
        # What the user set themselves, as data on the contact (the user, 2026-11-22).
        self.assertIn("added by the agent, changed by the user (relationships)", said)
        # NO LESSONS (the user, 2026-11-22): none looked for, none given.
        self.assertNotIn("LESSONS", said)
        self.assertEqual(asked, [])
        self.assertFalse(hasattr(self.store, "lessons_text"))

    def test_a_name_in_the_news_is_not_a_contact(self) -> None:
        """What counts is the context: someone the user deals with - not a
        name they read about, nor the author of what they read."""
        said = " ".join(people_step.INSTRUCTION.split())
        for rule in ("A NAME ON THE SCREEN IS NOT A CONTACT", "DEALS WITH THEM",
                     "in the news", "the author of what they read",
                     "In doubt, leave them out"):
            self.assertIn(rule, said)
        self.assertNotIn("the author of a post they read. Not", said)

    def test_it_is_step_two_of_the_heartbeat(self) -> None:
        from personalized_agent.heartbeat.checklist.store import STEPS
        from personalized_agent.heartbeat.core.heartbeat import (GATHERS_FOR_ITSELF,
                                                                 PAUSED_STEPS, STEP_PROMPTS)
        # What runs: who the user is stays kept, and paused; the notifications step paused too since 2026-12-03 (a
        # thing's notifications are set by the work step).
        self.assertEqual([one.id for one in STEPS if one.id not in PAUSED_STEPS],
                         ["step_state", "step_people"])
        self.assertIn("step_people", GATHERS_FOR_ITSELF)
        self.assertIn("KEEP THE USER'S CONTACTS FROM THE PEOPLE IN THE STATES",
                      STEP_PROMPTS["step_people"]["instruction"])
        self.assertIn("add_back_because", STEP_PROMPTS["step_people"]["returns"])

    def test_a_whole_review_writes_the_people(self) -> None:
        from datetime import timedelta
        from personalized_agent.common.events.models import ListenerEvent, utcnow
        self.store.add("Ana Ruiz", by="user", relationship="colleague")
        self.app.raw_store.add_event(ListenerEvent(
            event_type="screen.text", source="screen", timestamp=utcnow() - timedelta(minutes=3),
            application="chrome.exe", data={"text": "Email from Ana Ruiz: the Q4 plan"}))
        prompts = []

        class _Models:
            def invoke(self, request, *a, **k):
                prompts.append(json.dumps([m.get("content") for m in request.messages],
                                          ensure_ascii=False, default=str))
                return SimpleNamespace(text=json.dumps({
                    "states": [], "notifications": [],
                    "people": [{"name": "Ana Ruiz", "recent": "Sent the Q4 plan."}]}),
                    tool_calls=[], usage=None, model="m", provider="p", raw_content="")

            def resolve(self, *a, **k):
                return SimpleNamespace(to_dict=lambda: {})

            def check_availability(self, *a, **k):
                return SimpleNamespace(available=True, to_dict=lambda: {}, state=None)

        self.app.heartbeat.models = _Models()
        report = self.app.heartbeat.run_once(trigger="manual_debug")
        self.assertEqual(report["people_written"][0]["name"], "Ana Ruiz", report.get("error"))
        self.assertTrue(any("THE USER'S CONTACTS" in one and "Ana Ruiz" in one
                            for one in prompts))
        ana = self.store.find("Ana Ruiz")
        # Her two lines, not activity (the user, 2026-11-25).
        self.assertEqual(self.store.get(ana["id"])["recent"], "Sent the Q4 plan.")
        self.assertEqual(self.store.activity(ana["id"]), [])

    def test_a_review_gives_in_full_those_its_states_name_and_looks_up_the_rest(self) -> None:
        """THE CONTACTS THE WINDOW IS ABOUT IN FULL, THE REST BY NAME (the user, 2026-11-24): one
        named only in step one's state is given whole; one not named is in the index, and the
        step looks them up by a name of theirs and gets them whole, with their id."""
        from datetime import timedelta
        from personalized_agent.common.events.models import ListenerEvent, utcnow
        orla = self.store.add("Orla Fenwick", by="user", relationship="colleague",
                              org="Quince Labs")
        tove = self.store.add("Tove Marsh", by="agent", aliases=["T. Marsh"], org="Pear Co")
        self.app.raw_store.add_event(ListenerEvent(
            event_type="screen.text", source="screen", timestamp=utcnow() - timedelta(minutes=3),
            application="Code.exe", data={"text": "The orchard survey, row four"}))
        people_asked = []

        class _Models:
            def invoke(self, request, *a, **k):
                if request.task == "heartbeat:step_state":
                    text = json.dumps({"states": [{"title": "Counting trees with Orla Fenwick",
                                                   "detail": "the orchard survey"}]})
                    return SimpleNamespace(text=text, tool_calls=[], usage=None, model="m",
                                           provider="p", raw_content=text)
                if request.task == "heartbeat:step_people":
                    people_asked.append(request)
                    if len(people_asked) == 1:
                        return SimpleNamespace(
                            text="Who is T. Marsh?", usage=None, model="m", provider="p",
                            raw_content="Who is T. Marsh?", tool_calls=[ToolCall(
                                "call_1", "look_up_contacts", {"names": ["T. Marsh"]})])
                text = json.dumps({"people": [], "notifications": []})
                return SimpleNamespace(text=text, tool_calls=[], usage=None, model="m",
                                       provider="p", raw_content=text)

            def resolve(self, *a, **k):
                return SimpleNamespace(to_dict=lambda: {})

            def check_availability(self, *a, **k):
                return SimpleNamespace(available=True, to_dict=lambda: {}, state=None)

        self.app.heartbeat.models = _Models()
        self.app.heartbeat.run_once(trigger="manual_debug")
        self.assertEqual(len(people_asked), 2, "it looked someone up, then answered")
        first = people_asked[0].messages[0]["content"]
        self.assertIn(f"[{orla['id']}] Orla Fenwick", first, "named in the state: in full")
        self.assertIn("Quince Labs", first)
        self.assertNotIn(tove["id"], first)
        self.assertIn("Tove Marsh (T. Marsh)", first[first.index("THE INDEX"):])
        self.assertIn("look_up_contacts", [one.name for one in people_asked[0].tools])
        looked = json.dumps(people_asked[1].messages[-1]["content"], ensure_ascii=False)
        self.assertIn(f"[{tove['id']}] Tove Marsh", looked)
        self.assertIn("Pear Co", looked)


class _Grouper:
    """The model of the Connections step: the names' tidy, then the wordings' grouping - each new wording filed."""

    def __init__(self, files=None, md_edits=None):
        self.files, self.md_edits, self.asked = files or {}, md_edits or [], []

    def invoke(self, request, role=""):
        self.asked.append(request)
        text = request.messages[0]["content"]
        if "ONE THING WRITTEN DIFFERENTLY" in text:
            return ModelResponse(text='{"groups": []}', usage=ModelUsage(5, 5))
        return ModelResponse(text=json.dumps({**self.files, "md_edits": self.md_edits}), usage=ModelUsage(5, 5))


class TheRoundTests(_Base):
    """THE CONNECTIONS STEP (the user, 2026-12-04): the names tidied, then what the contacts know and their tags
    filed under categories - only the new wordings, beside the categories so far; nothing on the web."""

    def _notes(self):
        from personalized_agent.common.step_notes import StepNotes, steps_root
        return StepNotes("connections", steps_root(self.app.paths.data_dir))

    def test_new_wordings_filed_under_categories_and_its_own_md_written(self) -> None:
        ana = self.store.add("Ana Ruiz", by="user", tags=["ML", "WeChat group"])
        bo = self.store.add("Bo Lind", by="user", tags=["machine learning"])
        self.store.know(ana["id"], [{"what": "DNS setup", "evidence": ["ev_1"]}])
        models = _Grouper({"knows": {"web hosting": ["DNS setup"]},
                           "tags": {"machine learning": ["ML", "machine learning"], "WeChat group": ["WeChat group"],
                                    "made up": ["Never given"]}},
                          [{"old": "", "new": "- Short forms go with their full name (ML -> machine learning).",
                            "why": "ML and machine learning were one"}])
        round_ = ConnectionsRound(self.store, models, self.app.db)
        round_.notes = self._notes
        said = round_.run()
        self.assertTrue(said["whole"])
        self.assertEqual(said["grouped"], {"calls": 1, "knows": 1, "tags": 3})
        asked = models.asked[-1].messages[0]["content"]
        self.assertIn("- ML (1)", asked)
        self.assertIn("- DNS setup (1)", asked)
        self.assertEqual(sorted(self.store.wordings_of("tag", "Machine Learning")), ["ML", "machine learning"])
        self.assertEqual(self.store.category_of("knows", "dns setup"), "web hosting")
        self.assertEqual(self.store.wordings_of("tag", "made up"), [], "a wording not asked is not filed")
        self.assertIn("Short forms go with their full name", self._notes().md())
        # Nothing new since: no call; a new wording: only it, beside the categories so far.
        calls = len(models.asked)
        self.assertEqual(round_._group({"calls": 0, "tokens_in": 0, "tokens_out": 0}, lambda: True)["calls"], 0)
        self.assertEqual(len(models.asked), calls)
        self.store.edit(bo["id"], by="user", tags=["machine learning", "deep learning"])
        round_._group({"calls": 0, "tokens_in": 0, "tokens_out": 0}, lambda: True)
        asked = models.asked[-1].messages[0]["content"]
        self.assertIn("- deep learning (1)", asked)
        self.assertIn("- machine learning (2)", asked[:asked.index("THE NEW WORDINGS")])
        self.assertNotIn("- ML (1)", asked)

    def test_with_connections_off_no_model_is_asked(self) -> None:
        self.store.add("Ana Ruiz", by="user", tags=["ML"])
        models = _Grouper()
        round_ = ConnectionsRound(self.store, models, self.app.db)
        round_.people_on = lambda: False
        self.assertEqual(round_.run()["skipped"], "Connections is off")
        self.assertEqual(models.asked, [])

    def test_a_whole_round_is_when_it_last_ran(self) -> None:
        from personalized_agent.heartbeat.connections.schedule import LAST_ROUND
        round_ = ConnectionsRound(self.store, _Grouper(), self.app.db)
        self.assertEqual(self.store.meta(LAST_ROUND), "")
        self.assertTrue(round_.start())
        round_.wait(20)
        self.assertTrue(self.store.meta(LAST_ROUND))
        self.assertEqual((round_.progress["running"], round_.progress["stage"]), (False, "done"))
        # One stopped before its end is not.
        self.store.meta(LAST_ROUND, "before")
        round_._run(lambda: False)
        self.assertEqual(self.store.meta(LAST_ROUND), "before")
        self.assertEqual(round_.progress["stage"], "stopped")

    def test_only_a_runaway_is_ended(self) -> None:
        from personalized_agent.heartbeat.connections import round as round_module
        round_ = ConnectionsRound(self.store, None, self.app.db)
        used = {"calls": 0, "tokens_in": 0, "tokens_out": 0}
        self.assertTrue(round_._room(used))
        used["calls"] = round_module.RUNAWAY_CALLS
        self.assertFalse(round_._room(used))

    def test_the_old_web_stages_are_gone(self) -> None:
        from personalized_agent.heartbeat.connections import round as round_module
        for gone in ("SYSTEM", "PLAN", "MY_SYSTEM", "SUMMARISE", "work_context", "FOLD_FAILED"):
            self.assertFalse(hasattr(round_module, gone), gone)
        for gone in ("_look_me_up", "_fold_lessons", "_tool", "_loop"):
            self.assertFalse(hasattr(ConnectionsRound, gone), gone)


class TheContactsClockTests(_Base):
    """ITS OWN CLOCK (the user, 2026-11-22): at the times of day set, while Connections is on;
    the Newspaper's times carried over once."""

    def _now(self, hour=9):
        from datetime import datetime
        return datetime.now().astimezone().replace(hour=hour, minute=0, second=0, microsecond=0)

    def test_due_at_its_times_once_while_connections_is_on(self) -> None:
        from unittest import mock
        from personalized_agent.heartbeat.connections.schedule import LAST_ROUND
        clock = self.app.connections_clock
        with mock.patch.object(self.app.connections_round, "start", return_value=True) as start:
            # Once a day by default (2026-11-22); no time set: nothing by itself.
            self.assertEqual(clock.times(), ["08:00"])
            self.app.config.set("connections_times", "")
            self.assertFalse(clock.look(self._now()))
            self.app.config.set("connections_times", "08:00, 18:30")
            self.assertEqual(clock.times(), ["08:00", "18:30"])
            self.app.config.set("module_connections_enabled", False)
            self.assertFalse(clock.look(self._now()), "Connections off")
            self.app.config.set("module_connections_enabled", True)
            self.assertTrue(clock.look(self._now()))
            self.assertFalse(clock.look(self._now()), "not twice for one time")
            self.assertEqual(start.call_count, 1)
        # A round since the time: not due; the time before it: due.
        fresh = type(clock)(self.app.config, self.app.connections_round, self.store)
        self.store.meta(LAST_ROUND, self._now(8).replace(minute=30).isoformat())
        self.assertFalse(fresh.due(self._now()))
        self.store.meta(LAST_ROUND, self._now(7).isoformat())
        self.assertTrue(fresh.due(self._now()))
        status = fresh.status()
        self.assertEqual(status["times"], ["08:00", "18:30"])
        self.assertEqual(set(status), {"times", "time_zone", "next"})
        self.assertTrue(status["next"])

    def test_the_newspapers_times_carried_over_once_where_it_made_issues(self) -> None:
        from personalized_agent.heartbeat.connections.schedule import CARRIED, LAST_ROUND, carry_over
        config = self.app.config
        config.set(CARRIED, False, internal=True)
        config.set("connections_times", "", internal=True)
        config.set("recommend_times", "07:30", internal=True)
        config.set("recommend_auto_on", True, internal=True)
        self.app.db.execute("CREATE TABLE IF NOT EXISTS connection_briefings (id TEXT, at TEXT)")
        self.app.db.execute("INSERT INTO connection_briefings (id, at) VALUES ('i1', "
                            "'2026-11-21T07:30:00+00:00')")
        self.store.meta(LAST_ROUND, "")
        carry_over(config, self.store)
        self.assertEqual(config.get("connections_times"), "07:30")
        self.assertEqual(self.store.meta(LAST_ROUND), "2026-11-21T07:30:00+00:00",
                         "the last issue counts as the last round")
        # Once: a change of the user's afterwards stays.
        config.set("connections_times", "")
        carry_over(config, self.store)
        self.assertEqual(config.get("connections_times"), "")
        # Its switch off, it made no issues by itself: no times are carried.
        config.set(CARRIED, False, internal=True)
        config.set("recommend_auto_on", False, internal=True)
        carry_over(config, self.store)
        self.assertEqual(config.get("connections_times"), "")


class TheRoutesTests(_Base):

    def setUp(self) -> None:
        super().setUp()
        from personalized_agent.api.routes import build_routes
        self.routes = build_routes(self.app)

    def _post(self, path, body):
        return self.routes[("POST", path)](_Request(body))

    def _get(self, path, body=None):
        return self.routes[("GET", path)](_Request(body or {}))

    def test_several_jobs_and_places_through_the_panel(self) -> None:
        made = self._post("/api/connections/person", {"action": "add", "name": "Bo",
                                                       "profession": "teacher"})
        self._post("/api/connections/person", {
            "action": "edit", "id": made["id"], "professions": ["writer", "teacher"],
            "locations": ["Boston", "Lisbon"]})
        whole = self._get("/api/connections/person", {"id": made["id"]})
        self.assertEqual((whole["professions"], whole["profession"]),
                         (["writer", "teacher"], "writer"))
        self.assertEqual((whole["locations"], whole["location"]),
                         (["Boston", "Lisbon"], "Boston"))

    def test_the_users_changes_through_the_panel(self) -> None:
        from personalized_agent.api.errors import ApiError
        made = self._post("/api/connections/person", {"action": "add", "name": "Ana",
                                                       "relationship": "friend",
                                                       "reason": "from the climbing gym"})
        self._post("/api/connections/person", {"action": "edit", "id": made["id"],
                                               "org": "Acme", "reason": "new job"})
        listed = self._get("/api/connections")
        self.assertEqual([one["name"] for one in listed["people"]], ["Ana"])
        self.assertEqual(listed["lessons"]["kept"], 2)
        self.assertIn("friend", listed["relationships"])
        whole = self._get("/api/connections/person", {"id": made["id"]})
        self.assertEqual(whole["actions"][0]["reason"], "new job")
        self._post("/api/connections/person", {"action": "delete", "id": made["id"],
                                               "reason": "moved away"})
        lessons = self._get("/api/connections/lessons")
        self.assertEqual(lessons["deleted"][0]["deleted_reason"], "moved away")
        self._post("/api/connections/person", {"action": "restore", "id": made["id"]})
        self.assertEqual(len(self._get("/api/connections")["people"]), 1)
        # THE NEWSPAPER TAKEN OUT (2026-11-22): no issue with the contacts, and its routes gone;
        # the round's progress and its own clock instead.
        self.assertNotIn("briefing", listed)
        self.assertEqual(set(listed["schedule"]), {"times", "time_zone", "next"})
        self.assertIn("running", listed["progress"])
        for gone in (("GET", "/api/connections/briefing"), ("GET", "/api/connections/briefing/picture"),
                     ("POST", "/api/connections/cancel"), ("POST", "/api/recommend/feedback"),
                     ("GET", "/api/reading"), ("POST", "/api/reading/run")):
            self.assertNotIn(gone, self.routes)
        # A profile of the user's own is their Agents Society account's (2026-11-12): not
        # added from here - and never among the contacts.
        with self.assertRaises(ApiError):
            self._post("/api/connections/source", {"url": "https://github.com/me-myself"})
        listed = self._get("/api/connections")
        self.assertEqual(listed["me"]["accounts"], [])
        self.assertEqual([one["name"] for one in listed["people"]], ["Ana"])
        with self.assertRaises(ApiError):
            self._post("/api/connections/source", {"url": "file:///etc/passwd"})
        with self.assertRaises(ApiError):
            self._post("/api/connections/person", {"action": "edit", "id": "person_none"})


def _route(app, method, path, body):
    from personalized_agent.api.routes import build_routes
    return build_routes(app)[(method, path)](_Request(body))


class YourOwnProfileTests(_Base):

    def test_you_are_one_profile_never_among_the_contacts(self) -> None:
        me = self.store.me()
        self.assertTrue(me["is_self"])
        self.assertEqual(self.store.me()["id"], me["id"], "only one is yours")
        ana = self.store.add("Ana", by="user")
        self.assertEqual([one["id"] for one in self.store.people()], [ana["id"]])
        self.assertNotIn(me["id"], [one["id"] for one in self.store.search("")])
        # Step 2 never writes the user from their screen - not even by an
        # account of theirs it saw.
        self.store.add_profile(me["id"], "https://github.com/me-myself", by=self.store.SOCIETY)
        said = people_step.apply(self.store, [{
            "name": "Someone", "accounts": [{"url": "https://github.com/me-myself"}],
            "activity": [{"at": "2026-10-11", "what": "Typed an email"}]}])
        self.assertEqual(said[0]["error"], "the user themselves")
        self.assertEqual(self.store.me()["activity"], [])

    def test_a_second_you_is_folded_into_the_first(self) -> None:
        me = self.store.me()
        self.store.add_profile(me["id"], "https://me.example", by=self.store.SOCIETY)
        self.app.db.execute(
            "INSERT INTO connection_people (id, name, org, created_at, updated_at, is_self) "
            "VALUES ('person_other_me', 'Robin H', 'Northfield University', '2099-01-01', '2099-01-01', 1)")
        self.store.add_account("person_other_me", "GitHub", "", "https://github.com/me2")
        one = self.store.me()
        self.assertEqual(one["id"], me["id"])
        self.assertEqual((one["name"], one["org"]), ("Robin H", "Northfield University"))
        self.assertEqual(sorted(a["url"] for a in one["accounts"]),
                         ["https://github.com/me2", "https://me.example"])
        self.assertIsNone(self.store.get("person_other_me"))

    def test_several_profiles_when_adding_and_each_one_a_lesson(self) -> None:
        made = self._post("/api/connections/person", {
            "action": "add", "name": "Bo", "profiles": [
                {"url": "https://github.com/bo"}, "https://www.linkedin.com/in/bo", ""]})
        self.assertEqual(sorted(one["platform"] for one in made["accounts"]),
                         ["GitHub", "LinkedIn"])
        gone = made["accounts"][0]
        after = self._post("/api/connections/person", {
            "action": "remove_profile", "id": made["id"], "account": gone["id"],
            "reason": "not his"})
        self.assertEqual(len(after["accounts"]), 1)
        kinds = [one["action"] for one in self.store.actions("user", 10)]
        self.assertIn("add a profile", kinds)
        self.assertIn("remove a profile", kinds)
        self.assertIn("not his", self.store.changes_text())

    def _post(self, path, body):
        return _route(self.app, "POST", path, body)

    def test_your_own_profile_is_myself_and_no_lesson(self) -> None:
        """Changes to the user's own profile - found by the agent and checked
        by them, or made by them - are kept, never lessons; and who they are
        to themselves is "myself", whoever tries to change it."""
        me = self.store.me()
        self.assertEqual((me["relationship"], me["relationships"]), ("myself", ["myself"]))
        self.assertIsNone(self.store.propose_for_me({"field": "name", "value": "Robin Hale"},
                                                    "the page"), "nothing asked: the account's")
        self.store.edit(me["id"], by=self.store.SOCIETY, reason="from your account",
                        name="Robin Hale", role="PhD student", relationship="friend")
        self.store.edit(me["id"], by="agent", relationships=["colleague"])
        me = self.store.me()
        self.assertEqual((me["name"], me["role"]), ("Robin Hale", "PhD student"))
        self.assertEqual(me["relationships"], ["myself"])
        mei = self.store.add("Mei Tan", by="user", reason="my advisor")
        self.assertEqual([one["person_id"] for one in self.store.actions("user")],
                         [mei["id"]])
        self.assertEqual([one["title"] for one in self.store.describe_lessons()["lessons"]],
                         ["Mei Tan"])
        self.assertNotIn("Robin Hale", self.store.changes_text())

    def test_nothing_of_yours_is_proposed_your_account_has_it(self) -> None:
        """Was: a change to the user's own details found on the web, waiting in their inbox.
        Since 2026-11-12 their details are their Society account's: none is proposed."""
        for change in ({"field": "name", "value": "Robin Hale"},
                       {"field": "add_profile", "url": "https://x.com/someone"},
                       {"field": "summary", "value": "x"}):
            self.assertIsNone(self.store.propose_for_me(change, "the page"))
        self.assertEqual(self.store.inbox(), [])
        self.assertEqual(self.store.me()["name"], "You")

    def test_pages_given_before_are_not_made_yours_without_asking(self) -> None:
        ana = self.store.add("Ana", by="user")
        self.app.db.execute("INSERT INTO connection_sources (id, url, label, person_id, "
                            "updated_at) VALUES ('s1', 'https://ana.example', '', ?, "
                            "'2026-01-02T00:00:00')", (ana["id"],))
        self.app.db.execute("INSERT INTO connection_sources (id, url, label, person_id, "
                            "updated_at) VALUES ('s2', 'https://who.example', 'a page', '', "
                            "'2026-01-03T00:00:00')")
        self.store.ensure()
        self.assertEqual([one["url"] for one in self.store.get(ana["id"], True)["accounts"]],
                         ["https://ana.example"])
        self.assertEqual(self.store.me()["accounts"], [], "nobody's page is not yours")
        # Nor asked about (2026-11-12): the user's own accounts are their Society account's.
        self.assertEqual(self.store.inbox(), [])
        self.assertEqual(self.store.sources(), [])


class _Tidies:
    """The model of the tidying step: says which names are one thing."""

    def __init__(self, groups):
        self.groups, self.asked = groups, []

    def invoke(self, request, role=""):
        self.asked.append(request)
        text = json.dumps(request.messages[0], ensure_ascii=False)
        if "ONE THING WRITTEN DIFFERENTLY" in text:
            return ModelResponse(text=json.dumps({"groups": self.groups}),
                                 usage=ModelUsage(5, 5))
        return ModelResponse(text='{"needs": [], "items": []}', usage=ModelUsage(1, 1))


class OneSpellingForEachThingTests(_Base):

    def test_labels_and_organisations_are_written_as_the_one_in_use(self) -> None:
        a = self.store.add("A", by="user", org="Northfield University")
        b = self.store.add("B", by="agent", org="northfield-university")
        self.assertEqual(self.store.get(b["id"])["org"], "Northfield University")
        self.store.add_account(a["id"], "twitter", "a", "")
        self.store.add_account(a["id"], "领英", "", "https://www.linkedin.com/in/a")
        self.assertEqual(sorted(one["platform"] for one in self.store.accounts(a["id"])),
                         ["LinkedIn", "X"])
        labels = [one["name"] for one in self.store.names_in_use("label")]
        self.assertEqual(labels[:2], ["LinkedIn", "X"], "in use first")
        self.assertIn("GitHub", labels, "the known platforms offered too")
        self.assertIn("Northfield University", self._get()["orgs"])
        self.assertIn("LinkedIn", self._get()["labels"])

    def _get(self):
        return _route(self.app, "GET", "/api/connections", {})

    def test_a_profile_added_with_its_label(self) -> None:
        a = self.store.add("A", by="user")
        said = _route(self.app, "POST", "/api/connections/person", {
            "action": "add_profile", "id": a["id"], "url": "https://a.example.org",
            "label": "homepage"})
        self.assertEqual(said["accounts"][0]["platform"], "Homepage")
        made = _route(self.app, "POST", "/api/connections/person", {
            "action": "add", "name": "B", "profiles": [
                {"url": "https://b.example.org", "label": "Blog"}]})
        self.assertEqual(made["accounts"][0]["platform"], "Blog")

    def test_the_round_merges_what_means_the_same_keeping_the_users_spelling(self) -> None:
        a = self.store.add("A", by="user", org="NFU")
        b = self.store.add("B", by="agent", org="Northfield University")
        c = self.store.add("C", by="agent", org="Harbor College")
        models = _Tidies([{"kind": "org", "keep": "Northfield University",
                           "same": ["NFU"]},
                          {"kind": "org", "keep": "Nowhere", "same": ["Unheard of"]}])
        round_ = ConnectionsRound(self.store, models, self.app.db)
        said = round_.run()
        # NFU was the user's: theirs is kept, for both.
        self.assertEqual([one["keep"] for one in said["tidied"]["merged"]], ["NFU"])
        self.assertEqual({self.store.get(one["id"])["org"] for one in (a, b)}, {"NFU"})
        self.assertEqual(self.store.get(c["id"])["org"], "Harbor College")
        # Learned: written so from now on.
        later = self.store.add("D", by="agent", org="Northfield University")
        self.assertEqual(later["org"], "NFU")
        # Nothing new since: not asked again.
        asked = len(models.asked)
        self.assertIn("skipped", round_._tidy_names(dict(calls=0, web=0, tokens_in=0,
                                                         tokens_out=0)))
        self.assertEqual(len(models.asked), asked)

    def test_you_cannot_be_deleted_or_merged_away(self) -> None:
        me = self.store.me()
        other = self.store.add("Other", by="user")
        with self.assertRaises(ValueError):
            self.store.delete(me["id"])
        with self.assertRaises(ValueError):
            self.store.merge(other["id"], me["id"])
        self.assertFalse(self.store.me()["deleted"])


class TimesTests(_Base):

    def test_each_record_keeps_when_it_was_found_and_written(self) -> None:
        ana = self.store.add("Ana", by="agent", org="Acme", found_at="2026-01-01T00:00:00")
        first = ana["field_times"]["org"]
        self.assertEqual(first["found_at"], "2026-01-01T00:00:00")
        # Said again later: found again; not changed.
        again = self.store.edit(ana["id"], by="agent", org="Acme",
                                found_at="2026-05-01T00:00:00")
        self.assertEqual(again["field_times"]["org"]["found_at"], "2026-05-01T00:00:00")
        self.assertEqual(again["field_times"]["org"]["updated_at"], first["updated_at"])
        # An older sighting does not move it back.
        older = self.store.edit(ana["id"], by="agent", org="Acme",
                                found_at="2026-02-01T00:00:00")
        self.assertEqual(older["field_times"]["org"]["found_at"], "2026-05-01T00:00:00")
        changed = self.store.edit(ana["id"], by="agent", org="Globex")
        self.assertGreaterEqual(changed["field_times"]["org"]["updated_at"], first["updated_at"])
        self.assertEqual(changed["field_times"]["org"]["by"], "agent")
        # An account and an activity: found, and written.
        account = self.store.add_account(ana["id"], "GitHub", "", "https://github.com/ana",
                                         found_at="2026-03-01T00:00:00")
        self.assertEqual(account["found_at"], "2026-03-01T00:00:00")
        self.store.add_account(ana["id"], "GitHub", "", "https://github.com/ana",
                               found_at="2026-06-01T00:00:00")
        self.assertEqual(self.store.accounts(ana["id"])[0]["found_at"], "2026-06-01T00:00:00")
        self.store.add_activity(ana["id"], "Moved", "", found_at="2026-04-01T00:00:00")
        one = self.store.activity(ana["id"])[0]
        self.assertEqual(one["at"], "2026-04-01T00:00:00", "undated: dated when found")
        self.assertEqual(one["found_at"], "2026-04-01T00:00:00")
        self.assertTrue(one["created_at"])


class ConnectionLessonsInTheLessonsTabTests(_Base):

    def test_listed_with_the_notification_lessons_and_deletable(self) -> None:
        ana = self.store.add("Ana", by="user", reason="gym")
        self.store.edit(ana["id"], by="user", org="Acme", reason="new job")
        self.store.delete(ana["id"], by="user", reason="moved away")
        kinds = _route(self.app, "GET", "/api/lessons", {})["kinds"]
        self.assertEqual([one["kind"] for one in kinds], ["notifications", "connections"])
        mine = kinds[1]
        self.assertEqual([one["did"] for one in mine["lessons"]],
                         ["deleted", "edited", "added"])
        self.assertTrue(mine["lessons"][0]["deleted_now"])
        self.assertEqual(mine["lessons"][1]["event"]["changes"],
                         [{"field": "org", "before": "", "after": "Acme"}])
        self.assertEqual(mine["lessons"][1]["event"]["user_said"], "new job")
        _route(self.app, "POST", "/api/lessons/delete",
               {"kind": "connections", "id": mine["lessons"][1]["id"]})
        self.assertNotIn("new job", self.store.changes_text())
        self.assertEqual(self.store.get(ana["id"])["org"], "Acme", "the change itself stands")


class InTheLessonsPackageTests(unittest.TestCase):

    def test_packed_and_loaded_on_another_computer(self) -> None:
        one, other = TemporaryAgent(), TemporaryAgent()
        try:
            store = one.app.connections
            ana = store.add("Ana Ruiz", by="user", relationship="colleague", reason="team")
            store.add_activity(ana["id"], "Sent the Q4 plan", "2026-10-11T09:00:00+01:00")
            store.add_source("https://github.com/ana", "Ana's GitHub")
            gone = store.add("Spam", by="agent")
            store.delete(gone["id"], by="user", reason="a bot")
            stats = one.app.lessons_package.package()
            report = other.app.lessons_package.load(stats["zip_path"])
            self.assertEqual(report["kinds"]["connection_person"]["added"], 2)
            here = other.app.connections
            loaded = here.get(ana["id"], with_details=True)
            self.assertEqual(loaded["relationship"], "colleague")
            self.assertEqual(loaded["activity"][0]["what"], "Sent the Q4 plan")
            self.assertTrue(here.get(gone["id"])["deleted"])
            self.assertIn("a bot", here.changes_text())
            self.assertEqual(here.sources()[0]["label"], "Ana's GitHub")
        finally:
            one.cleanup()
            other.cleanup()



class SeveralRelationshipsAndOrganisationsTests(_Base):
    """A person has several relationships and several organisations - each
    with their role there - the first of each the main one; and a job or
    profession. The user's lists are as they gave them; the agent adds to
    them, and moves the main one only when the user did not choose it."""

    def test_the_main_one_and_the_rest(self) -> None:
        ana = self.store.add("Ana", by="user", relationships=["colleague", "friend"],
                             affiliations=[{"org": "Acme", "role": "VP Finance"},
                                           {"org": "MIT", "role": "lecturer"}],
                             profession="accountant")
        self.assertEqual(ana["relationships"], ["colleague", "friend"])
        self.assertEqual(ana["relationship"], "colleague")
        self.assertEqual((ana["org"], ana["role"]), ("Acme", "VP Finance"))
        self.assertEqual([one["org"] for one in ana["affiliations"]], ["Acme", "MIT"])
        self.assertEqual(ana["profession"], "accountant")
        # The main one chosen again: the others kept after it.
        ana = self.store.edit(ana["id"], by="user", relationships=["friend", "colleague"],
                              affiliations=[ana["affiliations"][1], ana["affiliations"][0]])
        self.assertEqual((ana["relationship"], ana["org"], ana["role"]),
                         ("friend", "MIT", "lecturer"))
        # One relationship given alone is the main one; the rest stay.
        ana = self.store.edit(ana["id"], by="user", relationship="mentor")
        self.assertEqual(ana["relationships"], ["mentor", "colleague"])
        # Searched by any of them.
        self.assertEqual([one["id"] for one in self.store.search("lecturer")], [ana["id"]])
        self.assertEqual([one["id"] for one in self.store.search("", "colleague")], [ana["id"]])
        self.assertIn("Acme", [one["name"] for one in self.store.names_in_use("org")])
        self.assertIn("MIT", [one["name"] for one in self.store.names_in_use("org")])

    def test_on_a_contact_the_agents_find_comes_first(self) -> None:
        # Even over what the user chose: on a contact, the agent's newest
        # find is the main one, and what the user had is kept after it.
        ana = self.store.add("Ana", by="user", relationship="colleague", org="Acme")
        ana = self.store.edit(ana["id"], by="agent", relationships=["friend"],
                              affiliations=[{"org": "Globex", "role": "advisor"}],
                              role="VP Finance", profession="accountant")
        self.assertEqual(ana["relationships"], ["friend", "colleague"])
        self.assertEqual([one["org"] for one in ana["affiliations"]], ["Globex", "Acme"])
        self.assertEqual(ana["org"], "Globex")
        self.assertEqual(ana["profession"], "accountant")
        # Another organisation alone: the main one now.
        ana = self.store.edit(ana["id"], by="agent", org="Initech", role="CFO")
        self.assertEqual((ana["org"], ana["role"]), ("Initech", "CFO"))
        # One the user did not choose: the agent's first is the main one.
        bo = self.store.add("Bo", by="agent", relationship="classmate", org="Acme")
        bo = self.store.edit(bo["id"], by="agent", relationships=["colleague"],
                             affiliations=[{"org": "Globex", "role": "engineer"}])
        self.assertEqual(bo["relationships"], ["colleague", "classmate"])
        self.assertEqual((bo["org"], bo["role"]), ("Globex", "engineer"))
        self.assertEqual([one["org"] for one in bo["affiliations"]], ["Globex", "Acme"])

    def test_people_from_before_have_theirs_as_the_main_one(self) -> None:
        ana = self.store.add("Ana", by="user", relationship="friend", org="Acme", role="CFO")
        self.app.db.execute("UPDATE connection_people SET relationships = '[]', "
                            "affiliations = '[]' WHERE id = ?", (ana["id"],))
        ConnectionsStore(self.app.db)
        row = self.app.db.query_one("SELECT relationships, affiliations FROM connection_people "
                                    "WHERE id = ?", (ana["id"],))
        self.assertEqual(json.loads(row["relationships"]), ["friend"])
        self.assertEqual(json.loads(row["affiliations"]), [{"org": "Acme", "role": "CFO"}])

    def test_a_merge_brings_their_others_after_this_ones(self) -> None:
        keep = self.store.add("Ana", by="user", relationship="colleague", org="Acme")
        other = self.store.add("Ana R", by="agent", relationships=["friend"],
                               affiliations=[{"org": "MIT", "role": "lecturer"}],
                               profession="accountant")
        said = self.store.merge_preview(keep["id"], other["id"])
        self.assertEqual(said["relationships"], ["friend"])
        self.assertEqual(said["affiliations"], [{"org": "MIT", "role": "lecturer"}])
        kept = self.store.merge(keep["id"], other["id"], by="user")
        self.assertEqual(kept["relationships"], ["colleague", "friend"])
        self.assertEqual([one["org"] for one in kept["affiliations"]], ["Acme", "MIT"])
        self.assertEqual(kept["profession"], "accountant")

    def test_your_own_profession_and_organisation_are_not_proposed(self) -> None:
        """Since 2026-11-12 the user's own details are their Society account's: what is found
        of their job is not put to them."""
        me = self.store.me()
        self.store.edit(me["id"], by=self.store.SOCIETY,
                        affiliations=[{"org": "Northfield University", "role": "PhD student"}])
        self.assertIsNone(self.store.propose_for_me({"field": "profession",
                                                     "value": "researcher"}, "seen"))
        self.assertIsNone(self.store.propose_for_me({"field": "affiliation", "org": "Globex",
                                                     "role": "research scientist"}, "a new job"))
        me = self.store.me()
        self.assertEqual([one["org"] for one in me["affiliations"]], ["Northfield University"])
        self.assertEqual(self.store.inbox(), [])

    def test_the_agent_heartbeat_writes_them(self) -> None:
        said = people_step.apply(self.store, [{
            "name": "Ana Ruiz", "relationships": ["colleague", "friend", "made-up word"],
            "profession": "accountant",
            "affiliations": [{"org": "Acme", "role": "CFO"}, {"org": "MIT", "role": ""}]}])
        self.assertTrue(said[0].get("added"), said)
        ana = self.store.find("Ana Ruiz")
        self.assertEqual(ana["relationships"], ["colleague", "friend"])
        self.assertEqual(ana["profession"], "accountant")
        self.assertEqual([one["org"] for one in ana["affiliations"]], ["Acme", "MIT"])


class StepTwoKeepsTheWholeListTests(_Base):
    """Step 2 is given THE CONTACTS ITS WINDOW NAMES IN FULL - their details,
    accounts and latest activity - and every other contact by name in an
    index, to be looked up whole (the user, 2026-11-24: "1是可以做的"); it
    answers with what to do with each: update, add, merge or delete; a person
    added again, or activity written again, is not."""

    def test_those_named_in_full_with_their_latest_activity(self) -> None:
        ana = self.store.add("Ana Ruiz", by="user", relationship="colleague", org="Acme",
                             profession="accountant")
        self.store.add_account(ana["id"], "LinkedIn", "", "https://linkedin.com/in/ana")
        for n in range(7):
            self.store.add_activity(ana["id"], f"thing {n}", f"2026-10-0{n + 1}")
        mei_zh = self.store.add("谭梅", by="agent")
        far = self.store.add("Someone Elsewhere", by="agent", org="Faraway Ltd",
                             aliases=["S. Elsewhere"])
        said = people_step.context(self.store, "a message from 谭梅 about the draft, "
                                               "Ana Ruiz in copy")
        self.assertIn("job: accountant", said)
        self.assertIn("https://linkedin.com/in/ana", said)
        self.assertIn("thing 6", said)
        self.assertIn("thing 2", said)
        self.assertNotIn("thing 1", said, "the latest five")
        self.assertIn("added by the agent, untouched", said)
        self.assertIn(mei_zh["id"], said)
        self.assertIn(ana["id"], said)
        # NOT NAMED: a line in the index - their names, to be recognised by; no id, no details.
        index = said[said.index("THE INDEX"):]
        self.assertIn("Someone Elsewhere (S. Elsewhere)", index)
        self.assertNotIn(far["id"], said)
        self.assertNotIn("Faraway Ltd · ", said)
        self.assertNotIn("Ana Ruiz", index, "given in full, not again in the index")
        self.assertIn("look_up_contacts", said)

    def test_a_whole_name_not_letters_inside_other_words(self) -> None:
        # "Dan" is not in "and any", nor "Oran" in "for an hour": the whole name, as words
        # - or run together as a handle is.
        dan = self.store.add("Dan", by="agent")
        oran = self.store.add("Oran Vosk", by="agent", aliases=["Oran"])
        handle = self.store.add("Pia Lund", by="agent")
        chosen = {one["id"] for one in people_step.in_full(
            self.store, '{"text": "labels and any list, waited for an hour",'
                        ' "from": "pialund@example.org"}')}
        self.assertEqual(chosen, {handle["id"]})
        chosen = {one["id"] for one in people_step.in_full(
            self.store, '{"text": "Mail\\nDan wrote back"}', states_text="Met Oran about it")}
        self.assertEqual(chosen, {dan["id"], oran["id"]}, "named in the states counts too")

    def test_the_contact_of_a_wechat_chat_in_full(self) -> None:
        lin = self.store.add("Lin Qiao", by="agent")
        self.store.add_account(lin["id"], "WeChat", "Qiao lab mate")
        said = people_step.context(self.store, "two new messages",
                                   events=[{"data": {"wechat_chat": "Qiao lab mate"}}])
        self.assertIn(f"[{lin['id']}] Lin Qiao", said)

    def test_past_the_room_the_named_go_in_the_index(self) -> None:
        from unittest import mock
        for n in range(6):
            person = self.store.add(f"Person Number{n}", by="agent", org="Acme")
            self.store.add_activity(person["id"], "x" * 300, "2026-10-01")
        window = " ".join(f"Person Number{n}" for n in range(6))
        with mock.patch.object(people_step, "MOST_WHOLE", 4):
            said = people_step.context(self.store, window)
        self.assertIn("in full, 4;", said)
        self.assertEqual(said[said.index("THE INDEX"):].count("Person Number"), 2)
        with mock.patch.object(people_step, "MOST_WHOLE_CHARS", 900):
            said = people_step.context(self.store, window)
        self.assertIn("in full, 2;", said)
        # The activity of one given in full is whole (the user, 2026-12-02: the cuts taken out).
        self.assertIn("x" * 300, said)

    def test_the_index_is_small(self) -> None:
        for n in range(400):
            self.store.add(f"Fictional Person{n:03d}", by="agent", org="An Organisation Inc",
                           aliases=[f"FP{n:03d}"], profession="a long profession description")
        said = people_step.context(self.store, "")
        index = said[said.index("THE INDEX"):said.index("RELATIONSHIPS IN USE")]
        # The relationships alone (the user, 2026-12-04): no list of organisations or platforms.
        self.assertNotIn("organisations:", said[said.index("RELATIONSHIPS IN USE"):])
        self.assertIn("Fictional Person123 (FP123)", index)
        self.assertLess(len(index), 15000, "400 contacts in under 15K characters")
        self.assertNotIn("An Organisation Inc ·", index)

    def test_the_deleted_in_the_index_say_so(self) -> None:
        gone = self.store.add("Spam Bot", by="agent")
        self.store.delete(gone["id"], by="user", reason="a newsletter, not a person")
        said = people_step.context(self.store, "")
        line = [one for one in said.splitlines() if one.startswith("Spam Bot")][0]
        self.assertIn("DELETED by the user on", line)
        self.assertIn("a newsletter, not a person", line)

    def test_looked_up_whole_by_name_other_name_account_or_id(self) -> None:
        ana = self.store.add("Ana Ruiz", by="user", relationship="colleague",
                             aliases=["A. Ruiz"])
        self.store.add_account(ana["id"], "GitHub", "anaruiz", "https://github.com/anaruiz")
        self.store.add_activity(ana["id"], "y" * 400, "2026-10-01")
        gone = self.store.add("Old Friend", by="user")
        self.store.delete(gone["id"], by="user", reason="we lost touch")
        found = people_step.look_up(self.store, ["A. Ruiz", "anaruiz",
                                                 "https://github.com/anaruiz/", ana["id"],
                                                 "Old Friend", "Nobody Atall", "colleague"])
        for key in ("A. Ruiz", "anaruiz", "https://github.com/anaruiz/", ana["id"]):
            self.assertEqual(len(found[key]), 1, key)
            self.assertIn(f"[{ana['id']}] Ana Ruiz", found[key][0])
            self.assertIn("y" * 400, found[key][0], "whole, not cut")
        self.assertIn("DELETED by the user", found["Old Friend"][0])
        self.assertIsInstance(found["Nobody Atall"], str)
        self.assertIn(ana["id"], found["colleague"][0], "other words: the contacts holding them")

    def test_an_add_of_someone_listed_is_an_update(self) -> None:
        ana = self.store.add("Ana Ruiz", by="user")
        self.store.add_account(ana["id"], "GitHub", "anaruiz", "https://github.com/anaruiz")
        said = people_step.apply(self.store, [{
            "action": "add", "name": "A. Ruiz",
            "accounts": [{"platform": "GitHub", "url": "https://github.com/anaruiz"}],
            "activity": [{"at": "2026-10-05", "what": "Opened a pull request"}]}])
        self.assertEqual(said[0]["person_id"], ana["id"], said)
        self.assertEqual(len(self.store.people()), 1, "not added again")
        self.assertIn("A. Ruiz", self.store.get(ana["id"])["aliases"])

    def test_activity_is_not_written_any_more(self) -> None:
        """The user, 2026-11-25: what a person did is kept with the states that name them."""
        ana = self.store.add("Ana Ruiz", by="user")
        entry = {"action": "update", "person_id": ana["id"], "name": "Ana Ruiz",
                 "activity": [{"at": "2026-10-05", "what": "Sent the budget"}]}
        people_step.apply(self.store, [entry])
        self.assertEqual(self.store.activity(ana["id"]), [])

    def test_merge_two_entries_that_are_one_person(self) -> None:
        keep = self.store.add("Mei Tan", by="agent")
        other = self.store.add("谭梅", by="agent")
        self.store.add_activity(other["id"], "Sent the draft", "2026-10-04")
        said = people_step.apply(self.store, [{
            "action": "merge", "person_id": keep["id"], "same_as": other["id"],
            "why": "the same person, in Chinese and in English", "name": "Mei Tan",
            "activity": [{"at": "2026-10-06", "what": "Booked the room"}]}])
        self.assertTrue(said[0]["ok"], said)
        self.assertIsNone(self.store.get(other["id"]))
        kept = self.store.get(keep["id"], with_details=True)
        self.assertIn("谭梅", kept["aliases"])
        # What the other had comes over; nothing new is written as activity (2026-11-25).
        self.assertEqual({one["what"] for one in kept["activity"]}, {"Sent the draft"})
        refused = people_step.apply(self.store, [{"action": "merge", "person_id": keep["id"],
                                                  "same_as": keep["id"], "why": "x"}])
        self.assertIn("error", refused[0])

    def test_delete_only_the_agents_own_untouched(self) -> None:
        mine = self.store.add("My Friend", by="user")
        theirs = self.store.add("A Columnist", by="agent")
        edited = self.store.add("Bo", by="agent")
        self.store.edit(edited["id"], by="user", relationship="friend")
        said = people_step.apply(self.store, [
            {"action": "delete", "person_id": one["id"], "why": "a name from the news"}
            for one in (mine, theirs, edited)] + [
            {"action": "delete", "person_id": theirs["id"]}])
        self.assertIn("theirs to delete", said[0]["error"])
        self.assertTrue(said[1]["ok"], said)
        self.assertIn("theirs to delete", said[2]["error"])
        self.assertTrue(self.store.get(theirs["id"])["deleted"])
        self.assertFalse(self.store.get(mine["id"])["deleted"])
        self.assertEqual(self.store.actions("agent")[0]["reason"], "a name from the news")
        # Never the user themselves.
        me = self.store.me()
        said = people_step.apply(self.store, [{"action": "delete", "person_id": me["id"],
                                               "why": "x"}])
        self.assertEqual(said[0]["error"], "the user themselves")

    def test_the_instruction_says_how(self) -> None:
        said = " ".join(people_step.INSTRUCTION.split())
        for words in ("WITHOUT DUPLICATES", '"update"', '"add"', '"merge"', '"delete"',
                      "谭梅 / Mei Tan",
                      "added by the agent, untouched"):
            self.assertIn(words, said)

if __name__ == "__main__":
    unittest.main()
