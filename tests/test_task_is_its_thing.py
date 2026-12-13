"""A task asked in the chat is its thing's ONE run - as a Claude CLI session: what more is said of it goes into that
same work; its progress button stays till the user closes it, coloured by where it stands, saying what it waits for;
said in its chat as it changes; never handed to the notification model (the user, 2026-11-29: "活变成事 ... 可以的";
"一个事情有一个类似claude cli session一样的东西"; "只能用户自己关掉"; "chat框旁边只有chat发起的按钮"). Made up."""

from __future__ import annotations

import inspect
import unittest
from datetime import timedelta
from unittest import mock

import support  # noqa: F401
from support import ROOT, TemporaryAgent

from test_work_stage import _Stage


class _Ask(dict):
    def require(self, key):
        return self[key]


class ToldNeverLostTests(unittest.TestCase):
    """The user, 2026-11-30: "这个我批准的动作，不管他还有多少activity, 哪怕是他已经结束了，都会重新唤醒他（相当于user给了一个新的
    话)"."""

    def test_words_a_run_ended_before_taking_carry_it_on(self) -> None:
        from types import SimpleNamespace as NS
        import threading as _threading
        from personalized_agent.app import AgentApplication
        tools = NS(_log_lock=_threading.Lock(), incoming=[])
        going = {"now": True}
        told = []
        app = NS(TOLD_WATCH_SECONDS=0.01, TOLD_WATCH_MOST=5,
                 work=NS(_running={"run_a": NS(tools=tools)}, run_going=lambda run: going["now"],
                         tell=lambda run, words: tools.incoming.append(str(words)[:6000]) or True),
                 continue_work=lambda run, words, title="": told.append((run, words)) or "resumed")
        self.assertTrue(AgentApplication.tell_running_work(app, "run_a", "THEY APPROVED IT", "Harbour"))
        self.assertEqual(tools.incoming, ["THEY APPROVED IT"], "given with its next step")
        going["now"] = False                      # it ended without taking them
        for _ in range(200):
            if told:
                break
            import time as _time
            _time.sleep(0.01)
        self.assertEqual(told, [("run_a", "THEY APPROVED IT")], "carried on with them")
        self.assertEqual(tools.incoming, [])
        # taken in time: nothing more
        told.clear()
        going["now"] = True
        AgentApplication.tell_running_work(app, "run_a", "SAID IN ITS PANEL", "Harbour")
        tools.incoming.clear()                    # its next step took them
        going["now"] = False
        import time as _time
        _time.sleep(0.2)
        self.assertEqual(told, [])


class ItsButtonsColourTests(unittest.TestCase):
    """The user, 2026-11-30: "你现在在ongoing的时候也是灰色，只是有蓝点闪，太不明显了，你只有做好了之后才是灰色"."""

    def test_the_whole_button_in_its_colour_till_done_and_done_alone_grey(self) -> None:
        css = (ROOT / "personalized_agent" / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        for state in ("running", "waiting", "others", "stopped"):
            self.assertRegex(css, r'\.side-task-tab\[data-state="%s"\][^{]*\{[^}]*color: var\(--task-' % state)
        self.assertIn('.side-task-tab[data-state="done"] { color: var(--muted); }', css)
        self.assertIn("--task-done: #8a8f98", css)
        # NOT WHILE PLAY IS OPEN (the user, 2026-11-30: "play的时候，progress panel不要显示")
        self.assertIn("body.side-playing .side-task-tabs { display: none !important; }", css)


class TheTaskTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.works = self.app.chat_work
        self.works.begin = lambda: None
        self.works._stage_takes = lambda: True
        self.side = self.app.side_conversation()
        self.told = []
        self.stage = self.app.work_stage
        mock.patch.object(self.stage, "from_chat",
                          side_effect=lambda thing, title, words: self.told.append((thing, words)) or {"began": "run_t"}
                          ).start()
        self.session = {}
        mock.patch.object(self.stage.sessions, "get", side_effect=lambda thing: self.session or None).start()
        self.runs, self.going = {}, set()
        mock.patch.object(self.app.work, "run", side_effect=lambda ident: self.runs.get(ident)).start()
        # what a run handed, read alone (runner.handed_of, 2026-12-08): from the same runs stood in for
        mock.patch.object(self.app.work, "handed_of", side_effect=lambda ident: (
            ((self.runs[ident].get("plan") or {}).get("handed") or []) if ident in self.runs else None)).start()
        mock.patch.object(self.app.work, "run_going", side_effect=lambda ident: ident in self.going).start()
        self.addCleanup(mock.patch.stopall)

    def ask(self, words, **more):
        return self.works.start({"instruction": words, "title": "Harbour privacy page", "label": "隐私页", **more},
                                from_chat=self.side)

    def test_asked_and_more_said_go_to_the_same_things_one_run(self) -> None:
        first = self.ask("Write the harbour privacy page")
        self.assertEqual(first["said"], __import__("personalized_agent.agent.work.chat_work", fromlist=["SAID"]).SAID)
        thing = first["thing"]
        self.assertTrue(self.works.owns(thing))
        more = self.ask("And publish it on the site", thing=thing)
        self.assertEqual(more["work"], first["work"], "one task a thing")
        self.assertIn("Given to the work already on it", more["said"])
        self.assertEqual([one[0] for one in self.told], [thing, thing])
        self.assertIn("THE USER ASKED IN THE CHAT:\nAnd publish it on the site", self.told[1][1])
        row = self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (first["work"],))
        self.assertEqual((row["thing"], row["draft_id"]), (thing, ""))
        self.assertIn("And publish it on the site", row["asked"])

    def test_its_run_held_for_a_command_to_approve_is_waiting_for_you_with_its_buttons(self) -> None:
        """The user, 2026-12-09: "work ask me to approve, 但是没有改状态" - a command outside the sandbox asked of the user
        is kept in the run's own plan, in neither action_requests nor approvals_held, and its run still going was said
        Running. Waiting for you now, the command its card, answered as its session answers it."""
        said = self.ask("Copy the patrol scripts to the dock")
        ident = said["work"]
        self.session = {"project": said["thing"], "run": "run_c", "runs": ["run_c"], "state": "working"}
        self.going.add("run_c")
        self.runs["run_c"] = {"status": "waiting for you", "plan": {"rounds": [{"objective": "Send the scripts"}],
            "approvals": [{"id": "act_1", "kind": "action", "command": "Copy-Item a b", "cwd": "C:/work",
                           "why": "the user asked it done", "tried": ["copied inside the sandbox, refused"],
                           "status": "pending", "asked_at": "2026-12-09T22:23:58+00:00"},
                          {"id": "act_0", "kind": "action", "command": "older", "status": "approved"}],
            "packages": {"requests": [{"id": "pkg_1", "packages": ["numpy"], "status": "pending"}]},
            "model_waits": [{"id": "mw_1", "trouble": "limit", "status": "pending", "reason": "usage limit"}]}}
        row = lambda: self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (ident,))
        state = self.works.state(row())
        self.assertEqual((state["state"], state["waiting_for"]), ("waiting", "approval"))
        asks = state["asks"]
        self.assertEqual([(one["kind"], one["id"], one["request_kind"]) for one in asks],
                         [("run_request", "pkg_1", "packages"), ("run_request", "act_1", "action"),
                          ("run_request", "mw_1", "model")], "only what is still pending")
        command = asks[1]
        self.assertEqual((command["run"], command["what"], command["cwd"], command["why"], command["tried"]),
                         ("run_c", "Copy-Item a b", "C:/work", "the user asked it done",
                          ["copied inside the sandbox, refused"]))
        self.assertEqual((command["yes"], command["no"]), ("Approve", "Decline"))
        self.assertEqual((asks[2]["yes"], asks[2]["no"]), ("Try again now", "End the run"))
        # nudged on just now, a click still waits: still waiting for you
        self.app.db.execute("UPDATE chat_works SET nudged_at = ? WHERE id = ?",
                            (__import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(), ident))
        self.assertEqual(self.works.state(row())["state"], "waiting")
        # a run no longer going holds nothing
        self.going.discard("run_c")
        self.assertFalse(any(one["kind"] == "run_request" for one in self.works.state(row())["asks"]))
        # its run saying it waits, its process there, nothing listed: waiting all the same, never Running
        self.going.add("run_c")
        self.runs["run_c"]["plan"] = {"rounds": []}
        self.app.db.execute("UPDATE chat_works SET nudged_at = '' WHERE id = ?", (ident,))
        self.assertEqual(self.works.state(row())["state"], "waiting")
        self.runs["run_c"]["status"] = "running"
        self.assertEqual(self.works.state(row())["state"], "running")
        # the panel draws it and answers it by its run (POST /api/work/approve)
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('one.kind === "run_request"\n        ? sideTaskRunRequestHtml(one)', notes)
        self.assertIn('api.post("/api/work/approve", { run: runRequest.dataset.run, request: '
                      'runRequest.dataset.taskRunRequest,', notes)

    def test_its_record_lists_what_all_its_runs_handed_obsolete_folded_one_link(self) -> None:
        """The user, 2026-12-01: "每个 task 的 deliverable instruction 永远是一个链接，但是东西是会变的" - "不能是取代，而是
        obsolete": what every run of its thing handed, the same handed again in place of the earlier, what no longer
        matters marked at its summary (said why, never gone, taken back on asking); its link opens the newest that
        matters."""
        said = self.ask("Publish version 0.0.11 to the store")
        ident, thing = said["work"], said["thing"]
        self.session = {"project": thing, "run": "run_b", "runs": ["run_a", "run_b"], "state": "done", "todos": [thing]}
        self.runs["run_a"] = {"status": "done", "plan": {"handed": [
            {"kind": "text", "title": "0.0.11 update notes"}, {"kind": "text", "title": "Why the store said 403"},
            {"kind": "text", "title": "Store listing words"}]}}
        self.runs["run_b"] = {"status": "done", "plan": {"handed": [
            {"kind": "text", "title": "0.0.12 update notes"}, {"kind": "text", "title": "Store listing words"}]}}
        record = self.app.work_record
        kept = record.handed(thing)
        self.assertEqual([(one["run"], one["title"]) for one in kept["current"]],
                         [("run_a", "0.0.11 update notes"), ("run_a", "Why the store said 403"),
                          ("run_b", "0.0.12 update notes"), ("run_b", "Store listing words")],
                         "every run's, the one handed again in its later place")
        # marked at its summary, by the work session's tool
        out = record.mark(thing, ["0.0.11 update notes", "why the store said  403", "Nothing so named"], "0.0.12 is out")
        self.assertEqual(out["marked"], ["0.0.11 update notes", "Why the store said 403"])
        self.assertEqual(out["not found"], ["Nothing so named"])
        self.assertIn("Store listing words", out["its things, by title"])
        kept = record.handed(thing)
        self.assertEqual([one["title"] for one in kept["obsolete"]], ["0.0.11 update notes", "Why the store said 403"])
        self.assertEqual(kept["obsolete"][0]["why"], "0.0.12 is out")
        self.assertEqual(record.newest(thing), ("run_b", 1))
        # its row and its link: what still matters, each in its run; how many are folded
        state = self.works.state(self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (ident,)))
        self.assertEqual([(one["run"], one["title"]) for one in state["deliverables"]],
                         [("run_b", "0.0.12 update notes"), ("run_b", "Store listing words")])
        self.assertEqual(state["obsolete"], 2)
        from personalized_agent.agent.work.chat_work import _opens
        self.assertEqual(_opens(state), {"run": "run_b", "n": 1, "thing": thing})
        # taken back: it matters again
        record.mark(thing, ["Why the store said 403"], "", undo=True)
        self.assertEqual(len(record.handed(thing)["current"]), 3)
        # the session is given the tool; its report asks for it
        from personalized_agent.agent.work import runner
        self.assertIn('tools.extra["deliverables_obsolete"]', inspect.getsource(runner))
        stage_source = (ROOT / "personalized_agent" / "agent" / "work_stage" / "stage.py").read_text(encoding="utf-8")
        self.assertIn("(deliverables_obsolete)", stage_source)
        # in every session's opening rules too - a thing begun in the chat opens with them (a side agent, 2026-12-01)
        from personalized_agent.agent.work_stage.stage import HOW_YOU_WORK
        self.assertIn("(deliverables_obsolete", HOW_YOU_WORK)

    def test_more_asked_under_a_new_name_names_it_anew(self) -> None:
        """The user, 2026-12-01: 0.0.12 was given to "扩展 0.0.11 上架和更新" and kept that name - "好的": more given with a
        new label and title names its button, its panel and its thing so; given with none, it keeps its name."""
        first = self.ask("Publish version 0.0.11 to the store")
        thing = first["thing"]
        # a label and a title filled by habit with one more detail: its name kept
        self.works.start({"instruction": "Also add a contact line", "thing": thing, "label": "联系方式",
                          "title": "Contact line"}, from_chat=self.side)
        row = self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (first["work"],))
        self.assertEqual((row["label"], row["title"]), ("隐私页", "Harbour privacy page"), "no new_label: its name kept")
        # its aim changed, new_label given on purpose: named so
        self.works.start({"instruction": "Now publish 0.0.12", "thing": thing, "new_label": "扩展 0.0.12 上架"},
                         from_chat=self.side)
        row = self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (first["work"],))
        self.assertEqual((row["label"], row["title"]), ("扩展 0.0.12 上架", "扩展 0.0.12 上架"))
        self.assertEqual(self.app.things.get(thing)["title"], "扩展 0.0.12 上架")
        said = (ROOT / "personalized_agent" / "app.py").read_text(encoding="utf-8")
        self.assertIn('"new_label"', said, "the chat told of it (assign_work)")

    def test_typed_in_its_panel_told_answered_or_carried_on_and_shown_there(self) -> None:
        """The user, 2026-11-30: "展开之后是类似claude cli的机制，用户可以直接回复打字，可以随时中断，有什么waiting的用户直接在内部
        chat里回。可以在主chat里加instruction之类的（... 只是显示是agent加的)"."""
        said = self.ask("Write the harbour privacy page")
        ident, thing = said["work"], said["thing"]
        self.session = {"project": thing, "run": "run_t", "state": "working", "todos": [thing]}
        self.runs["run_t"] = {"status": "running", "unit_id": "u", "plan": {"rounds": [{"n": 1, "objective": "draft"}]}}
        # Going: told with its next step.
        self.going.add("run_t")
        heard = []
        with mock.patch.object(self.app.work, "tell", side_effect=lambda run, words: heard.append(words) or True):
            self.assertEqual(self.works.say(ident, "Use the shorter title")["how"], "told")
        # told as the user's words in its panel, with the ask to report them (the user, 2026-11-30 - "可以的")
        from personalized_agent.agent.work.chat_work import PANEL_WORDS
        self.assertEqual(heard, [PANEL_WORDS.format(words="Use the shorter title")])
        # Waiting for its answer: the words ARE the answer.
        self.going.discard("run_t")
        self.runs["run_t"]["status"] = "waiting for your answer"
        with mock.patch.object(self.app, "work_questions", return_value=[
                {"id": "ap_q1", "question": "Which publisher?", "choices": ["Mine", "The group's"], "status": "open"}]),                 mock.patch.object(self.app.approvals, "decide", return_value={"done": True}) as decided:
            self.assertEqual(self.works.say(ident, "the group's - it owns WaterMelon")["how"], "answered")
        decided.assert_called_once_with("held:ap_q1", True, text="the group's - it owns WaterMelon")
        # Answered just now: carrying on, not still waiting.
        with mock.patch.object(self.app, "work_questions", return_value=[
                {"id": "ap_q1", "question": "Which publisher?", "status": "open"}]):
            self.assertEqual(self.works.progress(ident)["state"], "running")
        # Nothing waits, not going: its thing's run carried on with them.
        self.works.db.execute("UPDATE chat_works SET nudged_at = '' WHERE id = ?", (ident,))
        self.runs["run_t"]["status"] = "done"
        self.assertEqual(self.works.say(ident, "Now publish it")["how"], "carried on")
        self.assertIn("THE USER SAID IN THIS WORK'S PANEL:\nNow publish it", self.told[-1][1])
        # The chat's instruction: shown there as said for the user, marked the agent's.
        self.ask("Also add a contact line", thing=thing)
        lines = [(one["who"], one["text"]) for one in self.works.progress(ident)["said_here"]]
        self.assertEqual(lines, [("you", "Use the shorter title"), ("you", "the group's - it owns WaterMelon"),
                                 ("you", "Now publish it"), ("chat", "Also add a contact line")])
        # Interrupt: its run stopped now; nothing running - said so.
        self.going.add("run_t")
        with mock.patch.object(self.app.work, "interrupt", return_value=True) as stopped:
            self.assertEqual(self.works.interrupt(ident)["interrupted"], "run_t")
        stopped.assert_called_once_with("run_t")
        self.going.discard("run_t")
        self.assertIn("error", self.works.interrupt(ident))
        self.assertEqual(self.works.say("cw_none", "hello"), {"error": "no such task"})

    def test_interrupted_stopped_at_once_and_gone_on_with_in_place(self) -> None:
        """Interrupt, as Esc: stopped now; carried on, in place - nothing undone (2026-11-30)."""
        from personalized_agent.agent.work.runner import CUT_OFF, STOPPED_AT_ONCE, WorkRuns
        self.assertIn(STOPPED_AT_ONCE, CUT_OFF)
        run = mock.Mock()
        run.alive.return_value = True
        runs = WorkRuns.__new__(WorkRuns)
        runs._running = {"run_x": run}
        with mock.patch.object(WorkRuns, "stop", return_value=True, autospec=True) as stopped:
            self.assertTrue(WorkRuns.interrupt(runs, "run_x"))
        stopped.assert_called_once_with(runs, "run_x", now=True)
        self.assertFalse(WorkRuns.interrupt(runs, "run_gone"))

    def test_its_resources_dropped_in_opened_and_its_work_directory_last(self) -> None:
        """The user, 2026-12-09: "在交流框左边，有一个resource panel, 里面是通往这个project相关位置的超链接。固定最下面一个是通往
        这个project的work directory的链接" - "除了固定的工作目录，剩下可以用户自己添加 ... 拉进去，就代表加上了这个item的链接".
        Nothing opened here: the opener stood in for."""
        import tempfile
        from pathlib import Path
        from personalized_agent.api.routes import ApiError, build_routes
        said = self.ask("Write the harbour privacy page")
        ident = said["work"]
        place = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(place, ignore_errors=True))
        notes_file = place / "harbour notes.md"
        notes_file.write_text("made up", encoding="utf-8")
        program = place / "setup.exe"
        program.write_bytes(b"")
        added = self.works.resources_add(ident, [{"path": str(place)}, {"path": str(notes_file)}, {"path": str(program)},
                                                 {"url": "https://harbour.example/privacy", "name": "Privacy draft"},
                                                 {"path": str(place / "gone.txt")}, {"path": "relative.txt"},
                                                 {"url": "file:///C:/Windows"}, {"url": "javascript:alert(1)"},
                                                 {"path": str(place)}])
        self.assertEqual(added["added"], 4, "what is not there, a relative path, no web address, twice: left out")
        listed = self.works.progress(ident)["resources"]
        self.assertEqual([(one["kind"], one["name"]) for one in listed],
                         [("folder", place.name), ("file", "harbour notes.md"), ("file", "setup.exe"),
                          ("url", "Privacy draft")])
        self.assertEqual(self.works.resource_place(ident, 1), {"kind": "file", "target": str(notes_file), "select": False,
                                                              "program": False})
        # A program started by the user's press, as on the desktop (2026-12-10: "点击gephi之后，不是弹出应用程序，而是那个应用
        # 程序的directory， 这是错误的"); a script shown in its folder, never run.
        self.assertEqual({key: self.works.resource_place(ident, 2)[key] for key in ("select", "program")},
                         {"select": False, "program": True})
        from personalized_agent.agent.work.chat_work import RUNS_WHEN_OPENED, STARTED_WHEN_OPENED
        self.assertEqual(STARTED_WHEN_OPENED, {".exe", ".lnk", ".url", ".appref-ms"})
        self.assertFalse(STARTED_WHEN_OPENED & RUNS_WHEN_OPENED)
        self.assertLessEqual({".bat", ".cmd", ".ps1", ".vbs", ".js", ".py", ".msi", ".reg"}, RUNS_WHEN_OPENED)
        self.assertEqual(self.works.resource_place(ident, 3)["kind"], "url")
        routes = build_routes(self.app)

        class _Ask:
            def __init__(self, body):
                self.body = body

            def get(self, key, default=None):
                return self.body.get(key, default)

            def require(self, key):
                return self.body[key]

            def int_param(self, key, default):
                try:
                    return int(self.body.get(key, default))
                except (TypeError, ValueError):
                    return default
        opened = []
        with mock.patch("personalized_agent.platform_layer.front_folder.opened_in_front",
                        lambda path, select=False, program=False: opened.append(
                            (str(path), "program" if program else select))), \
                mock.patch("webbrowser.open", lambda url: opened.append((url, "browser")) or True):
            routes[("POST", "/api/work/tasks/resources/open")](_Ask({"id": ident, "n": 2}))
            routes[("POST", "/api/work/tasks/resources/open")](_Ask({"id": ident, "n": 3}))
            with self.assertRaises(ApiError):
                routes[("POST", "/api/work/tasks/workdir")](_Ask({"id": ident}))       # no run yet: no folder
            self.assertFalse(self.works.progress(ident)["workdir"])
            with mock.patch.object(self.works, "_thing_state", return_value={"run": "run_res"}):
                self.app.db.execute("INSERT INTO work_runs (id, unit_id, folder, started_at, updated_at) VALUES "
                                    "(?, 'u', ?, '2026-12-09T10:00:00+00:00', '2026-12-09T10:00:00+00:00')",
                                    ("run_res", str(place)))
                routes[("POST", "/api/work/tasks/workdir")](_Ask({"id": ident}))
        self.assertEqual(opened, [(str(program), "program"), ("https://harbour.example/privacy", "browser"), (str(place), False)])
        # Renamed in its panel only (F2); no name - its own again.
        rename = routes[("POST", "/api/work/tasks/resources/rename")]
        self.assertEqual(rename(_Ask({"id": ident, "n": 0, "name": "  Harbour   folder "}))["resources"][0]["name"],
                         "Harbour folder")
        self.assertEqual(rename(_Ask({"id": ident, "n": 3, "name": ""}))["resources"][3]["name"], "harbour.example")
        self.assertEqual(rename(_Ask({"id": ident, "n": -1, "name": "Go2 scripts"})), {"workdir_name": "Go2 scripts"})
        self.assertEqual(self.works.progress(ident)["workdir_name"], "Go2 scripts")
        with self.assertRaises(ApiError):
            rename(_Ask({"id": ident, "n": 9, "name": "x"}))
        self.assertTrue(place.exists() and notes_file.exists(), "nothing renamed on the computer")
        # Taken out: the link only - the file left as it is.
        left = routes[("POST", "/api/work/tasks/resources/remove")](_Ask({"id": ident, "n": 1}))["resources"]
        self.assertEqual([one["name"] for one in left], ["Harbour folder", "setup.exe", "harbour.example"])
        self.assertTrue(notes_file.exists())
        # The panel: its resources at the left of its lines, the work directory last; dropped paths from the host.
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertLess(notes.index('<aside class="side-task-res" data-task-res='), notes.index('<div class="side-task-cli">'))
        self.assertIn('data-task-workdir="${ident}"', notes)
        self.assertIn("window.sideResourcesDropped = (paths) => {", notes)
        from personalized_agent.platform_layer import panel_host
        self.assertIn("window.sideResourcesDropped && window.sideResourcesDropped(",
                      inspect.getsource(panel_host.take_dropped_paths))
        self.assertIn('if is_drawer_page(str(asked.get("url") or "")):', inspect.getsource(panel_host.serve))
        # The drawer known through the sign-in link it is opened by, its own address encoded in it (2026-12-09: a file
        # dragged in not taken - "drawer=1" had been looked for as written, never there).
        from urllib.parse import urlencode
        signed = "http://127.0.0.1:8765/sign-in?" + urlencode({"ticket": "abcitem", "next": "/notes.html?placed=1&drawer=1"})
        self.assertNotIn("drawer=1", signed)
        self.assertTrue(panel_host.is_drawer_page(signed))
        self.assertTrue(panel_host.is_drawer_page("http://127.0.0.1:8765/notes.html?placed=1&drawer=1"))
        self.assertFalse(panel_host.is_drawer_page(
            "http://127.0.0.1:8765/sign-in?" + urlencode({"ticket": "abcitem", "next": "/notes.html?placed=1"})))
        self.assertFalse(panel_host.is_drawer_page("http://127.0.0.1:8765/project_pop.html?id=newitem"))

    def test_its_resources_named_and_drawn_as_the_desktop_does_dropped_in_at_once(self) -> None:
        """The user, 2026-12-10, a shortcut of the desktop dropped in: "非常慢，而且显示的不是和桌面图标一样的东西"."""
        import sys
        from types import SimpleNamespace
        import io
        import tempfile
        from pathlib import Path
        from personalized_agent.api.routes import ApiError, build_routes
        from personalized_agent.platform_layer import file_icons, panel_host
        ident = self.ask("Write the harbour privacy page")["work"]
        place = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(place, ignore_errors=True))
        shortcut, notes_file = place / "Harbour Map.lnk", place / "notes.md"
        shortcut.write_bytes(b"")
        notes_file.write_text("made up", encoding="utf-8")
        added = self.works.resources_add(ident, [{"path": str(shortcut)}, {"path": str(notes_file)},
                                                 {"url": "https://harbour.example/"}])["resources"]
        self.assertEqual([one["name"] for one in added], ["Harbour Map", "notes.md", "harbour.example"])
        self.assertEqual(self.works.resources_rename(ident, 0, "")["resources"][0]["name"], "Harbour Map")
        # one put in before, its whole name kept then: said as the desktop says it too
        row = self.works._row(ident)
        row["resources"] = __import__("json").dumps([{"kind": "file", "target": str(shortcut), "name": "Harbour Map.lnk"}])
        self.assertEqual(self.works.resources(row)[0]["name"], "Harbour Map")
        # its icon: of one put in alone, by its place; a page has none
        asked = []
        ask = lambda n: SimpleNamespace(require=lambda key: ident, int_param=lambda key, default: n)
        route = build_routes(self.app)[("GET", "/api/work/tasks/resources/icon")]
        with mock.patch.object(file_icons, "icon_png", lambda path: asked.append(path) or b"png"):
            self.assertEqual(route(ask(0)).body, b"png")
            for n in (2, 9, -1, -2):                     # a page, none there, no work folder yet, nonsense
                with self.assertRaises(ApiError):
                    route(ask(n))
        self.assertEqual(asked, [str(shortcut)])
        self.assertIsNone(file_icons.icon_png(str(place / "gone.txt")))
        if sys.platform == "win32":
            from PIL import Image
            made = file_icons.icon_png(str(place))
            picture = Image.open(io.BytesIO(made))
            self.assertEqual((picture.format, picture.size, picture.mode), ("PNG", (96, 96), "RGBA"))
            self.assertGreater(picture.getextrema()[3][1], 0, "something to be seen")
            self.assertIs(file_icons.icon_png(str(place)), made, "asked of the shell once")
        # "Opening…" on it from the press till its window is in front (2026-12-10: "点击一个resources之后要有openning的提示"),
        # the press again meanwhile nothing - run as it is, in node
        self._opening_said_till_its_window_comes()
        # dropped in: the files alone sent to the host, never a copy of the page with them (pywebview's way, seconds)
        self.assertEqual(panel_host.dropped_paths([SimpleNamespace(Path="C:/a.txt"), SimpleNamespace(Path=""), object()]),
                         ["C:/a.txt"])
        self.assertEqual(panel_host.dropped_paths(None), [])
        source = inspect.getsource(panel_host.take_dropped_paths)
        self.assertLess(source.index("if take_dropped_files(window):"), source.index("DOMEventHandler"))
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('host.postMessageWithAdditionalObjects("FilesDropped", files);', notes)
        self.assertIn('core.ExecuteScriptAsync("window.sideDropNative = true")',
                      inspect.getsource(panel_host.take_dropped_files))
        self.assertIn("if (!window.sideDropNative || !host || !host.postMessageWithAdditionalObjects) return false;", notes)

    def test_its_resources_each_at_its_place_from_the_foot_dragged_to_any(self) -> None:
        """The user, 2026-12-10: "default是从下往上堆叠" - "每个slot都有一个位置，可以拖动到中间的slot放下"."""
        import json
        import shutil
        import subprocess
        ident = self.ask("Write the harbour privacy page")["work"]
        add = lambda *names: self.works.resources_add(ident, [{"url": f"https://{name}.example/"} for name in names])["resources"]
        seen = lambda said: {one["name"][0]: one["slot"] for one in said}
        kept = lambda: seen(self.works.resources(self.works._row(ident)))
        self.assertEqual(seen(add("a", "b", "c")), {"a": 0, "b": 1, "c": 2}, "from the foot up")
        self.assertEqual(seen(self.works.resources_place(ident, [5, 1, 2])["resources"]), {"a": 5, "b": 1, "c": 2})
        self.assertEqual(kept(), {"a": 5, "b": 1, "c": 2}, "a free place left free")
        self.assertEqual(seen(add("d", "e")), {"a": 5, "b": 1, "c": 2, "d": 0, "e": 3}, "a new one at the lowest free")
        self.works.resources_remove(ident, 1)
        self.assertEqual(kept(), {"a": 5, "c": 2, "d": 0, "e": 3}, "the others stay where they are")
        for wrong in ([0, 1], [0, 0, 1, 2], [0, 1, 2, -1], [0, 1, 2, "3"], [0, 1, 2, True], None):
            self.assertTrue(self.works.resources_place(ident, wrong).get("error"), wrong)
        self.assertTrue(self.works.resources_place("cw_none", []).get("error"))
        # put in before they had places: in their order, from the foot
        row = self.works._row(ident)
        row["resources"] = json.dumps([{"kind": "url", "target": f"https://{name}.example/", "name": name} for name in "xyz"])
        self.assertEqual(seen(self.works.resources(row)), {"x": 0, "y": 1, "z": 2})
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('api.post("/api/work/tasks/resources/place", { id, slots: now })', notes)
        if not shutil.which("node"):
            return
        cut = lambda start, end: notes[notes.index(start):notes.index(end, notes.index(start))]
        script = (cut("const SIDE_TASK_RES_GAP", "function sideTaskResFit(") + cut("function sideTaskResSeats(", "async function sideTaskResAdd(")
                  + cut("function sideTaskResNearest(", 'document.addEventListener("pointerdown"')
                  + "const list = { dataset: { cols: '2', rows: '3' } };"
                  "const tiles = [0, 1, 2].map(() => ({ style: {}, dataset: {} }));"
                  "sideTaskResSeat(list, tiles, [0, 3, 4]);"
                  "const r = (left, top) => ({ left, top, right: left + 50, bottom: top + 70 });"
                  "const places = [r(0, 140), r(54, 140), r(0, 70), r(54, 70), r(0, 0), r(54, 0)];"
                  "console.log(JSON.stringify([tiles.map((t) => t.style.gridRow + '/' + t.style.gridColumn),"
                  " sideTaskResSeats([0, 9, 5, 7], 6), sideTaskResSeats([2, 0], 6),"
                  " [[10, 200], [90, 100], [90, -50], [20, 400]].map(([x, y]) => sideTaskResNearest(places, x, y)),"
                  " [436, 400, 348, 372, 20].map((room) => { const one = sideTaskResRows(room, 40); return [one.rows, one.high, one.icon]; })]))")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [
            ["3/1", "2/2", "1/1"], [0, 4, 5, 3], [2, 0], [0, 3, 5, 0],
            # its whole room made places ("感觉这里还可以再放一个位置"): five that fit; four and most of a fifth - five, a little
            # lower; four that fit; four and a little - four, a little higher; none that fits - one
            [[5, 84, 40], [5, 76, 32], [4, 84, 40], [4, 90, 40], [1, 72, 28]]])

    def _opening_said_till_its_window_comes(self) -> None:
        import shutil
        import subprocess
        if not shutil.which("node"):
            return
        done = subprocess.run(["node", str(ROOT / "tests" / "side_res_opening.js"),
                               str(ROOT / "personalized_agent" / "api" / "web" / "notes.js")],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.split("\n")[:6], [
            "pressed: busy, pressed again: asked 1", "its window in front at once: still said", "a moment later: gone",
            "a file, no window seen: gone after 4000", "a program, no window seen: gone after 12000",
            "not opened: gone at once, said why: it could not be opened"])

    def test_what_waits_dragged_taller_or_shorter_and_kept(self) -> None:
        """The user, 2026-12-12: "waiting for you 这个界面也可以resize" - and its box had stood as its head alone, a scroll
        bar beside it ("不能expand"): never lower than a few lines."""
        import json, shutil, subprocess
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        css = (ROOT / "personalized_agent" / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        shown = notes[notes.index("function sideTaskShow("):notes.index("function sideTaskAsksHtml(")]
        self.assertLess(shown.index('<div class="side-task-asks"></div>'), shown.index('<div class="side-task-asks-grip"'))
        self.assertLess(shown.index('<div class="side-task-asks-grip"'), shown.index('<div class="side-task-log" role="log">'))
        self.assertIn("max-height: max(160px, min(50vh, calc(100vh - 230px)));", css)
        self.assertIn(":has(.side-task-ask-list):not(.folded) + .side-task-asks-grip { display: block; }", css)
        if not shutil.which("node"):
            self.skipTest("no node here")
        part = notes[notes.index("const SIDE_TASK_ASKS_HEIGHT"):notes.index("function sideTaskAsksSqueezed")]
        script = """
const kept = {}; const localStorage = {getItem: (k) => kept[k] ?? null, setItem: (k, v) => { kept[k] = v; }};
const window = {innerHeight: 840}; let down = null;
const document = {addEventListener: (type, fn) => { if (type === "pointerdown") down = fn; },
  documentElement: {classList: {contains: (name) => name === "side-drawer-page"}}};
const sideZoomNow = () => 1;
const make = (cls, tall) => ({classList: {_: new Set(cls), contains(n) { return this._.has(n); }, add(n) { this._.add(n); },
  remove(n) { this._.delete(n); }}, style: {}, on: {}, getBoundingClientRect: () => ({height: tall}),
  addEventListener(t, f) { this.on[t] = f; }, removeEventListener(t) { delete this.on[t]; }, setPointerCapture() {}});
const cli = make(["side-task-cli"], 660), asks = make(["side-task-asks"], 370), grip = make(["side-task-asks-grip"], 10);
asks.closest = () => cli; grip.closest = (s) => (s === ".side-task-asks-grip" ? grip : null); grip.previousElementSibling = asks;
""" + part + """
const drag = (from, to) => { down({button: 0, target: grip, clientY: from, preventDefault() {}});
  grip.on.pointermove({clientY: to}); grip.on.pointerup(); };
drag(500, 300); const up = asks.style.maxHeight, keptUp = kept["side-task-asks-height"];
drag(300, 3000); const most = asks.style.maxHeight;
drag(300, -3000); const least = asks.style.maxHeight;
asks.style.maxHeight = ""; sideTaskAsksHeight(asks); const again = asks.style.maxHeight;
drag(300, 380); asks.style.maxHeight = ""; sideTaskAsksHeight(asks);
process.stdout.write(JSON.stringify({up, keptUp, most, least, again, tall: asks.style.maxHeight, moving: grip.classList.contains("moving")}));"""
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)
        self.assertEqual((said["up"], said["keptUp"]), ("170px", "170"), "200 px up from 370")
        self.assertEqual(said["most"], "550px", "the lines and the prompt kept under it: its column less 110")
        self.assertEqual(said["least"], "60px", "never under a few lines")
        # Drawn again as the user left it - no cap by the window's height that a zoomed page reads otherwise (2026-12-12:
        # "如果我resize了这个card, 好像会自动刷新回原size").
        self.assertEqual(said["again"], "60px", "kept for the next look and the next task's panel")
        self.assertEqual(said["tall"], "450px", "made taller, drawn again as tall")
        self.assertFalse(said["moving"])

    def test_what_waits_and_each_approval_card_can_be_chatted_about(self) -> None:
        """The user, 2026-12-12: "waiting for you或者各种approval的card, 也有chat about this 按钮，我可以在主界面问"."""
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        asks = notes[notes.index("function sideTaskAsksHtml("):notes.index("function sideTaskLook")]
        self.assertIn('carded(one) ? "" : sideChatAboutHtml({ kind: "task", id: String(said.id || ""),', asks,
                      "each that waits - a card drawn whole has its own")
        card = notes[notes.index("function sideActionHtml("):notes.index("function sideCommandsRanHtml(")]
        self.assertIn('sideChatAboutHtml({ kind: "approval", id: String(one.id || ""),', card)
        self.assertLess(card.index("data-action-decline"), card.index('kind: "approval"'), "beside Approve and Decline")
        # Pressed in a drawer's own window, it is the side panel's chat that takes it.
        self.assertIn("if (SIDE_DRAWER_PAGE) sideApartSay({ chatAbout: about }); else sideChatAbout(about);\n});", notes)
        self.assertIn("else if (said.chatAbout) sideChatAbout(said.chatAbout);", notes)

    def test_its_panel_as_a_cli_its_live_line_and_its_asks_folded(self) -> None:
        """The user, 2026-12-09: "能不能做成一个类似claude cli的显示界面，就是会不断的update当前的具体进度" - "面板顶部，可以
        collapse"."""
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        shown = notes[notes.index("function sideTaskShow("):notes.index("function sideTaskAsksHtml(")]
        # What waits on top of its lines, in their column alone - its resources the whole height beside them (2026-12-09:
        # "waiting for you 可以只在chat框展开，就是给更多的resources的空间").
        self.assertLess(shown.index('<div class="side-task-cli">'), shown.index('<div class="side-task-asks">'))
        self.assertLess(shown.index('<div class="side-task-asks">'), shown.index('<div class="side-task-log" role="log">'))
        self.assertLess(shown.index('<div class="side-task-log" role="log">'), shown.index('class="side-task-say"'))
        self.assertIn('<span class="side-task-prompt" aria-hidden="true">&gt;</span>', shown)
        self.assertIn("sideTask.ticking = setInterval(tick, 1000);", notes, "its time counted each second")
        self.assertIn('sideWords("esc to interrupt")', notes)
        self.assertIn('<button type="button" class="side-task-asks-head" aria-expanded="true">', notes)
        css = (ROOT / "personalized_agent" / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-task-asks.folded .side-task-ask-list { display: none; }", css)
        self.assertIn("html.side-drawer-page #side-drawer-task .side-task-log { flex: 1 1 auto;", css, "its lines fill it")
        # What waits never squeezed to a sliver by the lines (2026-12-09: "这个按钮没有展开").
        self.assertIn("html.side-drawer-page #side-drawer-task .side-task-asks { flex: 0 0 auto; max-height: 50vh;", css)
        # Its work directory an icon, "Work directory" or as the user named it, its path on hovering it (2026-12-09:
        # "工作目录可以是work directory ... 鼠标放在上面久了会显示具体directory").
        self.assertIn('textContent = String(said.workdir_name || "") || sideWords("Work directory");', notes)
        self.assertIn('workdir.title = path || sideWords("Its work has no folder yet");', notes)
        self.assertIn(".side-task-workdir-icon { font-size: 30px;", css)
        # Each resource an icon, one column, two or three as they grow many (2026-12-09: "每个文件加入之后都是一个图标。另外
        # 图标是会随着数量增多变小，比如变成2列，3列这种").
        self.assertIn("const SIDE_TASK_RES_COLS = [{ cols: 1, icon: 40 }, { cols: 2, icon: 30 }, { cols: 3, icon: 22 }];", notes)
        self.assertIn("grid-template-columns: repeat(var(--res-cols, 1), minmax(0, 1fr));", css)
        self.assertIn(".side-task-res-icon { flex: none; font-size: var(--res-icon, 40px);", css)
        self.assertIn("  sideTaskResFit(list);\n  // ITS WORK DIRECTORY AN ICON", notes, "fitted each time it is drawn")
        # Opened at one press, renamed by F2 alone (2026-12-10: "还是改成单击打开，重命名只是f2").
        self.assertIn("if (event.detail > 1) return;                              // the second of two presses", notes)
        self.assertIn('if (event.key !== "F2" || event.altKey || event.shiftKey || event.ctrlKey || event.metaKey) return;', notes)
        self.assertEqual(notes.count("sideTaskResRename(at)"), 2, "its own definition and F2's - no press renames")
        self.assertNotIn("SIDE_TASK_RES_RENAME_MS", notes)
        self.assertIn('if (typing && typing.classList && typing.classList.contains("side-task-rename")) return;', notes,
                      "Esc in a name being typed never stops the work")

    def test_its_clicks_in_its_panel_alone_and_no_chat_about_it(self) -> None:
        from personalized_agent.api.routes import build_routes
        said = self.ask("Write the harbour privacy page")
        ident, thing = said["work"], said["thing"]
        self.session = {"project": thing, "run": "run_t", "state": "idle", "todos": [thing]}
        self.runs["run_t"] = {"status": "waiting for you", "unit_id": "u", "plan": {}}
        sent = []
        with mock.patch.object(self.app.delivery, "send", side_effect=lambda *a, **k: sent.append(a)):
            request = self.app.action_requests.request("publish", "Publish the page", "For the site", "It goes live",
                                                       run="run_t")
        self.assertEqual(sent, [], "no 'go to Approvals' notice: its panel shows it")
        with mock.patch.object(self.app.approvals, "waiting_works", return_value=[]):
            listed = build_routes(self.app)[("GET", "/api/action-requests")](_Ask())
        row = next(one for one in listed["pending"] if one["id"] == request["id"])
        self.assertEqual(row["task"], ident, "named by its task: drawn in its panel")
        self.assertEqual(listed["count"], 0, "not counted in Approvals")
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("const rows = sideActions.pending.filter((one) => !one.task);", notes, "left out of Approvals")
        self.assertIn("sideActionHtml(sideActions.pending.find((row) => row.id === one.id))", notes, "its whole card")
        self.assertIn('<form class="side-task-say" data-task-say=', notes, "a box to type in")
        # STOPPED BY Esc OR Ctrl+C, NO BUTTON (the user, 2026-12-09: "ctrl C 或者ESC打断，不保留按钮").
        self.assertNotIn('data-task-interrupt="', notes)
        self.assertIn('await api.post("/api/work/tasks/interrupt", { id });', notes)
        self.assertNotIn('escapeHtml(sideWords("Chat about it"))}</button></div></div>`;', notes, "Chat about it gone")
        self.assertIn('!String(id).startsWith("cw_")', notes, "See its progress: a task's alone")

    def test_a_thing_asked_in_the_chat_woken_by_the_background_asks_in_approvals(self) -> None:
        """The user, 2026-12-04: "我当时的规则是，chat发起的work放在work session里，这个是后台工作吧" - "做1"."""
        from personalized_agent.agent.work_stage.sessions import WorkSessions
        from personalized_agent.api.routes import build_routes
        said = self.ask("Upload the harbour extension")
        ident, thing = said["work"], said["thing"]
        self.runs["run_t"] = {"status": "waiting for you", "unit_id": "u", "plan": {}}
        # Its stretch begun from the chat: the task's.
        self.session = {"project": thing, "run": "run_t", "state": "idle", "todos": [thing],
                        "items": [{"todo": thing, "woken_by": "chat"}]}
        self.assertEqual(self.works.task_of_run("run_t"), ident)
        # Woken since by the background (the state step's item): the background's - asked in Approvals, counted.
        items = [{"todo": thing, "woken_by": "item_1"}]
        self.session = dict(self.session, items=items, by_chat=WorkSessions.stretch_from_chat(self.session, items))
        self.assertFalse(self.session["by_chat"])
        self.assertEqual(self.works.task_of_run("run_t"), "")
        with mock.patch.object(self.app.delivery, "send", return_value=None):
            request = self.app.action_requests.request("publish", "Publish harbour-1.2.zip", "For the store",
                                                       "It goes live", run="run_t")
        with mock.patch.object(self.app.approvals, "waiting_works", return_value=[]):
            listed = build_routes(self.app)[("GET", "/api/action-requests")](_Ask())
        row = next(one for one in listed["pending"] if one["id"] == request["id"])
        self.assertNotIn("task", row, "not drawn in the chat task's panel")
        self.assertEqual(listed["count"], 1, "counted in Approvals")
        # The user's decision on what it asked carries its stretch on as it was.
        decision = [{"todo": thing, "woken_by": "decision:run_t"}]
        self.assertFalse(WorkSessions.stretch_from_chat({"by_chat": False}, decision))
        self.assertTrue(WorkSessions.stretch_from_chat({"by_chat": True}, decision))
        self.assertTrue(WorkSessions.stretch_from_chat({"by_chat": False}, [{"todo": thing, "woken_by": "chat"}]))

    def test_a_background_matter_is_never_added_to_its_work_given_as_a_reference(self) -> None:
        """The user, 2026-11-30: "没有的话新开一个work, 但是可能能用到之前做好的deliverable, 这时候新的work和后台work是不合并的"."""
        background = self.app.things.add("Harbour tide report", source="heartbeat")
        with mock.patch("personalized_agent.agent.things.works.works_of", return_value=[
                {"title": "Tide report draft", "state": "done", "run": "run_bg", "made": ["Tide report v1"]}]):
            self.runs["run_bg"] = {"status": "done", "folder": "C:/work/harbour tide report", "plan": {}}
            said = self.ask("Write a one-page summary of the tide report", thing=background["id"])
        self.assertNotEqual(said["thing"], background["id"], "a thing of its own")
        self.assertTrue(self.works.owns(said["thing"]))
        self.assertFalse(self.works.owns(background["id"]), "the background matter untouched")
        handed = self.told[-1][1]
        self.assertIn("EARLIER WORK ON A RELATED MATTER - Harbour tide report - ANOTHER WORK'S, NOT THIS ONE", handed)
        self.assertIn("- Tide report draft (done) - its folder: C:/work/harbour tide report - it made: Tide report v1",
                      handed)
        # More said of its own task: the same one.
        again = self.ask("Make it shorter", thing=said["thing"])
        self.assertEqual(again["thing"], said["thing"])
        from personalized_agent.agent.core.agent_core import SYSTEM_PROMPT
        self.assertIn("FIRST LOOK WHETHER IT IS DONE ALREADY", SYSTEM_PROMPT)

    def _things(self) -> int:
        return int(self.app.db.query_one("SELECT COUNT(*) AS n FROM things")["n"])

    def test_one_thing_made_when_none_is_named(self) -> None:
        """The user, 2026-12-07 (go2): a thing just made was taken for another matter's - a second one made, the first
        left open for the work stage to run as a work of its own; "可以"."""
        before = self._things()
        first = self.ask("Write the harbour privacy page")
        self.assertEqual(self._things(), before + 1, "no thing named: one made")
        apart = self.ask("Draw the harbour patrol map")
        self.assertEqual(self._things(), before + 2, "a new one, one more")
        self.assertNotEqual(apart["thing"], first["thing"])
        for said in (first, apart):
            self.assertTrue(self.works.owns(said["thing"]))
        self.assertEqual([one[0] for one in self.told], [first["thing"], apart["thing"]], "each told once")
        # a background matter's: one of the chat's own made, the background one neither typed nor added to
        background = self.app.things.add("Harbour tide report", source="heartbeat")
        before = self._things()
        with mock.patch("personalized_agent.agent.things.works.works_of", return_value=[]):
            other = self.ask("Summarise the tide report", thing=background["id"], type="harbour report")
        self.assertEqual(self._things(), before + 1)
        self.assertNotEqual(other["thing"], background["id"])
        self.assertEqual(str(self.app.things.get(background["id"]).get("type") or ""), "", "the background's untyped")

    def test_a_name_that_is_no_thing_begins_nothing_and_lists_the_chats_works(self) -> None:
        """The user, 2026-12-07 (go2: "Go2 巡航搭建", the button's name, began a work beside it): "报错是继续让模型判断吗" -
        told so, the model hands it over again; "好的"."""
        first = self.ask("Write the harbour privacy page")
        before, told = self._things(), len(self.told)
        said = self.ask("Add a cookie notice", thing="隐私页")               # its button's name, no thing's
        self.assertIn("nothing handed over", said["error"])
        self.assertIn("by its thing's id, not its button's name", said["error"])
        self.assertEqual((self._things(), len(self.told)), (before, told), "nothing made, nothing told")
        self.assertTrue(any(first["thing"] in line for line in said["your_works"]), said["your_works"])
        # handed over again by the id listed: the same work
        again = self.ask("Add a cookie notice", thing=first["thing"])
        self.assertEqual(again["work"], first["work"])
        # by its exact title, as before: found
        self.assertEqual(self.ask("And a footer", project="Harbour privacy page")["work"], first["work"])
        # none from this chat: said so
        other = self.works.start({"instruction": "Sort the harbour photos", "thing": "Harbour photos"},
                                 from_chat="conv_some_other_chat")
        self.assertEqual(other["your_works"], ["(none from this chat lately)"])

    def test_the_chat_is_told_its_works_by_their_things_ids(self) -> None:
        """The user, 2026-12-07 (go2): a session begun again knew its work only by its button's name, and more for it
        began works beside it - "把 work 的 id 给主对话 ... 可以"."""
        first = self.ask("Write the harbour privacy page")
        cut = self.works.start({"instruction": "Draw the harbour patrol map", "title": "Harbour patrol map",
                                "label": "Harbour p…"}, from_chat=self.side)
        note = self.app._works_of_this_chat_note(self.side)
        self.assertIn("THE WORKS YOU GAVE FROM THIS CHAT, by their things' ids", note)
        self.assertIn(f"“隐私页”: thing {first['thing']}", note)
        self.assertIn(f"“Harbour patrol map”: thing {cut['thing']}", note, "a name cut short: its title")
        self.assertLess(note.index(cut["thing"]), note.index(first["thing"]), "the newest first")
        self.assertIn("assign_work with its thing id, never its name", note)
        self.assertEqual(self.app._works_of_this_chat_note("conv_some_other_chat"), "", "only this chat's works")
        self.app.things.update(cut["thing"], by="test", status="closed")
        self.assertNotIn(cut["thing"], self.app._works_of_this_chat_note(self.side), "a closed one left out")
        self.app.db.execute("UPDATE chat_works SET removed_at = 'x' WHERE id = ?", (first["work"],))
        self.assertEqual(self.app._works_of_this_chat_note(self.side), "", "a removed one left out")
        self.assertIn("_works_of_this_chat_note(conversation_id)",
                      inspect.getsource(type(self.app)._more_context), "given with the chat's notes")

    def test_a_deliverable_changed_is_told_to_the_main_agent(self) -> None:
        """The user, 2026-11-30: the email was fixed in its instructions and the main agent, not knowing, fixed the copy in
        Gmail apart - "When a work changes a deliverable, report it to the main agent ... 就可以了"."""
        from types import SimpleNamespace
        from personalized_agent.agent.work import handed
        from personalized_agent.agent.work.runner import Run
        told = []
        first = handed.checked({"kind": "email", "title": "Email to Ada: harbour records", "to": ["ada@example.org"],
                                "subject": "Harbour records", "body": "They are all at Harbour Registry."}, lambda p: None)
        run = SimpleNamespace(plan={"handed": [first], "work_stage": {"chat": "1"}}, id="run_h1",
                              _event=lambda *a, **k: None, _chat_task=lambda: True,
                              owner=SimpleNamespace(save=lambda r: None, report_to_chat=told.append))
        Run._hand_over(run, dict(first))                       # handed again, the same words: nothing told
        self.assertEqual(told, [])
        Run._hand_over(run, dict(first, body="They go in the hosting account, not at Harbour Registry."))
        self.assertEqual(len(told), 1)
        self.assertEqual(told[0]["updated"]["title"], "Email to Ada: harbour records")
        self.assertIn("not at Harbour Registry", told[0]["report"])
        self.assertTrue(told[0]["report"].startswith("DELIVERABLE CHANGED - email"))
        # TOLD TO THE MAIN AGENT WITH EACH MESSAGE (app._works_changed_note), the work of this chat
        said = self.ask("Write the harbour privacy page")
        task = self.app.db.query_one("SELECT id, from_chat FROM chat_works WHERE thing = ?", (said["thing"],))
        import json as _json
        from personalized_agent.agent.things.store import now_iso
        self.app.db.execute("INSERT INTO kv (key, value) VALUES (?, ?)", (f"work_updated:{task['id']}", _json.dumps(
            {"report": told[0]["report"], "at": now_iso(), "run": "run_h1", "updated": told[0]["updated"]})))
        note = self.app._works_changed_note(task["from_chat"] or self.app.side_conversation())
        self.assertIn("WHAT YOUR WORKS FROM THIS CHAT CHANGED LATELY", note)
        self.assertIn("not at Harbour Registry", note)
        self.assertIn("a copy the user made elsewhere", note)
        self.assertEqual(self.app._works_changed_note("conv_some_other_chat"), "", "only this chat's works")

    def test_a_chat_tasks_run_is_watched_and_reviewed_as_a_background_ones(self) -> None:
        """The user, 2026-11-30: "从chat开始的work也要加monitor 和reviewer" (earlier: "对chat 发起的工作，不需要审核/监督")."""
        import json as _json
        from personalized_agent.agent.work import runner
        said = self.ask("Write the harbour privacy page")
        work = self.app.work
        self.assertIs(work.chat_owned.__func__, type(self.works).owns, "asked in the application's own process")
        self.assertEqual(work._chat_marked({"project": said["thing"], "title": "x"})["chat"], "1")
        background = self.app.things.add("Harbour tide report", source="heartbeat")
        self.assertNotIn("chat", work._chat_marked({"project": background["id"], "title": "y"}))
        # A run carried on: marked in its kept plan before it goes on.
        self.app.db.execute("INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, log, final, "
                            "started_at, ended_at, updated_at) VALUES ('run_c', 'u', 'n', '', 'waiting for you', '', ?, "
                            "'[]', '{}', '', '', '')", (_json.dumps({"work_stage": {"project": said["thing"]}}),))
        work._mark_chat_run("run_c")
        kept = _json.loads(self.app.db.query_one("SELECT plan FROM work_runs WHERE id = 'run_c'")["plan"])
        self.assertEqual(kept["work_stage"]["chat"], "1")
        # Its run: the final checks (the reviewer's, the quality and privacy checks) and the monitor, as any work's.
        run = runner.Run.__new__(runner.Run)
        run.owner = mock.Mock(final_checks=True)
        run.plan = {"work_stage": {"project": said["thing"], "chat": "1"}}
        self.assertTrue(run._chat_task())
        self.assertTrue(run._checks_on(), "a chat task's: checked too")
        run.plan = {"work_stage": {"project": background["id"]}}
        self.assertTrue(run._checks_on(), "a background work's: checked")
        source = (ROOT / "personalized_agent" / "agent" / "work" / "runner.py").read_text(encoding="utf-8")
        self.assertIn("if self.variant == QUICK and self.monitor is None:", source)
        self.assertNotIn("and not self._chat_task()", source)

    def test_an_answer_or_a_click_is_a_line_in_its_panel_at_once(self) -> None:
        """The user, 2026-11-30: "这里我已经回复了，你要迅速写一个user 回复了什么什么"."""
        said = self.ask("Upload WaterMelon 0.0.11")
        ident, thing = said["work"], said["thing"]
        self.session = {"project": thing, "run": "run_t", "state": "idle", "todos": [thing]}
        self.runs["run_t"] = {"status": "waiting for your answer", "unit_id": "u", "plan": {}}
        with mock.patch.object(self.app, "continue_work", return_value="its thing"):
            self.app._work_question_answered({"run": "run_t", "question": "Which publisher?", "answer": "The group's"})
            self.app.action_request_answered({"id": "areq_1", "kind": "publish", "status": "approved", "run": "run_t",
                                              "what": "Upload WaterMelon 0.0.11"})
        lines = [(one["who"], one["text"]) for one in self.works.progress(ident)["said_here"]]
        self.assertEqual(lines, [("you", "answered: The group's"), ("you", "approved: Upload WaterMelon 0.0.11")])
        self.assertEqual(self.works.progress(ident)["state"], "running", "carrying on at once")
        # Typed in the panel: its own line already - not said twice.
        with mock.patch.object(self.app, "work_questions", return_value=[
                {"id": "ap_q2", "question": "Which month?", "status": "open"}]), \
                mock.patch.object(self.app.approvals, "decide",
                                  side_effect=lambda key, yes, text="": self.app._work_question_answered(
                                      {"run": "run_t", "question": "Which month?", "answer": text}) or {"done": True}), \
                mock.patch.object(self.app, "continue_work", return_value="its thing"):
            self.works.db.execute("UPDATE chat_works SET nudged_at = '' WHERE id = ?", (ident,))
            self.works.say(ident, "March")
        texts = [one["text"] for one in self.works.progress(ident)["said_here"]]
        self.assertEqual(texts[-1], "March")
        self.assertNotIn("answered: March", texts)

    def test_its_waits_said_once_whole_after_its_run_stopped(self) -> None:
        """The user, 2026-12-04: "不需要每多一件就给我发清单。他把自己能做好的所有东西都弄好之后给我发清单就行"; "你的输出不够
        structured, 清单看起来很累"."""
        said = self.ask("Upload the harbour extension")
        ident, thing = said["work"], said["thing"]
        self.session = {"project": thing, "run": "run_t", "state": "working", "todos": [thing]}
        self.runs["run_t"] = {"status": "running", "unit_id": "u", "plan": {"rounds": [{"n": 1, "objective": "pack"}]}}
        self.going.add("run_t")
        self.app.action_requests.request("publish", "Send harbour-1.2.zip to the add-on store", "For the store",
                                         "It goes live", run="run_t")
        self.works.look()
        self.app.action_requests.request("publish", "Publish harbour-1.2.zip to the web store", "For the store",
                                         "It goes live", run="run_t")
        with mock.patch.object(self.app, "work_questions", return_value=[
                {"id": "ap_q1", "question": "Is the new code committed yet?", "status": "open"}]):
            self.works.look()

            def waits():
                return [one for one in self.app.conversations.messages(self.side, limit=None)
                        if (one.get("metadata") or {}).get("kind") == "chat_work_waiting"]
            self.assertEqual(waits(), [], "nothing said while its run still works")
            self.going.discard("run_t")
            self.runs["run_t"]["status"] = "waiting for you"
            self.session["state"] = "idle"
            self.works.look()
            self.works.look()
        self.assertEqual(len(waits()), 1, "said once, whole")
        self.assertEqual(waits()[0]["content"].split("\n"), [
            "Upload the harbour extension is waiting for you:" if not self.works._row(ident).get("label")
            else f"{self.works._row(ident)['label']} is waiting for you:",
            "1. To click: Send harbour-1.2.zip to the add-on store",
            "2. To click: Publish harbour-1.2.zip to the web store",
            "3. To answer: Is the new code committed yet?"])
        # CHAT ABOUT IT, FROM ITS WORD IN THE CHAT (the user, 2026-12-04: "为什么这个不能chat about this" - "加上").
        from personalized_agent.agent import chat_about
        words, about = chat_about.said_about(self.app, {"kind": "task", "id": ident, "title": "is waiting for you"})
        self.assertEqual(about["kind"], "task")
        self.assertIn(thing, words, "its thing, for the tools that take it")
        self.assertIn("Send harbour-1.2.zip to the add-on store", words)
        self.assertIn("a click", words)
        self.assertIn("run_t", words)
        self.assertEqual(chat_about.said_about(self.app, {"kind": "task", "id": "cw_none", "title": "x"})[1]["kind"],
                         "task", "a work gone: its title alone")
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('sideChatAboutHtml({ kind: "task", id: String(id), title: said })', notes, "its button")

    def test_a_run_held_for_a_click_says_its_list_once_it_settled(self) -> None:
        """The user, 2026-12-04: "是的" - a run standing still for the user's click has done what it could; its list
        said once nothing more came for a while, else it would never come."""
        from personalized_agent.agent.work import chat_work
        said = self.ask("Upload the harbour extension")
        ident, thing = said["work"], said["thing"]
        self.session = {"project": thing, "run": "run_t", "state": "working", "todos": [thing]}
        self.runs["run_t"] = {"status": "waiting for you", "unit_id": "u", "plan": {}}
        self.going.add("run_t")                           # held in its call, waiting for the click
        self.app.action_requests.request("publish", "Send harbour-1.2.zip to the add-on store", "For the store",
                                         "It goes live", run="run_t")

        def waits():
            return [one for one in self.app.conversations.messages(self.side, limit=None)
                    if (one.get("metadata") or {}).get("kind") == "chat_work_waiting"]
        clock = [1000.0]
        with mock.patch.object(chat_work.time, "monotonic", side_effect=lambda: clock[0]):
            self.works.look()
            clock[0] += 30
            self.app.action_requests.request("publish", "Publish harbour-1.2.zip to the web store", "For the store",
                                             "It goes live", run="run_t")
            self.works.look()
            clock[0] += chat_work.WAITS_SETTLE_SECONDS - 1
            self.works.look()
            self.assertEqual(waits(), [], "a new one came: its wait counted again")
            clock[0] += 2
            self.works.look()
            self.works.look()
        self.assertEqual(len(waits()), 1)
        self.assertEqual(waits()[0]["content"].count("To click:"), 2)

    def test_where_it_stands_its_colour_what_it_waits_for_and_its_button_till_closed(self) -> None:
        said = self.ask("Write the harbour privacy page")
        ident, thing = said["work"], said["thing"]
        self.assertEqual(self.works.tasks()[0]["state"], "starting")
        self.session = {"project": thing, "run": "run_t", "state": "working", "todos": [thing]}
        self.runs["run_t"] = {"status": "running", "unit_id": "u", "plan": {"rounds": [{"n": 1, "objective": "draft"}]}}
        self.going.add("run_t")
        self.assertEqual(self.works.tasks()[0]["state"], "running")
        # Waiting for the user's click: what, by id - for its buttons.
        request = self.app.action_requests.request("publish", "Publish the page", "For the site", "It goes live",
                                                   run="run_t")
        self.going.discard("run_t")
        self.runs["run_t"]["status"] = "waiting for you"
        self.session["state"] = "idle"
        row = dict(self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (ident,)))
        state = self.works.state(row)
        self.assertEqual(state["state"], "waiting")
        self.assertEqual(state["asks"], [{"kind": "request", "id": request["id"], "asked_at": request["created_at"],
                                           "first_at": request["created_at"],
                                          "what": "Publish the page", "request_kind": "publish", "shows": ""}])
        self.assertEqual(self.works.progress(ident)["asks"][0]["id"], request["id"])
        # Said once in its chat, with its link.
        self.works.look()
        self.works.look()
        waits = [one for one in self.app.conversations.messages(self.side, limit=None)
                 if (one.get("metadata") or {}).get("kind") == "chat_work_waiting"]
        self.assertEqual(len(waits), 1)
        # Done as its run says: still shown - only the user closes it.
        self.app.action_requests.answer_by_click(request["id"], False)
        self.runs["run_t"].update(status="done", plan={"handed": [{"kind": "file", "title": "privacy.md"}]})
        self.assertEqual(self.works.tasks()[0]["state"], "done")
        self.works.look()
        # ITS RECORD TOUCHED AFTER ITS END (a version saved): not said again (the user, 2026-11-30: "is done" twice)
        self.runs["run_t"]["updated_at"] = "2026-11-30T22:15:00+00:00"
        self.works.look()
        done = [one for one in self.app.conversations.messages(self.side, limit=None)
                if (one.get("metadata") or {}).get("kind") == "chat_work_done"]
        self.assertEqual(len(done), 1)
        self.assertIn("privacy.md", done[0]["content"])
        self.assertEqual(len(self.works.tasks()), 1, "done, it stays till the user closes it")
        self.assertTrue(self.works.close_panel(ident))
        self.assertEqual(self.works.tasks(), [], "closed - the work goes on")
        self.assertEqual(self.works.show_panel(thing=thing), ident)
        self.assertEqual(len(self.works.tasks()), 1, "shown again")
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)
        self.assertEqual(routes[("POST", "/api/work/tasks/close")](_Ask({"id": ident})), {"closed": True})
        tools = {one.name for one in self.app.agent.tools.specs}
        self.assertIn("show_progress", tools)
        self.assertEqual(self.app.agent.tools.call("show_progress", {"thing": thing}), {"shown": ident})

    def test_heard_when_it_needs_you_and_when_done_unless_switched_off(self) -> None:
        """"如果需要approve, done什么的也是有音效的 ... 这个可以在setting里设置关掉"; "这个要打包发给用户"."""
        from personalized_agent.common import sound
        from personalized_agent.common.config.schema import SettingField  # noqa: F401
        played = []
        said = self.ask("Write the harbour privacy page")
        thing = said["thing"]
        self.session = {"project": thing, "run": "run_t", "state": "idle", "todos": [thing]}
        self.runs["run_t"] = {"status": "waiting for you", "unit_id": "u", "plan": {}, "updated_at": "1"}
        self.app.action_requests.request("publish", "Publish the page", "For the site", "It goes live", run="run_t")
        with mock.patch.object(sound, "play_task_sound", side_effect=lambda kind: played.append(kind) or True):
            self.works.look()
            self.works.look()
            self.assertEqual(played, [sound.NEEDS_YOU], "once, as it newly needs you")
            [request] = self.app.action_requests.pending()
            # THE SAME CARD ASKED AGAIN: a new wait - said and heard anew (2026-11-30)
            self.app.action_requests.answer_by_click(request["id"], False)
            self.works.look()
            before = len(played)
            self.app.action_requests.ask_again(request["id"])
            self.works.look()
            self.assertEqual(played[before:], [sound.NEEDS_YOU], "asked again: heard again")
            # ITS PANEL CLOSED: not heard (the user, 2026-11-30: "只对挂在sidebar旁边的时候生效")
            self.app.action_requests.answer_by_click(request["id"], False)
            self.app.db.execute("UPDATE chat_works SET panel_closed = '2026-11-30T20:00:00+00:00'")
            self.works.look()
            before = len(played)
            self.app.action_requests.ask_again(request["id"])
            self.works.look()
            self.assertEqual(len(played), before, "its panel closed: not heard")
            self.app.db.execute("UPDATE chat_works SET panel_closed = ''")
            self.app.action_requests.answer_by_click(request["id"], True)
            self.runs["run_t"].update(status="done", updated_at="2")
            self.app.config.set("task_sounds", False)
            before = len(played)
            self.works.look()
            self.assertEqual(len(played), before, "switched off: not heard")
        # Nothing shipped: the machine's own sounds only.
        self.assertEqual(sound.TASK_SOUNDS, {sound.NEEDS_YOU: "chimes.wav", sound.DONE: "notify.wav"})
        self.assertFalse(any(one.suffix == ".wav" for one in (ROOT / "personalized_agent").rglob("*.wav")))

    def test_waiting_on_others_says_what_from_whom_until_when(self) -> None:
        said = self.ask("Write the harbour privacy page")
        thing = said["thing"]
        self.session = {"project": thing, "run": "run_t", "state": "idle", "todos": [thing]}
        self.runs["run_t"] = {"status": "waiting on others", "unit_id": "u", "plan": {}}
        self.stage.waits.add(thing, "Harbour privacy page", "run_t",
                             {"todo": thing, "for": "Wren's review", "from": "Wren", "until": "2099-01-02", "key": "k"})
        row = dict(self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (said["work"],)))
        state = self.works.state(row)
        self.assertEqual(state["state"], "others")
        self.assertEqual(state["waiting_on"]["for"], "Wren's review")

    def test_its_thing_waiting_with_no_wait_kept_is_waiting_not_stopped(self) -> None:
        """2026-12-04: the work step gave it a new wait, the old one ended, none kept in its place - "stopped"."""
        said = self.ask("Write the harbour privacy page")
        thing = said["thing"]
        self.session = {"project": thing, "run": "run_t", "state": "idle", "todos": [thing]}
        self.runs["run_t"] = {"status": "waiting on others", "unit_id": "u", "plan": {}}
        self.app.things.update(thing, status="waiting", waiting={
            "for": "Wren's review of the page", "from": "Wren", "label": "Wren's review", "on": "someone else",
            "until": "2099-01-02T00:00:00+00:00"})
        row = dict(self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (said["work"],)))
        state = self.works.state(row)
        self.assertEqual(state["state"], "others")
        self.assertEqual(state["why"], "Wren's review")
        self.assertEqual(state["waiting_on"]["for"], "Wren's review of the page")

    def test_stopped_said_once_its_record_read_once_a_look(self) -> None:
        """2026-12-04: "stopped" said twice word for word, 0.5 s after its run was carried on - its words from the
        record before, its "said already?" from the record after."""
        said = self.ask("Write the harbour privacy page")
        self.session = {"project": said["thing"], "run": "run_t", "state": "idle", "todos": [said["thing"]]}
        old = {"status": "waiting on others", "unit_id": "u", "plan": {},
               "final": {"ended": "2026-12-04T16:30:00+00:00", "reason": "the cards are pressed"}}
        self.runs["run_t"] = old
        self.works.look()

        def stopped():
            return [one for one in self.app.conversations.messages(self.side, limit=None)
                    if (one.get("metadata") or {}).get("kind") == "chat_work_done"]
        self.assertEqual(len(stopped()), 1)
        # carried on in the middle of the next look: the first read the old record, any later one the new
        reads = iter([old])
        new = dict(old, status="running", final={})
        with mock.patch.object(self.app.work, "run", side_effect=lambda ident: next(reads, new)):
            self.works.look()
        self.assertEqual(len(stopped()), 1, "said once")

    def test_woken_and_queued_to_go_on_is_carrying_on_not_stopped(self) -> None:
        """2026-12-04: both cards pressed, its run not carried on yet - "stopped" while it waited its turn."""
        said = self.ask("Write the harbour privacy page")
        thing = said["thing"]
        self.session = {"project": thing, "run": "run_t", "state": "idle", "todos": [thing]}
        self.runs["run_t"] = {"status": "waiting on others", "unit_id": "u", "plan": {}, "final": {"reason": "pressed"}}
        row = dict(self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (said["work"],)))
        self.assertEqual(self.works.state(row)["state"], "stopped")
        queued = {"waiting": {thing: {"project": thing, "items": [{"todo": thing, "woken_by": "decision:run_t"}]}}}
        with mock.patch.object(self.stage, "_state", return_value=queued):
            self.assertEqual(self.works.state(row)["state"], "running")
        not_woken = {"waiting": {thing: {"project": thing, "items": [{"todo": thing}]}}}
        with mock.patch.object(self.stage, "_state", return_value=not_woken):
            self.assertEqual(self.works.state(row)["state"], "stopped", "queued, not woken: may be dropped")

    def test_its_runs_question_is_asked_in_the_chat_and_its_run_is_its_tasks(self) -> None:
        said = self.ask("Write the harbour privacy page")
        self.session = {"project": said["thing"], "run": "run_t", "state": "idle", "runs": ["run_t"]}
        self.assertEqual(self.works.task_of_run("run_t"), said["work"])


class TheStageTakesItTests(_Stage):
    def test_begun_told_while_it_goes_and_its_report_said_in_its_chat(self) -> None:
        self.assertEqual(self.stage.from_chat("th_h", "Harbour page", "Write it"), {"began": "run_1"})
        told = []
        self.engine.tell = lambda run, words: told.append((run, words)) or True
        self.assertEqual(self.stage.from_chat("th_h", "Harbour page", "And publish it"), {"told": "run_1"})
        self.assertEqual(told, [("run_1", "And publish it")])
        self.assertEqual(len(self.engine.begun), 1, "the same run")
        # Its report: its chat's, not the notification model's.
        self.stage.chat_owned = lambda thing: thing == "th_h"
        self.engine.end("run_1")
        for report in self.stage.sessions.look():
            self.stage._report(report)
        self.assertEqual(self.stage.handoff.pending(), [], "not handed to the notification model")
        self.assertEqual(self.told, [], "not delivered either")
        # Stopped, more said: carried on, that same run.
        del self.engine.tell
        self.stage.from_chat("th_h", "Harbour page", "Also link it from the README")
        self.assertEqual([one["run"] for one in self.engine.carried], ["run_1"])


class ThePanelTests(unittest.TestCase):
    def test_closable_coloured_its_waits_with_their_buttons_and_chat_about_it(self) -> None:
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        styles = (ROOT / "personalized_agent" / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        for one in ('"/api/work/tasks/close"', "data-task-close", "data-task-request", "side-task-asks",
                    'kind: "ongoing", ref:', '"/api/work/tasks/show"'):
            self.assertIn(one, notes)
        for state in ("running", "waiting", "others", "done", "stopped"):
            self.assertIn(f'.side-task-tab[data-state="{state}"]', styles)


class EveryThingHandedOpensItsInstructionsTests(unittest.TestCase):
    """The user, 2026-11-30: "每个有交付物的东西都应该有个open instruction panel, 里面是所有交付物"; "统一交open the
    instruction"; "4个都可以，改"."""

    def test_one_button_named_alike_everywhere(self) -> None:
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        start = js.index("function sideMadeOpenHtml(")
        made = js[start:js.index("function sideOngoingMade(", start)]
        self.assertIn('sideWords("Open what it handed you")', made)
        self.assertIn("const items = sideMadeOpenHtml(run, made);", js, "the notification's card")
        self.assertIn('const made = sideOngoingMade(one);                 // whatever its state', js, "Work's list")
        self.assertIn("sideOngoingLink(line, meta.chat_work, meta.opens)", js, "its word in the chat")
        self.assertIn("sideOngoingLink(told, said.work, said.opens)", js)
        self.assertNotIn('escapeHtml(sideWords("Open"))}</button>', js)

    def test_a_path_in_its_instructions_is_pressed_to_open(self) -> None:
        """The user, 2026-11-30: "为什么这个地方有地址，但是不是超链接" - opened as a work's file is (that run's folders)."""
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("sideLinkPaths(sideMdHtml(note.how), note.run)", js)
        start = js.index("function sideLinkPaths(")
        linked = js[start:js.index("function sideLinkBare(", start)]
        self.assertIn('class="side-file-link" data-file-run=', linked, "the work's file button, /api/work/reveal")
        self.assertIn("if (inside) return part;", linked, "never inside a link already made")
        self.assertIn(r"(?:[A-Za-z]:\\|\/Users\/|\/home\/)", js)

    def test_how_to_use_it_laid_out_and_written_so(self) -> None:
        """The user, 2026-11-30: "可以让instruction用markdown形式输出吗，这样输出更容易读（比如几个命令单独一行之类的)" - "改"."""
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('<div class="side-handed-md">${sideLinkPaths(sideMdHtml(note.how), note.run)}</div>', js)
        start = js.index("function sideMdHtml(")
        md = js[start:js.index("function sideContextDetails(", start)]
        self.assertIn('class="side-md-copy" data-side-copy=', md, "a command's block, copied with a press")
        self.assertIn('` start="${Number(item[1])}"`', md, "step 3 after a block stays 3")
        from personalized_agent.agent.work import handed, tools
        self.assertEqual(handed.HOW_MOST, 2000)
        self.assertIn("written in Markdown", handed.HAND_OVER_RULES)
        self.assertIn("commands in a ``` block, one a line", inspect.getsource(tools))

    def test_three_sizes_its_head_pressed_every_drawer(self) -> None:
        """The user, 2026-11-30: "不要最小化按钮，但是点一下header就是最小化，然后是小屏，最后是现在这样。最小化和小屏是置顶的
        （就是header位置保持不变)"; "这个功能对所有sidebar延展出的panel都加". No window is opened here."""
        from personalized_agent.platform_layer import app_window
        kept = app_window._DRAWER_SIZE["mode"]
        self.addCleanup(app_window._DRAWER_SIZE.__setitem__, "mode", kept)
        for mode, want in (("full", (100, 1000)), ("small", (100, 400)), ("bar", (100, 138))):
            app_window._DRAWER_SIZE["mode"] = mode
            self.assertEqual(app_window._drawer_rows(100, 1000, 96), want, f"{mode}: its head where it is")
        app_window._DRAWER_SIZE["mode"] = "small"
        self.assertEqual(app_window._drawer_rows(0, 600, 96), (0, 260), "at least DRAWER_SMALL_LEAST tall")
        from types import SimpleNamespace
        from personalized_agent.api.routes import ApiError, build_routes
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        asked = []
        agent.app.drawer_size_notes_panel = lambda size, which="": asked.append(size) or True
        route = build_routes(agent.app)[("POST", "/api/notifications/drawer_size")]
        ask = lambda size: route(SimpleNamespace(get=lambda key, default=None: {"size": size}.get(key, default)))
        self.assertEqual(ask("bar"), {"placed": True})
        self.assertEqual(asked, ["bar"])
        with self.assertRaises(ApiError):
            ask("huge")
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        # WHOLE OR ITS HEAD ALONE, each press the other (2026-12-10: "本来应该点一下就在最小化/展开切换，现在好像有一下是没反应的" - the
        # small one between, dragged as tall as the whole one, was a press that changed nothing).
        self.assertIn('const SIDE_DRAWER_SIZES = ["full", "bar"];', js)
        self.assertIn('return SIDE_DRAWER_SIZES.includes(kept) ? kept : "full"; }', js, "one left small opens whole")
        self.assertIn('event.target.closest("#side-visual .side-visual-head, .side-handed-head")', js, "every drawer's head")
        self.assertIn("const size = sideDrawerSizeKept(which);", js, "opened as tall as it was itself left")
        self.assertNotIn("side-handed-min", js, "no button for it")
        # ITS HEAD ALONE NEVER HELD TALLER (the user, 2026-11-30: "还是这么高呀" - pywebview's own least was 200 x 100)
        import inspect as _inspect
        from personalized_agent.platform_layer import panel_host
        self.assertLessEqual(panel_host.WINDOW_LEAST[1], app_window.DRAWER_BAR)
        self.assertIn("min_size=WINDOW_LEAST", _inspect.getsource(panel_host.serve))
        # NOT IN THE PANEL WIDENED FOR IT - what it left would stand black; its own window waited for after a start
        css = (ROOT / "personalized_agent" / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("html:not(.side-drawer-page) body:not(.side-left) #side-visual.drawer-size-bar {", css)
        self.assertIn("for (let again = 0; said && !said.apart && said.making && again < SIDE_APART_WAITS; again += 1) {", js)

    def test_small_its_lower_edge_dragged_its_height_kept(self) -> None:
        """The user, 2026-11-30: "在小窗口延展的时候，可以在下面用鼠标resize, resize的大小保持，并且下一次打开的时候，默认是上一次
        user选用的模式". No window is dragged here: the desktop's drag stood in for."""
        from types import SimpleNamespace
        from unittest import mock
        from personalized_agent.platform_layer import app_window
        from personalized_agent.ui.desktop import DesktopAgent
        kept = dict(app_window._DRAWER_SIZE)
        self.addCleanup(lambda: app_window._DRAWER_SIZE.update(kept))
        app_window._DRAWER_SIZE.update(mode="small", small_h=500, dragging=False, box=None)
        self.assertEqual(app_window._drawer_rows(100, 1000, 96), (100, 600), "as tall as it was dragged")
        self.assertEqual(app_window._drawer_rows(100, 1000, 192), (100, 1000), "never past the panel's bottom")
        saved = {}
        me = SimpleNamespace(DRAWER_TITLE=DesktopAgent.DRAWER_TITLE, DRAWER_LEAST=DesktopAgent.DRAWER_LEAST,
                             DRAWER_SMALL_HEIGHT=DesktopAgent.DRAWER_SMALL_HEIGHT, DRAWER_AT=DesktopAgent.DRAWER_AT,
                             DRAWER_WIDTH=DesktopAgent.DRAWER_WIDTH,
                             config=SimpleNamespace(set=lambda key, value, internal=False: saved.__setitem__(key, value)))
        held = {}

        def drag(titles, sides, least, let_go=None, strips=None, outside=0):
            held["while"] = app_window._DRAWER_SIZE["dragging"]
            let_go((0, 100, 400, 333))
            return True
        with mock.patch.object(app_window, "drag_edges_titled", drag),                 mock.patch.object(app_window, "dpi_titled", lambda titles: 96):
            self.assertTrue(DesktopAgent.window_drag(me, "drawer", "s"))
            self.assertTrue(held["while"], "not placed while its edge is held")
            self.assertFalse(app_window._DRAWER_SIZE["dragging"])
            self.assertEqual(saved[DesktopAgent.DRAWER_SMALL_HEIGHT], 333)
            self.assertEqual(saved[DesktopAgent.DRAWER_AT][:3], [0, 100, 400], "where it floats (2026-12-09)")
            # Floating (2026-12-09), whole too - its whole height kept, the small one's left as it was.
            app_window._DRAWER_SIZE["mode"] = "full"
            self.assertTrue(DesktopAgent.window_drag(me, "drawer", "s"))
            self.assertEqual(saved[DesktopAgent.DRAWER_AT], [0, 100, 400, 333])
            self.assertEqual(app_window._DRAWER_SIZE["small_h"], 333)
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('api.post("/api/side/window_drag", { which: "drawer", sides: "s" })', js)
        self.assertIn('try { localStorage.setItem(`side-drawer-size:${sideDrawerNow}`, mode); }', js, "opened as the user left it")

    def test_the_final_review_asks_whether_it_is_correct_first(self) -> None:
        """The user, 2026-11-30: "那个最后的review 不要写check the quality, 就写类似你这样的check if it's correct, and of
        high quality" - "改"."""
        from personalized_agent.agent.work import runner
        from personalized_agent.agent.work_stage import reviewer
        self.assertIn("check whether it is CORRECT, and of high quality", " ".join(reviewer.FINAL_SYSTEM.split()))
        self.assertIn("1. IS IT RIGHT?", reviewer.FINAL_SYSTEM)
        self.assertIn("THE FACTS IT RESTS ON", reviewer.FINAL_SYSTEM)
        # ONE THAT CANNOT BE CHECKED, TOLD IN ITS "Check", PASSES (the user, 2026-11-30: "我觉得可以")
        for text in (reviewer.FINAL_SYSTEM, runner.QUALITY_SYSTEM):
            self.assertIn("ONLY WHEN THE USER", text)
            self.assertIn("IS NOT TOLD", " ".join(text.split()))
        self.assertIn("2. PRIVACY:", reviewer.FINAL_SYSTEM)
        self.assertIn("1. PRIVACY:", reviewer.ACTION_SYSTEM, "the outside step's reviewer as it was")
        self.assertTrue(runner.QUALITY_SYSTEM.startswith("You CHECK whether a finished piece of work is CORRECT"))
        self.assertNotIn("CHECK THE QUALITY", runner.QUALITY_SYSTEM)

    def test_the_work_drawer_opened_again_never_emptied_first(self) -> None:
        """The user, 2026-11-30: "这个work打开的时候，他的这些waiting on others之类的panel会闪一下"."""
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        # (the drawer page's open passes the press's time on, to time the list: 2026-12-08, "先量")
        self.assertIn("sideOngoingFresh(); sideOngoingList(); }", js, "the rail's open")
        self.assertIn("sideOngoingFresh();\n      sideOngoingOpening = sideOngoingList(", js,
                      "the drawer page's, once while it reads (2026-12-08)")
        self.assertIn("const redrawn = box._drawn !== html || !box.querySelector(\".side-work-cat\");\n  if (redrawn) {", js,
                      "the same: left as it is")
        start = js.index("function sideOngoingFresh(")
        self.assertIn('box.querySelector(".side-ongoing-one")', js[start:start + 400], "emptied only for one work's view")

    def test_its_foots_cross_held_two_seconds_to_close(self) -> None:
        """The user, 2026-11-30: "这个progress bar的叉叉，用延时功能。我点击之后叉叉开始转圈，一直按住2秒钟才删除"."""
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("const SIDE_TASK_HOLD_MS = 2000;", js)
        self.assertIn("if (close && event.isTrusted && event.detail === 0) {", js, "a mouse's press alone closes nothing")
        start = js.index("const close = event.button === 0 && event.isTrusted")
        held = js[start:start + 800]
        self.assertIn('close.classList.add("holding");', held)
        self.assertIn("sideTaskHold.timer = setTimeout(() => {", held)
        self.assertIn('for (const kind of ["pointerup", "pointercancel"]) document.addEventListener(kind, () => sideTaskHoldEnd());', js)
        css = (ROOT / "personalized_agent" / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-task-tab-close.holding::after {", css)
        # ONCE ROUND IN EXACTLY THE TWO SECONDS (the user, 2026-11-30: "2秒钟之后刚好转满一圈，删掉")
        self.assertIn("animation: side-task-hold 2s linear forwards;", css)
        self.assertIn("@keyframes side-task-hold { from { --side-hold: 0deg; } to { --side-hold: 360deg; } }", css)
        self.assertNotIn("side-task-hold 0.5s linear infinite", css)

    def test_what_the_user_said_stands_in_its_place_by_time(self) -> None:
        """The user, 2026-11-30: "这里这个时间，为什么跳的这么大" - an answer of 16:00 stood after the run's lines of 21:18."""
        import shutil
        import subprocess
        if not shutil.which("node"):
            self.skipTest("no node here")
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        start = js.index("function sideTaskPlace(")
        place = js[start:js.index("document.addEventListener(\"submit\"", start)]
        script = place + """
const kids = [];
const log = { get lastElementChild() { return kids[kids.length - 1] || null; }, get children() { return kids; },
  appendChild(r) { kids.push(r); }, insertBefore(r, before) { const i = before ? kids.indexOf(before) : -1;
    if (i < 0) kids.push(r); else kids.splice(i, 0, r); } };
const row = (name) => ({ name, dataset: {} });
for (const [name, at] of [["asked", 1000], ["readme", 5000], ["ended", 6000]]) sideTaskPlace(log, row(name), at);
sideTaskPlace(log, row("answered"), 2000);
sideTaskPlace(log, row("later"), 7000);
console.log(kids.map((one) => one.name).join(","));
"""
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(done.stdout.strip(), "asked,answered,readme,ended,later", done.stderr)
        self.assertIn("sideTaskPlace(log, row, at.getTime());", js[js.index("function sideTaskSaidRow("):])

    def test_its_state_said_plainly_and_one_open_the_instructions_whatever_it(self) -> None:
        """The user, 2026-11-30: "有deliverable之后就一直有open the instructions ... 一直是用的一个"; "我现在不知道他在waiting on
        others, 你要explicitly 写出状态呀"."""
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('others: "Waiting on others" };', js)
        self.assertIn('<div class="side-task-made"></div>', js)
        self.assertIn("const madeHtml = sideOngoingMade(said);", js)
        start = js.index("function sideTaskAsksHtml(")
        asks = js[start:js.index("async function sideTaskLook(", start)]
        self.assertNotIn("sideOngoingMade", asks, "never in the part that changes with its state")
        # each part of its wait a short line, the user's first (sideWaitPartsHtml; 2026-12-01)
        self.assertIn("sideWaitPartsHtml(said.waiting_on)", asks)
        self.assertIn('escapeHtml(sideWords(one.on === "you" ? "Waiting for you" : "Waiting on others"))', js)

    def test_a_categorys_new_ones_counted_in_red(self) -> None:
        """The user, 2026-11-30: "这个弹出的红点，可以再明显一点，和那个work panel上显示的红色的1一样，显示红色数字"."""
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("const freshIn = (list) => list.filter(sideWorkIsNew).length;", js)
        self.assertIn("fresh ? sideNewCount(fresh) : \"\"", js)
        self.assertIn('class="side-new-dot side-new-count"', js)
        css = (ROOT / "personalized_agent" / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-new-dot.side-new-count {", css)

    def test_its_panel_shows_each_line_once_opened_twice_or_looked_at_twice(self) -> None:
        """The user, 2026-12-01: every line of a task's panel twice - its "open" said twice (once more when its window
        was shown), each building it anew, two looks running side by side - "改"."""
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        show = js[js.index("function sideTaskShow("):js.index("function sideTaskShow(") + 900]
        self.assertIn("box.querySelector(`.side-task[data-task=\"${CSS.escape(String(id))}\"]`)", show)
        self.assertIn("sideTaskLookSoon(0);\n    return;", show.replace("\r\n", "\n"), "the same one: not built anew")
        look = js[js.index("async function sideTaskLook("):js.index("async function sideTaskLookOnce(")]
        self.assertIn("if (sideTask.busy) { sideTask.again = id; return; }", look, "one look at a time")
        lines = js[js.index("function sideTaskLines("):js.index("function sideTaskLines(") + 1200]
        self.assertIn("const key = `${run}:${line.seq}`;", lines)
        self.assertIn("sideTask.seen.has(key)", lines, "each line once, by its run and number")
        self.assertNotIn("setTimeout(() => sideTaskLook(sideTask.id), 300)", js, "every look soon on the one timer")
        self.assertNotIn("setTimeout(() => sideTaskLook(sideTask.id), 400)", js)

    def test_its_word_carries_its_run_and_its_state_what_it_handed(self) -> None:
        from personalized_agent.agent.work import chat_work
        self.assertEqual(chat_work._opens({"run": "run_1", "deliverables": [{"n": 2, "title": "Email"}]}),
                         {"run": "run_1", "n": 2})
        self.assertIsNone(chat_work._opens({"run": "run_1", "deliverables": []}))
        source = inspect.getsource(chat_work.ChatWork._thing_state)
        # (read once, 2026-12-08)
        self.assertLess(source.index('made = self._made_of(run, thing_id)\n        out["deliverables"] = made["deliverables"]'),
                        source.index("if asks and not"), "handed before it ended: there while it waits")


if __name__ == "__main__":
    unittest.main()
