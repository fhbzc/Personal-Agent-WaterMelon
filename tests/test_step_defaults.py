"""TWO mds A STEP (the user, 2026-12-03: "每个md有2个，一个是我自己用的这个，一个是initial md ... 我自己在chat里说的一些是我自己的
md,不会给别人同步"; "你就两份md，每次只更新初始md就行"): the application's defaults a file of its own, read with every call and
never written into the user's md; the user's md only theirs, over the defaults; what the old updates wrote into it
taken back out once - unless it was changed since. And a work's question put to the notification model, its default
rule: into the next report unless that is too late."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401

from personalized_agent.common.step_notes import StepNotes, default_rules, steps_root


class TheDefaultsTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)

    def test_given_with_every_call_never_in_the_users_md(self) -> None:
        notes = StepNotes("notification_model", steps_root(self.data))
        self.assertEqual(notes.md(), "", "nothing written into the user's md")
        given = notes.context()
        self.assertIn("## The application's default rules", given)
        self.assertIn("# A question the agent's work waits on", given, "the rule of 2026-12-03, a default")
        self.assertNotIn("<!--", given, "the developer's note not given")
        notes.write_md("Never at night.", "the user said so")
        given = notes.context()
        self.assertLess(given.index("default rules"), given.index("Never at night."))
        self.assertIn("the user's own, over the defaults", given)
        self.assertIn("the user's own lasting rules > what the reflection learned", given)
        self.assertIn("> the application's default rules", given)

    def test_each_default_file_is_a_steps_md(self) -> None:
        from personalized_agent.common.step_notes import STEPS
        folder = Path(__file__).resolve().parents[1] / "personalized_agent" / "resources" / "step_rules"
        names = {step.md for step in STEPS if not step.per_item}
        for path in folder.glob("*.md"):
            self.assertIn(path.name, names, "a defaults file no step reads")
            self.assertTrue(default_rules(path.name))
        self.assertEqual(default_rules("no-such.md"), "")
        project = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('"resources/step_rules/*"', project, "packaged")

    def test_the_old_updates_write_nothing_now(self) -> None:
        from personalized_agent.migrations import m0010_recommendation_rules as m10
        from personalized_agent.migrations import m0011_thing_notification_rules as m11
        ctx = SimpleNamespace(data_dir=self.data)
        self.assertFalse(m10.run(ctx)["written"])
        self.assertFalse(m11.run(ctx)["written"])
        self.assertFalse((steps_root(self.data) / "recommendation" / "recommendation.md").exists())

    def test_what_they_wrote_taken_back_out_unless_changed(self) -> None:
        from personalized_agent.migrations import m0010_recommendation_rules as m10
        from personalized_agent.migrations import m0011_thing_notification_rules as m11
        from personalized_agent.migrations import m0014_defaults_out_of_users_md as m14
        from personalized_agent.migrations import m0019_chat_notes as m19
        from personalized_agent.heartbeat.judgment.chat_notes import chat_notes_of
        root = steps_root(self.data)
        # The recommendation's md, a step no more (2026-12-15): left to m0019, which leaves m0010's block out.
        (root / "recommendation").mkdir(parents=True)
        (root / "recommendation" / "recommendation.md").write_text(m10.RULES + "\nPages over videos.", encoding="utf-8")
        StepNotes("notification_model", root).write_md(m11.NOTIFY_RULES, "as m0011 wrote it, nothing of theirs")
        changed = m11.WORK_RULES.replace("a week for a paper", "two weeks for a paper")
        StepNotes("work_scheduler", root).write_md(changed, "changed since by the user")
        said = m14.run(SimpleNamespace(data_dir=self.data))
        self.assertEqual(sorted(said["taken_out"]), ["notification_model"])
        self.assertEqual(said["changed_so_kept"], ["work_scheduler"])
        self.assertEqual(StepNotes("notification_model", root).md(), "")
        self.assertIn("two weeks for a paper", StepNotes("work_scheduler", root).md(), "changed: the user's own now")
        self.assertTrue(StepNotes("notification_model", root).md_history()[-1]["kept"], "the version before kept")
        again = m14.run(SimpleNamespace(data_dir=self.data))
        self.assertEqual(again["taken_out"], [], "once")
        m19.run(SimpleNamespace(data_dir=self.data))
        self.assertEqual(chat_notes_of(root).file("what-to-find")["content"], "Pages over videos.", "theirs kept")


class _Store:
    def __init__(self) -> None:
        self.others = []

    def add_other(self, record):
        record = dict(record, id=f"ot_{len(self.others)}")
        self.others.append(record)
        return record


class AWorksQuestionTests(unittest.TestCase):
    """2026-12-03: "是给notification model看，然后notification model选择写进报告对吧" - "改"."""

    def model(self):
        from personalized_agent.agent.notify_model.service import NotificationModel
        model = NotificationModel.__new__(NotificationModel)
        model.store, model._begun, model.taking = _Store(), True, True
        model.clock = lambda: __import__("datetime").datetime(2026, 12, 3, 12, 0)
        model.told, model.kept, model.woken = [], [], []
        model.wake = lambda: model.woken.append(1)
        model.when_not_busy = lambda builtin, title, message, **said: model.told.append((title, said)) or {"id": "n1"}
        model._keep_for_report = lambda notice: model.kept.append(notice) or {"how": "report"}
        return model

    def test_handed_to_its_batch_then_told_or_kept_for_the_report(self) -> None:
        model = self.model()
        said = {"kind": "info", "dedupe_key": "work-question:ah_1", "metadata": {"work_question": {"held": "ah_1"}}}
        record = model.question("agent_work", "Your agent asks: Harbour", "Which date?", said, "ah_1", why="needed",
                                project="th_1", project_title="Harbour survey", todos=["td_1"])
        self.assertEqual((model.told, len(model.woken)), ([], 1), "nothing told before its decision")
        entry = model._from_other(record)
        self.assertEqual((entry["question"], entry["needs_user"], entry["project"]), ("ah_1", True, "th_1"))
        from personalized_agent.agent.notify_model.decide import entry_view
        self.assertIn("ah_1", entry_view(entry)["waits_for_the_users_answer"])
        notice = {"id": "nt_1", "question": ""}
        self.assertEqual(model._question_carried_out(entry, notice, "report"), {"how": "report"})
        self.assertEqual(model.kept[0]["question"], "ah_1", "in the report, its answers with it")
        self.assertEqual(model.told, [])
        model._question_carried_out(entry, notice, "now")
        self.assertEqual(model.told, [("Your agent asks: Harbour", said)], "its own card, as before")
        model._question_carried_out(entry, notice, "drop")
        self.assertEqual(len(model.kept), 2, "never dropped")

    def test_not_running_told_as_before(self) -> None:
        model = self.model()
        model._begun = False
        model.question("agent_work", "T", "Q?", {"kind": "info"}, "ah_2")
        self.assertEqual((len(model.told), model.store.others), (1, []))


class TheOldDoneCheckTests(unittest.TestCase):
    """2026-12-03: "把这套老检查停掉（代码留着）"."""

    def test_off_and_what_it_had_open_closed_once(self) -> None:
        from personalized_agent.agent.notify_model import asks
        self.assertFalse(asks.RUNS)
        kept = {"k1": {"id": "ask_1", "state": "asking", "cards": ["n1"]}, "k2": {"id": "ask_2", "state": "to_ask"},
                "k3": {"id": "ask_3", "state": "answered"}}
        done = asks.DoneAsks.__new__(asks.DoneAsks)
        done.asks = lambda: dict(kept)
        done._put = lambda key, one: kept.__setitem__(key, one)
        done.clock = lambda: __import__("datetime").datetime(2026, 12, 3)
        read = []
        done.mark_read = read.append
        self.assertEqual(sorted(done.retire()), ["ask_1", "ask_2"])
        self.assertEqual((kept["k1"]["state"], kept["k3"]["state"], read), ("closed", "answered", ["n1"]))
        self.assertEqual(done.retire(), [], "once")


if __name__ == "__main__":
    unittest.main()
