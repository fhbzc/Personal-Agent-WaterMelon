"""FOR THE USER'S APPROVAL, TOGETHER, AT THEIR TIMES (the user, 2026-11-12: "所有给user approve的信息，
要作为一个summary, 比如早中晚给user summarize和一起approve (open approve一次显示所有需要approve的)。
什么时候给user summarize看你要和user协调(default现在是早中晚3次)"). agent/approvals.py."""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from personalized_agent.agent import approvals as ap  # noqa: E402
from personalized_agent.data_manage.storage.database import Database  # noqa: E402


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)

    def set(self, key, value, **_kwargs):
        self[key] = value


class _Notes:
    def __init__(self):
        self.said = []

    def notify(self, title, message, **kwargs):
        self.said.append((title, message, kwargs))
        return {"id": f"n{len(self.said)}"}


class ApprovalsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._dir.cleanup)
        self.gone = []
        self.app = SimpleNamespace(db=Database(Path(self._dir.name) / "agent.db"),
                                   config=_Config(), notifications=_Notes())
        self.addCleanup(self.app.db.close)
        # TOLD THROUGH THE ONE DELIVERY OUTLET (2026-11-13: "所有的通知必须在monitor里"; the Monitor deleted
        # 2026-11-23): by its "Your report".
        self.relayed = []
        self.app.delivery = SimpleNamespace(send=lambda builtin, title, message, **said: (
            self.relayed.append(builtin), self.app.notifications.said.append((title, message, said)))[-1]
            or {"id": "n"})
        self.approvals = ap.Approvals(self.app)
        self.carried = []
        self.approvals.carriers["todo"] = self.carried.append

    def test_everything_waiting_gathered_and_answered_together(self) -> None:
        self.approvals.hold("society_reply", "todo", "Ada: a to-do, \"Pay the deposit\"",
                            {"action": {"text": "Pay the deposit"}}, why="It spends money.")
        items = self.approvals.items()
        # (No to-do list's suggestions among them: the list went - the user, 2026-11-28.)
        self.assertEqual(sorted(one["source"] for one in items), ["held"])
        held = next(one for one in items if one["source"] == "held")
        self.assertEqual((held["why"], held["batch"]), ("It spends money.", True))
        said = self.approvals.approve_all()
        self.assertTrue(all(one["done"] for one in said))
        self.assertEqual(self.carried, [{"action": {"text": "Pay the deposit"}}])
        self.assertEqual(self.approvals.items(), [])

    def test_a_no_is_a_no(self) -> None:
        ident = self.approvals.hold("trigger", "todo", "x", {"action": {}})
        self.assertTrue(self.approvals.decide(f"held:{ident}", False)["done"])
        self.assertEqual(self.carried, [])
        self.assertFalse(self.approvals.decide("held:no-such", True)["done"])

    def test_the_same_thing_held_again_is_one_thing(self) -> None:
        """2026-11-13: "这些task item 不是duplicate 了吗" - a reminder held, its why written again and held
        again."""
        title = "Garden plan: remind of “Order the seeds” at 2026-11-16 09:00"
        first = self.approvals.hold("trigger", "add_a_calendar_reminder", title,
                                    {"args": {"why": "first"}}, why="Seeds sell out.")
        again = self.approvals.hold("trigger", "add_a_calendar_reminder", title,
                                    {"args": {"why": "again"}}, why="Seeds sell out by spring.")
        self.assertEqual(again, first, "the one already waiting, not a second")
        held = [one for one in self.approvals.items() if one["source"] == "held"]
        self.assertEqual([one["why"] for one in held], ["Seeds sell out by spring."], "its newer why")
        other = self.approvals.hold("trigger", "add_a_calendar_reminder",
                                    title.replace("09:00", "10:00"), {})
        self.assertNotEqual(other, first, "another time is another thing")
        # Twins already kept (held before this): shown once, settled together.
        self.app.db.execute("INSERT INTO approvals_held (id, at, source, kind, title, detail, why, due, "
                            "payload) VALUES ('ap_twin', '9999', 'trigger', 'add_a_calendar_reminder', "
                            "?, '', '', '', '{}')", (title,))
        held = [one for one in self.approvals.items() if one["source"] == "held"]
        self.assertEqual(sorted(one["id"] for one in held), sorted([first, other]))
        self.assertTrue(self.approvals.decide(f"held:{first}", False)["done"])
        row = self.app.db.query_one("SELECT status FROM approvals_held WHERE id = 'ap_twin'")
        self.assertEqual(row["status"], "declined")

    def test_a_carrier_that_fails_is_said_and_kept_failed(self) -> None:
        def fail(_payload):
            raise ValueError("it may be done already")
        self.approvals.carriers["todo"] = fail
        ident = self.approvals.hold("trigger", "todo", "x", {})
        said = self.approvals.decide(f"held:{ident}", True)
        self.assertEqual((said["done"], said["said"]), (False, "it may be done already"))
        row = self.app.db.query_one("SELECT status FROM approvals_held WHERE id = ?", (ident,))
        self.assertEqual(row["status"], "failed")

    def test_morning_noon_and_evening_by_default_and_told_once_each(self) -> None:
        self.approvals.hold("trigger", "todo", "Send the survey", {})
        self.approvals.hold("trigger", "todo", "Old idea", {})
        self.assertEqual(self.approvals.times(), ["08:00", "12:00", "21:00"])
        day = datetime(2026, 11, 12, 7, 0).astimezone()
        self.assertFalse(self.approvals.look(day), "the first look only marks where it is")
        self.assertTrue(self.approvals.look(day.replace(hour=11)), "08:00 missed: told when back")
        self.assertFalse(self.approvals.look(day.replace(hour=11, minute=30)))
        self.assertTrue(self.approvals.look(day.replace(hour=12, minute=1)))
        title, message, kwargs = self.app.notifications.said[-1]
        self.assertEqual(self.relayed[-1], "summary", "through the Monitor's own")
        self.assertEqual(title, "For your approval: 2")
        self.assertIn("- Send the survey", message)
        self.assertEqual((kwargs["kind"], kwargs["metadata"]), ("approval", {"approvals": True}))
        self.assertFalse(self.approvals.look(day.replace(hour=12, minute=30)), "told once")

    def test_a_time_added_after_it_passed_counts_from_tomorrow(self) -> None:
        """2026-11-12: "为什么21.23会有一个summary, 不是21.00的定时工作吗" - 21:00 added at 21:18."""
        self.approvals.hold("trigger", "todo", "Send the survey", {})
        day = datetime(2026, 11, 12, 20, 0).astimezone()
        self.assertFalse(self.approvals.look(day))
        self.app.config.set("approval_summary_times", "08:00, 12:00, 21:00")
        self.approvals.times_changed(day.replace(hour=21, minute=18))
        self.assertFalse(self.approvals.look(day.replace(hour=21, minute=19)), "not told as missed")
        self.assertTrue(self.approvals.look(day.replace(day=13, hour=8, minute=1)), "from the next one")
        told = []
        self.app.reports = SimpleNamespace(tell=lambda for_time=None: told.append(for_time) or {"id": "i"})
        self.assertTrue(self.approvals.look(day.replace(day=13, hour=12, minute=2)))
        self.assertEqual(told[0].strftime("%H:%M"), "12:00", "the report named by its time")

    def test_nothing_waiting_nothing_told(self) -> None:
        day = datetime(2026, 11, 12, 7, 0).astimezone()
        self.approvals.look(day)
        self.assertFalse(self.approvals.look(day.replace(hour=8, minute=5)))
        self.assertEqual(self.app.notifications.said, [])

    def test_what_cannot_wait_is_due_before_the_next_time(self) -> None:
        now = datetime(2026, 11, 12, 9, 0).astimezone()
        self.assertTrue(self.approvals.urgent("2026-11-12 11:00", now))
        self.assertFalse(self.approvals.urgent("2026-11-12 13:00", now))
        self.assertFalse(self.approvals.urgent("", now))

    def test_the_times_settled_in_settings_or_the_chat(self) -> None:
        from personalized_agent.agent.core.tools import ToolRegistry
        registry = ToolRegistry()
        ap.add_tools(registry, self.approvals, self.app.config)
        self.approvals.hold("trigger", "todo", "Send the survey", {})
        self.approvals.hold("trigger", "todo", "Old idea", {})
        self.assertEqual(registry.call("approval_summary_times", {})["times"],
                         ["08:00", "12:00", "21:00"])
        said = registry.call("approval_summary_times", {"times": "9:00 and 17.30"})
        self.assertEqual(said["times"], ["09:00", "17:30"])
        self.assertEqual(self.app.config[ap.TIMES], "09:00, 17:30")
        upcoming = self.approvals.next_time(datetime(2026, 11, 12, 18, 0).astimezone())
        self.assertEqual((upcoming.hour, upcoming.minute, upcoming.day), (9, 0, 13))
        waiting = registry.call("approvals_waiting", {})["waiting_for_approval"]
        self.assertEqual(len(waiting), 2)

    def test_each_cards_state_read_by_the_chat_and_nothing_changed(self) -> None:
        """2026-12-15: "chat读不到卡批了没、用了没； 这些允许chat查" - answered, used, waiting; one by its id; read only."""
        from personalized_agent.agent.core.tools import ToolRegistry
        from personalized_agent.common.action_requests import ActionRequests
        registry = ToolRegistry()
        ap.add_tools(registry, self.approvals, self.app.config)
        asked = self.approvals.hold("trigger", "todo", "Send the survey", {"action": {"text": "Send the survey"}})
        let_go = self.approvals.hold("trigger", "todo", "Old idea", {})
        waits = self.approvals.hold("trigger", "todo", "Paint the buoy", {})
        self.assertTrue(self.approvals.decide(f"held:{asked}", True)["done"])
        self.assertTrue(self.approvals.decide(f"held:{let_go}", False)["done"])
        clicks = ActionRequests(self.app.db)
        sent = clicks.request("other", "Send the harbour letter", "For the survey", "Sends the letter")
        clicks.answer_by_click(sent["id"], True)
        clicks.use(sent["id"], kind="other", made_print=sent["fingerprint"])
        pending = clicks.request("publish", "Publish the tide page", "For the survey", "Publishes the page")

        def kept():
            return ([tuple(row) for row in self.app.db.query("SELECT * FROM approvals_held ORDER BY id")],
                    [tuple(row) for row in self.app.db.query("SELECT * FROM action_requests ORDER BY id")])
        before = kept()
        plain = registry.call("approvals_waiting", {})
        self.assertNotIn("cards", plain, "as before, unasked")
        self.assertEqual([one["id"] for one in plain["waiting_for_approval"]], [waits])
        said = registry.call("approvals_waiting", {"settled_hours": 24})
        states = {one["id"]: one["state"] for one in said["cards"]}
        self.assertEqual(states[asked], "approved - carried out")
        self.assertEqual(states[let_go], "declined")
        self.assertEqual(states[waits], "waiting")
        self.assertEqual(states[sent["id"]], "approved and used - the action was done")
        self.assertEqual(states[pending["id"]], "waiting for the user's click")
        one = registry.call("approvals_waiting", {"id": sent["id"]})["cards"]
        self.assertEqual([(card["card"], bool(card.get("answered")), bool(card.get("used"))) for card in one],
                         [("click", True, True)])
        self.assertEqual(registry.call("approvals_waiting", {"id": f"held:{asked}"})["cards"][0]["title"],
                         "Send the survey")
        self.assertEqual(registry.call("approvals_waiting", {"id": "areq_none"})["cards_said"], "no card with that id")
        self.assertEqual(kept(), before, "only read")
        spec = next(one for one in registry.specs if one.name == "approvals_waiting")
        self.assertIn("It only reads", spec.description)


class AWorksAskTests(unittest.TestCase):
    """2026-11-12: "让主 agent 给这类请求带上所属工作的截止时间， 带上ddl"."""

    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._dir.cleanup)
        self.notes = _Notes()
        self.app = SimpleNamespace(
            db=Database(Path(self._dir.name) / "agent.db"), config=_Config(), notifications=self.notes,
            work=SimpleNamespace(run_states=lambda: [{"run": "r1", "state": "waiting_for_you"}]),
            _asks_of=lambda run: [{"id": "q1", "kind": "approval", "title": "Run outside the sandbox",
                                   "what": "git push", "why": "to publish the page"}],
            run_deadline=lambda run: "2026-11-13 09:00")
        self.addCleanup(self.app.db.close)

    def test_the_ask_is_shown_without_the_plans_deadline(self) -> None:
        """Its work's deadline was the day's plan's judging - gone with it (the user, 2026-11-23)."""
        [item] = ap.Approvals(self.app).items()
        self.assertEqual((item["source"], item["due"], item["title"]),
                         ("work", "", "Run outside the sandbox: git push"))

    def test_a_command_waits_for_the_summary_its_model_in_trouble_told_at_once(self) -> None:
        """(Its deadline, told at once when due before the summary, was the day's plan's - gone with it, the user,
        2026-11-23.)"""
        from personalized_agent.app import AgentApplication
        told = {}
        for kind in ("approval", "model"):
            fake = SimpleNamespace(
                work=SimpleNamespace(run_states=lambda: [{"run": "r1", "state": "waiting_for_you"}]),
                _asks_of=lambda run, kind=kind: [{"id": "q1", "kind": kind, "title": "Run outside the sandbox",
                                                  "what": "git push"}],
                notifications=_Notes(), config=_Config())
            fake.relayed = []
            fake.delivery = SimpleNamespace(send=lambda builtin, title, message, fake=fake, **said: (
                fake.relayed.append(builtin), fake.notifications.said.append((title, message, said))))
            AgentApplication.tell_work_waiting(fake)
            told[kind] = fake.relayed
        self.assertEqual(told, {"approval": [], "model": ["system"]})


class TheHeldTests(unittest.TestCase):
    """What a review held: what approving does, said; settled before the answer, said how; its time past, let go of.
    THE DAY'S PLAN'S THINGS ARE GONE FROM HERE (the user, 2026-11-23: "好的" to deleting the old daily agenda)."""

    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._dir.cleanup)
        self.app = SimpleNamespace(db=Database(Path(self._dir.name) / "agent.db"), config=_Config(),
                                   notifications=_Notes())
        self.addCleanup(self.app.db.close)
        self.approvals = ap.Approvals(self.app)

    def test_what_approving_does_is_said(self) -> None:
        """2026-11-12: "你让我approve的是什么，你得写清楚 ... 后一步是需要我approve的内容，你得标注"."""
        ident = self.approvals.hold("trigger", "add_a_calendar_reminder", "Walk, Monday 14:00", {})
        held = next(one for one in self.approvals.items() if one["id"] == ident)
        self.assertEqual(held["asks"], {"lead": "Approving puts this reminder on your calendar",
                                        "steps": ["Walk, Monday 14:00"]})

    def test_a_question_carries_its_choices_and_a_bare_yes_never_settles_it(self) -> None:
        """2026-11-24: "你这个quick response 给了个answer 是什么意思"."""
        got = []
        self.approvals.carriers["work_question"] = lambda payload: got.append(payload.get("answer"))
        ident = self.approvals.hold("work", "work_question", "Draft the review notes, or will you read it yourself?",
                                    {"run": "r9", "question": "Draft or read?", "choices": ["Draft them", "I'll read it"]})
        held = next(one for one in self.approvals.items() if one["id"] == ident)
        self.assertTrue(held["answer"])
        self.assertEqual(held["choices"], ["Draft them", "I'll read it"])
        said = self.approvals.decide("held:" + ident, True)
        self.assertFalse(said["done"], "a yes with no words answers nothing")
        self.assertEqual(got, [])
        self.assertTrue(self.approvals.decide("held:" + ident, True, "Draft them")["done"])
        self.assertEqual(got, ["Draft them"])

    def test_the_plans_held_kinds_are_no_longer_shown_nor_looked_at(self) -> None:
        for kind in ("agenda_done", "agenda_clean_up", "check_happened"):
            self.approvals.hold("agenda", kind, f"Old: {kind}", {"item": "agenda_abc123"})
        self.assertEqual(self.approvals.items(), [], "kept in the table, unread")
        self.assertEqual(self.approvals.check_done(force=True), [])
        import inspect
        source = inspect.getsource(ap)
        for gone in ("agenda_items", "app.agenda", "agenda_executor", "agenda_feedback", "heartbeat.agenda"):
            self.assertNotIn(gone, source)

    def test_answered_after_it_was_settled_says_how_not_an_error(self) -> None:
        """2026-11-12: "That could not be done: no such thing waiting ... 这个no such thing waiting应该是
        indicate什么bug" - a page shown before the agent let the thing go."""
        ident = self.approvals.hold("trigger", "add_a_calendar_reminder", "Old call", {})
        self.approvals._settle(ident, "done_by_agent")
        said = self.approvals.decide("held:" + ident, True)
        self.assertFalse(said["done"])
        self.assertIn("Your agent found it done and took it off already", said["settled"])
        self.assertNotEqual(said["said"], "no such thing waiting")
        from personalized_agent.agent.events import Events
        lines = []
        fake = SimpleNamespace(say=lambda event, who, text, item="": lines.append((who, text)),
                               db=self.approvals.db)
        result = Events.answer(fake, "ev1", "Approve", lambda: said, "Put on your calendar: Old call.")
        self.assertTrue(result["done"], "no error shown")
        self.assertEqual(lines, [("you", "Approve"), ("agent", said["settled"])])

    def test_what_a_review_held_whose_time_is_past_is_let_go_of(self) -> None:
        self.approvals.hold("trigger", "add_a_calendar_reminder", "Old walk", {}, due="2020-01-01 10:00")
        let_go = self.approvals.check_done(force=True)
        self.assertEqual([one["title"] for one in let_go], ["Old walk"])
        self.assertEqual([one for one in self.approvals.items() if one["source"] == "held"], [])


class TheRunsAskAnsweredInWordsTests(unittest.TestCase):
    def test_denied_with_the_users_words_told_to_the_run(self) -> None:
        from personalized_agent.agent.work import runner
        run = runner.Run.__new__(runner.Run)
        run.plan = {"packages": {"requests": []}, "approvals": [
            {"id": "q1", "status": runner.PENDING}], "model_waits": []}
        run._answer_lock, run._model_lock = __import__("threading").Lock(), __import__("threading").Lock()
        run._answers = {"q1": __import__("threading").Event()}
        said = run.answer("q1", False, "Use the staging server instead.")
        self.assertEqual((said["status"], said["note"]),
                         (runner.DENIED, "the user said: Use the staging server instead."))


class TheApplicationTests(unittest.TestCase):
    """What pops one by one now waits for the summary - by the code's own words."""

    def test_wired(self) -> None:
        source = (ROOT / "personalized_agent" / "app.py").read_text("utf-8")
        for words in ("self.approvals = Approvals(self)", '("Approvals", self.approvals.start)',
                      'if ask.get("kind") != "model":'):
            self.assertIn(words, source)


if __name__ == "__main__":
    unittest.main()
