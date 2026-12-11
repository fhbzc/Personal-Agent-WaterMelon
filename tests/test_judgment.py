"""THE JUDGMENT SYSTEM (heartbeat/judgment/; the user, 2026-11-22, the redesign's section 6: "every 60s (skip when the
screen did not change) ONE small-model call judges heads-up / recommendation / spam risk"). Every screen, page, name and
answer here is made up; the models are fakes."""

from __future__ import annotations

import json
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from support import TemporaryAgent

from personalized_agent.common import modules
from personalized_agent.common.notifications import category_of
from personalized_agent.common.step_notes import StepNotes, steps_root
from personalized_agent.heartbeat.judgment import look as jl
from personalized_agent.heartbeat.judgment import recommend as jr

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"

#: A page about soaking beans, and a mail that is a made-up scam.
BEANS = {"application": "firefox.exe", "title": "Soaking beans overnight - Bean Club - Mozilla Firefox",
         "address": "https://beanclub.example.org/soaking", "text": "Soak the beans for 12 hours. Change the water twice."}
PRIZE = {"application": "OUTLOOK.EXE", "title": "You have won a prize - Inbox - Outlook",
         "text": "Dear customer, you have won! Claim your prize now: verify your account and send a gift card code "
                 "to unlock it. Act now, final notice."}

NOTHING = {"heads_up": {"say": False}, "recommendation": {"worth": False}, "scam": {"risk": False}}


def answer(**parts):
    said = json.loads(json.dumps(NOTHING))
    said.update(parts)
    return said


class FakeModels:
    """The small model's answers in turn; the large model searches once through the tool runner, then answers."""

    def __init__(self) -> None:
        self.small = []            # the small model's answers, in turn (a dict, or an exception to raise)
        self.large = {"send": True, "title": "A soaking chart", "url": "https://soak.example.net/chart",
                      "message": "A one-page chart of soaking times by bean.\n- Pinto 8-12 h", "why": "they are soaking beans",
                      "about": "the Bean Club soaking page",
                      "adds": "soaking times for every bean on one page"}
        self.asked = []
        self.searched = []

    def invoke(self, request, role=None):
        self.asked.append((request, role))
        if role == "fast_reply":
            said = self.small.pop(0) if self.small else NOTHING
            if isinstance(said, Exception):
                raise said
            return SimpleNamespace(text=json.dumps(said), stop_reason="end_turn", tool_calls=[])
        # The large model: one search through the app's tool, as a client running tools during the call does.
        found = request.tool_runner("web_search", {"query": "bean soaking times chart"})
        self.searched.append(found)
        return SimpleNamespace(text=json.dumps(self.large), stop_reason="end_turn", tool_calls=[])


class JudgmentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.models = FakeModels()
        self.shown = dict(BEANS)
        self.queries = []

        def search(query):
            self.queries.append(query)
            return {"results": [{"title": "Soaking chart", "url": "https://soak.example.net/chart",
                                 "snippet": "Soaking times for every bean"}]}
        self.judge = jl.Judgment(self.app.db, self.models, self.app.config, self.app.paths.data_dir,
                                 screen=lambda: dict(self.shown), context=lambda: "OPEN TO-DOS:\n- soak the beans",
                                 tell=lambda t, m, **k: self.app.delivery.send("judgment", t, m, **k),
                                 search=search, fetch=lambda url: {"url": url, "text": "a chart"},
                                 later=lambda job: job())
        self.now = datetime.now(timezone.utc)

    def tick(self, minutes: float = 0.0):
        return self.judge.tick(self.now + timedelta(minutes=minutes))

    def small_calls(self):
        return [one for one in self.models.asked if one[1] == "fast_reply"]

    # -- when ----------------------------------------------------------------------------------------------------
    def test_no_look_when_the_screen_did_not_change_and_at_most_once_a_minute(self) -> None:
        self.assertTrue(self.tick().get("looked"))
        self.assertEqual(self.tick(0.5), {"skipped": "looked less than a minute ago"})
        self.assertEqual(self.tick(2), {"skipped": "the screen did not change"})
        self.assertEqual(len(self.small_calls()), 1, "the same screen judged once")
        self.shown["text"] += " Rinse them before cooking."
        self.assertTrue(self.tick(3).get("looked"), "changed: looked at again")
        self.assertEqual(len(self.small_calls()), 2)

    def test_none_in_private_mode_with_a_privacy_folder_open_or_while_away(self) -> None:
        from personalized_agent.common import privacy_folders
        self.app.config.set("listener_private_mode", True, internal=True)
        self.assertEqual(self.tick(), {"skipped": privacy_folders.NO_PICTURE_PRIVATE_MODE})
        self.app.config.set("listener_private_mode", False, internal=True)
        with mock.patch.object(privacy_folders, "why_no_picture",
                               return_value=privacy_folders.NO_PICTURE_PRIVACY_FOLDER):
            self.assertEqual(self.tick(), {"skipped": privacy_folders.NO_PICTURE_PRIVACY_FOLDER})
        self.app.db.execute("INSERT INTO raw_events (id, event_type, source, timestamp, application, data, metadata, "
                            "processed) VALUES (?, 'presence.away', 'presence', ?, '', '{}', '{}', 0)",
                            (str(uuid.uuid4()), self.now.isoformat()))
        self.assertEqual(self.tick(), {"skipped": "the user is away"})
        self.assertEqual(self.models.asked, [], "no model asked")

    def test_the_switch_off_means_no_looks_at_all(self) -> None:
        self.app.config.set("module_judgment_enabled", False, internal=True)
        self.assertEqual(self.tick(), {"skipped": "switched off"})
        self.assertEqual(self.models.asked, [])
        self.assertFalse(modules.enabled(self.app.config, "judgment"))
        # Its own switch, not the Monitor's: the Monitor off, it still looks.
        self.app.config.set("module_judgment_enabled", True, internal=True)
        self.app.config.set("module_monitor_enabled", False, internal=True)
        self.assertTrue(self.tick().get("looked"))

    # -- the one call ------------------------------------------------------------------------------------------------
    def test_one_small_call_judges_the_three_each_given_its_own_notes(self) -> None:
        root = steps_root(self.app.paths.data_dir)
        StepNotes("heads_up", root).write_md("Never about the weather.", "the user said so")
        StepNotes("recommendation", root).append("No videos this week, only pages.", expires=self.now + timedelta(days=5))
        StepNotes("scam", root).write_md("Mail from the Bean Club is never a scam.", "the user said so")
        self.tick()
        self.assertEqual(len(self.models.asked), 1, "one call")
        request, role = self.models.asked[0]
        self.assertEqual((request.task, role), ("judgment_look", "fast_reply"), "its own task, the small model")
        self.assertFalse(request.builtin_web, "the small model reads; the large one searches")
        given = json.loads(request.messages[0]["content"])
        for part in ("heads_up", "recommendation", "scam"):
            self.assertIn(f'"{part}"', request.system, "the three judged in the one call")
        self.assertIn("Soak the beans for 12 hours", given["their_screen"]["words"])
        self.assertEqual(given["their_screen"]["address"], BEANS["address"])
        self.assertNotIn("what_they_mean_to_do", given, "the screen alone (the user, 2026-11-28)")
        self.assertIn("Never about the weather.", given["heads_up_notes"])
        self.assertIn("No videos this week", given["recommendation_notes"])
        self.assertIn("Mail from the Bean Club", given["scam_notes"])
        self.assertNotIn("lesson", json.dumps(given).lower(), "no lessons anywhere")
        self.assertIsNotNone(request.language, "it says the language it writes in")

    def test_a_heads_up_is_said_at_once_straight_to_the_side_panel(self) -> None:
        self.models.small.append(answer(heads_up={
            "say": True, "title": "Twelve hours, not eight", "sure": 0.9, "evidence": "Soak the beans for 12 hours",
            "message": "The page says 12 hours.\n- Your to-do says 8", "about": "the soaking page",
            "why": "their to-do has another time", "now_or_never": True}))
        said = self.tick()
        made = self.app.notifications.get(said["heads_up"])
        self.assertEqual(category_of(made), "Heads up")
        meta = made["metadata"]
        self.assertEqual(meta["delivery"]["shown_as"], "Judgment system", "through the delivery, its own sender")
        self.assertEqual(meta["judgment"]["kind"], "heads_up")
        self.assertFalse(meta.get("held"), "never held for the information queue's main model")
        self.assertEqual(meta["level"], "pop")
        self.assertIn(said["heads_up"], [row["id"] for row in self.app.notifications.for_the_side()])

    def test_a_heads_up_that_can_wait_is_held_and_looked_at_again_after_the_heartbeat(self) -> None:
        """The user, 2026-11-29: "这个明明已经做完了，为什么还在提示" - "hold到下一次heartbeat发现这个没做好才继续 ... 用小模型"."""
        heads = {"say": True, "title": "Publish prompt waiting on you", "message": "A confirm dialog waits.",
                 "sure": 0.9, "evidence": "Push to production?", "waits_on_them": True, "now_or_never": False}
        self.models.small.append(answer(heads_up=heads))
        said = self.tick()
        self.assertTrue(said["heads_up"].startswith("held_"), "held, not told")
        self.assertEqual(self.app.db.query("SELECT id FROM notifications WHERE title = ?", (heads["title"],)), [])
        # The agent had the screen meanwhile, pressed through it, and said so in the chat.
        began = self.now + timedelta(seconds=5)
        self.judge.agent_times = lambda: [(began.isoformat(), (began + timedelta(minutes=1)).isoformat())]
        self.app.db.execute("INSERT INTO raw_events (id, event_type, source, timestamp, application, data, metadata, "
                            "processed) VALUES (?, 'screen.text', 'screen', ?, 'firefox.exe', ?, '{}', 0)",
                            (str(uuid.uuid4()), (began + timedelta(seconds=10)).isoformat(),
                             json.dumps({"title": "Audience - Console", "text": "Published - In production"})))
        side = self.app.side_conversation()
        self.app.conversations.add_message(side, "assistant", "It is published - in production now.")
        self.models.small.append({"decisions": [{"id": said["heads_up"], "verdict": "done",
                                                 "why": "the agent pressed Confirm; it is in production"}]})
        out = self.judge.recheck(self.now + timedelta(minutes=3))
        self.assertEqual((out["told"], [one["verdict"] for one in out["dropped"]]), ([], ["done"]))
        request = self.models.asked[-1][0]
        self.assertEqual(request.task, jl.TASK_RECHECK)
        given = json.loads(request.messages[0]["content"])
        self.assertTrue(any("AGENT screen.text" in one and "In production" in one for one in given["since"]), given)
        self.assertTrue(any("in production now" in one for one in given["the_agent_said_in_the_chat"]))
        self.assertEqual(self.judge.held(), [])
        self.assertEqual(self.app.db.query("SELECT id FROM notifications WHERE title = ?", (heads["title"],)), [])

    def test_a_held_one_still_standing_is_told_and_one_the_model_cannot_judge_too(self) -> None:
        # Only one waiting on them is held - a missing attachment is told at once (the user: "其他 Heads up 照旧立刻弹").
        self.models.small.append(answer(heads_up={"say": True, "title": "An attachment is missing", "sure": 0.9,
                                                  "message": "The mail says attached; nothing is."}))
        at_once = self.tick(-28)["heads_up"]
        self.assertFalse(str(at_once).startswith("held_"), "told at once")
        self.assertIsNotNone(self.app.notifications.get(at_once))
        # One waiting on them that cannot wait: told at once too.
        self.shown["text"] += " The form."
        self.models.small.append(answer(heads_up={"say": True, "title": "The form times out", "sure": 0.9,
                                                  "message": "It closes in two minutes.", "waits_on_them": True,
                                                  "now_or_never": True}))
        self.assertFalse(str(self.tick(-26)["heads_up"]).startswith("held_"))
        heads = {"say": True, "title": "A sign-up form not sent", "message": "The form is filled; not sent.",
                 "sure": 0.9, "waits_on_them": True}
        self.shown["text"] += " The sign-up."
        self.models.small.append(answer(heads_up=heads))
        held = self.tick()["heads_up"]
        self.models.small.append({"decisions": [{"id": held, "verdict": "still", "why": "still unsent"}]})
        out = self.judge.recheck(self.now + timedelta(minutes=15))
        made = self.app.notifications.get(out["told"][0])
        self.assertEqual(made["metadata"]["held"]["why"], "still unsent")
        self.assertEqual(category_of(made), "Heads up")
        # The model not to be had: told, never lost.
        self.shown["text"] += " Another page."
        other = dict(heads, title="A choice waits on you")
        self.models.small += [answer(heads_up=other), RuntimeError("no model")]
        self.tick(2)
        self.assertEqual(len(self.judge.recheck(self.now + timedelta(minutes=20))["told"]), 1)
        # No heartbeat for long: the minute's tick looks at what is held anyway.
        self.shown["text"] += " A third page."
        self.models.small += [answer(heads_up=dict(heads, title="A confirm dialog is open")), {"decisions": []}]
        self.tick(4)
        self.assertEqual(len(self.judge.held()), 1)
        self.shown["text"] += " A fourth page."
        self.tick(4 + jl.HOLD_MOST_MINUTES + 1)
        self.assertEqual(self.judge.held(), [], "looked at again, no heartbeat needed")

    def test_the_same_thing_is_not_said_twice(self) -> None:
        heads = {"say": True, "title": "Twelve hours, not eight", "message": "The page says 12 hours.", "sure": 0.9,
                 "now_or_never": True}
        self.models.small += [answer(heads_up=heads), answer(heads_up=heads)]
        self.assertTrue(self.tick()["heads_up"])
        self.shown["text"] += " More on beans."
        second = self.tick(2)
        self.assertTrue(second.get("looked") and second["judged"])
        self.assertIsNone(second["heads_up"], "said once: not again")
        rows = self.app.db.query("SELECT id FROM notifications WHERE title = ?", ("Twelve hours, not eight",))
        self.assertEqual(len(rows), 1)

    def test_quiet_in_a_meeting(self) -> None:
        self.app.activity.latest = {"in_meeting": True}
        self.models.small.append(answer(heads_up={"say": True, "title": "A clash at three", "message": "Two at 3pm.",
                                                  "sure": 0.95, "now_or_never": True}))
        made = self.app.notifications.get(self.tick()["heads_up"])
        self.assertEqual(made["metadata"]["held_by"], "In a meeting", "kept in the list")
        self.assertEqual(made["metadata"]["level"], "collapse", "nothing pops")

    def test_a_scam_is_warned_at_once(self) -> None:
        self.shown = dict(PRIZE)
        self.models.small.append(answer(scam={"risk": True, "title": "This prize mail looks like a scam", "sure": 0.9,
                                              "message": "It asks for a gift card code.\n- Do not reply",
                                              "evidence": "send a gift card code", "about": "the prize mail"}))
        said = self.tick()
        made = self.app.notifications.get(said["scam"])
        self.assertEqual(made["metadata"]["judgment"]["kind"], "scam")
        self.assertEqual(made["metadata"]["scam"]["by"], "model")
        self.assertEqual(made["metadata"]["level"], "pop")
        self.assertIsNone(said["fallback"])

    def test_the_keyword_fallback_when_the_model_is_unavailable(self) -> None:
        from personalized_agent.models.base import AvailabilityState, ModelAvailability
        from personalized_agent.models.manager import ModelUnavailable, ResolvedModel
        self.shown = dict(PRIZE)
        self.models.small.append(ModelUnavailable(ResolvedModel("fast_reply", "fake", "small", False),
                                                  ModelAvailability(False, AvailabilityState.RATE_LIMITED,
                                                                    reason="held")))
        said = self.tick()
        self.assertFalse(said["judged"])
        made = self.app.notifications.get(said["fallback"])
        self.assertEqual(made["title"], "This looks like a scam", "the Monitor's own spam built-in's words")
        self.assertEqual(made["metadata"]["scam"]["by"], "keywords")
        self.assertGreaterEqual(made["metadata"]["scam"]["score"], jl.SCAM_WORDS_SCORE)
        # An ordinary page with the model down: nothing said.
        self.shown = dict(BEANS)
        self.models.small.append(RuntimeError("down"))
        self.assertIsNone(self.tick(2)["fallback"])

    def test_a_recommendation_flag_one_large_call_with_a_web_search_delivered(self) -> None:
        root = steps_root(self.app.paths.data_dir)
        StepNotes("recommendation", root).write_md("Pages over videos.", "the user said so")
        self.models.small.append(answer(recommendation={"worth": True, "sure": 0.9, "look_for": "bean soaking chart",
                                                        "why": "a chart would save looking it up",
                                                        "about": "the soaking page"}))
        said = self.tick()
        self.assertEqual(said["recommendation"], "flagged")
        large = [one for one in self.models.asked if one[1] != "fast_reply"]
        self.assertEqual(len(large), 1, "one large call")
        request, role = large[0]
        self.assertEqual((request.task, role), ("judgment_recommendation", "primary"), "the large model")
        self.assertTrue(request.builtin_web and request.web_guard is not None, "the web, live, held to the guard")
        self.assertIn("web_search", [tool.name for tool in request.tools])
        self.assertEqual(self.queries, ["bean soaking times chart"], "searched through the app's web tool")
        given = json.loads(request.messages[0]["content"])
        self.assertIn("Soak the beans", given["their_screen_now"]["words"], "the screen read again")
        self.assertEqual(given["flagged"]["look_for"], "bean soaking chart")
        self.assertIn("Pages over videos.", given["recommendation_notes"])
        rows = self.app.db.query("SELECT id, metadata FROM notifications WHERE title = 'A soaking chart'")
        self.assertEqual(len(rows), 1, "delivered")
        meta = json.loads(rows[0]["metadata"])
        self.assertEqual(meta["url"], "https://soak.example.net/chart", "the link it found")
        self.assertTrue(meta["recommended"])
        self.assertEqual(category_of({"metadata": meta, "kind": "proactive"}), "Recommended content")
        # The same thing flagged again soon: no second large call.
        self.shown["text"] += " Day two."
        self.models.small.append(answer(recommendation={"worth": True, "sure": 0.9, "look_for": "bean soaking chart",
                                                        "about": "the soaking page"}))
        self.assertEqual(self.tick(2)["recommendation"], "flagged before")
        self.assertEqual(len([one for one in self.models.asked if one[1] != "fast_reply"]), 1)

    def test_a_link_it_did_not_find_is_left_out(self) -> None:
        self.models.large = dict(self.models.large, url="https://made-up.example.com/secret?q=soak+the+beans")
        self.models.small.append(answer(recommendation={"worth": True, "sure": 0.9, "look_for": "soaking chart"}))
        self.tick()
        rows = self.app.db.query("SELECT metadata FROM notifications WHERE title = 'A soaking chart'")
        self.assertEqual(json.loads(rows[0]["metadata"])["url"], "", "never a link it did not find")

    def test_not_sure_enough_nothing_said(self) -> None:
        self.models.small.append(answer(heads_up={"say": True, "title": "Maybe", "message": "Maybe.", "sure": 0.4},
                                        scam={"risk": True, "title": "Maybe a scam", "message": "Maybe.", "sure": 0.3},
                                        recommendation={"worth": True, "look_for": "x", "sure": 0.4}))
        said = self.tick()
        self.assertEqual((said["heads_up"], said["scam"], said["recommendation"]), (None, None, None))

    # -- the old look, the Monitor's scam words, the modules ------------------------------------------------------------
    def test_its_module_its_tiers_its_switch(self) -> None:
        from personalized_agent.models.usage_budget import tier_of
        self.assertEqual(modules.module_of(jl.TASK_LOOK), "judgment")
        self.assertEqual(modules.module_of(jr.TASK_RECOMMEND), "judgment")
        self.assertEqual(modules.module_name("judgment"), "Judgment system")
        self.assertEqual(tier_of(jl.TASK_LOOK), "important", "the heads-up and the scam warning")
        self.assertEqual(tier_of(jr.TASK_RECOMMEND), "background", "the large model's recommendation")
        one = modules.BY_KEY["judgment"]
        self.assertNotIn("parent", one, "not under the Monitor")
        from personalized_agent.common.config.schema import SCHEMA_BY_KEY
        self.assertTrue(SCHEMA_BY_KEY[one["setting"]].default, "a switch in Settings, on by default")
        self.assertTrue(self.app.config.get("module_judgment_enabled"), "on by default")

    def test_the_application_wires_it(self) -> None:
        self.assertIsInstance(self.app.judgment, jl.Judgment)
        # What the user means to do, without the lessons (the missed chances went with the Monitor, 2026-11-23).
        self.assertNotIn("WHEN THEY NEEDED HELP", self.app._heads_up_context())
        # The screen as the listener recorded it - the window in front and its words (with the listener on: off, nothing
        # is seen and nothing looked at).
        self.assertEqual(self.app.judgment.screen(), {}, "the listener off in a test: nothing seen")
        self.app.config.set("listener_enabled", True, internal=True)
        at = datetime.now(timezone.utc)
        for kind, when, data in (("application.focused", at - timedelta(minutes=2),
                                  {"window_title": BEANS["title"], "application": "firefox.exe"}),
                                 ("screen.text", at - timedelta(seconds=30),
                                  {"window_title": BEANS["title"], "application": "firefox.exe", "text": BEANS["text"]})):
            self.app.db.execute("INSERT INTO raw_events (id, event_type, source, timestamp, application, data, metadata, "
                                "processed) VALUES (?, ?, ?, ?, ?, ?, '{}', 0)",
                                (str(uuid.uuid4()), kind, kind.split(".")[0], when.isoformat(), "firefox.exe",
                                 json.dumps(data)))
        self.assertIn("Soak the beans", self.app.judgment.screen().get("text", ""))
        self.app.judgment.models = self.models
        self.models.small.append(answer(heads_up={"say": True, "title": "Rinse first", "message": "Rinse them.",
                                                  "sure": 0.9, "now_or_never": True}))
        said = self.app.judgment.tick(at)
        self.assertTrue(said.get("looked"))
        self.assertEqual(self.app.notifications.get(said["heads_up"])["metadata"]["delivery"]["shown_as"],
                         "Judgment system")

    def test_a_coding_agent_waiting_on_them_is_no_heads_up(self) -> None:
        # 2026-11-29: 22 of a week's 36 heads-ups were a coding agent in a terminal asking the user something.
        self.assertIn("A CODING AGENT THE USER DIRECTS IS THEIR OWN TOOL", jl.SYSTEM)
        self.assertIn("never a heads-up", jl.SYSTEM)


class TheSidePanelTests(unittest.TestCase):
    def test_add_to_collection_on_every_message_and_the_collections_drawer(self) -> None:
        page = (WEB / "notes.html").read_text(encoding="utf-8")
        self.assertIn('id="side-drawer-collections"', page)
        self.assertIn('data-drawer="collections"', page)
        script = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('actions: "Approvals", collections: "Collections",', script, "beside the Approvals tab")
        self.assertIn('if (which === "collections") sideCollectionsLoad(true);', script)
        self.assertIn('api.get("/api/collection")', script, "what was collected")
        self.assertIn('api.post("/api/recommend/collection"', script)
        # On every message: each card drawn now and told before, and every reply.
        self.assertIn("sideCollectAdd(line, { id: row.id", script)
        self.assertIn("sideCollectAdd(line, { id: meta.notification_id", script)
        write = script[script.index("function sideWrite("):script.index("/* DRAGGED BY ITS LEFT EDGE")]
        self.assertIn("sideCollectAdd(line);", write)
        draw = script[script.index("function sideCollectionsDraw()"):script.index("document.addEventListener", script.index("function sideCollectionsDraw()"))]
        self.assertIn('target="_blank" rel="noopener noreferrer"', draw, "each with its link")
        self.assertIn("localeCompare", script[script.index("async function sideCollectionsLoad"):], "the newest first")
        table = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        for words in ("Collections", "Add to collection", "In your collection", "Judgment system",
                      "What you kept of what the agent told you, the newest first.",
                      "Nothing collected yet. \"Add to collection\" under anything the agent says keeps it here."):
            self.assertIn(words, table)

    def test_the_drawer_has_what_the_collections_tab_had(self) -> None:
        """THE APP'S COLLECTIONS TAB GONE (item 13; the user, 2026-11-22, the redesign's section 9: "Collections tab
        (side panel)"): the drawer searches by words and by the day added, removes one, and keeps the groups - renamed,
        deleted, added, an item moved, folded - each by the same request the tab made."""
        import html as _html
        import re
        import subprocess
        import tempfile
        from test_panels import _javascript_engine
        kind, engine = _javascript_engine()
        if kind != "chrome":
            self.skipTest("no browser available to draw the drawer")
        notes = (WEB / "notes.js").read_text(encoding="utf-8").replace("\r\n", "\n")
        helpers = notes[notes.index("function escapeHtml"):notes.index("/* Not signed in")]
        at = notes.index("function notesAt(at) {")
        helpers += notes[at:notes.index("\n}\n", at) + 3]
        block = notes[notes.index("/* -- ADD TO COLLECTION ON EVERY MESSAGE"):notes.index("/* THE PICTURES OF THIS CONVERSATION")]
        items = [{"id": "c1", "text": "Tide table for the harbour", "detail": "Low at 06:10", "url": "https://tide.example.net",
                  "at": "2026-11-20T08:00:00+00:00"},
                 {"id": "c2", "text": "Ferry times", "detail": "", "url": "", "at": "2026-11-21T08:00:00+00:00"},
                 {"id": "c3", "text": "Seed list", "detail": "", "url": "", "at": "2026-11-19T08:00:00+00:00"},
                 {"id": "c4", "text": "Boat hire", "detail": "", "url": "", "at": "2026-11-22T08:00:00+00:00"}]
        groups = {"groups": [{"name": "Tides", "items": ["c1"]}, {"name": "Empty", "items": []},
                             {"name": "Others", "others": True, "items": ["c3"]}],
                  "new": ["c2"], "grouping": False, "others": "Others"}
        page = """<!doctype html><html><head><meta charset="utf-8"><style>STYLES</style></head><body>
<div id="side-drawer-collections"></div><div id="toast"></div>
<script>
const SIDE_LOG = null;
let sideDrawerNow = "collections";
function sideDrawer() {}
const posted = [];
let gets = 0;
const api = { get: async () => { gets += 1; return { items: ITEMS, groups: GROUPS }; },
              post: async (path, body) => { posted.push([path, body]); return { groups: GROUPS, kept: true }; } };
HELPERS
BLOCK
</script>
<script>
(async () => {
  const out = {};
  const box = document.getElementById("side-drawer-collections");
  const wait = (ms) => new Promise((r) => setTimeout(r, ms || 50));
  const click = (el) => el.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  const ids = () => [...box.querySelectorAll(".side-collected")].map((one) => one.dataset.collected);
  const type = (el, v) => { el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); };
  await sideCollectionsLoad(true);
  out.heads = [...box.querySelectorAll(".ov-group-head .ov-group-title")].map((one) => one.textContent.trim());
  out.order = ids();
  out.link = box.querySelector(".side-collected a").getAttribute("target");
  type(box.querySelector("[data-collected-words]"), "ferry");
  out.found = ids();
  type(box.querySelector("[data-collected-words]"), "");
  out.cleared = ids().length;
  out.byWordOnly = !box.querySelector("[data-collected-from], [data-collected-to], [data-collected-clear]");
  click(box.querySelector('[data-collected-remove="c3"]')); await wait();
  out.getsAfterRemove = gets;
  click(box.querySelector('[data-collected-move="c2"]')); await wait();
  const to = box.querySelector("[data-collected-mover-to]");
  to.value = "new"; to.dispatchEvent(new Event("change", { bubbles: true }));
  box.querySelector("[data-collected-mover-new]").value = "Boats";
  click(box.querySelector("[data-collected-mover-go]")); await wait();
  out.moverGone = !box.querySelector("[data-collected-mover]");
  click(box.querySelector('[data-collected-rename="Tides"]')); await wait();
  box.querySelector("[data-collected-rename-text]").value = "Tide tables";
  click(box.querySelector('[data-collected-rename-save="Tides"]')); await wait();
  click(box.querySelector('[data-collected-delete="Empty"]')); await wait();
  click(box.querySelector("[data-collected-add]")); await wait();
  box.querySelector("[data-collected-add-text]").value = "Later";
  click(box.querySelector("[data-collected-add-save]")); await wait();
  click(box.querySelector('[data-collected-fold="group:Tides"]')); await wait();
  out.folded = ids();
  out.posted = posted;
  document.title = JSON.stringify(out);
})().catch((err) => { document.title = JSON.stringify({ error: String(err && err.stack || err) }); });
</script></body></html>"""
        page = (page.replace("STYLES", (WEB / "styles.css").read_text(encoding="utf-8"))
                .replace("ITEMS", json.dumps(items)).replace("GROUPS", json.dumps(groups))
                .replace("HELPERS", helpers).replace("BLOCK", block))
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "drawer.html"
            path.write_text(page, encoding="utf-8")
            done = subprocess.run([engine, "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
                                   f"--user-data-dir={work}/profile", "--virtual-time-budget=6000",
                                   "--window-size=440,900", "--dump-dom", path.as_uri()],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        found = re.search(r"<title>(.*?)</title>", done.stdout, re.S)
        self.assertIsNotNone(found, (done.stdout[-600:], done.stderr[-1500:]))
        said = json.loads(_html.unescape(found.group(1)))
        self.assertNotIn("error", said, said.get("error"))
        self.assertEqual(said["heads"], ["Tides", "Empty", "Not grouped yet", "Others"])
        self.assertEqual(said["order"], ["c1", "c4", "c2", "c3"],
                         "in its groups; the new ones - and one no group names - the newest first; Others last")
        self.assertEqual(said["link"], "_blank")
        self.assertEqual(said["found"], ["c2"], "searched by its words, whatever its group")
        self.assertEqual(said["cleared"], 4, "the word taken away: all again")
        self.assertTrue(said["byWordOnly"], "by word alone (2026-11-23: \"collections 只用search by keyword就行\")")
        self.assertGreaterEqual(said["getsAfterRemove"], 2, "read again after a removal")
        self.assertTrue(said["moverGone"])
        self.assertEqual(said["posted"], [
            ["/api/recommend/collection", {"story": "c3", "keep": False}],
            ["/api/lists/groups/move", {"list": "collection", "item": "c2", "to": "Boats"}],
            ["/api/lists/groups/rename", {"list": "collection", "from": "Tides", "to": "Tide tables"}],
            ["/api/lists/groups/delete", {"list": "collection", "name": "Empty"}],
            ["/api/lists/groups/add", {"list": "collection", "name": "Later"}]])
        self.assertNotIn("c1", said["folded"], "a folded group's own are put away")
        table = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        script = (WEB / "notes.js").read_text(encoding="utf-8")
        drawn = script[script.index("function sideCollectionsDraw()"):script.index("/* THE PICTURES OF THIS CONVERSATION")]
        for words in set(re.findall(r'escapeHtml\("([^"\\]+)"\)', drawn)):
            self.assertIn(words, table, "the drawer's own words, in the table")

    def test_the_collection_route_lists_what_a_message_kept(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        from personalized_agent.api.routes import build_routes
        routes = build_routes(agent.app)

        class Ask:
            def __init__(self, body):
                self.body = body

            def get(self, key, default=None):
                return self.body.get(key, default)

            def require(self, key):
                return self.body[key]
        routes[("POST", "/api/recommend/collection")](Ask({"story": "msg-1", "title": "A soaking chart",
                                                           "detail": "Pinto 8-12 h", "url": "https://soak.example.net"}))
        listed = routes[("GET", "/api/collection")](Ask({}))
        self.assertEqual([(one["id"], one["url"]) for one in listed["items"]], [("msg-1", "https://soak.example.net")])


if __name__ == "__main__":
    unittest.main()
