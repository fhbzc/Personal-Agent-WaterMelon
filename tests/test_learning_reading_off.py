"""THE LEARNING READS NOTHING ANY MORE, AND NO RUN IS GIVEN WHAT IT READ (the user, 2026-11-24: "我觉得是不是只需要
留着example library和learning from my feedback就行了，reviewer和builder都不需要其它learning的lesson。"):

- an update, on its 12-hour clock, makes the example library's step alone - no unit read, no reasons, terms or
  answers asked for, no history of the screen looked for, no unit marked first read; one left half read by an
  earlier version ends the same way;
- the quick way is given no package of what was learned, no open_case / open_reason. (A thorough run's reviewer
  neither - it went, 2026-12-16: "thorough 可以都删掉".)

No model is called: each answer is made up; the work and the reasons are fictional."""

from __future__ import annotations

import json
import time
import unittest
from datetime import datetime, timezone

from test_learning import _Base, _Config

from personalized_agent.agent.work import runner as rn
from personalized_agent.learning import service
from personalized_agent.learning.service import Learning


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


class AnUpdateReadsNothingTests(_Base):

    def setUp(self) -> None:
        super().setUp()
        self.models = _Models()
        self.learning = Learning(self.db, _Config(), self.models, self.dir / "data")
        self.library = _Library()
        self.learning.example_library = self.library
        # (A reader, the reasons and the screen's history went with the old learning, 2026-12-15: none to be made.)

    def _update(self, plan=None):
        return self.store.save_update({"cutoff": datetime.now(timezone.utc).isoformat(), "by": "schedule",
                                       "state": "running", "plan": plan or {}})

    def test_off_with_the_users_words(self) -> None:
        self.assertFalse(hasattr(service, "READING_ON"), "the reading went, 2026-12-15")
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

    def test_the_clock_carries_an_open_one_on_to_the_end(self) -> None:
        ident = self._update({"units": [{"id": "work:orchard", "size": 5}]})
        self.learning.look()
        for _ in range(100):
            if not self.learning.running():
                break
            time.sleep(0.05)
        self.assertEqual(self.store.update(ident)["state"], "done")
        self.assertEqual(self.library.updates, 1)


# (A thorough run's reviewer given no package of what was learned went with the thorough way, 2026-12-16:
# "thorough 可以都删掉".)


class TheQuickWayIsGivenNothingLearnedTests(unittest.TestCase):

    def test_the_word_swaps_are_in_their_prompts(self) -> None:
        for said, _instead in rn.QUICK_UNLEARNED_WORDS:
            self.assertIn(said, rn.QUICK_RULES)
        for said, _instead in rn.MONITOR_UNLEARNED_WORDS:
            self.assertIn(said, rn.MONITOR_SYSTEM)
        quick = rn._unlearned(rn.QUICK_RULES, rn.QUICK_UNLEARNED_WORDS, None)
        monitor = rn._unlearned(rn.MONITOR_SYSTEM, rn.MONITOR_UNLEARNED_WORDS, None)
        for text in (quick, monitor):
            self.assertNotIn("open_case", text)
            self.assertNotIn("what was learned", text)


if __name__ == "__main__":
    unittest.main()
