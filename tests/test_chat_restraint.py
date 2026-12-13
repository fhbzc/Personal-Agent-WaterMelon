"""THE CHAT: THE SCREEN ONLY WHEN ASKED; THE EXTENSION OFFERED; THE REAL RECORD LOOKED UP BEFORE WRITING; MAKING IS WORK
(the user, 2026-11-23). Everything here is made up: no real person, project or message."""

from __future__ import annotations

import json
import time
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent import screen_control as sc

ROOT = support.ROOT / "personalized_agent"
WEB = ROOT / "api" / "web"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _function(source: str, name: str) -> str:
    start = source.index(f"function {name}(")
    depth, at = 0, source.index("{", start)
    for i in range(at, len(source)):
        depth += {"{": 1, "}": -1}.get(source[i], 0)
        if depth == 0:
            return source[start:i + 1]
    raise ValueError(name)


# -- 1. the screen only when asked ------------------------------------------------------------------------------------
class TheScreenOnlyWhenAskedTests(unittest.TestCase):

    def test_the_users_words_tell_reading_from_taking(self) -> None:
        # The case of 2026-11-23: "现在在屏幕上，写个draft" - read it, never take it.
        for words in ("现在在屏幕上，写个draft", "The email is on my screen - write a reply",
                      "It is on my screen, can you summarise it?", "write a draft for the note on screen"):
            self.assertFalse(sc.asks_for_screen(words), words)
            self.assertFalse(sc.screen_allowed(words), words)
        for words in ("Use my screen and fill the form.", "take control of my screen", "type it in for me",
                      "帮我在屏幕上输入这段话", "你来操作我的电脑", "直接帮我填进去", "do it on my screen"):
            self.assertTrue(sc.asks_for_screen(words), words)
        # A yes to the agent's own ask.
        self.assertTrue(sc.screen_allowed("好的", "我可以用你的屏幕在 Gmail 里输入吗？"))
        self.assertTrue(sc.screen_allowed("yes", "", asked_here=True))
        self.assertFalse(sc.screen_allowed("yes", "Here is the draft."))

    def _agent(self):
        from support import TemporaryAgent
        fixture = TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        return fixture.app

    def test_the_agent_may_start_it_itself_the_users_click_is_the_gate(self) -> None:
        """The user, 2026-11-29: "我不需要明确要求，agent可以自己调用，但是会有一个approve按钮"."""
        from personalized_agent.models.base import ModelResponse, ToolCall
        app = self._agent()
        started = []
        app.screen_control.start = lambda why, card="", handover="": started.append(why) or {"started": True}
        # The work itself is the screen worker's (agent/screen_worker.py), from the chat's brief.
        worked = []
        app.screen_control.worker = lambda brief, why, out: worked.append(brief) or {"done": True, "report": "Typed."}
        with mock.patch.object(app.models, "invoke", side_effect=[
                ModelResponse(tool_calls=[ToolCall("a", "screen_control_start", {
                    "why": "type the reply in", "brief": "Type the reply into the open page's reply box."})]),
                ModelResponse(text="Done.")]):
            app.agent.handle_message("put this reply into the page", chat=True)
        self.assertEqual(started, ["type the reply in"], "no words of theirs needed: its card asks")
        self.assertEqual(worked, ["Type the reply into the open page's reply box."])
        self.assertIs(app.screen_control.approve.__func__, type(app)._screen_approval)

    def test_its_card_waited_for_approved_declined_or_let_go(self) -> None:
        import threading
        from personalized_agent.common.action_requests import EXPIRED, USED
        app = self._agent()
        store = app.action_requests

        def press(yes):
            for _ in range(100):
                waiting = [one for one in store.pending() if one["kind"] == "screen"]
                if waiting:
                    store.answer_by_click(waiting[0]["id"], yes)
                    return
                time.sleep(0.05)
        for yes, expected in ((True, True), (False, False)):
            threading.Thread(target=press, args=(yes,), daemon=True).start()
            said = app._screen_approval("fill the form")
            self.assertEqual(said["approved"], expected, said)
        rows = store.db.query("SELECT * FROM action_requests WHERE kind = 'screen' ORDER BY created_at")
        # the same thing again - THE SAME CARD asked again (2026-11-30: "注意不是新建"): approved and spent at once, then
        # asked again and declined
        self.assertEqual(len(rows), 1, "one card")
        self.assertEqual(rows[0]["status"], "declined")
        self.assertIn("asked again (it was used)", store.get(rows[0]["id"])["note"] + "asked again (it was used)")
        self.assertEqual(len(store.get(rows[0]["id"])["asks"]["asked_again"]), 1)
        self.assertEqual(rows[0]["what"], "Use your screen: fill the form")
        self.assertIn("declined", app._screen_approval.__doc__ + "declined")
        # NOT CLICKED IN ITS TURN: THE CARD WAITS ON (the user, 2026-11-30: "屏幕的approve request 可以就一直等着，不需要2分钟
        # 没人点就cancel") - the turn ends, the chat free; approved later, the chat told and the next start spends it.
        # ... BOUND TO ITS CONVERSATION AND WHAT IT IS FOR, NO TIME LIMIT ("没有30min的限制，我批准了哪个卡agent就做哪个").
        app.side_conversation = lambda: "conv_here"
        with mock.patch.object(type(app), "SCREEN_APPROVE_SECONDS", 0.3):
            said = app._screen_approval("open the page")
        self.assertFalse(said["approved"])
        self.assertIn("waits for the user's click, as long as it takes", said["said"])
        card = store.get(said["waiting"])
        self.assertEqual(card["status"], "pending", "never let go")
        self.assertEqual(card["asks"]["conversation"], "conv_here")
        self.assertGreater(card["expires_at"], "2100", "it never runs out")
        told = []
        app.two_speed = SimpleNamespace(send=lambda words, conversation, **k: told.append((words, conversation)))
        app.action_request_answered(store.answer_by_click(card["id"], True))
        for _ in range(50):
            if told:
                break
            time.sleep(0.05)
        self.assertEqual(told[0], (f"（已批准操控屏幕：open the page，卡 {card['id']}）继续吧。", "conv_here"),
                         "its number in the words")
        self.assertGreater(store.get(card["id"])["expires_at"], "2100", "approved, it never runs out either")
        app.side_conversation = lambda: "conv_elsewhere"
        with mock.patch.object(type(app), "SCREEN_APPROVE_SECONDS", 0.3):
            other = app._screen_approval("fill the form")
        self.assertFalse(other["approved"], "another conversation's start never spends it")
        self.assertEqual(store.get(card["id"])["status"], "approved")
        app.side_conversation = lambda: "conv_here"
        with mock.patch.object(type(app), "SCREEN_APPROVE_SECONDS", 0.3):
            unnamed = app._screen_approval("something else")
        self.assertFalse(unnamed["approved"], "without its number, never another card's approval")
        self.assertNotEqual(unnamed["waiting"], card["id"], "a card of its own, asked")
        self.assertEqual(store.get(card["id"])["status"], "approved")
        # BY ITS NUMBER ALONE (the user, 2026-11-30: "批准给的是一个具体的卡"): spent for what the card says
        said = app._screen_approval("something else", card["id"])
        self.assertEqual((said["approved"], said["for"], said["card"]), (True, "open the page", card["id"]))
        self.assertEqual(store.get(card["id"])["status"], USED)
        # THE SAME CARD AGAIN, never a new one: used, asked again by its number - waiting for a click again
        with mock.patch.object(type(app), "SCREEN_APPROVE_SECONDS", 0.3):
            again = app._screen_approval("open the page", card["id"])
        self.assertEqual((again["approved"], again["waiting"]), (False, card["id"]))
        self.assertEqual(store.get(card["id"])["status"], "pending")
        self.assertNotIn(EXPIRED, [one["status"] for one in store.db.query(
            "SELECT status FROM action_requests WHERE kind = 'screen'")])
        notices = [one for one in app.notifications.recent(50) if "Use your screen" in str(one.get("title") or "")]
        self.assertEqual(notices, [], "its card is in the chat: no notice more")

    def test_its_description_and_the_chats_instruction_say_it(self) -> None:
        added = {}
        sc.add_tools(SimpleNamespace(add=lambda spec, run: added.__setitem__(spec.name, spec)), mock.MagicMock())
        words = added["screen_control_start"].description
        self.assertIn("means READ it", words)
        self.assertIn("THE USER APPROVES IT WITH A CLICK on a card in the chat", words)
        from personalized_agent.agent.core.agent_core import SYSTEM_PROMPT
        self.assertIn('"It is on my screen" means read it, never take it.', SYSTEM_PROMPT)
        self.assertIn("they approve it with a click on its card", SYSTEM_PROMPT)


# -- 2. the extension, offered --------------------------------------------------------------------------------------
class TheExtensionOfferedTests(unittest.TestCase):

    def test_said_per_browser_and_its_link_once_a_day(self) -> None:
        from support import TemporaryAgent
        from personalized_agent.agent.core import extension_offer as eo
        fixture = TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        db = fixture.app.db
        rows = [{"key": "chrome", "name": "Chrome", "state": "absent", "store": "https://example.test/chrome"},
                {"key": "firefox", "name": "Firefox", "state": "installed", "store": "https://example.test/firefox"}]
        with mock.patch("personalized_agent.platform_layer.browser_extension.browsers", return_value=rows):
            line = eo.context_line(db, fixture.dir, lambda: {"application": "chrome.exe"})
            self.assertIn("Chrome: not installed (the browser in front now) - its store link: extension_link", line)
            self.assertIn("Firefox: installed", line)
            self.assertIn("web_records_search", line)
            first = eo.link(db, fixture.dir, {"browser": "chrome"})
            self.assertEqual(first["link"], "https://example.test/chrome")
            self.assertIn("Install the WaterMelon extension for Chrome (https://example.test/chrome)", first["say"])
            again = eo.link(db, fixture.dir, {"browser": "chrome"})
            self.assertIn("today already", again["error"], "no nagging")
            self.assertIn("offered today already", eo.context_line(db, fixture.dir))
            self.assertIn("installed in Firefox already", eo.link(db, fixture.dir, {"browser": "firefox"})["error"])
        self.assertTrue(fixture.app.agent.tools.has("extension_link"))
        self.assertTrue(fixture.app.agent.tools.has("web_records_search"), "the captured records are read with it")


# -- 3. the real record: search_messages ----------------------------------------------------------------------------
class SearchMessagesTests(unittest.TestCase):

    def setUp(self) -> None:
        from support import TemporaryAgent
        from personalized_agent.heartbeat.connections.store import ConnectionsStore
        fixture = TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        self.app = fixture.app
        db = self.db = fixture.app.db
        ConnectionsStore(db)
        now = _now()
        db.execute("INSERT INTO connection_people (id, name, aliases, called, relationships, org, created_at, updated_at) "
                   "VALUES ('p_tide', 'Wren Tidewell', ?, ?, ?, 'Harbour Lab', ?, ?)",
                   (json.dumps(["W. Tidewell"]), json.dumps(["小潮"]), json.dumps(["labmate"]), now, now))
        db.execute("INSERT INTO connection_activity (id, person_id, at, what, updated_at) VALUES "
                   "('a1', 'p_tide', ?, 'ran the kelp survey dives', ?)", (now, now))
        db.execute("INSERT INTO listener_wechat_conversations (id, account_id, person_id, peer_name, header_key, kind, "
                   "created_at, last_seen_at) VALUES ('wc1', 'me', 'p_tide', 'Wren Tidewell', 'h', 'direct', ?, ?)",
                   (now, now))
        for n, (who, text) in enumerate((("other", "I finished the kelp transect counts for the tide pool project"),
                                         ("self", "Thanks Wren - the counts look great, send me the sheet"),
                                         ("other", "Sent. Also the dive log for March."))):
            db.execute("INSERT INTO listener_wechat_messages (id, conversation_id, sender_role, text, content_status, "
                       "first_seen_at, last_seen_at, payload) VALUES (?, 'wc1', ?, ?, 'ok', ?, ?, '{}')",
                       (f"m{n}", who, text, now, now))
        self.pictures = SimpleNamespace(
            projects=lambda: [{"id": "pr1", "title": "Tide pool census"}, {"id": "pr2", "title": "Garden"}],
            picture=lambda ident: {"md": "Wren Tidewell runs the kelp dives." if ident == "pr1" else "Tomatoes."})

    def _search(self, args, config=None):
        from personalized_agent.agent.core.memory_tools import ReadOnly
        from personalized_agent.agent.core.messages_tools import project_texts, search_messages
        return search_messages(ReadOnly(self.db), args, config or self.app.config, project_texts(self.pictures))

    def test_by_name_alias_or_what_the_user_calls_them_and_by_words(self) -> None:
        for person in ("Wren Tidewell", "W. Tidewell", "小潮"):
            said = self._search({"person": person})
            self.assertEqual(said["found"], 3, person)
            self.assertEqual(said["people"][0]["name"], "Wren Tidewell")
        said = self._search({"words": "kelp transect"})
        self.assertEqual([one["words"][:12] for one in said["messages"]], ["I finished t"])
        self.assertEqual(said["messages"][0]["who"], "Wren Tidewell")
        self.assertEqual(said["messages"][0]["where"], "WeChat")
        mine = self._search({"person": "Wren", "words": "sheet"})
        self.assertEqual(mine["messages"][0]["who"], "the user")
        around = self._search({"around": said["messages"][0]["id"]})
        self.assertEqual(len(around["messages"]), 3)

    def test_their_card_names_their_projects(self) -> None:
        card = self._search({"person": "Wren Tidewell"})["people"][0]
        self.assertEqual([one["project"] for one in card["projects"]], ["Tide pool census"])
        self.assertIn("labmate", card["relationships"])
        self.assertEqual(card["lately"][0]["what"], "ran the kelp survey dives")

    def test_nothing_while_private_and_read_only(self) -> None:
        self.app.config.set("listener_private_mode", True, internal=True)
        self.addCleanup(self.app.config.set, "listener_private_mode", False, internal=True)
        self.assertIn("not now", self._search({"person": "Wren Tidewell"})["error"])
        from personalized_agent.agent.core.memory_tools import ReadOnly
        with self.assertRaises(PermissionError):
            ReadOnly(self.db).execute("DELETE FROM listener_wechat_messages")
        self.assertTrue(self.app.agent.tools.has("search_messages"))


# -- 3b. the chat's instruction: sufficient detail, and making is work ------------------------------------------------
class TheChatsInstructionTests(unittest.TestCase):

    def test_sufficient_detail_and_complex_or_context_is_work(self) -> None:
        from personalized_agent.agent.core.agent_core import SYSTEM_PROMPT
        self.assertIn("SUFFICIENT DETAIL, JUDGED WITH THE REFERENCE", SYSTEM_PROMPT)
        self.assertIn("gather the details that are SUFFICIENT for that thing - not everything there\nis", SYSTEM_PROMPT)
        self.assertIn('never a\nplaceholder like "[project]"', SYSTEM_PROMPT)
        self.assertIn("RELATIVELY COMPLEX, OR NEEDS CONTEXT GATHERED -> WORK", SYSTEM_PROMPT)
        self.assertIn("only what is simple and needs no gathering is answered here", SYSTEM_PROMPT)
        self.assertIn("`search_messages`", SYSTEM_PROMPT)
        # No kind of task made special (the user, 2026-11-23: "不需要做专门prompt").
        for one in ("statement of purpose", "recommendation", "SOP"):
            self.assertNotIn(one, SYSTEM_PROMPT)


# -- 4. assign_work: the reference step, its own conversation, told done ---------------------------------------------
class TheReferenceStepForChatWorkTests(unittest.TestCase):

    def _fake_run(self, folder: Path, plan):
        return SimpleNamespace(
            tools=SimpleNamespace(handlers={"hand_over": lambda args: {"handed": True}}, extra={}, examples=None,
                                  files_read=set()),
            owner=SimpleNamespace(db=None, work_stage=None, save=lambda run: None), plan=plan,
            instruction="Review the grant abstract for the coral group", id="run_new", folder=folder)

    def test_a_hand_over_waits_for_a_judged_reference_as_a_sessions(self) -> None:
        from personalized_agent.agent.work.runner import Run
        folder = Path(tempfile.mkdtemp(prefix="pa-ref-"))
        self.addCleanup(shutil.rmtree, folder, True)
        run = self._fake_run(folder, {"started_from": "chat"})
        self.assertTrue(Run._judged_work(run))
        self.assertFalse(Run._judged_work(SimpleNamespace(plan={})))
        Run._reference_step(run)
        self.assertIn("judge_reference", run.tools.extra)
        self.assertTrue(run.plan["references"]["own_first_held"], "their own earlier work before the web, held")
        self.assertIn("NOT HANDED OVER - THE REFERENCE STEP", run.tools.handlers["hand_over"]({})["error"])
        from personalized_agent.agent.work_stage.references import refusal
        self.assertIn("NOT HANDED OVER YET", refusal(run.plan["references"]))
        source = (ROOT / "agent" / "work" / "runner.py").read_text(encoding="utf-8")
        self.assertIn('elif self.plan.get("started_from") == "chat" and local and not self.debug:', source)
        self.assertIn("if done and self._judged_work() and \"judge_reference\" in self.tools.extra:", source)

    def test_the_users_own_earlier_work_of_the_same_type_is_offered_and_judged_first(self) -> None:
        from personalized_agent.agent.work_stage import references as refs
        folder = Path(tempfile.mkdtemp(prefix="pa-ref-"))
        self.addCleanup(shutil.rmtree, folder, True)
        earlier = folder / "abstract feedback.md"
        earlier.write_text("Line by line notes on the abstract.", encoding="utf-8")
        library = SimpleNamespace(find=lambda what, most=4: [
            {"id": "e_online", "tier": "online", "kind": "online", "title": "abstract tips", "open_with": "x"},
            {"id": "e_doc", "tier": "user", "kind": "document", "title": "grant abstract notes",
             "open_with": "read_file", "where": str(folder / "notes.md")},
            {"id": "e_pair", "tier": "edited", "kind": "pair", "title": "feedback on a grant abstract",
             "open_with": "find_examples open"}],
            entry=lambda ident: {"id": ident, "kind": "pair", "title": "feedback on a grant abstract", "tier": "edited"})
        plan = json.dumps({"handed": [{"kind": "file", "title": "Feedback on the abstract", "path": str(earlier)}]})
        db = SimpleNamespace(query=lambda sql, params=(): [
            {"id": "run_old", "unit_name": "Feedback on the grant abstract", "plan": plan, "status": "done"},
            {"id": "run_other", "unit_name": "Plan the garden beds", "plan": plan, "status": "done"}])
        found = refs.own_earlier(library, db, "Review the grant abstract for the coral group", besides="run_new")
        self.assertEqual([one["key"] for one in found],
                         ["library:e_pair", "library:e_doc", f"earlier:{str(earlier).lower()}"],
                         "the pair first, never the online find, the earlier run of the same type - not the garden")
        book = {"own_first": found, "own_first_held": True}
        tools = SimpleNamespace(examples=library, files_read=set(), references_opened={"e_pair"}, pages_read={},
                                searched=[{"query": "abstract review"}], fetch_url=None)
        judge = refs.ReferenceJudge(book, tools, folder, save=lambda: None, run_id="run_new")
        web = judge({"source": "online", "url": "https://example.test/x", "verdict": "fits", "why": "w",
                     "borrows": "b", "tags": {"work_type": "review"}})
        self.assertIn("judge the user's own earlier work of this type first", web["error"])
        self.assertEqual(judge({"source": "library", "id": "e_pair", "verdict": "does not fit",
                                "why": "another occasion"})["kept"], "does not fit")
        after = judge({"source": "online", "url": "https://example.test/x", "verdict": "does not fit", "why": "w"})
        self.assertNotIn("judge the user's own earlier work", str(after.get("error") or ""),
                         "one of their own judged first: the web may be looked at")
        self.assertIn("read it first", judge({"source": "earlier", "where": str(earlier), "verdict": "fits",
                                              "why": "w", "borrows": "b"})["error"])
        tools.files_read.add(str(earlier))
        self.assertEqual(judge({"source": "earlier", "where": str(earlier), "verdict": "fits",
                                "why": "the same kind of review", "borrows": "line by line notes"})["kept"], "fits")
        self.assertEqual(refs.used(book)[0]["source"], "earlier")
        self.assertEqual(refs.ready(book), "")
        text = refs.own_first_text(book)
        self.assertIn("THE USER'S OWN EARLIER WORK OF THIS TYPE - YOUR FIRST REFERENCES", text)
        self.assertNotIn("statement of purpose", (ROOT / "agent" / "work_stage" / "references.py").read_text(
            encoding="utf-8").lower())


class ChatWorkTests(unittest.TestCase):

    def setUp(self) -> None:
        from support import TemporaryAgent
        fixture = TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        self.app = fixture.app
        self.works = self.app.chat_work
        self.works.begin = lambda: None                      # looked at by hand here
        # THE RUN OF ITS OWN A TASK HAD BEFORE (still a routine's, and where the work stage is off) - a task that is its
        # thing's one run is tested in tests/test_task_is_its_thing.py.
        self.works._stage_takes = lambda: False
        self.drafts: dict = {}
        self.runs: dict = {}
        self.going: set = set()
        self.app.drafts.get = lambda ident: self.drafts.get(ident)
        self.app.work.run = lambda ident: self.runs.get(ident)
        self.app.work.run_going = lambda ident: ident in self.going
        self.sent = []
        self.app.delivery = SimpleNamespace(send=lambda *a, **k: self.sent.append((a, k)))
        self.side = self.app.side_conversation()

    def _start(self, title="Kelp survey summary", from_chat=None, label=""):
        """Asked in the side chat (a task) - or, from_chat "", started by no chat (in the Work drawer)."""
        made = {"id": f"draft_{len(self.drafts):06x}aa"}
        self.drafts[made["id"]] = {"id": made["id"], "status": "collecting", "run_id": "", "options": {}}
        with mock.patch.object(self.app.drafts, "create", return_value=made) as create, \
                mock.patch.object(self.app.drafts, "compose") as compose, \
                mock.patch.object(self.app.drafts, "start_apart", return_value={"starting": True}) as start:
            said = self.works.start({"instruction": "Write up the kelp survey for the harbour group", "title": title,
                                     "details": "Wren ran the dives in March.", **({"label": label} if label else {})},
                                    from_chat=self.side if from_chat is None else from_chat)
        self.assertEqual(create.call_args.kwargs["source"], "chat", "foreground: started from the chat")
        self.assertIn("Wren ran the dives in March.", create.call_args.kwargs["text"])
        self.assertEqual(compose.call_args.args[1], "Write up the kelp survey for the harbour group")
        self.assertEqual(start.call_args.kwargs["plan"], {"way": "quick"})
        return said, made["id"]

    def test_handed_to_work_in_a_conversation_of_its_own(self) -> None:
        from personalized_agent.agent.work import chat_work as cw
        said, _draft = self._start()
        self.assertEqual(said["said"], cw.SAID)
        self.assertIn("not in Work", said["said"])
        self.assertNotIn("Overview", said["said"])
        thread = self.app.conversations.messages(said["conversation"], limit=None)
        self.assertEqual(thread[0]["content"], "Write up the kelp survey for the harbour group")
        title = self.app.db.query_one("SELECT title FROM conversations WHERE id = ?", (said["conversation"],))["title"]
        self.assertEqual(title, "Kelp survey summary")

    def test_the_list_in_each_state_and_a_done_ones_deliverables(self) -> None:
        states = {}
        for name, status, going, extra in (("Starting one", None, False, {}),
                                           ("Running one", "running", True, {}),
                                           ("Waiting one", "waiting for you", True, {}),
                                           ("Done one", "done", False, {"handed": [{"kind": "file", "title": "kelp.md"}]}),
                                           ("Stopped one", "stopped: stalled", False, {})):
            said, draft = self._start(name, from_chat="")
            if status:
                run = f"run_{name.split()[0].lower()}"
                self.drafts[draft].update(status="started", run_id=run)
                self.runs[run] = {"status": status, "plan": {"rounds": [{"n": 1, "objective": "read the dive log"}],
                                                             **extra}, "final": {"answer": "Made kelp.md"}}
                if going:
                    self.going.add(run)
            states[name] = said["work"]
        listed = {one["title"]: one for one in self.works.ongoing()["works"]}
        self.assertEqual({key: one["state"] for key, one in listed.items()},
                         {"Starting one": "starting", "Running one": "running", "Waiting one": "waiting",
                          "Done one": "done", "Stopped one": "stopped"})
        self.assertEqual(listed["Running one"]["step"], "read the dive log")
        self.assertEqual(listed["Done one"]["deliverables"], [{"n": 0, "title": "kelp.md", "kind": "file"}])
        self.assertEqual(self.works.ongoing()["running"], 3)
        from personalized_agent.api.routes import build_routes
        from personalized_agent.api.server import Request
        routes = build_routes(self.app)
        self.assertEqual(len(routes[("GET", "/api/work/ongoing")]({})["works"]), 5)
        one = routes[("GET", "/api/work/ongoing/one")](Request("GET", "/", {"id": [states["Done one"]]}, {}, {}))
        self.assertEqual(one["asked"], "Write up the kelp survey for the harbour group")
        self.assertEqual(one["rounds"][0]["what"], "read the dive log")
        self.assertIn("references", one)

    def test_done_said_once_in_its_chat_with_its_link_and_one_notice_with_its_context(self) -> None:
        said, draft = self._start(from_chat="")
        self.drafts[draft].update(status="started", run_id="run_k")
        self.runs["run_k"] = {"status": "running", "plan": {"rounds": [{"n": 1, "objective": "read the dive log"}]}}
        self.going.add("run_k")
        self.assertEqual(self.works.look(), 1)
        steps = [one["content"] for one in self.app.conversations.messages(said["conversation"], limit=None)]
        self.assertIn("Turn 1: read the dive log", steps, "its steps in its own conversation")
        self.going.clear()
        self.runs["run_k"].update(status="done", plan={"rounds": [{"n": 1, "objective": "read the dive log"}],
                                                       "handed": [{"kind": "file", "title": "kelp.md"}]})
        self.assertEqual(self.works.look(), 0)
        self.works.look()
        told = [one for one in self.app.conversations.messages(self.side, limit=None)
                if (one.get("metadata") or {}).get("kind") == "chat_work_done"]
        self.assertEqual(len(told), 1, "once")
        self.assertTrue(told[0]["content"].startswith("Kelp survey summary is done"))
        self.assertEqual(told[0]["metadata"]["chat_work"], said["work"], "its link opens its panel")
        self.assertEqual(len(self.sent), 1, "one notice")
        (kind, title, _rest), options = self.sent[0]
        self.assertEqual((kind, title), ("agent_work", "Kelp survey summary is done"))
        context = options["metadata"]["context"]
        self.assertEqual(context["todo_text"], "Write up the kelp survey for the harbour group")
        self.assertEqual(context["opens"][0], {"kind": "work", "ref": said["work"], "label": "Its work"})
        self.assertEqual(options["metadata"]["delivered"]["run"], "run_k")

    def test_waiting_said_there_once(self) -> None:
        said, draft = self._start()
        self.drafts[draft].update(status="started", run_id="run_w")
        self.runs["run_w"] = {"status": "waiting for you", "plan": {}}
        self.going.add("run_w")
        self.works.look()
        self.works.look()
        waits = [one for one in self.app.conversations.messages(self.side, limit=None)
                 if (one.get("metadata") or {}).get("kind") == "chat_work_waiting"]
        self.assertEqual(len(waits), 1)
        self.assertEqual(waits[0]["metadata"]["chat_work"], said["work"])

    def test_a_task_asked_in_the_chat_is_not_work_but_a_button_till_it_ends(self) -> None:
        """The user, 2026-11-29: "这个如果是chat开始的任务，不要放到work里。而是在那个collapose button 下面，每有一个任务就有一个
        button ... 好了之后就自动删除，由agent说好了"."""
        said, draft = self._start("Kelp survey summary", label="海带调查")
        other, other_draft = self._start("Harbour letter", from_chat="")
        for run, ident in (("run_t", draft), ("run_o", other_draft)):
            self.drafts[ident].update(status="started", run_id=run)
            self.runs[run] = {"status": "running", "plan": {"rounds": []}}
            self.going.add(run)
        self.app.work_activity.add({"work": "Kelp survey summary", "needs": "answer", "told": "card",
                                    "title": "Which harbour?", "run": "run_t"})
        work = self.works.ongoing()
        self.assertEqual([one["title"] for one in work["works"]], ["Harbour letter"], "the task is not in Work")
        self.assertFalse([one for one in work["activity"] if one.get("run") == "run_t"], "nor an activity of its run")
        self.assertEqual(work["running"], 1)
        tasks = self.works.tasks()
        self.assertEqual([(one["id"], one["label"], one["state"]) for one in tasks],
                         [(said["work"], "海带调查", "running")])
        self.assertEqual(self.works.task_of_run("run_t"), said["work"])
        self.assertEqual(self.works.task_of_run("run_o"), "")
        # Done: its button gone, said in its chat - nothing to the notification model or the delivery.
        self.going.discard("run_t")
        self.runs["run_t"].update(status="done", plan={"rounds": [], "handed": [{"kind": "file", "title": "kelp.md"}]})
        self.works.look()
        self.assertEqual(self.works.tasks(), [])
        told = [one for one in self.app.conversations.messages(self.side, limit=None)
                if (one.get("metadata") or {}).get("kind") == "chat_work_done"]
        self.assertEqual(len(told), 1)
        # Its short name, the model's label (the user, 2026-11-29: "标题用短的").
        self.assertTrue(told[0]["content"].startswith("海带调查 is done"), told[0]["content"])
        self.assertEqual(self.sent, [])
        self.assertNotIn("Kelp survey summary", [one["title"] for one in self.works.ongoing()["works"]])
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)
        self.assertEqual(routes[("GET", "/api/work/tasks")]({})["tasks"], [])

    def test_a_tasks_question_is_asked_at_once_in_the_chat_not_in_work(self) -> None:
        """"然后你可以在chat里和他对话" - its question no Work activity, not held for a moment the user is not busy."""
        said, draft = self._start()
        other, other_draft = self._start("Harbour letter", from_chat="")
        for run, ident in (("run_q", draft), ("run_s", other_draft)):
            self.drafts[ident].update(status="started", run_id=run)
            self.runs[run] = {"status": "running", "plan": {}}
            self.going.add(run)
        later = []
        self.app.notify_model = SimpleNamespace(question=lambda *a, **k: later.append(a))  # (2026-12-03)
        self.app.ask_from_work("run_q", "Which harbour group?", why="the survey names two")
        self.assertEqual(len(self.sent), 1, "told at once")
        self.assertEqual(later, [])
        self.assertFalse([one for one in self.app.work_activity.listed() if one.get("run") == "run_q"])
        self.app.ask_from_work("run_s", "Which letterhead?")
        self.assertEqual(len(later), 1, "a session's work: as before")
        self.assertTrue([one for one in self.app.work_activity.listed() if one.get("run") == "run_s"])

    def test_a_tasks_progress_its_runs_lines_stage_by_stage(self) -> None:
        """"类似于CLI一样的任务运行progress,（每个stage都有step的记录）" - read only."""
        said, draft = self._start()
        self.drafts[draft].update(status="started", run_id="run_p")
        self.runs["run_p"] = {"status": "running", "plan": {"rounds": []}}
        self.going.add("run_p")
        events = [{"seq": 1, "at": "2099-01-02T09:00:00+00:00", "who": "run", "kind": "milestone", "text": "Turn 1",
                   "detail": {"stage": "turn 1"}},
                  {"seq": 2, "at": "2099-01-02T09:00:05+00:00", "who": "worker", "kind": "tool",
                   "text": "read_file(notes/dives.md) → 40 lines"},
                  {"seq": 3, "at": "2099-01-02T09:01:00+00:00", "who": "worker", "kind": "milestone",
                   "text": "Turn 1: went on - " + "x" * 900}]
        asked = []

        def live(run_id, since=0, calls=0):
            asked.append((run_id, since))
            kept = [one for one in events if one["seq"] > since]
            return {"events": kept, "last": max([since] + [one["seq"] for one in kept])}
        self.app.work.live = live
        one = self.works.progress(said["work"])
        self.assertEqual((one["state"], one["last"]), ("running", 3))
        self.assertEqual([(line["stage"], line["kind"]) for line in one["lines"]],
                         [(True, "milestone"), (False, "tool"), (False, "milestone")])
        self.assertLessEqual(len(one["lines"][2]["text"]), 400)
        again = self.works.progress(said["work"], since=3)
        self.assertEqual((again["lines"], again["last"]), ([], 3))
        self.assertEqual(asked[-1], ("run_p", 3))
        from personalized_agent.api.routes import build_routes
        from personalized_agent.api.server import Request
        routes = build_routes(self.app)
        got = routes[("GET", "/api/work/tasks/one")](Request("GET", "/", {"id": [said["work"]], "since": ["1"]}, {}, {}))
        self.assertEqual([line["seq"] for line in got["lines"]], [2, 3])
        self.assertIsNone(self.works.progress("cw_none"))

    def test_the_side_panel_draws_a_task_button_and_its_progress(self) -> None:
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        styles = (ROOT / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn('api.get("/api/work/tasks")', notes)
        self.assertIn("/api/work/tasks/one?id=", notes)
        self.assertIn('const SIDE_RAIL_LEFT_OUT = new Set(["handed", "actions", "task"]);', notes)
        self.assertIn('data-task-open="${escapeHtml(String(id))}">${escapeHtml(sideWords("See its progress"))}', notes)
        self.assertIn(":not(.side-collapse-tab):not(.side-task-tabs)", styles, "not hidden in the panel's own window")

    def test_the_tool_says_it_generally_and_is_told_its_chat(self) -> None:
        spec = next(one for one in self.app.agent.tools.specs if one.name == "assign_work")
        self.assertIn("relatively complex OR that needs context gathered", spec.description)
        self.assertIn("details", spec.input_schema["properties"])
        source = (ROOT / "agent" / "core" / "agent_core.py").read_text(encoding="utf-8")
        self.assertIn('if name in (LOOK_BACK, "assign_work", "md_edit") and (gate or {}).get("conversation_id"):',
                      source)

    def test_a_start_that_waited_for_room_finds_its_run_or_is_started_again(self) -> None:
        """The user, 2026-11-25: "这个为什么work starting了这么久还没好" - started with no room on the computer, it waited in
        the work's queue, its run's id never came back, and a restart took the queue with it."""
        from personalized_agent.agent.work import chat_work as cw
        said, draft = self._start()
        self.drafts[draft].update(status="started", unit_id="work_kelp", updated_at="2099-01-02T09:00:00+00:00",
                                  plan={"way": "quick"})
        row = dict(self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (said["work"],)))
        # Still waiting: why.
        with mock.patch.object(self.app.work, "waiting_of", create=True,
                               return_value={"why": "two works running", "position": 1}):
            self.assertIn("waiting for room", self.works.state(row)["step"])
        # The queue lost: started again, once.
        with mock.patch.object(self.app.work, "waiting_of", create=True, return_value=None), \
                mock.patch.object(self.app.drafts, "_set"), \
                mock.patch.object(self.app.drafts, "start", return_value={"run": "run_again"}) as again:
            self.assertEqual(self.works.state(row)["step"], cw.LOST)
            self.works.look()
            self.works.look()
        self.assertEqual(again.call_count, 1)
        # Its run begun: found by its work, followed from then on.
        self.app.db.execute("INSERT INTO work_runs (id, unit_id, status, started_at, updated_at) VALUES "
                            "('run_kelp', 'work_kelp', 'running', '2099-01-02T09:05:00+00:00', "
                            "'2099-01-02T09:05:00+00:00')")
        self.runs["run_kelp"] = {"id": "run_kelp", "status": "running", "plan": {}}
        self.going.add("run_kelp")
        with mock.patch.object(self.app.drafts, "_set") as kept:
            state = self.works.state(row)
        self.assertEqual((state["state"], state["run"]), ("running", "run_kelp"))
        kept.assert_called_once()

    def test_a_run_cut_off_by_a_restart_carries_on_by_itself_or_waits_for_resume(self) -> None:
        """The user, 2026-11-25: "自己续，另外如果有必须要我点resume的，要写在work里写pending"."""
        from personalized_agent.agent.work import chat_work as cw
        said, draft = self._start(from_chat="")
        self.drafts[draft].update(status="started", run_id="run_cut", unit_id="work_kelp")
        row = dict(self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (said["work"],)))
        self.runs["run_cut"] = {"id": "run_cut", "status": "interrupted", "unit_id": "work_kelp",
                                "plan": {"call_task": "work_run"}}
        unit = {"id": "work_kelp"}
        with mock.patch.object(self.app.experience, "unit", return_value=unit), \
                mock.patch.object(self.app.work, "continue_run", create=True,
                                  side_effect=lambda run_id, u, **k: (self.going.add(run_id), {"run": run_id})[1]) as go:
            self.works.look()
        self.assertEqual(go.call_args.args[:2], ("run_cut", unit))
        self.assertEqual(go.call_args.kwargs["instruction"], cw.RESUME_WORDS)
        self.assertEqual(self.works.state(row)["state"], cw.RUNNING)
        # It could not go on by itself: waiting in the Work tab, with its Resume, counted with what asks.
        self.going.discard("run_cut")
        with mock.patch.object(self.app.experience, "unit", return_value=unit), \
                mock.patch.object(self.app.work, "continue_run", create=True, return_value={"error": "no room"}):
            self.works.look()
        state = self.works.state(row)
        self.assertEqual((state["state"], state["why"], state.get("resume")), (cw.WAITING, cw.NEEDS_RESUME, True))
        self.assertEqual(self.works.ongoing()["asking"], 1)
        notes = (Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web" / "notes.js").read_text(
            encoding="utf-8")
        self.assertIn('api.post("/api/work/continue", { run: at.dataset.ongoingResume });', notes)


# -- the screen picture shown at once, taken away if unused ----------------------------------------------------------
class _Ask:
    """A request as a route reads one."""

    def __init__(self, body):
        self.body = body

    def get(self, key, default=None):
        return self.body.get(key, default)

    def require(self, key):
        return self.body[key]

    def int_param(self, key, default=0):
        return int(self.body.get(key, default))


class ThePictureShownAtOnceTests(unittest.TestCase):

    def test_not_shown_as_it_is_sent_only_why_none_went(self) -> None:
        """The user, 2026-12-12: "截屏的图只有要用到才显示，不然不显示" - "发出时不显示截图，只在 agent 看了以后才补上":
        nothing of the picture told to the page as the line goes, nor in the send's answer before it is looked at; why
        none went (no picture) is said at once, before the turn is asked (2026-11-25: it came seconds late)."""
        from support import TemporaryAgent
        from personalized_agent.api.routes import build_routes
        fixture = TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        app = fixture.app
        order = []
        told_now = {"how": "sent", "why": "", "picture": b"made-up png"}

        def front(told):
            told.update(told_now)
            return "", [{"media_type": "image/png", "data": "AAAA"}]
        app.front_for_chat = front
        tell = app.side_events.tell
        app.side_events.tell = lambda kind, **data: (order.append(kind), tell(kind, **data))[1]
        route = build_routes(app)[("POST", "/api/chat/turn")]
        with mock.patch.object(app.two_speed, "send", side_effect=lambda *a, **k: order.append("send") or {}):
            said = route(_Ask({"message": "What is on my screen?", "panel": "side"}))
        self.assertNotIn("sent_picture", order)
        self.assertEqual(said.get("picture"), {}, "not looked at yet: no picture")
        order.clear()
        told_now.clear()
        told_now["withheld"] = "a private web page is open"
        with mock.patch.object(app.two_speed, "send", side_effect=lambda *a, **k: order.append("send") or {}):
            said = route(_Ask({"message": "And now?", "panel": "side"}))
        self.assertLess(order.index("sent_picture"), order.index("send"))
        self.assertEqual(said.get("picture"), {"withheld": "a private web page is open"})

    def test_kept_when_looked_at_taken_off_and_out_when_not(self) -> None:
        from personalized_agent.agent.two_speed import TwoSpeed
        conversations = SimpleNamespace(set_content=lambda *a: None)
        agent = SimpleNamespace(tools=None, handle_message=lambda *a, **k: {"answer": "Fine.", "message_id": ""})
        two = TwoSpeed(agent, conversations, None, SimpleNamespace(get=lambda key, default=None: default))
        dropped = []
        two.on_unlooked = lambda offer: dropped.append(offer["message_id"])
        unseen = {"message_id": "m_a", "pictures": [{"data": "x"}], "shown": {"url": "/p/1"}, "looked": False}
        seen = {"message_id": "m_b", "pictures": [{"data": "x"}], "shown": {"url": "/p/2"}, "looked": True}
        for turn, offer in (("t1", unseen), ("t2", seen)):
            two._turns[turn] = {"state": "running"}
            two._full_turn("conv", [{"turn": turn, "text": "hi", "ids": [], "reply": "", "attachments": [],
                                     "mentions": [], "on_done": None, "offer": offer}])
        self.assertTrue(two.state("t1")["picture_dropped"])
        self.assertNotIn("picture", two.state("t1"))
        self.assertEqual(two.state("t2")["picture"], {"url": "/p/2"})
        self.assertEqual(dropped, ["m_a"], "only the one never looked at, once")

    def test_out_of_the_history_its_file_let_go_old_ones_unchanged(self) -> None:
        from personalized_agent.agent.chat_pictures import ChatPictures
        from support import TemporaryAgent
        fixture = TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        app = fixture.app
        conversation = app.conversations.ensure(None)
        one = app.conversations.add_message(conversation, "user", "look")
        old = app.conversations.add_message(conversation, "user", "an old one")
        folder = fixture.dir / "pics"
        folder.mkdir()
        pictures = ChatPictures(folder, app.conversations, None)
        for message in (one, old):
            (folder / f"{message['id']}.jpg").write_bytes(b"jpg")
            app.conversations.set_metadata(message["id"], {"picture": {"file": f"{message['id']}.jpg", "summary": ""}})
        self.assertTrue(pictures.forget(one["id"]))
        self.assertNotIn("picture", app.conversations.message(one["id"]).get("metadata") or {})
        self.assertFalse((folder / f"{one['id']}.jpg").exists())
        self.assertTrue((folder / f"{old['id']}.jpg").exists(), "old messages unchanged")
        self.assertIn("picture", app.conversations.message(old["id"])["metadata"])
        routes = (ROOT / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertNotIn('else shown)}', routes, "no longer shown at once (2026-12-12)")
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn("if (state.picture_dropped && mine) sideShotDropped(mine);", notes)
        # AND THE QUICK VOICE ALONE, ITS ANSWER THE SEND'S OWN (the user, 2026-11-26: "这里应该没有读图？没有的画图片不应该继续
        # 显示在记录里"): taken off there too - shown first as it was taken, it was left on the line.
        self.assertIn("if (said.picture_dropped) sideShotDropped(mine);", notes)
        self.assertIn("if (line.dataset.pictureDropped) return;", notes, "not put back by one told late")
        if shutil.which("node"):
            script = ("const store=[];const line={dataset:{},querySelector:(s)=>store.length?store[0]:null,"
                      "querySelectorAll:()=>({forEach:(f)=>{store.slice().forEach(f);}}),"
                      "appendChild:(one)=>{one.remove=()=>store.splice(store.indexOf(one),1);store.push(one);}};"
                      "const document={createElement:()=>({set innerHTML(v){},className:'',querySelector:()=>null,"
                      "addEventListener:()=>{}})};const escapeHtml=(s)=>String(s);"
                      + _function(notes, "sideShotDropped")
                      + "line.appendChild({className:'side-shot'});sideShotDropped(line);"
                        "process.stdout.write(String(store.length)+','+line.dataset.pictureDropped);")
            done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout, "0,1")


# -- the side panel: the ongoing tab, the P button and its line ------------------------------------------------------
@unittest.skipUnless(shutil.which("node"), "node is not here")
class TheSidePanelTests(unittest.TestCase):

    def _node(self, script: str) -> str:
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_the_ongoing_tab_its_count_and_a_done_ones_opens(self) -> None:
        # The red count: what is done and not seen (the user, 2026-11-25) - and the tab called "Work".
        source_now = (WEB / "notes.js").read_text(encoding="utf-8")
        # And what waits for their answer or press, too ("也记录着").
        # Only what is new and not seen (the user, 2026-11-26: "红点是这样，我还没看过的新通知") - not what still waits.
        # Red only for what waits for the user, not seen yet (the user, 2026-12-01: "如果是新的closed, 就不要弹出通知的红点，只有在
        # waiting for you 有红点") - the rest in green in the drawer ("N unread").
        self.assertIn('sideOngoingCount(said ? sideWorkAll(said).all.filter((one) => sideWorkStateOf(one) === "waiting" '
                      '&& sideWorkUnseen(one)).length : 0);', source_now)
        self.assertIn('fresh ? (key === "waiting" ? sideNewCount(fresh) : sideUnreadHtml(fresh)) : ""', source_now)
        self.assertIn('freshIn(parts.waiting), freshIn([...all, ...routines]) - freshIn(parts.waiting))', source_now)
        self.assertIn('`class="side-ongoing-work ${key === "waiting" ? "side-new" : "side-new side-unread-card"}`', source_now)
        source = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('ongoing: "Work", calendar: "Calendar",', source)     # the Calendar after it (2026-11-24)
        self.assertIn('const SIDE_POP_DRAWERS = new Set(["handed", "actions", "collections", "ongoing", "calendar", "task"]);',
                      source)
        self.assertIn('(which === "ongoing" ? \'<span class="side-rail-count" id="side-ongoing-count" hidden></span>\' : "")',
                      source)
        script = ("const escapeHtml=(s)=>String(s);const sideWords=(s)=>s;const notesAt=(s)=>'at '+s;"
                  "const SIDE_ONGOING_STATES=" + json.dumps({"running": "Running", "done": "Done"}) + ";"
                  + _function(source, "sideMadeOpenHtml") + _function(source, "sideOngoingMade") + _function(source, "sideOngoingStateHtml")
                  + _function(source, "sideOngoingResumeHtml") + _function(source, "sideOngoingRemoveHtml")
                  + "const SIDE_ACTIVITY_TOLD={};" + _function(source, "sideActivityToldHtml")
                  + _function(source, "sideOngoingItemHtml")
                  + "process.stdout.write(sideOngoingItemHtml({id:'cw_1',title:'Kelp',project:'Tide pool census',"
                    "began:'b',state:'done',run:'run_k',deliverables:[{n:0,title:'kelp.md'}]}));"
                    "process.stdout.write('|'+sideOngoingItemHtml({id:'cw_2',title:'Dives',state:'running',"
                    "step:'reading the log',deliverables:[]}));")
        out = self._node(script)
        done, running = out.split("|")
        self.assertIn('data-ongoing-open="cw_1"', done)
        self.assertIn('data-side-deliver="run_k" data-n="0"', done)
        self.assertIn("kelp.md", done)
        self.assertIn("Tide pool census", done)
        self.assertIn('data-state="running"', running)
        self.assertIn("reading the log", running)
        self.assertNotIn("side-delivered", running)
        count = self._node("const store={};const $=(s)=>store[s]||(store[s]={hidden:true,textContent:''});"
                           "const document={querySelector:()=>null};const sideActions={fresh:0};"
                           + _function(source, "sideOngoingCount")
                           + "sideOngoingCount(3);process.stdout.write($('#side-ongoing-count').textContent+','"
                             "+$('#side-ongoing-count').hidden);sideOngoingCount(0);"
                             "process.stdout.write('|'+$('#side-ongoing-count').hidden);")
        self.assertEqual(count, "3,false|true")

    def test_the_p_button_and_the_two_lines_one_under_the_other(self) -> None:
        source = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('id="side-private-mode" aria-pressed="false"', source)
        self.assertIn('title="${escapeHtml("Private mode - only titles and addresses are kept")}"', source)
        # A tiny page: the head, and what goes after it, in order.
        dom = """
const nodes=[];const byId={};
function el(id,cls){const n={id,className:cls||'',hidden:false,dataset:{},attrs:{},classList:{toggle(c,on){n.on=on;}},
  setAttribute(k,v){n.attrs[k]=v;},getAttribute(k){return n.attrs[k];},
  after(x){nodes.splice(nodes.indexOf(n)+1,0,x);if(x.id)byId[x.id]=x;},
  insertAdjacentHTML(_w,html){const id=/id="([^"]+)"/.exec(html)[1];const x=el(id);x.hidden=true;nodes.splice(nodes.indexOf(n)+1,0,x);byId[id]=x;}};
  return n;}
const head=el('head');nodes.push(head);const button=el('side-private-mode');byId['side-private-mode']=button;
const document={querySelector:(s)=>s==='#notes-page .side-head'?head:null,createElement:()=>el('')};
const $=(s)=>byId[s.slice(1)]||null;const escapeHtml=(s)=>String(s);const sideWords=(s)=>s;
"""
        for order in ("sidePrivate(true);sideUsageLine();", "sideUsageLine();sidePrivate(true);"):
            out = self._node(dom + _function(source, "sidePrivate") + _function(source, "sideUsageLine") + order
                             + "process.stdout.write(nodes.map((n)=>n.id).join(',')+'|'+byId['side-private'].className"
                               "+'|'+button.attrs['aria-pressed']);")
            ids, classes, pressed = out.split("|")
            self.assertEqual(ids, "head,side-private,side-usage-line", order)
            self.assertIn("side-usage-line side-private-line", classes, "the token line's own format")
            self.assertEqual(pressed, "true")
        self.assertIn('await api.post("/api/settings", { values: { listener_private_mode: on } });', source)

    def test_zh_lines(self) -> None:
        zh = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        for words in ("Private mode - only titles and addresses are kept", "only titles and addresses are kept, no content",
                      "Ongoing work", "Open its work", "Handed to work - you will be told when it is done.",
                      "{0} is done", "Turn {0}: {1}", "Google Antigravity is not signed in - nothing that needs a model "
                      "runs till it is"):
            self.assertIn(words, zh)


if __name__ == "__main__":
    unittest.main()
