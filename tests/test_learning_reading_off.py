"""THE LEARNING READS NOTHING ANY MORE, AND NO RUN IS GIVEN WHAT IT READ (the user, 2026-11-24: "我觉得是不是只需要
留着example library和learning from my feedback就行了，reviewer和builder都不需要其它learning的lesson。"):

- an update, on its 12-hour clock, makes the example library's step alone - no unit read, no reasons, terms or
  answers asked for, no history of the screen looked for, no unit marked first read; one left half read by an
  earlier version ends the same way;
- a thorough run's reviewer is given no package of what was learned, no open_case / open_reason, no call to weigh
  reasons; the quick way neither;
- the lessons' retrieval gives no learned reason.

No model is called: each answer is made up; the work and the reasons are fictional."""

from __future__ import annotations

import json
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from support import TemporaryAgent
from test_learning import _Base, _Config
from test_lesson_cards_in_runs import _Asking, _reviewer

from personalized_agent.agent.work import runner as rn
from personalized_agent.learning import service
from personalized_agent.learning.service import Learning
from personalized_agent.learning.store import LearningStore


class _Models:
    """A model that must not be asked: every call is kept, and answered with nothing."""

    def __init__(self) -> None:
        self.asked = []

    def invoke(self, request, role=""):
        self.asked.append(request)
        raise AssertionError(f"a model call was made: {request.task}")


class _Library:
    """The example library, made up: on, and its step counted."""

    def __init__(self) -> None:
        self.updates = 0
        self.stopped = None

    def on(self):
        return True

    def update(self):
        self.updates += 1
        return {"added": 2}

    def view(self):
        return {"entries": []}


def _not_read(*args, **kwargs):
    raise AssertionError("the learning read something")


class AnUpdateReadsNothingTests(_Base):

    def setUp(self) -> None:
        super().setUp()
        self.models = _Models()
        self.learning = Learning(self.db, _Config(), self.models, self.dir / "data")
        self.library = _Library()
        self.learning.example_library = self.library
        self.lessons = []
        self.learning.after_update = lambda: self.lessons.append("lessons") or {}
        # Nothing of it may be made: a reader, the reasons, the screen's history.
        for name in ("UnitReader", "Reasons", "catch_up"):
            patcher = mock.patch.object(service, name, _not_read)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _update(self, plan=None):
        return self.store.save_update({"cutoff": datetime.now(timezone.utc).isoformat(), "by": "schedule",
                                       "state": "running", "plan": plan or {}})

    def test_off_with_the_users_words(self) -> None:
        self.assertFalse(service.READING_ON)
        self.assertFalse(rn.LEARNED_FOR_WORK)
        self.assertIn("2026-11-24", service.__doc__)

    def test_only_the_example_library_step_and_no_model_call(self) -> None:
        ident = self._update()
        self.learning._go(ident)
        update = self.store.update(ident)
        self.assertEqual(update["state"], "done")
        self.assertEqual(self.library.updates, 1, "the example library's step, as before")
        self.assertTrue(update["plan"]["examples_built"])
        self.assertEqual(update["plan"]["examples"], {"added": 2})
        self.assertEqual(update["plan"]["reading_off"], "2026-11-24")
        self.assertNotIn("units", update["plan"])
        self.assertNotIn("reasoned", update["plan"])
        self.assertEqual(self.models.asked, [], "no learning_read / reasons / terms / answers call")
        self.assertEqual(self.store.units(), [], "no unit planned")
        self.assertEqual(self.lessons, [], "the lessons round only while the library is off, as before")

    def test_the_library_off_the_lessons_round_in_its_place_as_before(self) -> None:
        self.library.on = lambda: False
        ident = self._update()
        self.learning._go(ident)
        self.assertEqual((self.library.updates, self.lessons), (0, ["lessons"]))
        self.assertEqual(self.store.update(ident)["state"], "done")

    def test_an_update_left_half_read_ends_with_the_library_alone(self) -> None:
        """One open in the application before it restarted with this code: never read further."""
        self.store.save_unit({"id": "work:orchard", "kind": "work", "key": "p1", "title": "Orchard",
                              "folders": [], "marks": {}, "state": "new"})
        ident = self._update({"units": [{"id": "work:orchard", "size": 40, "talk": True, "latest": "",
                                         "activity": 0}]})
        update = self.store.update(ident)
        update["total"], update["done"] = 40, 10
        self.store.save_update(update)
        self.learning._go(ident)
        update = self.store.update(ident)
        self.assertEqual(update["state"], "done")
        self.assertEqual(self.library.updates, 1)
        self.assertFalse(update["plan"]["units"][0].get("done_recent"), "its unit not read")
        unit = self.store.unit("work:orchard")
        self.assertFalse(unit.get("first_read"), "never marked first read")
        self.assertEqual(unit["state"], "new")
        self.assertEqual(self.models.asked, [])

    def test_the_clock_carries_an_open_one_on_to_the_end_and_looks_for_no_history(self) -> None:
        ident = self._update({"units": [{"id": "work:orchard", "size": 5}]})
        self.learning.look()
        for _ in range(100):
            if not self.learning.running():
                break
            time.sleep(0.05)
        self.assertEqual(self.store.update(ident)["state"], "done")
        self.assertEqual(self.library.updates, 1)
        # Its loop at the start: no history of the screen looked for.
        looked = []
        self.learning.catch_up = lambda: looked.append(True)
        self.learning._stop.set()
        self.learning._loop()
        self.assertEqual(looked, [])


class _Seeing(_Asking):
    """Keeps every reviewer call as it was asked: its system, all it was told, its tools."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.reviews = []

    def invoke(self, request, role=""):
        if _reviewer(request):
            self.reviews.append((request.system or "",
                                 "\n".join(str(one["content"]) for one in request.messages),
                                 {one.name for one in request.tools or []}))
        if "DOES EACH OF THESE REASONS" in (request.system or ""):
            raise AssertionError("a call to weigh the learned reasons was made")
        return super().invoke(request, role)


class TheReviewerIsGivenNothingLearnedTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        # WHAT WAS LEARNED BEFORE, still in the tables: a case and a reason that bear on any notes.
        store = LearningStore(self.app.db)
        case = store.save_case({"unit_id": "work:made-up", "title": "Lab notes TAPIRMOSS",
                                "facets": {"deliverable": ["deliverable:notes"]}})
        judgment = store.save_judgment({"case_id": case, "aspect": "output", "object": "object:length",
                                        "direction": "short", "strength": "changed", "at": "2026-05-01",
                                        "state": "linked"})
        reason = store.save_reason({"statement": "Notes are signed TAPIRMOSS", "source": "stated",
                                    "aspect": "output", "state": "active", "condition": {},
                                    "first_seen": "2026-09-01", "last_seen": "2026-10-01"})
        store.link(reason, judgment, "supports")

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_no_learned_package_no_case_tools_and_its_own_answers(self) -> None:
        unit = {"id": "task-notes-off", "name": "Write notes", "kind": "task", "why": ""}
        models = _Seeing()
        self.app.work.models = models
        self.assertNotIn("error", self.app.work.start(unit, "write the notes"))
        for _ in range(600):
            runs = self.app.work.runs(unit["id"])
            if runs and not runs[0]["alive"] and runs[0]["status"] != "running":
                break
            time.sleep(0.1)
        self.assertTrue(models.reviews, "the reviewer was asked")
        for system, told, tools in models.reviews:
            self.assertEqual(system.split("\n\n", 1)[0], rn.REVIEWER_SYSTEM_UNLEARNED.split("\n\n", 1)[0])
            self.assertNotIn("REASONS -", system, "not told of reasons and cases it is not given")
            self.assertNotIn("TAPIRMOSS", told)
            self.assertNotIn("== QUESTION", told, "no package of what was learned")
            self.assertNotIn(rn.ANSWER_RULES.split("\n", 1)[0], told)
            self.assertNotIn(rn.CRITERIA_NOTE, told)
            self.assertFalse({"open_case", "open_reason"} & tools, tools)
        self.assertTrue(any(rn.SELF_ANSWER.split("\n", 1)[0] in told for _s, told, _t in models.reviews),
                        "its questions answered by itself")
        self.assertFalse(self.app.db.query("SELECT key FROM work_run_experience"), "no package kept")

    def test_the_word_swaps_are_in_their_prompts(self) -> None:
        for said, _instead in rn.QUICK_UNLEARNED_WORDS:
            self.assertIn(said, rn.QUICK_RULES)
        for said, _instead in rn.MONITOR_UNLEARNED_WORDS:
            self.assertIn(said, rn.MONITOR_SYSTEM)
        quick = rn._unlearned(rn.QUICK_RULES, rn.QUICK_UNLEARNED_WORDS, None)
        monitor = rn._unlearned(rn.MONITOR_SYSTEM, rn.MONITOR_UNLEARNED_WORDS, None)
        for text in (quick, monitor, rn.REVIEWER_SYSTEM_UNLEARNED):
            self.assertNotIn("open_case", text)
            self.assertNotIn("what was learned", text)
        self.assertNotIn("cases and reasons", rn.REVIEWER_SYSTEM_UNLEARNED)
        self.assertIn("{checks}", rn.REVIEWER_SYSTEM_UNLEARNED)


class TheLessonsRetrievalTests(unittest.TestCase):

    def test_no_learned_reason_among_the_rules(self) -> None:
        from personalized_agent.heartbeat.lessons import retrieve
        self.assertFalse(retrieve.LEARNED_REASONS)
        engine = mock.Mock()
        engine.db.query.side_effect = AssertionError("the learned reasons were read")
        found = retrieve.LessonRetriever(engine)._learned_reasons()
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
