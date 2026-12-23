"""A WORK HANDS THE MAIN AGENT WHAT ONLY IT CAN DO - A STEP ON THE USER'S SCREEN (the user, 2026-11-30: "开的session是没有
screen权限的，只有主agent可以做这个，但是work可以hand over给主agent, 主agent给用户说"; "拍板，request approve什么他有些是可以做的，
只有操控屏幕这种他做不了才有主agent做"; "屏幕操控过程中主agent的其它消息都先别发，包括其它session返回了之类" - "改")."""

from __future__ import annotations

import inspect
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent


class TheWorksSideTests(unittest.TestCase):

    def test_handed_over_only_where_someone_can_take_it(self) -> None:
        from personalized_agent.agent.work import tools as tools_module
        tools = tools_module.WorkTools.__new__(tools_module.WorkTools)
        tools.run_id, tools.hand_to_chat = "run_h", None
        self.assertIn("no one here can take the user's screen", tools.hand_screen_step_to_chat({"what": "Click Save"})["error"])
        asked = []
        tools.hand_to_chat = lambda said: asked.append(said) or {"id": "ho_1"}
        said = tools.hand_screen_step_to_chat({"what": " Click  Save in the dashboard ", "why": "the privacy tab",
                                               "result": "whether it saved"})
        self.assertEqual(said["handed"], "ho_1")
        self.assertIn("End your turn now", said["said"])
        self.assertEqual(asked, [{"run": "run_h", "what": "Click Save in the dashboard", "why": "the privacy tab",
                                  "result": "whether it saved"}])
        self.assertIn("NOT for a decision, an answer or an approval", tools_module.HAND_SCREEN_STEP)


class OnlyTheApplicationTakesTheScreenTests(unittest.TestCase):
    """The user, 2026-12-07: two approvals pressed, no red screen - a work's child had given its own hand-over to the
    chat, run the chat's turn and taken the screen there, where no side panel listens. "改": A, B and C."""

    def test_a_works_own_process_never_gives_a_hand_over(self) -> None:
        from personalized_agent.app import AgentApplication
        from personalized_agent.data_manage.storage.database import CHILD_ENV
        here = SimpleNamespace(_in_a_work_child=AgentApplication._in_a_work_child,
                               screen_held=lambda: self.fail("nothing looked at in a child"))
        with mock.patch.dict(os.environ, {CHILD_ENV: "1"}):
            self.assertTrue(AgentApplication._in_a_work_child())
            self.assertEqual(AgentApplication.handover_look(here), "not in a work's own process")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(CHILD_ENV, None)
            self.assertFalse(AgentApplication._in_a_work_child())
        source = inspect.getsource(AgentApplication)
        self.assertIn("if not self._in_a_work_child():\n            threading.Thread(target=self._handover_beat", source,
                      "its beat begun in the application alone")

    def test_never_taken_in_a_works_own_process(self) -> None:
        from personalized_agent.agent import screen_control as sc
        from personalized_agent.data_manage.storage.database import CHILD_ENV
        panel = []
        control = sc.ScreenControl(SimpleNamespace(get=lambda key, default=None: default), said=lambda words: None,
                                   panel=lambda on: panel.append(on), hands=SimpleNamespace(watch=lambda f: True))
        control.approve = lambda *a: self.fail("no card asked in a child")
        with mock.patch.dict(os.environ, {CHILD_ENV: "1"}):
            out = control.start("run the check")
        self.assertIn("cannot be taken from a work's own process", out["error"])
        self.assertIn("hand_screen_step_to_chat", out["error"])
        self.assertFalse(control.on)
        self.assertEqual(panel, [])

    def test_a_step_naming_the_agents_own_folder_is_not_handed_over(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        app.chat_work.task_of_run = lambda run: ""
        root = app.paths.root
        for what in (f"Copy-Item \"{root}\\workspace\\agent_work\\run\\deliverables\\go2\" .",
                     f"cd {str(root).replace(chr(92), '/')}/workspace && ./go2 check",
                     f"copy {str(root).upper()}\\workspace\\x.sh ."):
            with self.subTest(what=what):
                said = app.handover_add({"run": "run_x", "what": what})
                self.assertIn("agent's own folder", said["error"])
                self.assertIn("Copy what it needs", said["error"])
        self.assertEqual(app._handovers(), [], "nothing kept")
        said = app.handover_add({"run": "run_x", "what": "cd C:\\Users\\someone\\go2_patrol && .\\go2 check"})
        self.assertEqual(said["state"], "waiting", "a place of the user's own is handed over")
        # the work is told why, in its own words
        from personalized_agent.agent.work import tools as tools_module
        tools = tools_module.WorkTools.__new__(tools_module.WorkTools)
        tools.run_id = "run_x"
        tools.hand_to_chat = lambda asked: {"error": "not handed over: the step names a place in the agent's own folder"}
        self.assertIn("agent's own folder", tools.hand_screen_step_to_chat({"what": "x"})["error"])
        self.assertIn("NOTHING ON THE USER'S SCREEN MAY READ THE AGENT'S OWN FOLDER", tools_module.HAND_SCREEN_STEP)


class TheMainAgentsSideTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        rows = {"cw_a": {"id": "cw_a", "thing": "th_a", "label": "Extension upload"},
                "cw_b": {"id": "cw_b", "thing": "th_b", "label": "Privacy page"}}
        self.app.chat_work.task_of_run = lambda run: {"run_a": "cw_a", "run_b": "cw_b"}.get(run, "")
        self.app.chat_work._row = lambda ident: rows.get(ident)
        self.app.side_conversation = lambda: "conv_side"
        self.sent = []
        self.app.two_speed.send = lambda text, conversation, **more: self.sent.append((text, conversation, more)) or {}
        self.app.two_speed.working = lambda conversation: False

    def test_one_at_a_time_never_over_the_screen_and_told_back(self) -> None:
        first = self.app.handover_add({"run": "run_a", "what": "Click Submit on the Privacy tab", "why": "0.0.11",
                                       "result": "its status"})
        self.assertEqual((first["task"], first["thing"], first["state"]), ("cw_a", "th_a", "waiting"))
        self.app.handover_add({"run": "run_b", "what": "Fill the support address", "why": "the listing"})
        # THE AGENT HAS THE SCREEN: nothing said meanwhile - the chat counts as busy, nothing given.
        self.app.screen_control.on = True
        try:
            self.assertEqual(self.app.handover_look(), "the screen is taken")
            self.assertTrue(self.app._side_chatting())
            self.assertEqual(self.app._chat_seconds(), 0.0)
        finally:
            self.app.screen_control.on = False
        self.assertEqual(self.sent, [])
        self.assertTrue(self.app.handover_look().startswith("given "))
        line, conversation, more = self.sent[0]
        self.assertEqual(conversation, "conv_side")
        self.assertIn("Extension upload", line)
        self.assertIn("Click Submit on the Privacy tab", line)
        self.assertEqual(more["origin"], "work_handover", "not the user's words")
        self.assertIs(more["quick"], False)
        self.assertIn("screen_control_start", more["about_said"])
        self.assertIn("assign_work, thing th_a", more["about_said"])
        self.assertEqual(self.app.handover_look(), "one is with the main agent", "one at a time")
        self.assertEqual(len(self.sent), 1)
        # the main agent tells the work what came of it: that one done, the next given
        self.app._handover_answered("th_a")
        self.assertEqual(self.app._handovers()[0]["state"], "done")
        self.assertTrue(self.app.handover_look().startswith("given "))
        self.assertIn("Privacy page", self.sent[1][0])

    def test_a_background_works_hand_over_goes_by_its_things_name_never_a_dash(self) -> None:
        """The user, 2026-12-01: a card said "work「-」" - a work of the work step's had no task of the chat's - "可以的":
        its thing's title, else its run's name; told to the chat by it, never "-"."""
        thing = self.app.things.add("Finish the harbour site's domain setup")
        from unittest import mock
        with mock.patch.object(self.app, "thing_of_run", return_value=thing["id"]):
            made = self.app.handover_add({"run": "run_bg", "what": "Press Verify in Search Console"})
        self.assertEqual((made["task"], made["thing"], made["label"]),
                         ("", thing["id"], "Finish the harbour site's domain setup"))
        with mock.patch.object(self.app.work, "run", return_value={"unit_name": "Harbour site setup"}), \
                mock.patch.object(self.app, "thing_of_run", return_value=""):
            self.assertEqual(self.app._handover_label(None, "", "run_x"), "Harbour site setup")
        self.assertTrue(self.app.handover_look().startswith("given "))
        line, _conversation, more = self.sent[0]
        self.assertIn("Finish the harbour site's domain setup", line)
        self.assertNotIn("“-”", line)
        self.assertNotIn('("-")', more["about_said"])

    def test_a_newer_from_the_same_work_takes_the_older_ones_place(self) -> None:
        self.app.handover_add({"run": "run_a", "what": "Click Save"})
        self.app.handover_add({"run": "run_a", "what": "Click Save and then Submit"})
        waiting = [one for one in self.app._handovers() if one["state"] == "waiting"]
        self.assertEqual([one["what"] for one in waiting], ["Click Save and then Submit"])

    def _given(self, what="Click Save"):
        self.app.handover_add({"run": "run_a", "what": what})
        self.assertTrue(self.app.handover_look().startswith("given "))
        self.told = []
        self.app.continue_work = lambda run, said, title="": self.told.append((run, said)) or "resumed"

    def _card(self, status):
        store = self.app.action_requests
        card = store.request("screen", "Use your screen: Click Save", "Click Save", "3 seconds, then it clicks",
                             about={"conversation": "conv_side"})
        self.app._handover_card(card["id"])
        if status in ("approved", "used"):
            store.answer_by_click(card["id"], True)
        if status == "used":
            store.used_now(card["id"])
        if status == "declined":
            store.answer_by_click(card["id"], False)
        return card

    def test_by_its_screen_card_never_by_time(self) -> None:
        """The user, 2026-11-30: "你那个改是可以的"; declined - "告诉"."""
        with mock.patch.object(type(self.app), "HANDOVER_SETTLE_SECONDS", 0):
            # its card waits for the user: it waits - and the next is given all the same (the user, 2026-11-30:
            # "一个工作处理好就下一个呗，消息发了就可以下一个了")
            self._given()
            self._card("pending")
            self.app.handover_add({"run": "run_b", "what": "Fill the support address"})
            self.assertTrue(self.app.handover_look().startswith("given "))
            self.assertEqual(len(self.sent), 2)
            states = {one["run"]: one["state"] for one in self.app._handovers()}
            self.assertEqual(states, {"run_a": "with the main agent", "run_b": "with the main agent"})
            self.assertIn("handover ho_", self.sent[1][2]["about_said"])
            self.assertIn('NAME THE WORK ("Privacy page") IN EVERY WORD', self.sent[1][2]["about_said"])

    def test_used_and_the_work_not_told_the_code_tells_it(self) -> None:
        with mock.patch.object(type(self.app), "HANDOVER_SETTLE_SECONDS", 0):
            self._given()
            self._card("used")
            self.app.handover_look()
        [(run, said)] = self.told
        self.assertEqual(run, "run_a")
        self.assertIn("THE MAIN AGENT DID IT", said)
        self.assertIn("never ask for the same step again", said)
        self.assertEqual(self.app._handovers()[0]["state"], "done")

    def test_declined_the_work_is_told(self) -> None:
        with mock.patch.object(type(self.app), "HANDOVER_SETTLE_SECONDS", 0):
            self._given()
            self._card("declined")
            self.app.handover_look()
        self.assertIn("THE USER DECLINED IT", self.told[0][1])
        self.assertEqual(self.app._handovers()[0]["state"], "declined")

    def test_no_card_asked_given_again_later(self) -> None:
        with mock.patch.object(type(self.app), "HANDOVER_SETTLE_SECONDS", 0):
            self._given()
            self.assertEqual(self.app.handover_look(), "none", "its turn asked for nothing: back, not yet due")
            one = self.app._handovers()[0]
            self.assertEqual((one["state"], one["given_times"]), ("waiting", 1))
            with mock.patch.object(type(self.app), "HANDOVER_AGAIN_SECONDS", 0):
                self.app._handovers_kept([dict(one, again_at="2000-01-01T00:00:00+00:00")])
                self.assertTrue(self.app.handover_look().startswith("given "), "given again")
        self.assertEqual(self.told, [], "the work waits - it is not told")

    def test_a_works_words_held_while_the_screen_is_taken(self) -> None:
        said = []
        with mock.patch.object(self.app.conversations, "add_message",
                               side_effect=lambda where, role, words, metadata=None: said.append(words) or {"id": "m"}):
            self.app.screen_control.on = True
            try:
                self.assertEqual(self.app.chat_work._in_chat({"id": "cw_a", "from_chat": "conv_side"}, "Done: uploaded", "x"), {})
                self.assertEqual(said, [], "held")
                self.assertEqual(self.app.chat_work.said_held(), 0, "not while the screen is taken")
            finally:
                self.app.screen_control.on = False
            self.assertEqual(self.app.chat_work.said_held(), 1)
        self.assertEqual(said, ["Done: uploaded"])


class TheWorksReportsTests(unittest.TestCase):
    """The user, 2026-11-30: "主agent还是就看session给的报告就行"; "工作的报告里写明'你在面板里说了什么、它怎么处理的' ... 报告要
    及时 ... 交还时附上最新报告的要点 ... 先读它最新的报告" - "可以的"."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.db.execute("INSERT INTO chat_works (id, draft_id, from_chat, thread, title, project, project_title, "
                            "asked, created_at, thing, label) VALUES ('cw_r', '', 'conv_side', '', 'Upload the "
                            "extension', '', '', 'Upload it', '2026-11-30T10:00:00+00:00', 'th_r', 'Extension')")
        self.app.chat_work.task_of_run = lambda run: "cw_r" if run == "run_r" else ""

    def test_its_latest_report_is_what_the_main_agent_reads(self) -> None:
        self.assertEqual(self.app.work_report(task="cw_r")["report"], "")
        self.app.work_report_add({"run": "run_r", "report": "Chrome submitted. The user said in the panel: skip Edge - "
                                                           "Edge left out."})
        said = self.app.work_report(thing="th_r")
        self.assertEqual((said["task"], said["by"]), ("cw_r", "its report"))
        self.assertIn("skip Edge", said["report"])
        self.assertEqual(self.app.work_report_add({"run": "run_other", "report": "x"}), {}, "not a chat's work")
        tool = next(spec for spec in self.app.agent.tools.specs if spec.name == "read_work_report")
        self.assertIn("READ IT FIRST whenever you answer about that work or tell it more", tool.description)

    def test_the_users_panel_words_asked_to_be_reported(self) -> None:
        from personalized_agent.agent.work.chat_work import PANEL_WORDS
        from personalized_agent.agent.work.tools import REPORT_TO_CHAT
        told = PANEL_WORDS.format(words="skip Edge")
        self.assertIn("skip Edge", told)
        self.assertIn("report_to_chat at once", told)
        self.assertIn("WHAT THE USER SAID IN THIS WORK'S PANEL", REPORT_TO_CHAT)

    def test_a_hand_over_carries_its_latest_report(self) -> None:
        self.app.work_report_add({"run": "run_r", "report": "The user said: use the new privacy page."})
        sent = []
        self.app.side_conversation = lambda: "conv_side"
        self.app.two_speed.send = lambda text, conversation, **more: sent.append(more) or {}
        self.app.two_speed.working = lambda conversation: False
        self.app.chat_work._row = lambda ident: {"id": "cw_r", "thing": "th_r", "label": "Extension"}             if ident == "cw_r" else None
        self.app.handover_add({"run": "run_r", "what": "Click Submit"})
        self.app.handover_look()
        self.assertIn("The user said: use the new privacy page.", sent[0]["about_said"])

    def test_any_work_read_by_its_run_with_what_it_made_and_the_latest_listed(self) -> None:
        """2026-12-15: "chat 看不到 work 做出的东西 ... 这些允许chat查" - a work no chat gave, by its run's id; what it
        handed (none from a privacy folder); the latest works with their ids, by words too."""
        import json
        import tempfile
        from pathlib import Path
        import shutil
        private = Path(tempfile.mkdtemp(prefix="pa-private-"))
        self.addCleanup(shutil.rmtree, private, True)
        (private / "ledger.txt").write_text("kept apart", encoding="utf-8")
        self.app.config.set("listener_privacy_paths", str(private))
        from personalized_agent.common import privacy_folders
        privacy_folders.forget()
        self.addCleanup(privacy_folders.forget)
        plan = {"last_report": "Drafting the tide-table note.", "handed": [
            {"kind": "text", "title": "Tide-table note", "text": "High water at 06:10.", "at": "2026-12-14T09:20:00+00:00"},
            {"kind": "file", "title": "Ledger", "path": str(private / "ledger.txt"), "at": "2026-12-14T09:25:00+00:00"}]}
        self.app.db.execute(
            "INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, log, final, started_at, "
            "ended_at, updated_at) VALUES ('run_tide', 'work_tide', 'Tide-table note for the harbour', '', 'done', "
            "'Write the tide-table note', ?, '[]', ?, '2026-12-14T09:00:00+00:00', '2026-12-14T09:30:00+00:00', "
            "'2026-12-14T09:30:00+00:00')", (json.dumps(plan), json.dumps({"answer": "The note is ready."})))

        def call(args):
            return self.app.agent.tools.call("read_work_report", args)
        said = call({"work": "run_tide"})
        self.assertEqual((said["work"], said["report"], said["by"], said["state"]),
                         ("run_tide", "The note is ready.", "its last answer", "done"))
        self.assertEqual([(one["title"], one["open"]) for one in said["made"]],
                         [("Tide-table note", "agent://instructions/run_tide/0")])
        self.assertIn("High water at 06:10.", said["made"][0]["shown"])
        self.assertIn("privacy folder", said["left_out"])
        self.assertNotIn("ledger", json.dumps(said).lower(), "nothing of the private file")
        self.assertIn("run_tide", [one["work"] for one in call({})["works"]])
        self.assertEqual([one["work"] for one in call({"words": "harbour tide"})["works"]], ["run_tide"])
        self.assertEqual(call({"words": "orchard"})["works"], [])
        self.assertIn("error", call({"work": "run_none"}))
        # A WORK FROM THE CHAT: its report as before, what it made with it.
        self.app.db.execute(
            "INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, log, final, started_at, "
            "ended_at, updated_at) VALUES ('run_r', 'work_r', 'Extension', '', 'running', 'Upload it', ?, '[]', '{}', "
            "'2026-11-30T10:00:00+00:00', '', '2026-11-30T10:05:00+00:00')",
            (json.dumps({"handed": [{"kind": "text", "title": "Store listing", "text": "A short listing."}]}),))
        self.app.work_report_add({"run": "run_r", "report": "Chrome submitted."})
        said = call({"thing": "th_r"})
        self.assertEqual((said["task"], said["report"]), ("cw_r", "Chrome submitted."))
        self.assertEqual([one["title"] for one in said["made"]], ["Store listing"])
        tool = next(spec for spec in self.app.agent.tools.specs if spec.name == "read_work_report")
        self.assertIn("any work's, whoever began it", tool.description)


class OneScreenAtATimeTests(unittest.TestCase):
    """The user, 2026-11-30: "你可以同时弹多张屏幕卡，但是我每次只能用一个，点开一个之后chat的其它地方不能操作，防止我点多个"."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.side_conversation = lambda: "conv_side"

    def test_a_second_screen_card_waits_while_one_approval_holds(self) -> None:
        """The user, 2026-11-30: "我点下批准的时候，所有屏幕按钮就不能再用，直到批准screen control被取消或者批准被cancle之类"."""
        from types import SimpleNamespace
        from personalized_agent.api.routes import ApiError, build_routes
        store = self.app.action_requests
        self.app.two_speed.working = lambda conversation: False
        self.app._screen_approved_later = lambda request: None
        first = store.request("screen", "Use your screen: [Extension] Click Submit", "[Extension] Click Submit", "3 s")
        second = store.request("screen", "Use your screen: [Privacy page] Fill the address", "[Privacy page] Fill", "3 s")
        routes = build_routes(self.app)
        press = lambda ident: routes[("POST", "/api/action-requests/<id>/approve")](SimpleNamespace(
            params={"id": ident}, get=lambda key, default=None: default))
        press(first["id"])
        self.assertEqual(self.app.screen_held(), first["id"])
        with self.assertRaises(ApiError) as refused:
            press(second["id"])
        self.assertIn("one screen step at a time", str(refused.exception))
        # the screen taken, then given back: free again
        self.app.screen_control.on = True
        self.assertEqual(self.app.screen_held(), first["id"])
        self.app.screen_control.on = False
        self.assertEqual(self.app.screen_held(), "", "given back")
        press(second["id"])
        self.assertEqual(store.get(second["id"])["status"], "approved")
        # taken back: free again
        self.assertEqual(self.app.screen_held(), second["id"])
        store.take_back(second["id"])
        self.assertEqual(self.app.screen_held(), "")
        # its turn over without taking the screen: free again, never held for good
        third = store.request("screen", "Use your screen: [Notes] Open", "[Notes] Open", "3 s")
        press(third["id"])
        with mock.patch.object(type(self.app), "SCREEN_HOLD_SETTLE_SECONDS", 0):
            self.assertEqual(self.app.screen_held(), "")
        listed = routes[("GET", "/api/action-requests")](SimpleNamespace(get=lambda key, default=None: default))
        self.assertEqual(listed["screen_held"], "")
        from pathlib import Path
        web = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
        self.assertIn('sideActions.screenHeld = String(said.screen_held || "");',
                      (web / "notes.js").read_text(encoding="utf-8"))
        css = (web / "styles.css").read_text(encoding="utf-8")
        self.assertIn("body.side-screen-held .side-action-screen:not(.pressed) .side-action-buttons", css)
        self.assertNotIn("body.side-screen-held #side-compose", css, "the chat's box never held")

    def test_the_card_of_a_hand_over_names_its_work(self) -> None:
        self.app.chat_work.task_of_run = lambda run: "cw_a"
        self.app.chat_work._row = lambda ident: {"id": "cw_a", "thing": "th_a", "label": "Extension upload"}
        self.app.two_speed.send = lambda *a, **k: {}
        self.app.two_speed.working = lambda conversation: False
        made = self.app.handover_add({"run": "run_a", "what": "Click Submit"})
        self.app.handover_look()
        from unittest import mock as _mock
        with _mock.patch.object(type(self.app), "SCREEN_APPROVE_SECONDS", 0.2):
            said = self.app._screen_approval("Click Submit", "", made["id"])
        card = self.app.action_requests.get(said["waiting"])
        self.assertEqual(card["why"], "[Extension upload] Click Submit")
        self.assertEqual(self.app._handovers()[0]["card"], card["id"])


class NotTheUsersWordsTests(unittest.TestCase):
    """A side note, 2026-11-30 - the user: "是不是用暗色gray, 说收到XX什么的，就一个message就行"."""

    def test_drawn_grey_and_never_learned_as_theirs(self) -> None:
        from pathlib import Path
        from personalized_agent.agent.two_speed import NOT_THE_USERS, said_by
        self.assertEqual(set(NOT_THE_USERS), {"work_handover", "screen_approved", "command_approved", "browser_approved"})
        self.assertEqual(said_by({"role": "user", "metadata": {"origin": "user"}}), "user")
        self.assertEqual(said_by({"role": "user", "metadata": {"origin": "work_handover"}}),
                         "the application (not the user)")
        self.assertEqual(said_by({"role": "assistant"}), "agent")
        root = Path(__file__).resolve().parents[1] / "personalized_agent"
        notes = (root / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('if (["work_handover", "screen_approved", "command_approved", "browser_approved"].includes(meta.origin)) { sideAppLine(one); continue; }',
                      notes)
        for name in ("chat_digest.py", "chat_writes.py"):
            self.assertIn("said_by(one)", (root / "agent" / name).read_text(encoding="utf-8"))
        app = (root / "app.py").read_text(encoding="utf-8")
        self.assertIn('quick=False, origin="screen_approved"', app)


if __name__ == "__main__":
    unittest.main()
