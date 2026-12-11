"""THE NOTIFICATION MODEL (the user, 2026-11-22: the redesign's build item 3). A batch of the work stage's reports told
now, kept for the report, or not told; one merged into a timed reminder, which keeps its time; the heartbeat's "others"
reaching the model while a task-linked reminder stays timed; the check right before sending dropping one done since;
the dedupe by linked ids (a duplicate, a follow-up, a near miss the small model judges); the daily report as a page
with its past issues; the offline-done ask, its one re-ask, then unconfirmed and never again, and an answer written to
the picture and its log; its md given to the call; its module and tier. Everything here is made up."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent.notify_model import NotificationModel
from personalized_agent.agent.notify_model import asks as asks_module
from personalized_agent.agent.notify_model.store import DECISIONS, HELD, SENT
from personalized_agent.agent.work_stage.handoff import HandOff
from personalized_agent.common import modules
from personalized_agent.common.events.models import ScheduledTask
from personalized_agent.common.step_notes import StepNotes, steps_root
from personalized_agent.models import usage_budget


class _Model:
    """Answers by the task each call is made under, in turn (a callable is given the request); keeps every call."""

    def __init__(self):
        self.by_task, self.asked = {}, []

    def answer(self, task, *texts):
        self.by_task.setdefault(task, []).extend(texts)

    def invoke(self, request, role=None):
        self.asked.append((request, role))
        queue = self.by_task.get(request.task) or []
        said = queue.pop(0) if queue else ""
        if isinstance(said, Exception):
            raise said
        if callable(said):
            said = said(request)
        return SimpleNamespace(text=said, usage=SimpleNamespace(input_tokens=100, output_tokens=10),
                               stop_reason="end_turn", tool_calls=[], raw_content=None)

    def tasks(self):
        return [request.task for request, _role in self.asked]

    def prompt(self, task):
        return next(request.messages[0]["content"] for request, _role in self.asked if request.task == task)


def _decisions(*rows):
    return json.dumps({"decisions": [dict(zip(("id", "decision", "target", "title", "say", "why"), row))
                                     for row in rows]})


def _todo(ident, text, state="open", deadline=None):
    return {"id": ident, "text": text, "state": state, "where": "/projects/harbour/notes.md",
            "deadline": deadline or {"kind": "unknown", "date": "", "source": "", "reason": ""},
            "size": "one short note", "difficulty": "easy", "basis": "a page of notes", "since": "2026-11-20T09:00:00+00:00"}


class _Case(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        self.pictures = self.app.project_pictures
        self.root = steps_root(self.app.paths.data_dir)
        # The wall's own time: the hand-off queue stamps its entries with it.
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.model = _Model()
        self.told, self.follow_ups, self.opened = [], [], []
        self.open_cards = set()
        self.busy = False
        self.handoff = HandOff(Path(self.app.paths.data_dir) / "notify_test_handoff")
        self.notify = self._model()

    def _relay(self, builtin, title, message, **said):
        ident = f"note_{len(self.told) + 1}"
        self.told.append({"builtin": builtin, "title": title, "message": message, "id": ident, **said})
        self.open_cards.add(ident)
        return SimpleNamespace(id=ident)

    def test_what_waits_for_an_approval_is_answered_in_the_card(self) -> None:
        """2026-11-23: "我在panel上就要能打开reply什么的" - its words whole and its yes and no; answered since, none."""
        waiting = [{"title": "Harbour office: about the charts", "text": "Dear harbour office, ...", "why": "drafted",
                    "approval": {"key": "society:m1", "yes": "Send", "no": "Remove", "detail": "Dear harbour office, the charts."}}]
        notify = self._model(waiting_for_user=lambda: list(waiting))
        issue = {"sections": {"waits": [{"title": "Harbour office: about the charts", "text": "Dear harbour office, ..."},
                                        {"title": "Something else"}]}}
        items = notify.card_sections(issue)[0]["items"]
        self.assertEqual(items[0]["approval"]["key"], "society:m1")
        self.assertEqual(items[0]["approval"]["detail"], "Dear harbour office, the charts.")
        self.assertNotIn("approval", items[1])
        waiting.clear()                                   # answered: it waits no more
        self.assertNotIn("approval", notify.card_sections(issue)[0]["items"][0])
        root = Path(__file__).resolve().parents[1] / "personalized_agent"
        notes = (root / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('await api.post("/api/approvals/decide", { key: button.dataset.reportKey, yes: Boolean(button.dataset.reportYes),', notes)
        # A question answered in words (2026-11-24: "给了个answer 是什么意思"): its choices, each sent as its text; its
        # box answers it; never a bare "Answer".
        self.assertIn("...(button.dataset.reportText ? { text: button.dataset.reportText } : {}) });", notes)
        self.assertIn("if (box.dataset.reportAnswer) {", notes)
        self.assertIn('"approval": {"key": one.get("key") or "", "yes": one.get("yes") or "Approve",', (root / "app.py").read_text(encoding="utf-8"))

    def _follow_up(self, notification, words):
        self.follow_ups.append((notification, words))
        return notification in self.open_cards

    def _model(self, **more):
        options = dict(handoff=self.handoff, pictures=self.pictures, relay=self._relay,
                       notifications=self.app.notifications, scheduler=self.app.scheduler,
                       follow_up=self._follow_up, not_busy=lambda: not self.busy,
                       waiting_for_user=lambda: [], did_since=lambda since: [],
                       seen_since=lambda since: {"states": [], "screens": []},
                       open_url=lambda path: self.opened.append(path) or True,
                       clock=lambda: self.now)
        options.update(more)
        return NotificationModel(self.app.config, self.model, lambda step: StepNotes(step, self.root),
                                 Path(self.app.paths.data_dir) / "notify_test", **options)

    def project(self, ident, title, todos):
        picture = {"v": 1, "project_id": ident, "title": title, "updated_at": self.now.isoformat(),
                   "one_line": f"{title}, as the records show it", "status": {"state": "active", "text": "going"},
                   "activity": [], "resources": [], "linked": [], "todos": todos, "changes": [], "questions": [],
                   "folders": []}
        self.pictures.folders.write_picture(ident, picture, f"# {title}\n")

    def deliverable(self, project="proj_harbour", title="Harbour survey", todos=("td-h1",), status="done",
                    summary="Drafted the tide table summary.", say="at report time", left=()):
        return self.handoff.add("deliverable", {
            "source": "session", "project": project, "project_title": title, "todos": list(todos),
            "items": [{"todo": one, "text": f"to-do {one}"} for one in todos], "status": status,
            "done": status == "done", "deliverable": [{"title": "tide-summary.md", "kind": "file",
                                                       "where": "/agent_work/harbour/tide-summary.md"}],
            "where": "/agent_work/harbour", "left": list(left), "summary": summary, "run": "run_7",
            "hints": {"urgent": False, "deadlines": [], "say": say, "waits_for_user": False}})

    def item(self, todo="td-h2", text="Send the buoy readings to the port office", deadline="2026-11-24"):
        return self.handoff.add("item", {"project": "proj_harbour", "project_title": "Harbour survey", "todo": todo,
                                         "text": text, "where": "/projects/harbour/notes.md",
                                         "deadline": {"kind": "firm", "date": deadline, "source": "/x", "reason": ""},
                                         "class": "mine", "why": "the user's own; its deadline - for the notification "
                                                                 "model only"}, key=f"{todo}|deadline")


class DecisionTests(_Case):

    def test_a_deliverable_told_now_kept_for_the_report_or_not_told(self) -> None:
        self.project("proj_harbour", "Harbour survey", [_todo("td-h1", "Write the tide table summary"),
                                                        _todo("td-h3", "Sort the harbour photos"),
                                                        _todo("td-h4", "Rename the survey files")])
        now = self.deliverable(todos=("td-h1",), status="needs the user", left=["approve the summary"])
        later = self.deliverable(todos=("td-h3",), summary="Sorted the photos by pier.")
        never = self.deliverable(todos=("td-h4",), summary="Renamed nothing - the names were right.")
        self.model.answer("notify_model", _decisions(
            (now["id"], "now", "", "Tide summary ready", "The tide summary waits for your yes.", "it needs you today"),
            (later["id"], "report", "", "Photos sorted", "Sorted by pier.", "nothing urgent"),
            (never["id"], "drop", "", "Files", "", "nothing changed - nothing to tell")))
        record = self.notify.run_batch()
        self.assertEqual(len(record["decided"]), 3)
        self.assertEqual([one["title"] for one in self.told], ["Tide summary ready"], "only the one told now")
        self.assertEqual(self.told[0]["builtin"], "agent_work")
        self.assertEqual(self.told[0]["metadata"]["delivered"]["run"], "run_7", "what it made, a press away")
        # A WORK'S RESULT IS NEVER DROPPED (the user, 2026-11-26: "要不要单独说还是放到report"): the one the model would
        # drop goes into the report, the code saying so.
        self.assertEqual([one["title"] for one in self.notify.queue()], ["Photos sorted", "Files"])
        self.assertEqual([one for one in self.notify.store.lines(DECISIONS) if one["decision"] == "drop"], [])
        kept = [one for one in self.notify.store.lines(DECISIONS) if one["entry"] == never["id"]][0]
        self.assertEqual((kept["decision"], kept["by"]), ("report", "code"))
        self.assertIn("never dropped", kept["why"])
        self.assertEqual(self.handoff.pending(), [], "every entry taken")
        log = [one["source"] for one in self.pictures.context("proj_harbour")["recent"]]
        self.assertIn("notification sent", log, "what was told, in the project's change log")

    def test_a_things_later_notice_joins_its_item_waiting_for_the_report(self) -> None:
        """The user, 2026-11-27: one card can come of several things; a thing's later notices go to its card."""
        first = self.deliverable(project="th_letter00000001", title="Lin Yue's letter", todos=("th_letter00000001",),
                                 summary="Drafted the letter.")
        self.model.answer("notify_model", _decisions((first["id"], "report", "", "Letter drafted", "Drafted.", "")))
        self.notify.run_batch()
        later = self.deliverable(project="th_letter00000001", title="Lin Yue's letter", todos=("th_letter00000001",),
                                 summary="Drafted the cover email too.")
        other = self.deliverable(project="th_orchard0000001", title="Orchard survey", todos=("th_orchard0000001",),
                                 summary="Summed up the survey.")
        self.model.answer("notify_model", _decisions((later["id"], "report", "", "Cover email", "And the cover.", ""),
                                                     (other["id"], "report", "", "Survey summed up", "Done.", "")))
        self.notify.run_batch()
        queue = self.notify.queue()
        self.assertEqual([one["title"] for one in queue], ["Letter drafted", "Survey summed up"])
        self.assertEqual(queue[0]["entries"], [first["id"], later["id"]])
        self.assertIn("And the cover.", queue[0]["say"])
        from personalized_agent.agent.notify_model.outlet import things_of
        self.assertEqual(things_of({"project": "th_a", "todos": ["th_b", "td-x"], "things": ["th_c"]}),
                         {"th_a", "th_b", "th_c"})

    def test_an_unknown_kind_is_shown_as_it_is_and_the_code_decides_what_the_answer_leaves(self) -> None:
        odd = self.handoff.add("deliverable", {"project": "proj_harbour", "project_title": "Harbour survey",
                                               "todos": [], "status": "draft ready", "summary": "x",
                                               "hints": {"say": "at report time"}})
        # "Not done, for the user" (item 2b): a report's fields, the work instruction, why the reviewer stopped it.
        self.handoff._append("handoff.jsonl", {
            "id": "ho_notdone1", "kind": "not_done", "at": datetime.now(timezone.utc).isoformat(),
            "project": "proj_harbour", "project_title": "Harbour survey", "status": "not done, for the user",
            "summary": "Copying the logbook stopped.", "instruction": "/agent_work/harbour/instructions/logbook.md",
            "stopped": {"checkpoint": "final", "fails": 3, "reasons": ["three revisions failed"]}, "todos": ["td-l1"]})
        # And a kind no one has made yet: shown as it is.
        self.handoff._append("handoff.jsonl", {"id": "ho_mystery1", "kind": "mystery", "at":
                                               datetime.now(timezone.utc).isoformat(), "project": "proj_harbour",
                                               "title": "Something new", "detail": "a field nobody named before"})
        self.model.answer("notify_model", _decisions(("ho_notdone1", "now", "", "Not done: the logbook", "", ""),
                                                     ("ho_mystery1", "report", "", "Something new", "", "")))
        record = self.notify.run_batch()
        prompt = self.model.prompt("notify_model")
        self.assertIn("ho_notdone1", prompt)
        self.assertIn("three revisions failed", prompt)
        self.assertIn("instructions/logbook.md", prompt)
        self.assertIn("a field nobody named before", prompt)
        by = {one["entry"]: one for one in record["decided"]}
        self.assertEqual(by["ho_notdone1"]["decision"], "now")
        self.assertEqual(by["ho_mystery1"]["decision"], "report")
        self.assertEqual((by[odd["id"]]["decision"], by[odd["id"]]["by"]), ("report", "code"),
                         "left out of the answer: the code, by its hints")

    def test_the_md_and_history_are_given_with_the_timed_reminders(self) -> None:
        notes = StepNotes("notification_model", self.root)
        notes.write_md("Never tell me about photo sorting before noon.\n", "the user's rule")
        notes.append("This week, nothing about the harbour after 18:00.", kind="temporary")
        self.app.scheduler.create_task(ScheduledTask(
            title="Call the port office", scheduled_at=self.now + timedelta(hours=3), execution_type="notification",
            task_payload={"message": "About the buoy readings.", "notify_user": True}, created_by="user"))
        self.deliverable()
        self.model.answer("notify_model", "")
        self.notify.run_batch()
        prompt = self.model.prompt("notify_model")
        self.assertIn("Never tell me about photo sorting before noon.", prompt)
        self.assertIn("nothing about the harbour after 18:00", prompt)
        self.assertIn("Call the port office", prompt, "the timed reminders, as context")
        request = next(request for request, _role in self.model.asked if request.task == "notify_model")
        self.assertIsNotNone(request.language, "its language said")

    def test_merged_into_a_timed_reminder_that_keeps_its_time(self) -> None:
        at = self.now + timedelta(hours=2)
        reminder = self.app.scheduler.create_task(ScheduledTask(
            title="Send the buoy readings", scheduled_at=at, execution_type="notification",
            task_payload={"message": "The port office waits for them.", "notify_user": True}, created_by="user"))
        entry = self.deliverable(todos=("td-h2",), summary="Prepared the buoy readings as a table.")
        self.model.answer("notify_model", _decisions(
            (entry["id"], "merge_reminder", reminder.id, "Readings ready", "The table is in tide-readings.csv.",
             "the same thing as the reminder")))
        record = self.notify.run_batch()
        self.assertEqual(record["decided"][0]["how"], "merged into the reminder")
        self.assertEqual(self.told, [], "nothing told apart from it")
        kept = self.app.scheduler.store.get(reminder.id)
        self.assertEqual(kept.scheduled_at, at, "it keeps its time")
        self.assertEqual(kept.status, "pending")
        self.assertIn("tide-readings.csv", kept.task_payload["message"], "the reminder carries the work's result")
        self.assertIn("The port office waits for them.", kept.task_payload["message"])

    def test_the_latest_result_alone_is_carried(self) -> None:
        """The user, 2026-11-25: "怎么3个基本一模一样的信息" - a reminder carrying three near-identical results."""
        reminder = self.app.scheduler.create_task(ScheduledTask(
            title="Send the buoy readings", scheduled_at=self.now + timedelta(hours=2), execution_type="notification",
            task_payload={"message": "The port office waits for them.", "notify_user": True}, created_by="user"))
        for n, say in enumerate(("Before you send them, decide two open points: the gauge offset and the units.",
                                 "Before sending, decide the two open points: the gauge offset and the units.",
                                 "The readings table is ready in tide-readings.csv - check it, then send it.")):
            entry = self.deliverable(todos=(f"td-h{n}",), summary=say)
            self.model.answer("notify_model", _decisions((entry["id"], "merge_reminder", reminder.id, "Readings",
                                                          say, "the same thing as the reminder")))
            self.notify.run_batch()
        message = self.app.scheduler.store.get(reminder.id).task_payload["message"]
        # The latest alone (the user, 2026-11-25: "为什么不直接用最新的来替代呢").
        self.assertEqual(message.count("From your agent's work"), 1, message)
        self.assertEqual(message.count("The port office waits for them."), 1, "its own words once")
        self.assertIn("tide-readings.csv", message, "the latest")
        self.assertNotIn("decide", message.lower())

    def test_a_reminder_told_already_gets_a_follow_up_in_its_card(self) -> None:
        reminder = self.app.scheduler.create_task(ScheduledTask(
            title="Send the buoy readings", scheduled_at=self.now - timedelta(hours=1), execution_type="notification",
            task_payload={"message": "The port office waits.", "notify_user": True}, created_by="user"))
        self.app.scheduler.store.update(reminder.id, status="completed")
        card = self.app.notifications.notify("Send the buoy readings", "The port office waits.", kind="proactive",
                                             metadata={"task_id": reminder.id})
        self.open_cards.add(card.id)
        entry = self.deliverable(todos=("td-h2",))
        self.model.answer("notify_model", _decisions((entry["id"], "merge_reminder", reminder.id, "Readings ready",
                                                      "The table is ready.", "same thing")))
        record = self.notify.run_batch()
        self.assertEqual(record["decided"][0]["how"], "follow_up")
        self.assertEqual(self.follow_ups[0][0], card.id)
        self.assertEqual(self.told, [])

    def test_the_model_away_leaves_them_waiting_then_the_code_decides(self) -> None:
        from personalized_agent.models.manager import ModelUnavailable
        away = ModelUnavailable(mock.Mock(label="the model"), mock.Mock(
            requires_user_action=lambda: False, reason="offline", state=mock.Mock(value="x")))
        self.model.answer("notify_model", away, away)
        entry = self.deliverable(say="now")
        record = self.notify.run_batch()
        self.assertEqual(record["waiting"], [entry["id"]])
        self.assertEqual(len(self.handoff.pending()), 1, "not taken: asked again later")
        self.now += timedelta(hours=3)
        record = self.notify.run_batch()
        self.assertEqual(record["decided"][0]["by"], "code")
        self.assertEqual(len(self.told), 1, "its own hints said now: told")

    def test_entries_told_before_it_existed_are_let_go(self) -> None:
        old = self.deliverable()
        self.handoff.mark(old["id"], "told", by="side panel")
        self.assertEqual(self.notify.pending(), [])
        self.assertEqual(self.handoff.pending(), [], "taken, never decided again")


class OthersTests(_Case):

    def setUp(self) -> None:
        super().setUp()
        self.notify.taking = True                    # running, as when the application has started

    def test_not_running_it_takes_none_and_they_stay_timed(self) -> None:
        self.notify.taking = False
        self.assertIsNone(self.notify.heartbeat_candidate({"title": "Choir rehearsal moved", "message": "x"}))
        self.assertEqual(self.notify.store.others_waiting(), [])

    def test_an_other_reaches_the_model_and_a_task_linked_one_stays_timed(self) -> None:
        self.project("proj_harbour", "Harbour survey", [_todo("td-h2", "Send the buoy readings to the port office")])
        heartbeat = self.app.heartbeat
        heartbeat.notification_candidate = self.notify.heartbeat_candidate
        local = (self.now + timedelta(days=1)).astimezone()
        when = local.strftime("%Y-%m-%d %H:%M")
        added = heartbeat._add_notifications("hb_test", [
            {"type": "reminder", "title": "Send the buoy readings to the port office",
             "message": "The port office asked for the buoy readings.", "at_local": when, "zone": "user",
             "why": "their mail asked for them"},
            {"type": "notice", "title": "Choir rehearsal moved", "message": "The rehearsal is at the old hall.",
             "at_local": when, "zone": "user", "why": "the newsletter said so"}], {})
        self.assertTrue(added[0].get("task_id"), "linked to the harbour's to-do: on the calendar as before")
        self.assertTrue(added[1].get("others"), "linked to no task: to the notification model")
        self.assertEqual([one["title"] for one in self.notify.store.others_waiting()], ["Choir rehearsal moved"])
        on_calendar = [task.title for task in self.app.scheduler.store.list(status="pending")]
        self.assertIn("Send the buoy readings to the port office", on_calendar)
        self.assertNotIn("Choir rehearsal moved", on_calendar)
        other = self.notify.store.others_waiting()[0]["id"]
        self.model.answer("notify_model", _decisions((other, "at_time", "", "Rehearsal moved", "", "it is for then")))
        record = self.notify.run_batch()
        self.assertIn("Choir rehearsal moved", self.model.prompt("notify_model"), "the model is shown it")
        self.assertEqual(record["decided"][0]["how"], "on the calendar at its time")
        task = self.app.scheduler.store.get(record["decided"][0]["task"])
        self.assertEqual(task.title, "Choir rehearsal moved")
        self.assertEqual(task.metadata["decided_by"], "notification model")
        self.assertEqual(self.notify.store.others_waiting(), [])

    def test_a_repeat_and_an_event_to_explore_stay_on_the_calendar(self) -> None:
        heartbeat = self.app.heartbeat
        heartbeat.notification_candidate = self.notify.heartbeat_candidate
        when = (self.now + timedelta(days=1)).astimezone().strftime("%Y-%m-%d %H:%M")
        added = heartbeat._add_notifications("hb_test", [
            {"type": "reminder", "title": "Water the plants", "message": "Every Monday.", "at_local": when,
             "zone": "user", "why": "they said weekly", "repeat": {"every": 1, "unit": "weeks"}},
            {"type": "explore", "title": "A talk on tides", "message": "At the museum.", "at_local": when,
             "zone": "user", "why": "seen on a page"}], {})
        self.assertTrue(all(one.get("task_id") for one in added))
        self.assertEqual(self.notify.store.others_waiting(), [])


class OutletTests(_Case):

    def _notice(self, **more):
        notice = {"id": "nt_" + str(len(self.told) + len(self.follow_ups)), "decision": "dc_1", "entries": ["ho_a"],
                  "project": "proj_harbour", "project_title": "Harbour survey", "todos": ["td-h1"],
                  "title": "Tide summary", "say": "The tide summary is drafted.", "asks_user": False}
        notice.update(more)
        return notice

    def test_the_check_before_sending_drops_one_done_since(self) -> None:
        self.project("proj_harbour", "Harbour survey", [_todo("td-h2", "Send the buoy readings", state="done")])
        entry = self.item(todo="td-h2")
        self.model.answer("notify_model", _decisions((entry["id"], "now", "", "Buoy readings due", "Due tomorrow.",
                                                      "a deadline")))
        record = self.notify.run_batch()
        self.assertEqual(record["decided"][0]["how"], "not needed")
        self.assertEqual(self.told, [])
        held = self.notify.store.lines(HELD)
        self.assertIn("done in the project's picture", held[0]["why"])

    def test_the_report_is_read_again_before_it_is_made(self) -> None:
        self.project("proj_harbour", "Harbour survey", [_todo("td-h3", "Sort the photos")])
        entry = self.deliverable(todos=("td-h3",))
        self.model.answer("notify_model", _decisions((entry["id"], "report", "", "Photos sorted", "By pier.", "")))
        self.notify.run_batch()
        queued = self.notify.queue()[0]["id"]
        self.notify.outlet.seen_since = lambda since: {"states": ["15:10 The user deleted the photo folder"],
                                                       "screens": []}
        self.model.answer("notify_model_check", json.dumps({"drop": [{"id": queued, "why": "the folder was deleted"}]}))
        issue = self.notify.make_report(self.now + timedelta(hours=1))
        self.assertEqual(issue["sections"]["for_you"], [])
        self.assertTrue(any("the folder was deleted" in one["why"] for one in issue["sections"]["not_told"]))

    def test_the_same_entry_twice_is_a_duplicate(self) -> None:
        first = self.notify.outlet.send(self._notice())
        again = self.notify.outlet.send(self._notice(id="nt_again"))
        self.assertEqual((first["how"], again["how"]), ("sent", "duplicate"))
        self.assertEqual(len(self.told), 1)

    def test_a_notice_about_a_to_do_told_lately_is_a_follow_up_in_its_card(self) -> None:
        first = self.notify.outlet.send(self._notice())
        later = self.notify.outlet.send(self._notice(id="nt_b", entries=["ho_b"], title="Tide summary approved",
                                                     say="Approved and filed."))
        self.assertEqual(later["how"], "follow_up")
        self.assertEqual(self.follow_ups[0][0], first["notification"])
        self.assertEqual(len(self.told), 1, "no second card")
        # Its card closed: a card of its own, saying what it follows.
        self.open_cards.clear()
        third = self.notify.outlet.send(self._notice(id="nt_c", entries=["ho_c"], title="Tide summary sent"))
        self.assertEqual(third["how"], "sent")
        self.assertTrue(self.told[-1]["title"].startswith("Follow-up: "))
        self.assertEqual(self.told[-1]["metadata"]["follow_up_of"], first["notification"])

    def test_a_near_miss_asks_the_small_model(self) -> None:
        self.notify.outlet.send(self._notice(todos=[], title="Harbour tide summary drafted",
                                             say="The harbour tide summary is drafted in the folder."))
        self.model.answer("notify_model_same", json.dumps({"same": True, "why": "both the tide summary"}))
        said = self.notify.outlet.send(self._notice(id="nt_n", entries=["ho_n"], todos=[],
                                                    title="Harbour tide summary ready",
                                                    say="The harbour tide summary is ready in the folder."))
        self.assertEqual(said["how"], "follow_up")
        request, role = next(one for one in self.model.asked if one[0].task == "notify_model_same")
        self.assertEqual(role, "fast_reply", "the small model")
        # Another project's alike words: no call.
        before = len(self.model.asked)
        self.notify.outlet.send(self._notice(id="nt_o", entries=["ho_o"], todos=[], project="proj_lighthouse",
                                             title="Harbour tide summary ready"))
        self.assertEqual(len(self.model.asked), before)

    def test_its_switch_off_is_not_sent_and_said(self) -> None:
        self.notify.outlet.relay = lambda *a, **k: None
        said = self.notify.outlet.send(self._notice())
        self.assertEqual(said["how"], "off")
        self.assertEqual(self.notify.store.lines(SENT), [])


class ReportTests(_Case):

    def _summaries(self):
        """THE MORNING AND EVENING SUMMARIES ON THIS MODEL - the report comes with them (the user, 2026-11-23)."""
        from personalized_agent.agent.notify_model.summaries import DaySummaries
        from personalized_agent.agent.notify_model.store import STATE
        # THE LAST REPORT JUST BEFORE THIS TEST'S WORK - at whatever hour the test runs (a run before 09:00 left the
        # work, stamped with the wall's time, before "a day before the summary").
        last = (self.now - timedelta(minutes=5)).isoformat()
        self.notify.store.change(STATE, {}, lambda kept: kept.update(last_report_at=last))
        self.signals = {}
        self.notify.summaries = DaySummaries(self.notify, lambda: self.signals,
                                             lambda sender, title, message, **said: self._relay(sender, title, message,
                                                                                                **said),
                                             clock=lambda: self.now)
        return self.notify.summaries

    def _at(self, day, hour, **signals):
        when = day.replace(hour=int(hour), minute=int(round(hour % 1 * 60)), second=0, microsecond=0)
        self.signals = dict({"present": True, "day": when.date().isoformat(), "hour": hour, "day_hour": hour,
                             "day_started_at": when.replace(hour=6, minute=0).isoformat()}, **signals)
        return when

    def test_the_report_right_after_each_summary_at_their_two_times_and_past_issues_listed(self) -> None:
        """The user, 2026-11-23: "每日汇报和summary用同一个时间，改成每天2次（时间是根据user的时间dynamically adjust的)。
        summary写完之后后面跟汇报"."""
        entry = self.deliverable(summary="Drafted the tide table summary.")
        self.model.answer("notify_model", _decisions((entry["id"], "report", "", "Tide summary drafted",
                                                      "It is in tide-summary.md.", "nothing urgent")))
        self.notify.run_batch()
        day = (self.now + timedelta(days=1)).astimezone()
        # NOT AT THE OLD REPORT'S THREE TIMES: its clock makes none.
        for hour in (8, 12, 21):
            said = self.notify.look(day.replace(hour=hour, minute=1, second=0, microsecond=0))
            self.assertNotIn("report", said)
        self.assertEqual(self.notify.issues(), [], "no report at the old times")
        summaries = self._summaries()
        # THE MORNING'S TIME FROM THE ROUTINE: their first stretch usually begins at 09:30 - from 08:30, not before.
        self.assertEqual(summaries.look(self._at(day, 8.0, usual_start_hour=9.5)), {})
        self.assertEqual(self.notify.issues(), [])
        told_before = len(self.told)
        morning = summaries.look(self._at(day, 8.75, usual_start_hour=9.5))["morning"]
        self.assertTrue(morning["said"])
        [summary, report] = self.told[told_before:]
        self.assertEqual((summary["builtin"], report["builtin"]), ("morning", "summary"),
                         "the summary, then the report")
        first = self.notify.store.issue(morning["report"])
        self.assertEqual(first["why"], "after the morning summary")
        self.assertEqual(summary["metadata"]["daily_report"]["issue"], first["id"], "the summary links to its report")
        self.assertEqual(first["sections"]["for_you"][0]["title"], "Tide summary drafted")
        self.assertTrue(first["sections"]["done"], "what the agent did")
        told = report["metadata"]["daily_report"]
        self.assertEqual(told["issue"], first["id"])
        # THE WHOLE REPORT IN THE CARD (the user, 2026-11-23: "summaries 还是要整个展开，而不是让我open the report").
        parts = {part["key"]: part for part in told["sections"]}
        self.assertEqual(parts["for_you"]["items"][0]["title"], "Tide summary drafted")
        self.assertIn("done", parts)
        self.assertTrue(all(part["items"] for part in told["sections"]), "only sections with things")
        # A card told before its sections came with it asks for them by its issue (/api/notify/report/card).
        self.assertEqual(self.notify.card_sections(self.notify.store.issue(first["id"])), told["sections"])
        self.assertEqual(self.notify.card_sections(self.notify.store.issue("latest")), [], "no such issue: nothing")
        notes = (Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("api.get(`/api/notify/report/card?issue=${encodeURIComponent(issue)}`)", notes)
        self.assertEqual(summaries.look(self._at(day, 10.0, usual_start_hour=9.5)), {}, "once a summary")
        self.assertEqual(len(self.notify.issues()), 1)
        # THE NEXT ONE: the evening's, near the usual end of their day (17:00 by the routine here).
        upcoming = self.notify.next_report(self._at(day, 10.0, evening_report_hour=17.0).astimezone(timezone.utc))
        self.assertEqual(upcoming.astimezone().strftime("%H:%M"), "17:00", "the next report: the next summary's time")
        self.now = day.replace(hour=12, minute=0).astimezone(timezone.utc)
        # Not told: something the heartbeat noticed (a work's result is never dropped - 2026-11-26).
        second_entry = self.notify.others("the heartbeat", "Harbour invoice filed", "The harbour invoice was filed.")
        self.model.answer("notify_model", _decisions((second_entry["id"], "drop", "", "Invoice", "", "routine")))
        self.notify.run_batch()
        self.assertNotIn("evening", summaries.look(self._at(day, 16.5, evening_report_hour=17.0,
                                                            worked_today_minutes=300)))
        self.notify.did_since = lambda since: [{"title": "Answered the harbour office", "at": self.now.isoformat()}]
        told_before = len(self.told)
        evening = summaries.look(self._at(day, 17.25, evening_report_hour=17.0, worked_today_minutes=300))["evening"]
        self.assertEqual([one["builtin"] for one in self.told[told_before:]], ["evening", "summary"])
        second = self.notify.store.issue(evening["report"])
        self.assertEqual(second["sections"]["not_told"][0]["why"], "routine")
        page = self.notify.page(first["id"])
        self.assertIn("<!doctype html>", page)
        self.assertIn('<meta charset="utf-8">', page)
        self.assertIn("Tide summary drafted", page)
        self.assertIn("For you to know", page)
        self.assertIn(f"?issue={first['id']}", page)
        self.assertIn(f"?issue={second['id']}", page, "past issues listed, each a link")
        self.assertIn("prefers-color-scheme: dark", page)
        self.assertEqual([one["id"] for one in self.notify.issues()], [second["id"], first["id"]])

    def test_a_summary_with_nothing_to_say_still_has_its_report_after_it(self) -> None:
        entry = self.deliverable(summary="Drafted the tide table summary.")
        self.model.answer("notify_model", _decisions((entry["id"], "drop", "", "Tide", "", "routine")))
        self.notify.run_batch()
        summaries = self._summaries()
        day = (self.now + timedelta(days=1)).astimezone()
        with mock.patch.object(summaries, "morning_facts", return_value={"today": [], "due": []}):
            said = summaries.look(self._at(day, 9.0))["morning"]
        self.assertEqual(said["why"], "nothing to say")
        self.assertTrue(said["report"])
        self.assertEqual(self.told[-1]["builtin"], "summary", "the report told all the same")

    def test_its_route_and_opening_it_in_the_browser(self) -> None:
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)
        model = self.app.notify_model

        class Ask:
            def __init__(self, body):
                self.body = body

            def get(self, key, default=None):
                return self.body.get(key, default)

            def require(self, key):
                return self.body[key]
        page = routes[("GET", "/api/notify/report")](Ask({}))
        self.assertIn(b"No report has been made yet", page.body)
        with mock.patch("webbrowser.open", return_value=True) as opened:
            said = routes[("POST", "/api/notify/report/open")](Ask({"issue": "rep_x"}))
        self.assertTrue(said["opened"])
        self.assertIn("sign-in", opened.call_args[0][0], "signed in, so the page opens in their own browser")
        # THE MAIN WINDOW'S REPORT PANEL, AT THAT ISSUE (the user, 2026-12-03: "你把report 做成一个panel").
        self.assertIn("next=%2F%23dailyreport%3Drep_x", opened.call_args[0][0])
        self.assertIs(model, self.app.daily_report)

    def test_the_old_report_is_no_longer_told_or_kept_current(self) -> None:
        told = []
        self.app.reports.tell = lambda for_time=None: told.append(for_time)
        self.app.reports.keep_current = lambda: told.append("current")
        self.app.db.execute("INSERT INTO kv (key, value) VALUES ('approvals.summary_told_for', '2000-01-01') "
                            "ON CONFLICT(key) DO UPDATE SET value = excluded.value")
        made = []
        with mock.patch.object(self.app.notify_model, "make_report", side_effect=lambda *a, **k: made.append(a)):
            self.assertFalse(self.app.approvals.look(datetime(2026, 11, 23, 12, 30).astimezone()))
        self.assertEqual(told, [], "the old report no longer")
        self.assertEqual(made, [], "nor the daily report at the old times: it comes with the summaries (2026-11-23)")
        # The old times hidden, kept; the report's next time is the next summary's.
        from personalized_agent.common.config.schema import SETTINGS_SCHEMA
        [field] = [one for one in SETTINGS_SCHEMA if one.key == "approval_summary_times"]
        self.assertTrue(field.hidden)
        self.assertNotIn("report_times", NotificationModel.__init__.__code__.co_varnames)
        with mock.patch.object(self.app.notify_model, "next_report", return_value=datetime(2026, 11, 23, 18, 0)):
            self.assertEqual(self.app.approvals.next_time().hour, 18)
        from personalized_agent.agent.core.tools import ToolRegistry
        from personalized_agent.agent import approvals as ap
        registry = ToolRegistry()
        ap.add_tools(registry, self.app.approvals, self.app.config)
        said = registry.call("approval_summary_times", {"times": "09:00"})
        self.assertIn("not set by times", said["said"])
        self.assertNotEqual(self.app.config.get("approval_summary_times"), "09:00", "nothing changed")


class AskTests(_Case):

    def _overdue(self, ident="td-h5", text="Post the survey forms"):
        due = (self.now - timedelta(hours=3)).astimezone()
        self.project("proj_harbour", "Harbour survey", [_todo(ident, text, deadline={
            "kind": "firm", "date": due.strftime("%Y-%m-%d %H:%M"), "source": "/projects/harbour/brief.md",
            "reason": ""})])

    def test_asked_once_again_once_then_unconfirmed_and_never_again(self) -> None:
        self._overdue()
        self.busy = True
        self.assertEqual(self.notify.asks.look(False, self.now)["asked"], [], "not while busy")
        out = self.notify.asks.look(True, self.now)
        self.assertEqual(len(out["asked"]), 1)
        card = self.told[-1]
        self.assertEqual([one["label"] for one in card["metadata"]["quick"]], ["Done", "Not yet", "Not needed"])
        self.assertEqual(card["metadata"]["quick"][0]["path"], "/api/notify/ask/answer")
        self.assertEqual(self.notify.asks.look(True, self.now + timedelta(hours=1))["again"], [], "not so soon")
        with mock.patch.object(self.app.notifications, "mark_read") as put_away:
            self.notify.asks.mark_read = put_away
            again = self.notify.asks.look(True, self.now + timedelta(hours=5))
            self.assertEqual(len(again["again"]), 1, "ONE more ask")
            put_away.assert_called_with(card["id"])
        self.assertIn("Asked once more", self.told[-1]["message"])
        self.assertEqual(self.notify.asks.look(True, self.now + timedelta(hours=7))["unconfirmed"], [])
        gone = self.notify.asks.look(True, self.now + timedelta(hours=10))
        self.assertEqual(len(gone["unconfirmed"]), 1)
        log = self.pictures.context("proj_harbour")["recent"]
        self.assertTrue(any("not asked again" in one["what"] for one in log))
        cards = len(self.told)
        for hours in (12, 30, 60):
            self.notify.asks.look(True, self.now + timedelta(hours=hours))
        self.assertEqual(len(self.told), cards, "never asked again")

    def test_an_answer_is_kept_in_its_log(self) -> None:
        self._overdue()
        self.notify.asks.look(True, self.now)
        ask = next(iter(self.notify.asks.asks().values()))
        said = self.notify.asks.answer(ask["id"], "done")
        self.assertEqual(said["state"], "done")
        entry = self.pictures.context("proj_harbour")["recent"][-1]
        self.assertEqual((entry["source"], entry["words"], entry["ref"]), ("user's word", "Done", "td-h5"))
        self.assertEqual(self.notify.asks.look(True, self.now + timedelta(hours=9))["again"], [], "answered: done")

    def test_seen_done_is_not_asked(self) -> None:
        self._overdue()
        self.notify.asks.seen_since = lambda since: {"states": ["14:10 The user posted the survey forms"],
                                                     "screens": []}
        self.model.answer("notify_done_check", json.dumps({"verdict": "done", "why": "posted at 14:10"}))
        out = self.notify.asks.look(True, self.now)
        self.assertEqual((out["asked"], out["done_seen"]), ([], ["td-h5"]))
        self.assertEqual(self.told, [])

    def test_the_answer_route(self) -> None:
        from personalized_agent.api.routes import build_routes
        model = self.app.notify_model
        model.pictures = self.pictures
        self._overdue()
        model.asks.outlet.relay = self._relay
        model.asks.look(True, self.now)
        ask = next(iter(model.asks.asks().values()))
        routes = build_routes(self.app)
        said = routes[("POST", "/api/notify/ask/answer")](SimpleNamespace(
            require=lambda key: {"ask": ask["id"], "how": "not_needed"}[key]))
        self.assertEqual(said["answered"], "not_needed")

    def test_answered_every_card_says_so_and_its_thing_is_woken(self) -> None:
        """The user, 2026-11-30: "我已经回复的是不是应该保留我回复的内容（不让我再选一次）"; "work 根据用户的反馈，选择接下来干什么
        （可以选择关掉）" - "改"."""
        from personalized_agent.api.routes import build_routes
        model = self.app.notify_model
        model.pictures = self.pictures
        self._overdue()
        model.asks.outlet.relay = self._relay
        model.asks.look(True, self.now)
        key, ask = next(iter(model.asks.asks().items()))
        model.asks._put(key, dict(ask, todo="th_harbour_forms", cards=["note_a", "note_b"]))
        cards = {"note_a": {"id": "note_a", "metadata": {}}, "note_b": {"id": "note_b", "metadata": {}}}
        with mock.patch.object(self.app.notifications, "get", side_effect=lambda ident: cards.get(ident)),                 mock.patch.object(self.app, "_fold_cards") as folded,                 mock.patch.object(self.app.things, "wake") as woken:
            routes = build_routes(self.app)
            ask_now = lambda: routes[("POST", "/api/notify/ask/answer")](SimpleNamespace(
                require=lambda name: {"ask": ask["id"], "how": "done"}[name]))
            self.assertEqual(ask_now()["answered"], "done")
            (shown, mark), _ = folded.call_args
            self.assertEqual([one["id"] for one in shown], ["note_a", "note_b"], "every card that asked it")
            self.assertEqual(mark["answered_elsewhere"]["said"], "Your answer: Done")
            thing, why = woken.call_args[0]
            self.assertEqual(thing, "th_harbour_forms")
            self.assertIn("Decide what follows from it - close it if it is done", why)
            # the code closes nothing itself - nor opens it (the user, 2026-12-08: "所有都是只标记")
            self.assertEqual(woken.call_args[1], {"by": "the user's answer", "open_it": False})
            ask_now()
            self.assertEqual((folded.call_count, woken.call_count), (1, 1), "answered once")

    def test_a_works_question_waits_for_a_moment_the_user_is_not_busy(self) -> None:
        self.notify._begun = True                    # running (not running, it is told at once: nothing would later)
        self.busy = True
        self.assertIsNone(self.notify.when_not_busy("agent_work", "Your agent asks: the pier", "Which pier first?",
                                                    kind="info", metadata={"work_question": {"held": "ap_1"}}))
        self.assertEqual(self.told, [])
        self.assertEqual(self.notify.look(self.now + timedelta(minutes=5))["told_when_not_busy"], [])
        self.busy = False
        self.assertEqual(len(self.notify.look(self.now + timedelta(minutes=6))["told_when_not_busy"]), 1)
        self.assertEqual((self.told[0]["title"], self.told[0]["metadata"]), ("Your agent asks: the pier",
                                                                             {"work_question": {"held": "ap_1"}}))
        # Busy for hours: told all the same, after MOST_WAIT_HOURS.
        self.busy = True
        self.notify.when_not_busy("agent_work", "Your agent asks: the tide", "Which day?")
        self.assertEqual(self.notify.look(self.now + timedelta(hours=1))["told_when_not_busy"], [])
        self.assertEqual(len(self.notify.look(self.now + timedelta(hours=4))["told_when_not_busy"]), 1)

    def test_the_application_asks_a_works_question_through_it(self) -> None:
        app = self.app
        app.notify_model._begun = True
        app.notify_model.not_busy = lambda: False
        app.ask_from_work("", "Which pier first?", "the survey order", about={"project": "p", "todo": "t", "text": "x"})
        kept = app.notify_model.store.read("not_busy_wait.json", [])
        self.assertEqual([one["message"] for one in kept], ["Which pier first?"])

    def test_the_deadline_read(self) -> None:
        self.assertIsNone(asks_module.deadline_of({"deadline": {"kind": "unknown", "date": "2026-11-20"}}))
        whole = asks_module.deadline_of({"deadline": {"kind": "estimate", "date": "2026-11-20"}})
        self.assertEqual(whole.astimezone().strftime("%H:%M"), "23:59", "a day alone, its end")


class WiredTests(unittest.TestCase):

    def test_it_is_wired_into_the_application(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        self.assertIsNone(app.notifications.gate, "the old information queue no longer decides")
        self.assertEqual(app.work_stage.deliver, app.notify_model.handed)
        self.assertFalse(app.notify_model.handed({"id": "ho_x"}), "not told to the side panel by the work stage")
        self.assertEqual(app.heartbeat.notification_candidate, app.notify_model.heartbeat_candidate)
        self.assertFalse(app.notify_model.taking, "built only, not started: the heartbeat's stay timed")
        app.notify_model.begin()
        self.addCleanup(app.notify_model.stop)
        self.assertTrue(app.notify_model.taking, "started with the application")

    def test_its_module_and_tier(self) -> None:
        for task in ("notify_model", "notify_model_check", "notify_model_same", "notify_done_check"):
            self.assertEqual(modules.module_of(task), "notification_model")
            self.assertEqual(usage_budget.tier_of(task), "important")
        self.assertIn("notification_model", modules.ALWAYS_ON_KEYS, "it cannot be switched off")
        self.assertNotIn("notification_model", modules.BY_KEY)



class ThePanelOnlyWhenTheWordsCarryItTests(unittest.TestCase):
    """The user, 2026-11-25: "如果比较简单的就用structured text就行（不用给open XX), 如果有open XX, 就是open instruction panel" -
    and a card with neither ("既没有structured text, 也没有open instruction") is never made: no Open only when the card
    has the lines to copy."""

    def _decided(self, say, panel):
        from types import SimpleNamespace
        from personalized_agent.agent.notify_model.decide import Decider
        answer = json.dumps({"decisions": [{"id": "e1", "decision": "now", "title": "The reply", "say": say,
                                            "panel": panel, "why": "Rowan asked at 14:02 in the ferry chat."}]})
        models = SimpleNamespace(invoke=lambda *a, **k: SimpleNamespace(text=answer, stop_reason="end_turn",
                                                                        usage=None, tool_calls=None))
        said = Decider(models).decide([{"id": "e1", "kind": "item", "text": "The reply to Rowan is drafted"}], {})
        return said["decisions"]["e1"]["panel"]

    def test_no_open_only_with_the_lines_to_copy(self) -> None:
        quoted = "Send Rowan this:\n> The 06:10 sailing is kept."
        self.assertFalse(self._decided(quoted, False))
        self.assertTrue(self._decided("The reply is drafted - send it today.", False), "nothing to copy: its Open stays")
        self.assertTrue(self._decided(quoted, True))


if __name__ == "__main__":
    unittest.main()
