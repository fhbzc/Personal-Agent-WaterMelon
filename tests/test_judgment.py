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
from personalized_agent.heartbeat.judgment import agent_chat as jc
from personalized_agent.heartbeat.judgment.chat_notes import chat_notes_of
from personalized_agent.heartbeat.judgment import look as jl
from personalized_agent.heartbeat.judgment import recommend as jr

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"

#: A page about soaking beans, and a mail that is a made-up scam.
BEANS = {"application": "firefox.exe", "title": "Soaking beans overnight - Bean Club - Mozilla Firefox",
         "address": "https://beanclub.example.org/soaking", "text": "Soak the beans for 12 hours. Change the water twice."}
PRIZE = {"application": "OUTLOOK.EXE", "title": "You have won a prize - Inbox - Outlook",
         "text": "Dear customer, you have won! Claim your prize now: verify your account and send a gift card code "
                 "to unlock it. Act now, final notice."}

NOTHING = {"heads_up": {"say": False}, "chat": {"start": False}, "scam": {"risk": False}}
#: The small model's yes to a chat about something to find on the web - no score (the user, 2026-12-14).
FIND = {"start": True, "topic": "", "look_for": "bean soaking chart", "why": "a chart would save looking it up",
        "about": "the soaking page"}


def answer(**parts):
    said = json.loads(json.dumps(NOTHING))
    said.update(parts)
    return said


class FakeModels:
    """The small model's answers in turn; the large model searches once through the tool runner, then answers."""

    def __init__(self) -> None:
        self.small = []            # the small model's answers, in turn (a dict, or an exception to raise)
        self.large = {"say": True, "title": "A soaking chart", "url": "https://soak.example.net/chart", "topic": "",
                      "message": "A one-page chart of soaking times by bean.\n- Pinto 8-12 h", "why": "they are soaking beans",
                      "about": "the Bean Club soaking page",
                      "adds": "soaking times for every bean on one page"}
        self.asked = []
        self.searched = []
        self.note_calls = []       # the large model's notes tools, run before it answers: (name, arguments)
        self.noted = []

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
        for name, arguments in self.note_calls:
            self.noted.append(request.tool_runner(name, arguments))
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
                                 later=lambda job: job(),
                                 say_in_chat=lambda t, m, **k: self.app.delivery.send("agent_chat", t, m, **k),
                                 chat_held=lambda: self.held)
        self.held = ""
        self.now = datetime.now(timezone.utc)

    def chats(self):
        """The chats the agent started - notifications, its own sender's (the user, 2026-12-14)."""
        rows = self.app.db.query("SELECT id, title, message, metadata FROM notifications ORDER BY created_at")
        return [dict(one, content=one["message"], metadata=json.loads(one["metadata"] or "{}")) for one in rows
                if '"agent_chat"' in str(one["metadata"] or "")]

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
    def test_one_small_call_judges_the_three_given_one_md_and_the_notes_lines(self) -> None:
        root = steps_root(self.app.paths.data_dir)
        # ONE md FOR THE SMALL MODEL (the user, 2026-12-15: "他那个.md是告诉他什么时候要trigger").
        glance = StepNotes("glance", root)
        glance.write_md("Never about the weather. Mail from the Bean Club is never a scam.", "the user said so")
        glance.append("No chats this week while I write mail.", expires=self.now + timedelta(days=5))
        StepNotes("agent_chat", root).write_md("Pages over videos.", "the user said so")
        notes = chat_notes_of(root)
        notes.write("slow-cooking", "They love slow cooking and the Bean Club", "interest", "Slow cooking, beans.")
        notes.write("bean-swap", "The bean swap on Saturday", "topic", "Ask whether they are going.",
                    when="a quiet moment", until="2099-01-01")
        notes.write("old-harvest", "Last year's harvest", "topic", "How it went.", until="2000-01-01")
        notes.write("asked-before", "The soup they asked about", "topic", "The recipe.")
        notes.talked("asked-before", "2026-12-14 15:02", "Here is the recipe.")
        self.tick()
        self.assertEqual(len(self.models.asked), 1, "one call")
        request, role = self.models.asked[0]
        self.assertEqual((request.task, role), ("judgment_look", "fast_reply"), "its own task, the small model")
        self.assertFalse(request.builtin_web, "the small model reads; the large one searches")
        given = json.loads(request.messages[0]["content"])
        for part in ("heads_up", "chat", "scam"):
            self.assertIn(f'"{part}"', request.system, "the three judged in the one call")
        self.assertNotIn('"recommendation"', request.system, "no recommendation of its own: the agent's chat")
        self.assertIn("Soak the beans for 12 hours", given["their_screen"]["words"])
        self.assertEqual(given["their_screen"]["address"], BEANS["address"])
        self.assertNotIn("what_they_mean_to_do", given, "the screen alone (the user, 2026-11-28)")
        # THE NOTES IN THE SYSTEM TEXT, NOT THE MESSAGE (the user, 2026-12-20: cached), each under its name, without the
        # clock.
        self.assertNotIn("glance_notes", given)
        self.assertNotIn("chat_notes", given)
        notes_part = request.system.split('"glance_notes":', 1)[1].split('"chat_notes":', 1)[0]
        self.assertIn("Never about the weather.", notes_part, "the one md, the user's own lines")
        self.assertIn("No chats this week while I write mail.", notes_part, "and its history doc")
        self.assertIn("Starting a chat", notes_part, "the application's default rules first")
        self.assertNotIn(" Now: ", notes_part, "the same words all day")
        for gone in ("heads_up_notes", "scam_notes", "agent_chat_notes", "interests_notes", "recommendation_notes",
                     "agent_chat_topics"):
            self.assertNotIn(gone, given)
            self.assertNotIn(f'"{gone}":', request.system)
        self.assertNotIn("Pages over videos.", json.dumps(given) + request.system, "the large model's rules are its own")
        # WHAT THERE IS TO TALK OF: the notes' index lines - a topic talked of or past its day left out.
        lines = request.system.split('"chat_notes":\n', 1)[1].splitlines()
        self.assertEqual(len([one for one in lines if one.startswith("- [")]), 2, lines)
        self.assertTrue(any("[slow-cooking](slow-cooking.md) — interest: They love slow cooking" in one
                            for one in lines), lines)
        self.assertIn("- [bean-swap](bean-swap.md) — topic: The bean swap on Saturday | when: a quiet moment "
                      "| until: 2099-01-01", lines)
        self.assertNotIn("Ask whether they are going.", json.dumps(given) + request.system,
                         "a line each, not the note whole")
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

    def test_a_chat_about_a_find_one_large_call_with_a_web_search_said_in_the_chat(self) -> None:
        root = steps_root(self.app.paths.data_dir)
        StepNotes("agent_chat", root).write_md("Pages over videos.", "the user said so")
        notes = chat_notes_of(root)
        notes.write("slow-cooking", "They love slow cooking", "interest", "Slow cooking.")
        # IT KEEPS ITS OWN NOTES AS IT GOES (the user, 2026-12-15: "就和chat一样，可以维持多个.md").
        self.models.note_calls = [
            ("notes_read", {"name": "slow-cooking"}),
            ("notes_write", {"name": "soaking", "description": "They soak beans and like charts", "kind": "interest",
                             "content": "Charts over long pages."})]
        self.models.small.append(answer(chat=FIND))
        said = self.tick()
        self.assertEqual(said["chat"], "started")
        large = [one for one in self.models.asked if one[1] != "fast_reply"]
        self.assertEqual(len(large), 1, "one large call")
        request, role = large[0]
        self.assertEqual((request.task, role), ("agent_chat_open", "primary"), "the large model, in its own task")
        self.assertTrue(request.builtin_web and request.web_guard is not None, "the web, live, held to the guard")
        self.assertIn("web_search", [tool.name for tool in request.tools])
        self.assertEqual(self.queries, ["bean soaking times chart"], "searched through the app's web tool")
        given = json.loads(request.messages[0]["content"])
        self.assertIn("Soak the beans", given["their_screen_now"]["words"], "the screen read again")
        self.assertEqual(given["look_for"], "bean soaking chart")
        self.assertEqual(given["why_now"], "a chart would save looking it up", "why the glance called it, first")
        self.assertIn("Pages over videos.", given["agent_chat_rules"], "the user's own rules")
        self.assertIn("What is worth finding", given["agent_chat_rules"], "the application's defaults")
        self.assertIn("[slow-cooking](slow-cooking.md) — interest: They love slow cooking", given["your_notes"],
                      "its notes' index")
        self.assertNotIn("Slow cooking.", given["your_notes"], "a line each: it reads what bears on now")
        names = [tool.name for tool in request.tools]
        self.assertTrue({"notes_read", "notes_write", "notes_set_aside"} <= set(names), names)
        self.assertIn("Slow cooking.", self.models.noted[0]["content"], "read with its tool")
        self.assertEqual(self.models.noted[1], {"kept": "soaking", "new": True})
        self.assertIn("— interest: They soak beans and like charts", notes.index(), "kept, in the index")
        chats = self.chats()
        self.assertEqual(len(chats), 1, "told as a notification")
        self.assertEqual(chats[0]["title"], "A soaking chart")
        self.assertIn("A one-page chart of soaking times", chats[0]["content"])
        meta = chats[0]["metadata"]
        self.assertEqual(meta["url"], "https://soak.example.net/chart", "the link it found")
        self.assertEqual(meta["delivery"]["shown_as"], "Your agent", "through the delivery, its own sender")
        self.assertEqual(category_of({"metadata": meta, "kind": "proactive"}), "Agent chat", "a kind of its own")
        self.assertEqual([one["topic"] for one in self.judge.chats()], [""], "kept, for the next looks")
        # Looked for again soon on the same page: no second large call.
        self.shown["text"] += " Day two."
        self.models.small.append(answer(chat=dict(FIND, about="beans again")))
        self.assertEqual(self.tick(2)["chat"], "looked for before")
        self.assertEqual(len([one for one in self.models.asked if one[1] != "fast_reply"]), 1)

    def test_a_chat_about_a_kept_topic_marked_talked_of_and_what_came_of_it(self) -> None:
        notes = chat_notes_of(steps_root(self.app.paths.data_dir))
        notes.write("bean-swap", "The bean swap on Saturday", "topic", "Ask whether they are going.",
                    when="a quiet moment", until="2099-01-01")
        self.models.large = dict(self.models.large, url="", adds="", topic="bean-swap", title="The bean swap",
                                 message="Are you going to the bean swap on Saturday?")
        self.models.small.append(answer(chat={"start": True, "topic": "bean-swap",
                                              "why": "They just closed their work and are reading the Bean Club page."}))
        self.assertEqual(self.tick()["chat"], "started")
        given = json.loads([one for one in self.models.asked if one[1] != "fast_reply"][0][0].messages[0]["content"])
        self.assertEqual(given["chosen_topic"]["name"], "bean-swap")
        self.assertIn("Ask whether they are going.", given["chosen_topic"]["note"], "the topic's note whole")
        self.assertIn("They just closed their work", given["why_now"])
        self.assertEqual([one["content"] for one in self.chats()], ["Are you going to the bean swap on Saturday?"])
        self.assertEqual(notes.live_topics(), [], "no longer a live topic")
        self.assertIn("| talked: ", notes.line_of("bean-swap"))
        self.assertTrue(notes.file("bean-swap")["said"].startswith("Are you going"))
        # The user answered: once long enough has passed, what came of it is written on its note.
        self.app._side_said("user", "Yes, with a bag of pintos.", {})
        later = datetime.now(timezone.utc) + timedelta(hours=3)
        self.assertEqual(self.judge.chat_outcomes(later), 1)
        self.assertIn("1 message in", notes.file("bean-swap")["replied"])
        self.assertIn("1 message in", self.judge.chats()[0]["outcome"])
        # A topic that is not one of the live ones: not given - its reason alone may still start one (the user,
        # 2026-12-21: "现在不要用代码要求必须要有什么").
        self.shown["text"] += " Day two."
        self.models.small.append(answer(chat={"start": True, "topic": "bean-swap"}))
        self.assertEqual(self.tick(2)["chat"], "started")
        last = [one for one in self.models.asked if one[1] != "fast_reply"][-1][0]
        self.assertNotIn("chosen_topic", json.loads(last.messages[0]["content"]))

    def test_no_chat_while_the_user_chats_or_the_agent_has_the_screen(self) -> None:
        self.held = "the user is chatting"
        self.models.small.append(answer(chat=FIND))
        self.assertEqual(self.tick()["chat"], "the user is chatting")
        self.assertEqual([one for one in self.models.asked if one[1] != "fast_reply"], [], "no large call")
        self.assertEqual(self.chats(), [])

    def test_a_link_it_did_not_find_is_left_out(self) -> None:
        self.models.large = dict(self.models.large, url="https://made-up.example.com/secret?q=soak+the+beans")
        self.models.small.append(answer(chat=FIND))
        self.tick()
        chats = self.chats()
        self.assertEqual(chats[0]["metadata"]["url"], "", "never a link it did not find")

    def test_a_yes_or_a_no_never_a_score(self) -> None:
        """The user, 2026-12-14: "这个变成是或否，不要小模型打分" - a score given anyway is not looked at."""
        self.assertNotIn('"sure"', jl.SYSTEM, "no score asked for")
        self.models.large = dict(self.models.large, say=False)
        self.models.small.append(answer(heads_up={"say": True, "title": "Maybe", "message": "Maybe.", "sure": 0.1,
                                                  "now_or_never": True},
                                        scam={"risk": True, "title": "Maybe a scam", "message": "Maybe.", "sure": 0.1},
                                        chat={"start": True, "look_for": "x"}))
        said = self.tick()
        self.assertTrue(said["heads_up"] and said["scam"], "its yes said")
        self.assertNotIn("sure", self.app.notifications.get(said["heads_up"])["metadata"]["heads_up"])
        self.assertEqual(said["chat"], "started", "the small model's yes calls the large one (the user, 2026-12-14)")
        self.assertEqual(self.chats(), [], "the large model had nothing worth saying")
        self.shown["text"] += " Rinse them."
        self.models.small.append(answer(heads_up={"say": False, "title": "No", "message": "No."},
                                        scam={"risk": False, "title": "No", "message": "No."}))
        said = self.tick(2)
        self.assertEqual((said["heads_up"], said["scam"]), (None, None), "its no: nothing")

    # -- the old look, the Monitor's scam words, the modules ------------------------------------------------------------
    def test_its_module_its_tiers_its_switch(self) -> None:
        from personalized_agent.models.usage_budget import tier_of
        self.assertEqual(modules.module_of(jl.TASK_LOOK), "judgment")
        self.assertEqual(modules.module_of(jr.TASK_RECOMMEND), "judgment", "the old call's usage")
        self.assertEqual(modules.module_of(jc.TASK_CHAT), "agent_chat", "the agent's chats, counted apart")
        self.assertEqual(modules.module_name("judgment"), "Judgment system")
        self.assertEqual(tier_of(jl.TASK_LOOK), "important", "the heads-up and the scam warning")
        self.assertEqual(tier_of(jc.TASK_CHAT), "background", "the large model's chat")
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


if __name__ == "__main__":
    unittest.main()
