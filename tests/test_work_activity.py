"""THE WORK PANEL'S ACTIVITY (the user, 2026-11-26: "每个work 不管当前是什么情况，遇到用户一定要参与的时候（比如做完了给用户
汇报，需要用户review, 需要用户resume), 都要交给notification model, notification model可以做一个决策（要不要单独说还是放到report),
然后每次这个决策被trigger的时候把activity要放到work panel里，work panel只有用户explicitly 移除才移除"); "关闭"和"完成"分开显示;
the approvals and the work in one drawer, each a category that folds; the instructions panel's things each a row to
choose, its Open saying what it opens. Everything here is made up."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent.notify_model import NotificationModel
from personalized_agent.agent.notify_model.decide import Decider
from personalized_agent.agent.notify_model.outlet import Outlet
from personalized_agent.agent.notify_model.store import NotifyStore
from personalized_agent.agent.things.board import TODO_STATE
from personalized_agent.agent.work import handed
from personalized_agent.agent.work.activity import WorkActivity, needs_of, told_of
from personalized_agent.agent.work_stage.handoff import HandOff
from personalized_agent.common.step_notes import StepNotes, steps_root

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"
WEB = ROOT / "api" / "web"


class _Model:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def invoke(self, request, role=None):
        self.asked.append(request)
        said = self.answer(request) if callable(self.answer) else self.answer
        return SimpleNamespace(text=said, usage=SimpleNamespace(input_tokens=10, output_tokens=5),
                               stop_reason="end_turn", tool_calls=[], raw_content=None)


def _decided(entry_id, decision, title="Tide table ready"):
    return json.dumps({"decisions": [{"id": entry_id, "decision": decision, "target": "", "title": title,
                                      "say": "Your agent summarised the tide table.", "why": "it finished today"}]})


class TheActivityKeptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.folder = Path(self.app.paths.data_dir) / "activity_test"
        self.now = datetime.now(timezone.utc).replace(microsecond=0)

    def test_what_a_work_needs_and_how_it_was_told(self) -> None:
        self.assertEqual(needs_of("done"), "done")
        self.assertEqual(needs_of("waiting for your answer"), "answer")
        self.assertEqual(needs_of("interrupted"), "resume")
        self.assertEqual(needs_of("cut off by a restart - press Resume"), "resume")
        self.assertEqual(needs_of("draft ready"), "review")
        self.assertEqual(needs_of("stopped: no room"), "stopped")
        self.assertEqual(told_of("now", {"how": "sent"}), "now")
        self.assertEqual(told_of("report", {"how": "kept for the report"}), "report")
        self.assertEqual(told_of("merge_notice", {}), "merged")
        self.assertEqual(told_of("now", {"how": "not needed"}), "not told")

    def test_it_leaves_only_when_the_user_removes_it(self) -> None:
        store = WorkActivity(self.folder)
        first = store.add({"work": "Harbour survey", "needs": "done", "told": "report"})
        second = store.add({"work": "Kelp census", "needs": "answer", "told": "card"})
        self.assertEqual([one["id"] for one in store.listed()], [second["id"], first["id"]], "newest first")
        self.assertEqual(store.unseen(), 2)
        self.assertEqual(store.seen_all(), 2)
        self.assertEqual(store.unseen(), 0)
        self.assertEqual(len(WorkActivity(self.folder).listed()), 2, "kept on disk, read again")
        self.assertTrue(store.remove(first["id"]))
        self.assertFalse(store.remove(first["id"]), "once")
        self.assertEqual([one["id"] for one in store.listed()], [second["id"]])

    def test_the_trash_keeps_it_three_days_to_put_back(self) -> None:
        """2026-11-26: "work 要有一个垃圾箱，清掉的东西保存3天，这样可以误删了resume"."""
        clock = {"now": self.now}
        store = WorkActivity(self.folder, clock=lambda: clock["now"])
        one = store.add({"work": "Harbour survey", "needs": "done", "told": "report"})
        store.remove(one["id"])
        self.assertEqual([row["id"] for row in store.trash()], [one["id"]])
        self.assertTrue(store.restore(one["id"]))
        self.assertEqual([row["id"] for row in store.listed()], [one["id"]], "back in the panel")
        self.assertEqual(store.trash(), [])
        store.remove(one["id"])
        clock["now"] = self.now + timedelta(days=3, minutes=1)
        self.assertEqual(store.trash(), [], "three days on: out of the trash")
        self.assertFalse(store.restore(one["id"]))
        store.add({"work": "Kelp census", "needs": "answer", "told": "card"})
        self.assertNotIn(one["id"], json.dumps(store._read()), "and gone from the file at the next write")
        # A work from the chat: the same.
        works = self.app.chat_work
        self.app.db.execute("INSERT INTO chat_works (id, draft_id, title, created_at) VALUES (?, ?, ?, ?)",
                            ("cw_reef", "draft_none", "Reef photos", self.now.isoformat()))
        works.remove("cw_reef")
        self.assertEqual([row["id"] for row in works.trash()], ["cw_reef"])
        self.assertTrue(works.restore("cw_reef"))
        self.assertIn("cw_reef", [row["id"] for row in works._rows()])
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('sideWorkCatHtml("trash", "Trash"', notes)
        self.assertIn('await api.post("/api/work/ongoing/restore", { id: at.dataset.ongoingRestore });', notes)

    def _model(self, answer, store):
        handoff = HandOff(Path(self.app.paths.data_dir) / "activity_handoff")
        model = NotificationModel(self.app.config, _Model(answer), lambda step: StepNotes(step, steps_root(
            self.app.paths.data_dir)), Path(self.app.paths.data_dir) / "activity_notify", handoff=handoff,
            pictures=self.app.project_pictures, relay=lambda *said, **more: SimpleNamespace(id="note_1"),
            notifications=self.app.notifications, scheduler=self.app.scheduler, follow_up=lambda *_: False,
            waiting_for_user=lambda: [], did_since=lambda since: [],
            seen_since=lambda since: {"states": [], "screens": []}, clock=lambda: self.now)
        model.on_work = store.decided
        return model, handoff

    def test_each_decision_about_a_work_is_an_activity(self) -> None:
        store = WorkActivity(self.folder)
        holder = {}
        model, handoff = self._model(lambda request: _decided(holder["id"], "report"), store)
        entry = handoff.add("deliverable", {"source": "session", "project": "th_tides", "project_title": "Tide table",
                                            "status": "done", "run": "run_t1", "summary": "Summarised the tide table.",
                                            "deliverable": [{"title": "tides.md", "kind": "file"}]})
        holder["id"] = entry["id"]
        model.run_batch()
        listed = store.listed()
        self.assertEqual(len(listed), 1)
        self.assertEqual((listed[0]["needs"], listed[0]["told"], listed[0]["work"]), ("done", "report", "Tide table"))
        self.assertEqual(listed[0]["made"], ["tides.md"])
        self.assertEqual(listed[0]["run"], "run_t1")

    def test_a_works_result_is_never_dropped(self) -> None:
        """2026-11-26: "要不要单独说还是放到report" - those two, never not at all."""
        store = WorkActivity(self.folder)
        holder = {}
        model, handoff = self._model(lambda request: _decided(holder["id"], "drop"), store)
        entry = handoff.add("deliverable", {"source": "session", "project": "th_tides", "project_title": "Tide table",
                                            "status": "waiting for your answer", "run": "run_t2"})
        holder["id"] = entry["id"]
        record = model.run_batch()
        self.assertEqual(record["decided"][0]["decision"], "report")
        self.assertEqual(record["decided"][0]["by"], "code")
        self.assertEqual(store.listed()[0]["told"], "report")
        self.assertEqual(store.listed()[0]["needs"], "answer")
        # An "other" of the heartbeat may still be dropped - it is no work's.
        decided = Decider(_Model(json.dumps({"decisions": [{"id": "o1", "decision": "drop", "why": "known"}]}))).decide(
            [{"id": "o1", "kind": "other", "title": "Rain later"}], {})
        self.assertEqual(decided["decisions"]["o1"]["decision"], "drop")


class TheWorkSinceV4LightBroughtInTests(unittest.TestCase):
    """2026-11-26: "你帮我把那个之前几个task，什么mcp registry, recommendation letter都调出来在work上（就是我改版为light后本来应该
    显示在work上的都调出来，这个算是migration 代码的一部分)"."""

    def test_each_result_decided_since_the_switch_once_at_its_own_time_and_seen(self) -> None:
        import tempfile
        from personalized_agent.agent.notify_model.store import DECISIONS, SENT
        from personalized_agent.agent.work.activity import BACKFILLED, backfill
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            kept = {"things_imported_from_projects": "2026-11-25T20:18:00+00:00"}
            config = SimpleNamespace(get=lambda key, default=None: kept.get(key, default),
                                     set=lambda key, value, internal=False: kept.__setitem__(key, value))
            handoff = HandOff(root / "work_stage")
            model = NotificationModel(config, None, lambda step: None, root / "notify_model", handoff=handoff)
            store = WorkActivity(root)

            def result(at, title, status, decision, how=None):
                entry = handoff.add("deliverable", {"source": "session", "project": "th_x", "project_title": title,
                                                    "status": status, "run": "run_" + title[:4]})
                lines = (root / "work_stage" / "handoff.jsonl").read_text(encoding="utf-8").splitlines()
                lines[-1] = json.dumps(dict(json.loads(lines[-1]), at=at), ensure_ascii=False)
                (root / "work_stage" / "handoff.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
                if decision:
                    ident = f"dc_{title[:4]}"
                    model.store.append(DECISIONS, {"id": ident, "at": at, "entry": entry["id"], "decision": decision,
                                                   "title": f"{title}: told", "say": "", "why": "w"})
                    if how:
                        model.store.append(SENT, {"id": "sn_" + ident, "at": at, "decision": ident, "how": how,
                                                  "notification": "note_1"})
                return entry
            result("2026-11-25T10:00:00+00:00", "Before the switch", "done", "report")
            result("2026-11-25T21:00:00+00:00", "Tide registry listing", "interrupted", "report")
            result("2026-11-25T22:00:00+00:00", "Reef letter draft", "done", "now", how="card")
            result("2026-11-25T22:30:00+00:00", "Not decided yet", "done", "")
            app = SimpleNamespace(config=config, work_activity=store, notify_model=model,
                                  work_stage=SimpleNamespace(handoff=handoff))
            self.assertEqual(backfill(app), 2)
            listed = {one["work"]: one for one in store.listed()}
            self.assertEqual(set(listed), {"Tide registry listing", "Reef letter draft"})
            self.assertEqual((listed["Tide registry listing"]["needs"], listed["Tide registry listing"]["told"]),
                             ("resume", "report"))
            self.assertEqual(listed["Reef letter draft"]["told"], "now")
            self.assertEqual(listed["Reef letter draft"]["at"], "2026-11-25T22:00:00+00:00", "at its own time")
            self.assertEqual(store.unseen(), 0, "seen already - the red dot not made to jump")
            self.assertTrue(kept.get(BACKFILLED))
            self.assertEqual(backfill(app), 0, "once")
        # Run once by the migrations (personalized_agent/migrations/m0004_work_activity_backfill.py, 2026-11-28).
        from personalized_agent.migrations import migrations
        self.assertIn("m0004_work_activity_backfill", [one.ID for one in migrations()])


class AWorkFromTheChatTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_its_end_goes_to_the_notification_model_and_it_leaves_only_by_remove(self) -> None:
        works = self.app.chat_work
        row = {"id": "cw_kelp", "title": "Kelp census summary", "project": "", "project_title": "Tide pool census",
               "asked": "Summarise the kelp census", "thread": "conv_k", "draft_id": "draft_k",
               "created_at": "2026-11-26T09:00:00+00:00"}
        said = {"state": "done", "run": "run_k", "deliverables": [{"n": 0, "title": "kelp.md", "kind": "file"}],
                "report": "Summarised it."}
        sent = []
        self.app.delivery.send = lambda *args, **kwargs: sent.append((args, kwargs))
        handed_over = []
        self.app.notify_model.taking = True
        self.addCleanup(setattr, self.app.notify_model, "taking", False)
        self.app.notify_model.handed = lambda entry: handed_over.append(entry) or False
        works._notify(row, said, "Kelp census summary is done\nIt made: kelp.md", status="done")
        self.assertEqual(sent, [], "not told straight through")
        self.assertEqual(len(handed_over), 1)
        entry = handed_over[0]
        self.assertEqual((entry["kind"], entry["source"], entry["status"]), ("deliverable", "chat", "done"))
        self.assertEqual(entry["chat_work"], {"id": "cw_kelp", "conversation": "conv_k"})
        self.assertEqual(entry["deliverable"], [{"title": "kelp.md", "kind": "file"}])
        # Not running: told straight through, as before.
        self.app.notify_model.taking = False
        works._notify(row, said, "Kelp census summary is done\nIt made: kelp.md")
        self.assertEqual(len(sent), 1)
        # In the panel till the user removes it.
        now = "2026-11-26T09:00:00+00:00"
        self.app.db.execute("INSERT INTO chat_works (id, draft_id, title, created_at) VALUES (?, ?, ?, ?)",
                            ("cw_dives", "draft_none", "Dive log", now))
        self.assertIn("cw_dives", [one["id"] for one in works._rows()])
        self.assertTrue(works.remove("cw_dives"))
        self.assertNotIn("cw_dives", [one["id"] for one in works._rows()])
        self.assertFalse(works.remove("cw_dives"))


class ClosedIsNotDoneTests(unittest.TestCase):
    """2026-11-26: "关闭"和"完成"分开显示."""

    def test_a_closed_thing_is_said_closed(self) -> None:
        self.assertEqual(TODO_STATE["closed"], "closed")
        self.assertEqual(TODO_STATE["done"], "done")
        pictures = SimpleNamespace(picture=lambda project: {"structured": {"todos": [
            {"id": "th_logo", "text": "Merge the new logo", "state": "closed"}]}})
        import tempfile
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        outlet = Outlet(NotifyStore(Path(folder.name)), None, pictures=pictures)
        needed, why, _note = outlet.still_needed({"project": "th_logo", "todos": ["th_logo"], "asks_user": True})
        self.assertFalse(needed)
        self.assertIn("was closed - not done", why)
        self.assertNotIn("is done", why)


class TheInstructionsPanelTests(unittest.TestCase):
    """2026-11-26: "不要是show, 而是每个Item我可以选（选中的标色)"; "不要open it, 而是open deliverable (并且标注是email, text,
    docx或者folder什么的), 如果没有需要打开的就没有open按钮"."""

    def test_its_open_says_what_it_opens_or_is_not_there(self) -> None:
        self.assertEqual(handed.opens_as({"kind": "email"}), "email")
        self.assertEqual(handed.opens_as({"kind": "folder"}), "folder")
        self.assertEqual(handed.opens_as({"kind": "file", "path": "C:/work/letter draft.DOCX"}), "docx")
        self.assertEqual(handed.opens_as({"kind": "text", "text": "a line"}), "")
        self.assertEqual(handed.opens_as({"kind": "answer"}), "")
        routes = (ROOT / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('told["opens"] = handed.opens_as(item)', routes)
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('sideWords("Open the deliverable ({0})")', notes)
        self.assertNotIn('escapeHtml("Open it")', notes)
        self.assertNotIn('escapeHtml("Shown")', notes)
        self.assertIn('class="side-handed-pick${chosen ? " chosen" : ""}${special ? " special" : ""}"', notes)
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-handed-pick.chosen {", css)

    def test_switching_things_is_at_once(self) -> None:
        """2026-11-26: "现在你切换item的时候感觉很卡" - the row coloured at once, each thing read once (the others ahead,
        in the background), drawn from the answer - no event sent round."""
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('await api.post("/api/work/handed/note", { run, n, quiet: true });', notes)
        self.assertIn("await sideHandedSwitch(note, Number(at.dataset.handedItem) || 0, at);", notes)
        self.assertIn("setTimeout(() => sideHandedAhead(note), 0);", notes)
        routes = (ROOT / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('announce=not bool(request.get("quiet")))', routes)
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-ongoing-remove { flex: none; display: inline-flex;", css, "its ×, level and bigger")

    def test_the_drawer_window_never_stands_shown_and_empty(self) -> None:
        """2026-11-26: "又出现这个bug了，我和它聊了个天就弹出这个，已经第三次了" - an empty box at the panel's left: the
        page looks while it stands shown (not only when it comes to be seen), and the desktop hides a drawer window
        shown with no drawer out."""
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('if (document.visibilityState !== "visible" || !sideDrawerPageEmpty()) { emptyLooks = 0; return; }',
                      notes)
        desktop = (ROOT / "ui" / "desktop.py").read_text(encoding="utf-8")
        self.assertIn('log.info("the side panel\'s drawer window stood shown with no drawer out - hidden")', desktop)
        self.assertIn("self._drawer_opening_at = time.monotonic()", desktop, "not taken for one being opened")
        # AND WHAT EMPTIED IT, TOLD WITH IT (the user, 2026-11-26: "你居然这么久了都还没加日志吗").
        self.assertIn("told: `standing shown and empty; ${sideDrawerEmptiedSaid()}`", notes)
        self.assertIn("else if (said.close) sideDrawerPageShut(said.by);", notes)
        if shutil.which("node"):
            start = notes.index("const sideDrawerEmptied = ")
            script = (notes[start:notes.index("/* The window narrow again", start)]
                      + "function sideHere(){sideDrawerEmptiedBy('told to close by the panel (x)');}sideHere();"
                        "process.stdout.write(sideDrawerEmptiedSaid());")
            done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue(done.stdout.startswith("emptied 0 s ago: told to close by the panel (x) - "), done.stdout)
            self.assertIn("sideHere", done.stdout, "and the code that did it")

    def test_the_tab_it_came_from_stays_lit(self) -> None:
        """2026-11-26: "我点open the instructions之后就没有标蓝了，再返回还是没有标蓝"."""
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('const lit = which === "handed" && sideHandedFrom ? sideHandedFrom : which;', notes)


@unittest.skipUnless(shutil.which("node"), "node is not here")
class OneDrawerTests(unittest.TestCase):
    """2026-11-26: "approves和work放一起吧，显示的时候是不同类(每个category可以collapose, 但是都是一个按钮触发)"."""

    def test_the_approvals_are_a_category_of_the_work_drawer(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('const SIDE_RAIL_LEFT_OUT = new Set(["handed", "actions", "task"]);', notes)
        self.assertIn('if (which === "actions") which = "ongoing";', notes)
        self.assertIn('sideWorkCatHtml("approvals", "Approvals"', notes)
        self.assertLess(notes.index('sideWorkCatHtml("work", "Work"'), notes.index('sideWorkCatHtml("approvals", "Approvals"'),
                        "the work first, then the approvals (the user, 2026-11-26)")
        self.assertIn('sideWorkCatHtml("work", "Work"', notes)
        # No red dot inside; on the button only what is new (the user, 2026-11-26).
        self.assertNotIn("side-work-cat-count", notes)
        self.assertIn("sideActions.fresh = keys.filter((key) => !known.has(key)).length;", notes)
        html = (WEB / "notes.html").read_text(encoding="utf-8")
        self.assertNotIn('data-drawer="actions"', html, "no drawer of its own")

    def test_where_something_is_new_it_is_marked_inside_too(self) -> None:
        """The user, 2026-11-27: "我展开之后你的side panel也要有红点notification (告诉我在哪里有new addition)" - the category,
        its part and the card marked; kept marked while the drawer stays open, though counted seen at once."""
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        start = notes.index("function sideWorkCatHtml(")
        end = notes.index("document.addEventListener", start)
        script = ("const sideWords = (w) => w; const escapeHtml = (t) => String(t);"
                  "const sideWorkFolded = () => new Set();" + notes[start:end]
                  + "const a = {activity: true, id: 'wa_1', seen: false}; const b = {activity: true, id: 'wa_2', seen: true};"
                    "const w = {id: 'cw_1', state: 'done', new: true};"
                    "const first = [a, b, w].map(sideWorkIsNew);"
                    "a.seen = true; w.new = false;"                   # counted seen by the server meanwhile
                    "const again = [a, w].map(sideWorkIsNew);"
                    "const head = sideWorkCatHtml('work', 'Work', 3, '', true, true);"
                    "process.stdout.write(JSON.stringify({first, again, dot: head.includes('side-new-dot')}));")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)
        self.assertEqual(said["first"], [True, False, True])
        self.assertEqual(said["again"], [True, True], "still marked while it stays open")
        self.assertTrue(said["dot"])
        self.assertIn("sideWorkNew.clear(); sideActions.newAtOpen.clear();", notes, "marked anew when opened again")
        self.assertIn('.side-ongoing-work.side-new::after', (WEB / "styles.css").read_text(encoding="utf-8"))

    def test_the_server_says_which_work_is_new(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        works = agent.app.chat_work
        done = {"id": "cw_new", "state": "done", "title": "x", "routine": ""}
        with unittest.mock.patch.object(works, "_rows", return_value=[{}]), \
                unittest.mock.patch.object(works, "state", return_value=dict(done)), \
                unittest.mock.patch.object(works, "activities", return_value=[]):
            said = works.ongoing()
            self.assertTrue(said["works"][0]["new"])
            agent.app.config.set(works.SEEN_KEY, ["cw_new"], internal=True)
            self.assertFalse(works.ongoing()["works"][0]["new"])

    def test_an_activity_is_drawn_with_its_need_how_it_was_told_and_its_remove(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")

        def function(name):
            start = notes.index(f"function {name}(")
            depth, at = 0, notes.index("{", start)
            for k in range(at, len(notes)):
                depth += {"{": 1, "}": -1}.get(notes[k], 0)
                if depth == 0:
                    return notes[start:k + 1] + "\n"
            raise AssertionError(name)

        def constant(name):
            start = notes.index(f"const {name} =")
            return notes[start:notes.index("};", start) + 2] + "\n"

        script = ("const escapeHtml=(s)=>String(s);const sideWords=(s)=>s;const notesAt=(s)=>'at '+s;"
                  + "".join(constant(one) for one in ("SIDE_ACTIVITY_TOLD", "SIDE_ACTIVITY_NEEDS", "SIDE_THING_ENDED",
                                                      "SIDE_ACT_WORDS"))
                  + "".join(function(one) for one in ("sideChatAboutHtml", "sideOngoingRemoveHtml", "sideActivityToldHtml",
                                                      "sideWaitingOnHtml",
                                                      "sideMadeOpenHtml", "sideOngoingMade", "sideActivityActsHtml",
                                                      "sideOngoingResumeHtml", "sideRoutineHtml", "sideActivityHtml"))
                  + "process.stdout.write(sideActivityHtml({id:'wa_1',work:'Logo merge',at:'t',needs:'answer',"
                    "told:'report',report_at:'r',title:'Which logo?',thing:{status:'closed'},run:'run_l',"
                    "deliverables:[{n:0,title:'patch'},{n:1,title:'README'}],chose:'',"
                    "actions:[{do:'answer',choices:['The green one','The old one'],words:true},{do:'not_needed'}]}));"
                    "process.stdout.write('|||'+sideActivityHtml({id:'wa_2',work:'Poster',at:'t',needs:'review',"
                    "actions:[{do:'accept',label:'Looks good'},{do:'changes',words:true},{do:'not_needed'}]}));")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = done.stdout
        self.assertIn("Waiting for your answer", out)
        self.assertIn("Kept for the report · at r", out)
        self.assertIn("Closed - not done", out)
        self.assertIn('data-ongoing-remove="wa_1"', out)
        self.assertIn("Open what it handed you", out, "its deliverables, one panel")
        # ITS BUTTONS (the user, 2026-11-26: "这些waiting for you, 我应该都有选项让我怎么操作吧").
        answer, review = out.split("|||")
        self.assertIn('data-activity-text="The green one"', answer)
        self.assertIn('data-activity-act="answer"', answer)
        self.assertIn('class="small secondary side-chat-about"', answer, "or in words: Chat about this (2026-11-28)")
        self.assertIn('&quot;kind&quot;:&quot;activity&quot;,&quot;id&quot;:&quot;wa_1&quot;', answer.replace('"', "&quot;"))
        self.assertIn('data-activity-act="not_needed"', answer)
        self.assertIn('data-activity-act="accept"', review)
        self.assertIn(">Needs changes</button>", review, "what to change: said in the chat")
        self.assertNotIn('data-activity-open-box="wa_2"', review)


if __name__ == "__main__":
    unittest.main()


class WaitingOnOthersTests(unittest.TestCase):
    """2026-11-26: "为什么当时没有放在waiting呢" - a work whose to-do has a wait going on is shown waiting on someone else,
    with what, from whom and until when - however its run ended."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_a_stopped_work_with_a_wait_going_on_is_waiting_on_others(self) -> None:
        from personalized_agent.agent.work.activity import needs_of
        self.assertEqual(needs_of("waiting on others"), "others")
        store = self.app.work_activity
        store.add({"work": "Compare the tide tables", "project": "th_tide", "needs": "stopped"})
        store.add({"work": "Count the kelp", "project": "th_kelp", "needs": "stopped"})
        wait = {"todo": "th_tide", "for": "the new tide table", "from": "the harbour office",
                "until": "2030-01-02T18:00:00+00:00", "state": "waiting"}
        self.app.work_stage = SimpleNamespace(waits=SimpleNamespace(active=lambda: [wait]))
        shown = {one["project"]: one for one in self.app.chat_work.activities()}
        self.assertEqual(shown["th_tide"]["needs"], "others")
        self.assertEqual(shown["th_tide"]["waiting_on"]["for"], "the new tide table")
        self.assertEqual(shown["th_tide"]["waiting_on"]["from"], "the harbour office")
        self.assertEqual(shown["th_kelp"]["needs"], "stopped", "no wait: stopped as it was")
        self.assertEqual(shown["th_tide"]["held"], "th_tide", "the agent's to end")
        script = (support.ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('["others", "Waiting on others"]', script)
        self.assertIn("${sideWaitingOnHtml(one.waiting_on)}", script)
        self.assertIn('${one.held ? "" : sideOngoingRemoveHtml(one.id)}', script, "no x on one that waits")

    def test_every_waiting_task_is_listed_and_only_the_agent_ends_it(self) -> None:
        """2026-11-26: "现在你所有waiting task, 要显示在work 里（这个不能手动关掉，只能让agent关掉)"."""
        person = self.app.connections.add("Mara Quell", by="user")
        thing = self.app.things.add("The harbour permit", status="waiting",
                                    waiting={"for": "the permit office's stamp", "from": person["id"],
                                             "until": "2030-01-02", "check_every_hours": 6})
        store = self.app.work_activity
        held = store.add({"work": "The harbour permit", "project": thing["id"], "needs": "stopped"})
        quiet = self.app.things.add("The ferry timetable", status="waiting", waiting={"for": "the new timetable"})
        said = self.app.chat_work.ongoing()
        listed = {one["id"]: one for one in said["waiting"]}
        self.assertNotIn(thing["id"], listed, "once: its activity is its card")
        self.assertEqual(listed[quiet["id"]]["waiting_on"]["for"], "the new timetable")
        self.assertTrue(listed[quiet["id"]]["waiting_on"]["next_check"], "when it is looked at next")
        card = next(one for one in said["activity"] if one["id"] == held["id"])
        self.assertEqual((card["needs"], card["waiting_on"]["from"]), ("others", "Mara Quell"), "the person by name")
        from personalized_agent.api.routes import build_routes
        remove = build_routes(self.app)[("POST", "/api/work/ongoing/remove")]
        asked = SimpleNamespace(require=lambda key: held["id"])
        self.assertEqual(remove(asked)["removed"], False, "the user cannot remove what waits")
        self.assertIn(held["id"], [one["id"] for one in self.app.chat_work.ongoing()["activity"]])
        # Its thing no longer waiting: the user may remove it again.
        self.app.things.update(thing["id"], status="done")
        self.assertFalse(self.app.chat_work.held(held["id"]))
        self.assertEqual(remove(asked)["removed"], held["id"])
        script = (support.ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        card_js = script[script.index("function sideWaitingCardHtml("):script.index("function sideActivityHtml(")]
        self.assertNotIn("sideOngoingRemoveHtml", card_js, "no x")
        routes = (support.ROOT / "personalized_agent" / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn("works.held(ident)", routes)


class WaitCardsButtonsTests(unittest.TestCase):
    """2026-12-03: a card waiting for the user or on someone else had no button, not even its chat - "一起改": every card
    its "Chat about this"; waiting for you - "I did it" and "Not needed"; waiting on others - "Not needed"."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def _card(self, thing):
        card = self.app.work_activity.add({"work": thing["title"], "project": thing["id"], "needs": "stopped"})
        return lambda: next(one for one in self.app.chat_work.activities() if one["id"] == card["id"])

    def test_waiting_for_you_i_did_it_handed_to_the_agent(self) -> None:
        thing = self.app.things.add("The picnic refund", status="waiting", waiting={
            "for": "the refund", "until": "2030-01-02",
            "parts": [{"label": "Nudge Pell", "for": "a nudge to Pell", "on": "you"},
                      {"label": "Pell sends it", "for": "the money back", "on": "Pell"}]})
        card = self._card(thing)
        self.assertEqual(card()["needs"], "yours")
        self.assertEqual([one["do"] for one in card()["actions"]], ["did_mine", "not_needed"])
        self.assertTrue(self.app.chat_work.act(card()["id"], "did_mine")["done"])
        after = self.app.things.get(thing["id"])
        self.assertTrue(after["woken_at"], "woken for the work step")
        self.assertIn("Nudge Pell", after["woken_why"])
        self.assertEqual(after["waiting"]["parts"], thing["waiting"]["parts"], "its wait the agent's to change")
        self.assertEqual((card()["actions"], card()["replied"]["words"]), ([], "I did it"), "its chat alone")

    def test_waiting_on_others_not_needed_handed_to_the_agent(self) -> None:
        thing = self.app.things.add("The ferry timetable", status="waiting",
                                    waiting={"for": "the new timetable", "from": "the port"})
        card = self._card(thing)
        self.assertEqual(card()["needs"], "others")
        self.assertEqual([one["do"] for one in card()["actions"]], ["not_needed"])
        self.assertTrue(self.app.chat_work.act(card()["id"], "not_needed")["done"])
        after = self.app.things.get(thing["id"])
        self.assertNotIn(after["status"], ("done", "closed"), "the agent closes it, or not")
        self.assertIn("Not needed", after["woken_why"])
        self.assertEqual(card()["replied"]["words"], "Not needed")

    def test_every_card_its_chat(self) -> None:
        script = (support.ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        acts = script[script.index("function sideActivityActsHtml("):script.index("document.addEventListener", script.index(
            "function sideActivityActsHtml("))]
        self.assertNotIn('if (!acts.length) return "";', acts, "its chat with no other button")
        card_js = script[script.index("function sideWaitingCardHtml("):script.index("function sideActivityHtml(")]
        self.assertIn('sideChatAboutHtml({ kind: "thing"', card_js)
        from personalized_agent.agent import chat_about
        thing = self.app.things.add("The picnic refund", status="waiting", waiting={"for": "the refund"})
        words, about = chat_about.said_about(self.app, {"kind": "thing", "id": thing["id"], "title": "The picnic refund"})
        self.assertEqual(about["kind"], "thing")
        self.assertIn(thing["id"], words)
        self.assertIn("close_thing", words)
        self.assertIn("did_mine", chat_about.ACTS)
        card = self._card(thing)
        self.app.work_activity.update(card()["id"], replied={"words": "Not needed", "at": "2026-12-03T03:20:00+00:00",
                                                             "ask": "x"})
        words, _ = chat_about.said_about(self.app, {"kind": "activity", "id": card()["id"]})
        self.assertIn("the_user_replied_on_it_before", words)


class CardsFollowTheirWorkTests(unittest.TestCase):
    """2026-11-26: "你这件事情变了之后你应该去更新卡片状态" - "每类卡该有哪些按钮 ... 可以的" - "按了以后 ... 可以的". A card
    follows its run, its thing and its question as each changes - not when the panel is opened; each one that waits for
    the user has its buttons; what they press is carried out, the card kept with their choice, and kept as a lesson."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.store = self.app.work_activity
        self.works = self.app.chat_work
        self.lessons = []
        self.app.lessons = SimpleNamespace(the_user_did=lambda kind, said, source="": self.lessons.append((kind, said)))

    def test_a_run_carried_on_and_done_makes_its_cut_off_card_a_result_to_look_at(self) -> None:
        card = self.store.add({"work": "The kelp report", "needs": "resume", "run": "run_kelp"})
        runs = {"run_kelp": {"id": "run_kelp", "status": "interrupted", "plan": {"handed": [{"title": "kelp.md"}]}}}
        going = set()
        self.app.work.run = lambda ident: runs.get(ident)
        self.app.work.run_going = lambda ident: ident in going
        going.add("run_kelp")
        self.app.work._status_changed("run_kelp", "running")
        self.assertEqual(self.store.get(card["id"])["needs"], "running", "followed as the run went on")
        going.clear()
        runs["run_kelp"]["status"] = "done"
        self.app.work._status_changed("run_kelp", "done")
        got = self.store.get(card["id"])
        self.assertEqual(got["needs"], "review", "what it made, for them to look at")
        self.assertEqual([one["to"] for one in got["changes"]], ["running", "review"], "each change kept")
        self.app.work._status_changed("run_kelp", "done")
        self.assertEqual(len(self.store.get(card["id"])["changes"]), 2, "told once per change")

    def test_its_thing_closed_moves_it_to_closed(self) -> None:
        thing = self.app.things.add("The ferry timetable", status="open")
        card = self.store.add({"work": "The ferry timetable", "needs": "review", "project": thing["id"]})
        self.app.things.close(thing["id"], "not needed after all")
        self.assertEqual(self.store.get(card["id"])["needs"], "closed")

    def test_a_card_made_after_its_thing_closed_is_closed_at_once(self) -> None:
        """2026-12-03: "所属事情关了为什么卡片还没关" - "你做吧": its report came before the thing closed, the card was made
        after (the notification model's batch) - closed when made, not "Cut off - press Resume" till the next start."""
        thing = self.app.things.add("The harbour survey", status="open")
        self.app.things.close(thing["id"], "not needed after all")
        self.app.work.run = lambda ident: {"id": ident, "status": "interrupted", "plan": {}}
        self.app.work.run_going = lambda ident: False
        made = self.app.notify_model.on_work(
            {"work_title": "The harbour survey", "project": thing["id"], "status": "interrupted", "run": "run_harbour"},
            {"decision": "report"}, {"how": "kept for the report"}, None)
        got = self.store.get(made["id"])
        self.assertEqual(got["needs"], "closed")
        self.assertEqual([(one["from"], one["to"]) for one in got["changes"]], [("resume", "closed")])
        self.assertIn("when the card was made", got["changes"][0]["why"])

    def test_a_card_made_as_its_work_stands_is_left_as_it_is(self) -> None:
        thing = self.app.things.add("The lighthouse log", status="open")
        self.app.work.run = lambda ident: {"id": ident, "status": "interrupted", "plan": {}}
        self.app.work.run_going = lambda ident: False
        made = self.app.notify_model.on_work(
            {"work_title": "The lighthouse log", "project": thing["id"], "status": "interrupted", "run": "run_light"},
            {"decision": "report"}, {"how": "kept for the report"}, None)
        got = self.store.get(made["id"])
        self.assertEqual(got["needs"], "resume")
        self.assertFalse(got.get("changes"))

    def test_a_question_answered_on_its_card_elsewhere_is_answered_here(self) -> None:
        ident = self.app.approvals.hold("work", "work_question", "Which colour for the poster?",
                                        {"question": "Which colour for the poster?", "choices": ["Green", "Blue"]})
        card = self.store.add({"work": "The poster", "needs": "answer", "question": ident, "told": "card"})
        [listed] = [one for one in self.works.activities() if one["id"] == card["id"]]
        self.assertEqual(listed["actions"][0], {"do": "answer", "choices": ["Green", "Blue"], "words": True})
        self.assertTrue(self.app.approvals.decide(f"held:{ident}", True, "Green")["done"])
        got = self.store.get(card["id"])
        self.assertEqual((got["needs"], got["chose"]), ("answered", "Green"))
        self.assertEqual([one["actions"] for one in self.works.activities() if one["id"] == card["id"]], [[]])

    def test_a_question_ended_without_an_answer_says_how_at_once(self) -> None:
        """2026-12-03: "为什么这个的状态是answered" - "可以的": left 24 hours with no answer it was shown "Answered", and
        only at the next start; now as it ended, at once."""
        def asked(words: str) -> tuple:
            ident = self.app.approvals.hold("work", "work_question", words, {"question": words})
            return ident, self.store.add({"work": words, "needs": "answer", "question": ident, "told": "card"})
        quiet, quiet_card = asked("Should the poster be green?")
        old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        self.app.approvals.db.execute("UPDATE approvals_held SET at = ? WHERE id = ?", (old, quiet))
        self.app.approvals._unanswered()
        self.assertEqual(self.app.approvals.db.query_one("SELECT status FROM approvals_held WHERE id = ?",
                                                         (quiet,))["status"], "unconfirmed")
        got = self.store.get(quiet_card["id"])
        self.assertEqual(got["needs"], "unanswered", "no answer is not an answer - said at once")
        self.assertEqual([one["to"] for one in got["changes"]], ["unanswered"])
        for status, shown in (("declined", "declined"), ("past", "expired"), ("done_by_agent", "done")):
            ident, card = asked(f"Book the {status} boat?")
            self.assertTrue(self.app.approvals._settle(ident, status))
            self.assertEqual(self.store.get(card["id"])["needs"], shown, status)

    def test_answered_in_the_work_panel_is_the_same_answer(self) -> None:
        ident = self.app.approvals.hold("work", "work_question", "Book the boat for Thursday?",
                                        {"question": "Book the boat for Thursday?", "choices": ["Yes", "No"]})
        card = self.store.add({"work": "The survey boat", "needs": "answer", "question": ident})
        self.assertFalse(self.works.act(card["id"], "answer", "")["done"], "an answer needs words or a choice")
        self.assertTrue(self.works.act(card["id"], "answer", "Yes, Thursday")["done"])
        row = self.app.db.query_one("SELECT status FROM approvals_held WHERE id = ?", (ident,))
        self.assertNotEqual(row["status"], "open", "settled where the card in the notifications is too")
        got = self.store.get(card["id"])
        self.assertEqual((got["needs"], got["chose"], got["acted"]["do"]), ("answered", "Yes, Thursday", "answer"))
        self.assertEqual(len(self.lessons), 1)
        self.assertIn("Yes, Thursday", self.lessons[0][1])

    def test_a_press_is_handed_first_and_its_reply_kept_after(self) -> None:
        """2026-12-05 ("B"): the page shows the reply at once by itself; the server hands the press over first and keeps
        the reply only once that is done - never "replied" kept with nothing handed. Not done: nothing replied, its
        buttons stay, why said on it; pressed again and done, that mark gone."""
        ident = self.app.approvals.hold("work", "work_question", "Book the boat for Thursday?",
                                        {"question": "Book the boat for Thursday?", "choices": ["Yes", "No"]})
        card = self.store.add({"work": "The survey boat", "needs": "answer", "question": ident})
        seen = []

        def refused(*args, **kwargs):
            seen.append(self.store.get(card["id"]).get("replied"))
            return {"done": False, "said": "the boat is gone"}
        with unittest.mock.patch.object(self.app.approvals, "decide", side_effect=refused):
            said = self.works.act(card["id"], "answer", "Yes, Thursday")
        self.assertEqual(said, {"done": False, "said": "the boat is gone"})
        self.assertEqual(seen, [None], "no reply kept before it was handed")
        got = self.store.get(card["id"])
        self.assertEqual(got["needs"], "answer", "its buttons stay")
        self.assertFalse(got.get("replied"))
        self.assertEqual((got["handed_failed"]["chose"], got["handed_failed"]["said"]), ("Yes, Thursday", "the boat is gone"))
        self.assertEqual(self.lessons, [], "not done: not a lesson")
        # An exception while handing: the same, said with it.
        with unittest.mock.patch.object(self.app.approvals, "decide", side_effect=RuntimeError("the database is locked")):
            said = self.works.act(card["id"], "answer", "Yes, Thursday")
        self.assertEqual(said, {"done": False, "said": "the database is locked"})
        self.assertFalse(self.store.get(card["id"]).get("replied"))
        # Pressed again, carried out: replied, and the mark of the failure gone.
        self.assertTrue(self.works.act(card["id"], "answer", "Yes, Thursday")["done"])
        got = self.store.get(card["id"])
        self.assertEqual((got["needs"], got["replied"]["words"]), ("answered", "Yes, Thursday"))
        self.assertIsNone(got.get("handed_failed"))
        # Answered already elsewhere: said so, nothing set going.
        other = self.store.add({"work": "The survey boat", "needs": "answer", "question": ident})
        said = self.works.act(other["id"], "answer", "No")
        self.assertFalse(said["done"])
        self.assertFalse(self.store.get(other["id"]).get("replied"))

    def test_a_result_looked_at_taken_changed_or_not_needed(self) -> None:
        stage_kicked = []
        self.app.work_stage.after_pictures_round = lambda report=None: stage_kicked.append(report) or True
        made = {}
        for name in ("taken", "changed", "dropped"):
            thing = self.app.things.add(f"The {name} poster", status="open")
            made[name] = (thing, self.store.add({"work": f"The {name} poster", "needs": "review",
                                                 "project": thing["id"]}))
        [listed] = [one for one in self.works.activities() if one["id"] == made["taken"][1]["id"]]
        self.assertEqual([one["do"] for one in listed["actions"]], ["accept", "changes", "not_needed"])
        # A PRESS IS A REPLY HANDED TO THE AGENT (2026-12-03): its thing told and woken - never closed by code; the card
        # shows the reply, its chat alone left.
        self.assertTrue(self.works.act(made["taken"][1]["id"], "accept")["done"])
        taken = self.app.things.get(made["taken"][0]["id"])
        self.assertEqual(taken["status"], "open", "the agent judges what comes of it")
        self.assertIn("Looks good", taken["woken_why"])
        [listed] = [one for one in self.works.activities() if one["id"] == made["taken"][1]["id"]]
        self.assertEqual((listed["needs"], listed["actions"], listed["replied"]["words"]),
                         ("replied", [], "Looks good"))
        self.assertFalse(self.works.act(made["taken"][1]["id"], "not_needed")["done"], "replied once to this ask")
        self.assertFalse(self.works.act(made["changed"][1]["id"], "changes", "")["done"], "say what to change")
        self.assertTrue(self.works.act(made["changed"][1]["id"], "changes", "Make the title bigger")["done"])
        thing = self.app.things.get(made["changed"][0]["id"])
        self.assertEqual((thing["status"], thing["class"]), ("open", "session"))
        self.assertIn("Make the title bigger", thing["instruction"])
        self.assertTrue(self.works.act(made["dropped"][1]["id"], "not_needed")["done"])
        dropped = self.app.things.get(made["dropped"][0]["id"])
        self.assertNotIn(dropped["status"], ("done", "closed"), "closed only by the agent")
        self.assertIn("Not needed", dropped["woken_why"])
        self.assertEqual(len(stage_kicked), 3, "the work step woken for each")
        self.assertEqual(len(self.lessons), 3, "each press a lesson")
        # ASKED ANEW (a new result): its buttons again.
        self.store.update(made["taken"][1]["id"], needs="review", run="run_newer")
        [listed] = [one for one in self.works.activities() if one["id"] == made["taken"][1]["id"]]
        self.assertTrue(listed["actions"], "a new ask, its buttons")
        # KEPT TILL THE USER REMOVES IT.
        ids = [one["id"] for one in self.works.activities()]
        self.assertTrue(all(made[name][1]["id"] in ids for name in made))

    def test_one_with_nothing_to_press_is_not_waiting_for_them(self) -> None:
        card = self.store.add({"work": "A cut-off run long gone", "needs": "resume", "run": "run_gone"})
        self.app.work.run = lambda ident: None
        [listed] = [one for one in self.works.activities() if one["id"] == card["id"]]
        self.assertEqual([one["do"] for one in listed["actions"]], ["not_needed"], "not needed, at least")
        question = self.store.add({"work": "An old question", "needs": "answer", "question": "held_none"})
        [listed] = [one for one in self.works.activities() if one["id"] == question["id"]]
        self.assertEqual((listed["actions"], listed["needs"]), ([], "stopped"))


class EveryCardOnceAtStartTests(unittest.TestCase):
    """2026-12-03: "这个要改" - the look at every card as the application starts was begun before the cards' store was
    made: it found none, each time, and a card whose work changed with no word of it stayed as it was."""

    def test_begun_once_the_cards_are_there_and_it_follows_them(self) -> None:
        import threading
        real, seen = threading.Thread, []

        def thread(*args, **kwargs):
            target = kwargs.get("target")
            if kwargs.get("name") == "work-cards-at-start":
                seen.append(getattr(getattr(target, "__self__", None), "app", None) is not None
                            and getattr(target.__self__.app, "work_activity", None) is not None)
            return real(*args, **kwargs)
        class Threading:                              # the application's own `threading` only - its Thread watched
            Thread = staticmethod(thread)

            def __getattr__(self, name):
                return getattr(threading, name)
        with unittest.mock.patch("personalized_agent.app.threading", Threading()):
            agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        self.assertEqual(seen, [True], "begun once, the cards' store made before it")
        app = agent.app
        thing = app.things.add("The tide gauge", status="open")
        card = app.work_activity.add({"work": "The tide gauge", "needs": "resume", "project": thing["id"]})
        app.things.db.execute("UPDATE things SET status = 'closed' WHERE id = ?", (thing["id"],))   # no word of it
        self.assertEqual(app.work_activity.get(card["id"])["needs"], "resume")
        self.assertEqual(app.chat_work.refresh(), 1)
        self.assertEqual(app.work_activity.get(card["id"])["needs"], "closed")
