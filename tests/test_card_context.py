"""EVERY CARD WITH ITS CONTEXT; WORK'S CALENDAR; A REFERENCE ALWAYS LOOKED FOR ONLINE (the user, 2026-11-23):

- "所有的event你得给我context, 我都不知道你是什么project的（描述里有，然后more details要有associated project之类的信息)" and, on
  a card that named a draft by its id, "这个也是没头没尾的": the notification model told to name the project and the
  to-do, never an id; `context` built from the entries; the side panel's head line, More details and Open buttons
  drawn from it; a `where` opened from the card, never said as an id; a card from before drawn as it was.
- "我的work agent是不是允许close calender event (或者chat之类的), 不能直接删，只能close ... 所有的calender都以自己的为准":
  calendar_read / calendar_add / calendar_close for the chat, the work and the small batch; a closed event kept, not
  reminded about, opened again by the user; a session's add or close past its reviewer, never held for a click.
- "找不到你上网找呀": a small item that needs the user, with nothing in the library, still gets its web search; a
  "none" said without one is not taken.

Everyone and everything here is made up; the models and the web are faked."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

import test_notify_model as nm
import test_work_references as wr
import test_work_stage as ws
from personalized_agent.agent.notify_model import NotificationModel
from personalized_agent.agent.notify_model import context as card_context
from personalized_agent.agent.work.tools import WorkTools
from personalized_agent.agent.work_stage import reviewer, small as small_module, stage as stage_module
from personalized_agent.agent.work_stage.handoff import HandOff
from personalized_agent.agent.work_stage.small import SmallBatch
from personalized_agent.api.errors import ApiError
from personalized_agent.common.events.models import ScheduledTask
from personalized_agent.common.step_notes import StepNotes, steps_root
from personalized_agent.learning.examples import ExampleLibrary
from personalized_agent.models.base import ToolCall

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"


class _Ask:
    def __init__(self, body):
        self.body = body

    def get(self, key, default=None):
        return self.body.get(key, default)

    def require(self, key):
        return self.body[key]


class _Here(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        self.pictures = self.app.project_pictures
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.model = nm._Model()
        self.told = []
        self.handoff = HandOff(Path(self.app.paths.data_dir) / "context_test_handoff")
        self.notify = NotificationModel(
            self.app.config, self.model, lambda step: StepNotes(step, steps_root(self.app.paths.data_dir)),
            Path(self.app.paths.data_dir) / "context_test", handoff=self.handoff, pictures=self.pictures,
            relay=self._relay, notifications=self.app.notifications, scheduler=self.app.scheduler,
            follow_up=lambda card, words: False, waiting_for_user=lambda: [], did_since=lambda since: [],
            seen_since=lambda since: {"states": [], "screens": []}, clock=lambda: self.now)

    def _relay(self, builtin, title, message, **said):
        ident = f"note_{len(self.told) + 1}"
        self.told.append({"builtin": builtin, "title": title, "message": message, "id": ident, **said})
        return SimpleNamespace(id=ident)

    def project(self, ident="proj_harbour", title="Harbour survey", todos=()):
        picture = {"v": 1, "project_id": ident, "title": title, "updated_at": self.now.isoformat(),
                   "one_line": f"{title}: the tide and buoy readings for the port office",
                   "status": {"state": "active", "text": "the readings are half done"}, "activity": [],
                   "resources": [], "linked": [], "todos": list(todos), "changes": [], "questions": [], "folders": []}
        self.pictures.folders.write_picture(ident, picture, f"# {title}\n")


# == 1. every card says what it is about ===============================================================================
class ACardSaysWhatItIsAboutTests(_Here):

    def test_the_words_name_the_project_and_the_context_is_built_from_the_entries(self) -> None:
        self.project(todos=[nm._todo("td-h2", "Answer the ferry office")])
        draft = self.app.drafts.create("Reply to the ferry office on both questions", collect=False)
        entry = self.handoff.add("item", {
            "project": "proj_harbour", "project_title": "Harbour survey", "todo": "td-h2",
            "text": "Answer the ferry office", "where": draft["id"], "class": "mine", "class_words": "yours",
            "urgent": True, "deadline": {"kind": "firm", "date": self.now.date().isoformat()},
            "why": "the user's own; its deadline"}, key="td-h2|deadline")
        said = ("About Harbour survey - “Answer the ferry office”: your agent drafted the reply to the ferry office on "
                "both questions; open the draft to check it.")
        self.model.answer("notify_model", nm._decisions((entry["id"], "now", "", "The ferry office reply", said,
                                                         "due today")))
        self.notify.run_batch()
        prompt = self.model.prompt("notify_model")
        self.assertIn("EVERY CARD SAYS WHAT IT IS ABOUT", self.model.asked[0][0].system)
        self.assertIn("never a bare id", self.model.asked[0][0].system)
        self.assertIn("About the 11:00 reminder", self.model.asked[0][0].system, "a follow-up says what it follows")
        self.assertIn("Harbour survey", prompt)
        self.assertIn('"about": ["Answer the ferry office"]', prompt, "the to-do's words given")
        self.assertIn("The work scheduler - its class: yours (urgent)", prompt, "where it came from")
        self.assertNotIn(draft["id"], prompt, "the draft never given to the model by its id")
        self.assertIn("the agent's draft of it", prompt)
        card = self.told[0]
        self.assertEqual(card["message"], said)
        self.assertNotIn("draft_", card["message"])
        about = card["metadata"]["context"]
        self.assertEqual(about["project"], "proj_harbour")
        self.assertEqual(about["project_title"], "Harbour survey")
        self.assertEqual(about["todo"], "td-h2")
        self.assertEqual(about["todo_text"], "Answer the ferry office")
        self.assertEqual(about["source"], "work_scheduler")
        self.assertIn("tide and buoy readings", about["project_line"], "its picture's one line")
        self.assertIn("half done", about["project_status"])
        self.assertEqual(about["opens"], [{"kind": "draft", "ref": draft["id"], "label": "The draft"}],
                         "the draft an Open button, not words")
        self.assertEqual(card_context.head_line(about), "Harbour survey · Answer the ferry office")

    def test_a_deliverable_names_its_file_and_its_run_to_open(self) -> None:
        folder = Path(self.agent.dir) / "small items" / "2026-11-23 0930"
        (folder / "deliverables").mkdir(parents=True)
        (folder / "deliverables" / "tides.md").write_text("High water at 06:10.", encoding="utf-8")
        self.project(todos=[nm._todo("td-h1", "Summarise the tide table")])
        entry = self.handoff.add("deliverable", {
            "source": "small", "project": "proj_harbour", "project_title": "Harbour survey", "todos": ["td-h1"],
            "items": [{"todo": "td-h1", "text": "Summarise the tide table"}], "status": "done", "done": True,
            "deliverable": [{"title": "the tide summary", "kind": "file", "where": "deliverables/tides.md"}],
            "where": "deliverables/tides.md", "folder": str(folder), "summary": "Summarised.",
            "hints": {"say": "now"}})
        self.model.answer("notify_model", nm._decisions((entry["id"], "now", "", "Tide summary", "Harbour survey - "
                                                         "“Summarise the tide table”: done, in tides.md.", "")))
        self.notify.run_batch()
        about = self.told[0]["metadata"]["context"]
        self.assertEqual(about["source"], "small_batch")
        self.assertEqual([(one["kind"], one["label"]) for one in about["opens"]], [("file", "the tide summary")])
        self.assertEqual(Path(about["opens"][0]["ref"]), folder / "deliverables" / "tides.md", "made whole")

    def test_a_follow_up_names_the_card_it_follows(self) -> None:
        self.project(todos=[nm._todo("td-h2", "Answer the ferry office")])
        first = self.notify.outlet.deliver({"id": "nt_1", "entries": ["ho_a"], "title": "The ferry office asks",
                                            "say": "x", "project": "proj_harbour", "project_title": "Harbour survey",
                                            "todos": ["td-h2"]})
        self.notify.outlet.deliver({"id": "nt_2", "entries": ["ho_b"], "title": "Follow-up: the reply",
                                    "say": "About the ferry office note: the reply is drafted.",
                                    "project": "proj_harbour", "project_title": "Harbour survey", "todos": ["td-h2"],
                                    "follow_up_of": first["notification"]})
        about = self.told[1]["metadata"]["context"]
        self.assertEqual(about["follows"], {"notification": first["notification"], "title": "The ferry office asks"})
        self.assertEqual(about["todo_text"], "Answer the ferry office", "the to-do's words from its picture")

    def test_a_reminder_followed_up_is_the_event_it_is_about(self) -> None:
        when = self.now + timedelta(hours=2)
        task = self.app.scheduler.create_task(ScheduledTask(title="Answer the ferry office", scheduled_at=when,
                                                            task_payload={"notify_user": True}))
        about = card_context.with_event({"project_title": "Harbour survey"}, task)
        self.assertEqual(about["event"]["title"], "Answer the ferry office")
        self.assertEqual(card_context.head_line(about),
                         f"Harbour survey · Answer the ferry office {when.astimezone():%Y-%m-%d %H:%M}")

    def test_what_a_card_names_is_opened_from_it_and_nothing_else(self) -> None:
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)
        draft = self.app.drafts.create("Reply to the ferry office on both questions", collect=False)
        made = Path(self.agent.dir) / "tides.md"
        made.write_text("High water at 06:10.", encoding="utf-8")
        note = self.app.notifications.notify("The ferry office reply", "x", force=True, metadata={"context": {
            "project_title": "Harbour survey",
            "opens": [{"kind": "draft", "ref": draft["id"], "label": "The draft"},
                      {"kind": "file", "ref": str(made), "label": "tides.md"}]}})
        opening = routes[("POST", "/api/notify/open")]
        said = opening(_Ask({"notification": note.id, "n": 0}))
        self.assertEqual(said["kind"], "draft")
        self.assertIn("Reply to the ferry office on both questions", said["text"], "the draft's words, in the card")
        with mock.patch("personalized_agent.platform_layer.front_folder.opened_in_front") as front:
            said = opening(_Ask({"notification": note.id, "n": 1}))
        self.assertEqual(said["opened"], str(made))
        front.assert_called_once()
        with self.assertRaises(ApiError):
            opening(_Ask({"notification": note.id, "n": 2, "ref": "C:/anything"}))

    def test_a_runs_open_is_its_instructions_or_its_words_never_its_folder(self) -> None:
        """The user, 2026-11-25: "我点open, 展开的为什么不是一个instrutcion panel一类，而是只有一个folder"."""
        import json as _json
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)
        runs = {"run_said": {"id": "run_said", "plan": {}, "final": _json.dumps(
                    {"answer": "Reply to the ferry office: the 06:10 sailing is kept."})},
                "run_handed": {"id": "run_handed", "status": "done",
                               "plan": {"handed": [{"title": "The reply", "text": "x"}]}, "final": ""}}
        note = self.app.notifications.notify("The ferry office reply", "x", force=True, metadata={"context": {
            "opens": [{"kind": "run", "ref": "run_said", "label": "2099-01-02 0910"},
                      {"kind": "run", "ref": "run_handed", "label": "2099-01-02 0915"}]}})
        opening = routes[("POST", "/api/notify/open")]
        published = []
        self.app.bus.subscribe("work.handed_opened", lambda _topic, said: published.append(said))
        with mock.patch.object(self.app.work, "run", side_effect=lambda ident: runs.get(ident)), \
                mock.patch.object(self.app.work, "open_logs") as logs:
            # Nothing handed over: its Instructions panel all the same, what it wrote whole in it (the user, 2026-11-25:
            # "如果有open XX, 就是open instruction panel").
            said = opening(_Ask({"notification": note.id, "n": 0}))
            self.assertTrue(said.get("handed"))
            self.assertIn("06:10 sailing is kept", published[-1]["item"]["text"])
            with mock.patch("personalized_agent.agent.work.handed.actions", return_value={}), \
                    mock.patch.object(self.app.work, "run_going", return_value=True):
                # Its record says done, its process still winding down (2026-11-25: "说了is done, 但是我这里点open 说没结束").
                said = opening(_Ask({"notification": note.id, "n": 1}))
            self.assertTrue(said.get("handed"), "what it handed over, in the Instructions panel")
        logs.assert_not_called()

    def test_a_cards_project_link_opens_a_thing(self) -> None:
        """The user, 2026-11-25: "为什么我点project 会是attributeerror" - the things have no pictures (v4-light)."""
        from personalized_agent.api.routes import build_routes
        thing = self.app.things.add("Answer the ferry office about the new key", type_="message reply",
                                    who=[{"id": "person_x", "name": "Rowan Tull"}])
        said = build_routes(self.app)[("GET", "/api/projects/picture")](_Ask({"id": thing["id"]}))
        self.assertIn("Answer the ferry office about the new key", said["md"])
        self.assertIn("Rowan Tull", said["md"])


class WhatItsToDoLinksAndItsWordsNameTests(_Here):
    """The user, 2026-11-24, on a card that said "choose programs for the earliest deadlines in <a spreadsheet>.xlsx" and
    had no Open for it: "这个怎么没有open program list之类的东西可以让我打开"."""

    def setUp(self) -> None:
        super().setUp()
        self.folder = Path(self.agent.dir) / "Advising Ferrow" / "applications"
        self.folder.mkdir(parents=True)
        self.sheet = self.folder / "Applicants_Fall2099.xlsx"
        self.sheet.write_bytes(b"not really a spreadsheet")

    def project(self, ident="proj_advising", title="Advising Ferrow", todos=(), folders=None, resources=()):
        picture = {"v": 1, "project_id": ident, "title": title, "updated_at": self.now.isoformat(),
                   "one_line": f"{title}: graduate applications for a made-up student",
                   "status": {"state": "active", "text": "the program list is half chosen"}, "activity": [],
                   "resources": list(resources), "linked": [], "todos": list(todos), "changes": [], "questions": [],
                   "folders": [str(self.folder.parent)] if folders is None else list(folders)}
        self.pictures.folders.write_picture(ident, picture, f"# {title}\n")

    def told_opens(self, say, text="Choose the programs with the earliest deadlines"):
        entry = self.handoff.add("item", {"project": "proj_advising", "project_title": "Advising Ferrow",
                                          "todo": "td-a1", "text": text, "class": "mine", "class_words": "yours"},
                                 key=f"td-a1|{len(self.told)}|{say}")
        self.model.answer("notify_model", nm._decisions((entry["id"], "now", "", "The program list", say, "")))
        self.notify.run_batch()
        return self.told[-1]["metadata"]["context"].get("opens") or []

    def test_a_file_its_words_name_in_the_projects_folder_is_an_open_and_one_only_elsewhere_is_not(self) -> None:
        self.project(todos=[{"id": "td-a1", "text": "Choose the programs", "state": "open", "where": ""}])
        elsewhere = Path(self.agent.dir) / "Somewhere else"
        elsewhere.mkdir()
        (elsewhere / "Deadlines_Fall2099.xlsx").write_bytes(b"x")
        opens = self.told_opens("Choose the programs with the earliest deadlines in Applicants_Fall2099.xlsx; "
                                "Deadlines_Fall2099.xlsx is not the project's.")
        self.assertEqual(opens, [{"kind": "file", "ref": str(self.sheet), "label": "Applicants_Fall2099.xlsx"}],
                         "the one in the project's folder, by its name; never one found elsewhere on the disk")

    def test_a_name_with_cjk_and_underscores_in_another_case_and_the_newest_of_several(self) -> None:
        self.project()
        older = self.folder / "Ferrow_博士项目表_Fall2099.xlsx"
        older.write_bytes(b"x")
        (self.folder / "2098").mkdir()
        newer = self.folder / "2098" / "Ferrow_博士项目表_Fall2099.xlsx"
        newer.write_bytes(b"x")
        import os
        os.utime(older, (1_000_000_000, 1_000_000_000))
        about = card_context.of_entry({"project": "proj_advising", "todos": [],
                                       "text": "选择ferrow_博士项目表_fall2099.xlsx里最早截止的项目"}, self.pictures)
        self.assertEqual([one["ref"] for one in about["opens"]], [str(newer)], "the newest of the two, in any case")
        about = card_context.of_entry({"project": "proj_advising", "todos": [],
                                       "text": "see Old_Applicants_Fall2099.xlsx"}, self.pictures)
        self.assertNotIn("opens", about, "a name inside a longer one is not it")

    def test_a_private_folders_file_is_never_an_open(self) -> None:
        private = self.folder / "letters"
        private.mkdir()
        (private / "Recommendations_Fall2099.xlsx").write_bytes(b"x")
        self.app.config.set("listener_privacy_paths", str(private))
        self.project()
        about = card_context.of_entry({"project": "proj_advising", "todos": [],
                                       "text": "Recommendations_Fall2099.xlsx and Applicants_Fall2099.xlsx"},
                                      self.pictures)
        self.assertEqual([one["ref"] for one in about["opens"]], [str(self.sheet)])
        self.project(todos=[{"id": "td-a1", "text": "Read the letters", "state": "open",
                             "where": str(private / "Recommendations_Fall2099.xlsx")}])
        about = card_context.of_entry({"project": "proj_advising", "todos": ["td-a1"]}, self.pictures)
        self.assertNotIn("opens", about, "nor the to-do's own place, when it is private")

    def test_the_todos_own_place_is_an_open_and_the_opens_are_capped(self) -> None:
        self.project(todos=[{"id": "td-a1", "text": "Choose the programs", "state": "open",
                             "where": str(self.sheet)}], folders=[])
        about = card_context.of_entry({"project": "proj_advising", "todos": ["td-a1"]}, self.pictures)
        self.assertEqual(about["opens"], [{"kind": "file", "ref": str(self.sheet),
                                           "label": "Applicants_Fall2099.xlsx"}], "what the to-do links")
        names = [f"Program_{n}_Fall2099.csv" for n in range(10)]
        for name in names:
            (self.folder / name).write_bytes(b"x")
        about = card_context.of_entry({"project": "proj_advising", "todos": ["td-a1"], "text": ", ".join(names)},
                                      self.pictures)
        self.assertEqual(len(about["opens"]), card_context.MOST_OPENS)
        self.assertEqual(about["opens"][0]["ref"], str(self.sheet), "the to-do's own first")
        self.assertEqual(len({one["ref"] for one in about["opens"]}), card_context.MOST_OPENS, "none twice")

    def test_a_thing_of_the_report_has_its_opens_and_opens_only_what_the_issue_kept(self) -> None:
        from personalized_agent.api.routes import build_routes
        self.project(todos=[{"id": "td-a1", "text": "Choose the programs", "state": "open", "where": ""}])
        entry = self.handoff.add("item", {"project": "proj_advising", "project_title": "Advising Ferrow",
                                          "todo": "td-a1", "text": "Choose the programs", "class": "mine"},
                                 key="td-a1|report")
        self.model.answer("notify_model", nm._decisions(
            (entry["id"], "report", "", "The program list", "The earliest deadlines are in Applicants_Fall2099.xlsx.",
             "")))
        self.notify.run_batch()
        issue = self.notify.make_report(self.now)
        thing = issue["sections"]["for_you"][0]
        self.assertEqual([one["ref"] for one in thing["opens"]], [str(self.sheet)], "kept in the issue")
        laid = self.notify.card_sections(issue)[0]["items"][0]
        self.assertEqual(laid["opens"], [{"kind": "file", "label": "Applicants_Fall2099.xlsx"}],
                         "the card's by kind and name")
        note = self.app.notifications.notify("Your report", "x", force=True,
                                             metadata={"daily_report": {"issue": issue["id"]}})
        opening = build_routes(self.app)[("POST", "/api/notify/open")]
        with mock.patch.object(self.app, "notify_model", self.notify), \
                mock.patch("personalized_agent.platform_layer.front_folder.opened_in_front") as front:
            said = opening(_Ask({"notification": note.id, "section": "for_you", "item": 0, "n": 0}))
            self.assertEqual(said["opened"], str(self.sheet))
            front.assert_called_once()
            for wrong in ({"item": 1}, {"item": -1}, {"n": 1}, {"section": "waits"}):
                with self.assertRaises(ApiError):
                    opening(_Ask(dict({"notification": note.id, "section": "for_you", "item": 0, "n": 0}, **wrong)))
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("${sideReportOpens(part, one, i)}${sideReportItemAnswers(part, one)}", notes)
        self.assertIn("Object.assign(body, { section: button.dataset.reportSection", notes)


class TheSidePanelDrawsItTests(unittest.TestCase):

    def test_the_head_line_more_details_and_opens_and_an_old_card_as_it_was(self) -> None:
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        # Drawn in the card, live and told before alike.
        self.assertEqual(notes.count('${typeof sideContextHead === "function" ? sideContextHead(row) : ""}'), 2,
                         "a card and a delivered card")
        self.assertIn("{ key: \"details\", label: \"More details\", html: moreDetails }", notes)
        self.assertIn("context: meta.context && typeof meta.context === \"object\" ? meta.context : null,", notes)
        app = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertEqual(app.count('**({"context": meta["context"]}'), 1)
        self.assertEqual(app.count('**({"context": dict(meta["context"])}'), 1)
        if not shutil.which("node"):
            self.skipTest("no node here")
        script = "const window = {};\n" + "\n".join([
            notes[notes.index("function escapeHtml"):notes.index("const $ =")],
            notes[notes.index("function localStamp"):notes.index("function toast")],
            notes[notes.index("function notesAt"):notes.index("/* ONE WAITING, AS THE AGENT")],
            notes[notes.index("function sideWords"):notes.index("/* A MAC'S PERMISSION MISSING")],
            notes[notes.index("function sideContextOf"):notes.index("document.addEventListener", notes.index(
                "function sideContextOf"))]]) + """
const context = {project: "proj_harbour", project_title: "Harbour survey", project_line: "the tide readings",
  project_status: "active - half done", todos: [{id: "td-h2", text: "Answer the ferry office"}], todo: "td-h2",
  todo_text: "Answer the ferry office", source: "work_scheduler", source_words: "The work scheduler - its class: yours",
  when: "2026-11-23T08:00:00+00:00", follows: {notification: "n0", title: "The ferry office asks"},
  opens: [{kind: "draft", ref: "draft_5c1e0a9b2d47", label: "The draft"}]};
const card = {id: "n1", context};
process.stdout.write(JSON.stringify([sideContextHead(card), sideContextDetails(card), sideContextOpens(card),
  sideContextHead({id: "n0"}), sideContextDetails({id: "n0"}), sideContextOpens({id: "n0"})]));"""
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        head, details, opens, *old = json.loads(ran.stdout)
        self.assertIn('data-side-project="proj_harbour"', head, "the project a press away from its picture")
        self.assertIn("Harbour survey", head)
        self.assertIn("Answer the ferry office", head)
        for words in ("Project", "the tide readings", "active - half done", "To-do", "Came from",
                      "The work scheduler - its class: yours", "Follows", "The ferry office asks"):
            self.assertIn(words, details)
        self.assertIn('data-side-open="0"', opens)
        self.assertIn('data-note-id="n1"', opens)
        self.assertIn("The draft", opens)
        self.assertNotIn("draft_5c1e0a9b2d47", opens, "an Open, never the id")
        self.assertEqual(old, ["", "", ""], "a card made before: drawn as it always was")


# == 2. work's calendar: the app's own, the truth ======================================================================
class TheCalendarToolsTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.when = self.now + timedelta(days=2)
        self.task = self.app.scheduler.create_task(ScheduledTask(
            title="Ferry office call", scheduled_at=self.when, task_payload={"notify_user": True},
            metadata={"details": {"place": "Pier 3 office", "people": "Tess Marlow"}}))

    def chat(self, name, args):
        return self.app.agent.tools.call(name, args)

    def test_read_close_kept_not_reminded_and_opened_again(self) -> None:
        said = self.chat("calendar_read", {})
        event = next(one for one in said["events"] if one["id"] == self.task.id)
        self.assertEqual((event["title"], event["state"], event["where"], event["people"]),
                         ("Ferry office call", "open", "Pier 3 office", "Tess Marlow"))
        from personalized_agent.common.times import shown       # on the user's clock with its offset (2026-11-28)
        self.assertEqual(event["start"], shown(self.when))
        self.assertIn("never delete", said["rule"])
        self.assertIn("error", self.chat("calendar_close", {"id": self.task.id, "how": "cancelled", "why": ""}),
                      "a close says why")
        closed = self.chat("calendar_close", {"id": self.task.id, "how": "cancelled",
                                              "why": "the ferry office moved it to next week"})
        self.assertTrue(closed["closed"])
        row = self.app.scheduler.store.get(self.task.id)
        self.assertIsNotNone(row, "never deleted")
        self.assertEqual(row.status, "closed")
        self.assertEqual(row.metadata["closed_how"], "cancelled")
        self.assertEqual(row.metadata["closed_by"], "the agent (chat)")
        event = next(one for one in self.chat("calendar_read", {})["events"] if one["id"] == self.task.id)
        self.assertEqual(event["state"], "closed")
        self.assertEqual(event["closed"]["why"], "the ferry office moved it to next week")
        self.assertNotIn(self.task.id, [one["id"] for one in self.chat("calendar_read", {"closed": False})["events"]])
        self.assertIn("closed already", self.chat("calendar_close", {"id": self.task.id, "how": "done",
                                                                     "why": "x"})["error"])
        # NOT REMINDED: its time comes, nothing runs; the notification model's reminders leave it out.
        ran = self.app.scheduler.tick(self.when + timedelta(minutes=1))
        self.assertNotIn(self.task.id, [one.get("task_id") for one in ran])
        self.assertNotIn(self.task.id, [one["id"] for one in self.app.notify_model.reminders(self.now)])
        # THE CALENDAR PAGE: struck through, with how and why, and the user's "Open again".
        css = (ROOT / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".cal-chip.status-closed .cal-chip-title", css)
        page = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('data-cal-reopen', page)
        from personalized_agent.api.routes import build_routes
        reopened = build_routes(self.app)[("POST", "/api/tasks/action")](_Ask({"id": self.task.id,
                                                                                "action": "reopen"}))
        self.assertEqual(reopened["status"], "pending")
        row = self.app.scheduler.store.get(self.task.id)
        self.assertNotIn("closed_reason", row.metadata)
        self.assertEqual(row.metadata["reopened"][-1]["closed_reason"], "the ferry office moved it to next week")

    def test_the_chat_has_them_and_schedule_task_is_its_add(self) -> None:
        names = {one.name for one in self.app.agent.tools.specs}
        self.assertTrue({"calendar_read", "calendar_close", "schedule_task"} <= names)
        self.assertNotIn("calendar_delete", names)

    def work_tools(self, with_calendar=True):
        tools = WorkTools(self.app.runtime)
        if with_calendar:
            tools.calendar = self.app.scheduler
            tools.calendar_schedule = lambda args: self.app.agent.tools.call("schedule_task", args)
            tools.asked_for = {"title": "Harbour survey"}
        return tools

    def added(self):
        return {"title": "Survey volunteers meeting", "description": "The volunteers and you agree the survey dates.",
                "at_local": (self.now + timedelta(days=4)).astimezone().strftime("%Y-%m-%d 10:00"), "zone": "user",
                "notify": "notify", "people": "the survey volunteers", "ends_local": "11:00",
                "rationale": "agreed in the volunteers' last message"}

    def test_the_work_and_the_small_batch_have_them(self) -> None:
        self.assertEqual({one.name for one in self.work_tools(False).specs()} & {"calendar_read", "calendar_add",
                                                                                 "calendar_close"}, set(),
                         "none where there is no calendar")
        tools = self.work_tools()
        self.assertTrue({"calendar_read", "calendar_add", "calendar_close"} <= {one.name for one in tools.specs()})
        said = tools.call("calendar_add", self.added())
        self.assertTrue(said.get("task_id"), said)
        row = self.app.scheduler.store.get(said["task_id"])
        self.assertEqual(row.metadata["details"]["people"], "the survey volunteers")
        self.assertEqual(row.metadata["added_by"], "the agent's work on Harbour survey")
        self.assertTrue(row.task_payload["notify_user"])
        closed = tools.call("calendar_close", {"id": said["task_id"], "how": "no longer so", "why": "moved"})
        self.assertEqual(self.app.scheduler.store.get(said["task_id"]).metadata["closed_by"],
                         "the agent's work on Harbour survey", closed)
        self.assertTrue({"calendar_read", "calendar_add", "calendar_close"} <= set(small_module.TOOLS))
        (Path(self.agent.dir) / "small").mkdir(parents=True, exist_ok=True)
        small_tools = self.app.work_stage.small.tools_for(Path(self.agent.dir) / "small", [])
        self.assertIs(small_tools.calendar, self.app.scheduler)
        self.assertEqual(small_tools.calendar_by, "the agent's small batch")
        self.assertIs(self.app.work.calendar, self.app.scheduler, "the runs' own (runner.py)")
        runner = (ROOT / "agent" / "work" / "runner.py").read_text(encoding="utf-8")
        self.assertIn('self.tools.calendar = getattr(owner, "calendar", None) if local and not self.debug else None',
                      runner)

    def test_the_prompts_say_the_calendar_is_the_truth(self) -> None:
        for text in (small_module.SYSTEM, stage_module.HOW_YOU_WORK):
            self.assertIn("THE USER'S CALENDAR HERE IS THE TRUTH", text)
            self.assertIn("never delete", text)

    def test_a_sessions_add_and_close_pass_its_reviewer_and_are_never_held_for_a_click(self) -> None:
        self.assertEqual(reviewer.outside_kind("calendar_add", {}), reviewer.CALENDAR)
        self.assertEqual(reviewer.outside_kind("calendar_close", {}), reviewer.CALENDAR)
        self.assertEqual(reviewer.outside_kind("calendar_read", {}), "")
        self.assertIn("calendar_add, calendar_close", reviewer.ACTION_SYSTEM)
        answers, calls, stopped = [], [], []

        def call(request):
            calls.append(request)
            return wr._said(json.dumps(answers.pop(0)))
        tools = self.work_tools()
        tools.before_outside = reviewer.OutsideReview({}, call, lambda: "THE RULES", lambda: "THE WORK",
                                                      self.app.action_requests, lambda args: {"id": "req_x"},
                                                      stopped.append, lambda: None, run_id="run_c1")
        # Sent back: not added.
        answers.append({"passed": False, "problems": [{"check": "goal", "say": "the volunteers agreed 11:00"}]})
        said = tools.call("calendar_add", self.added())
        self.assertIn("SENT BACK BY THE REVIEWER", said["error"])
        self.assertEqual(len(calls), 1, "reviewed")
        titles = [one.title for one in self.app.scheduler.store.list(limit=50)]
        self.assertNotIn("Survey volunteers meeting", titles)
        # Passed - even with a secretary's question, it is the user's own calendar: done, no click asked.
        answers.append({"passed": True, "problems": [], "ask_first": {"needed": True, "kind": "other",
                                                                      "what": "add it", "why": "unsure"}})
        said = tools.call("calendar_add", dict(self.added(), at_local=self.added()["at_local"][:11] + "11:00"))
        self.assertTrue(said.get("task_id"), said)
        self.assertEqual(self.app.action_requests.pending(), [], "never held for a click")
        answers.append({"passed": True, "problems": [], "ask_first": {"needed": False}})
        closed = tools.call("calendar_close", {"id": self.task.id, "how": "done", "why": "the call took place"})
        self.assertTrue(closed.get("closed"), closed)
        self.assertEqual(len(calls), 3, "the close reviewed too")
        self.assertIn("calendar_close", calls[-1].messages[0]["content"])


# == 3. a reference always looked for online ===========================================================================
class AReferenceAlwaysLookedForOnlineTests(ws._Stage):

    def setUp(self) -> None:
        super().setUp()
        self.folder = Path(self.agent.dir) / "small"
        self.library = ExampleLibrary(self.app.db, None, None, Path(self.app.paths.data_dir) / "examples_c")
        wr._library_with(self.library, {})
        self.items = [{"todo": "td-a", "project": "p1", "project_title": "Harbour",
                       "text": "Offer the ferry office two meeting times"}]

    def test_a_needs_the_user_item_with_none_in_the_library_gets_its_web_search_kept_online(self) -> None:
        tools = wr._FakeTools()
        model = wr._Steps(
            wr._said(json.dumps({"items": [{"id": "td-a", "result": "needs the user", "why": "the times are theirs",
                                            "where": "", "references": [], "no_reference_why": "no reference found"}]})),
            wr._said("", [ToolCall(id="f1", name="web_search", arguments={"query": "short reply offering times"})]),
            wr._said("", [ToolCall(id="f2", name="fetch_url", arguments={"url": wr.PAGE["url"]})]),
            wr._said(json.dumps({"items": [{"id": "td-a", "search": "short reply offering times",
                                            "url": wr.PAGE["url"], "title": wr.PAGE["title"], "verdict": "fits",
                                            "why": "a short reply to an office", "borrows": "its four parts",
                                            "tags": wr.TAGS}]})))
        out = SmallBatch(model, tools_for=lambda folder, read_also: tools).run(self.items, {}, "", self.folder, [],
                                                                               library=self.library)
        self.assertEqual([one.task for one in model.asked][1:], ["work_small_reference"] * 3,
                         "the follow-up made for an item that needs the user")
        self.assertIn("no reference found", model.asked[1].messages[0]["content"], "why the library's did not fit")
        result = out["results"][0]
        self.assertEqual(result["result"], "needs the user")
        self.assertEqual([one["source"] for one in result["references"]["used"]], ["online"])
        self.assertEqual([one["where"] for one in self.library.online_entries()], [wr.PAGE["url"]],
                         "kept as an online find")

    def test_none_with_no_search_is_not_taken(self) -> None:
        tools = wr._FakeTools()
        model = wr._Steps(
            wr._said(json.dumps({"items": [{"id": "td-a", "result": "draft ready", "why": "drafted", "where": "",
                                            "references": [], "no_reference_why": "nothing like it"}]})),
            wr._said(json.dumps({"items": [{"id": "td-a", "none_why": "nothing like it exists"}]})))
        out = SmallBatch(model, tools_for=lambda folder, read_also: tools).run(self.items, {}, "", self.folder, [],
                                                                               library=self.library)
        result = out["results"][0]
        self.assertEqual(tools.searched, [], "it never searched")
        self.assertNotIn("none", result["references"], "a reason none was found, said without looking: not taken")
        self.assertEqual(result["references"]["library_why"], "nothing like it")
        self.assertEqual(result["result"], "needs the user")
        self.assertIn("no reference was judged", result["why"])

    def test_the_sessions_gate_holds_the_same(self) -> None:
        from personalized_agent.agent.work_stage import references as refs
        book = {}
        judge = refs.ReferenceJudge(book, SimpleNamespace(searched=[], guard=None), Path(self.agent.dir), lambda: None)
        self.assertIn("search the web first", judge({"none_found": "nothing like it"})["error"])
        self.assertEqual(refs.ready(book), "no reference was judged yet")


if __name__ == "__main__":
    unittest.main()
