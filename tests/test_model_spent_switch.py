"""A MODEL WHOSE LIMIT IS HIT, PASSED OVER - THE USER TOLD - AND USED AGAIN ONCE IT ANSWERS (the user, 2026-12-01: "如果
model token用完，如果有多个model, 自动切换到第二个model, 无效就第三个，要发notification。然后每隔2个小时，按照顺序看看能不能切回
model 1/model 2/ (按照顺序detect, detect不成功之前不要切回)"; "setting里加个按钮是否开启智能token保护，默认是开启"). No model is
called: the models are stand-ins."""
from __future__ import annotations

import time
import unittest
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.models.base import AvailabilityState, FailureClass, ModelAvailability, ModelRequest
from personalized_agent.models.manager import ModelUnavailable, ResolvedModel


def _ask(task: str = "agent_instruction") -> ModelRequest:
    return ModelRequest(messages=[{"role": "user", "content": "hello"}], system="", max_tokens=10, task=task)


class TheSpentModelPassedOverTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.models = self.app.models
        self.first = ResolvedModel("primary", "claude_code", "first-model", False)
        self.second = ResolvedModel("primary", "codex", "second-model", False)
        self.third = ResolvedModel("primary", "kimi_code", "third-model", False)
        self.out = {self.first.label}
        self.asked = []

        def invoke_one(request, role, one, passed_on=False):
            self.asked.append(one.label)
            if one.label in self.out:
                raise ModelUnavailable(one, ModelAvailability(
                    False, AvailabilityState.QUOTA_EXHAUSTED, reason="usage limit reached",
                    failure_class=FailureClass.USER_ACTION_REQUIRED))
            return f"answered by {one.model_id}"
        for patch in (mock.patch.object(self.models, "chain", return_value=[self.first, self.second, self.third]),
                      mock.patch.object(self.models, "resolve", return_value=self.first),
                      mock.patch.object(self.models, "_invoke_one", side_effect=invoke_one)):
            patch.start()
            self.addCleanup(patch.stop)
        self.told = []
        self.app.bus.subscribe("model.switched", lambda _t, said: self.told.append(("switched", said)))
        self.app.bus.subscribe("model.switched_back", lambda _t, said: self.told.append(("back", said)))

    def test_its_limit_hit_the_next_used_told_once_and_it_passed_over_after(self) -> None:
        self.assertEqual(self.models.invoke(_ask()), "answered by second-model")
        self.assertEqual(self.asked, [self.first.label, self.second.label])
        self.assertIn(self.first.label, self.models.spent())
        self.assertEqual([one[0] for one in self.told], ["switched"])
        self.assertEqual((self.told[0][1]["from"], self.told[0][1]["to"]), (self.first.label, self.second.label))
        self.asked.clear()
        self.assertEqual(self.models.invoke(_ask()), "answered by second-model")
        self.assertEqual(self.asked, [self.second.label], "passed over: never asked till it is seen back")
        self.assertEqual(len(self.told), 1, "told once")

    def test_the_second_spent_too_the_third(self) -> None:
        self.out.add(self.second.label)
        self.assertEqual(self.models.invoke(_ask()), "answered by third-model")
        self.assertEqual(set(self.models.spent()), {self.first.label, self.second.label})

    def test_tried_again_in_order_every_two_hours_used_again_only_once_it_answers(self) -> None:
        self.out.add(self.second.label)
        self.models.invoke(_ask())
        self.assertFalse(self.models.recheck_due(), "not yet")
        later = time.time() + self.models.RECHECK_SECONDS + 5
        self.assertTrue(self.models.recheck_due(later))
        # still out, both: nothing used again
        self.assertIsNone(self.models.recheck())
        self.assertEqual(set(self.models.spent()), {self.first.label, self.second.label})
        # the second answers, the first not yet: the second used again; the first still passed over
        self.out.discard(self.second.label)
        self.assertEqual(self.models.recheck(), self.second.label)
        self.assertEqual(set(self.models.spent()), {self.first.label})
        self.assertEqual(self.told[-1], ("back", {"to": self.second.label, "to_provider": "codex"}))
        # the first answers: used again, first
        self.out.clear()
        self.assertEqual(self.models.recheck(), self.first.label)
        self.assertEqual(self.models.spent(), {})
        self.asked.clear()
        self.assertEqual(self.models.invoke(_ask()), "answered by first-model")

    def test_at_its_real_limit_held_calls_go_to_the_next_a_pause_still_waits(self) -> None:
        self.out.clear()
        budget = self.app.usage_budget
        with mock.patch.object(budget, "level", side_effect=lambda provider=None, now=None:
                               "blocked" if provider == "claude_code" else "normal"), \
                mock.patch.object(self.models, "_held", side_effect=lambda task, candidates, *a, **k:
                                  "the limit is hit" if candidates[0].provider_id == "claude_code" else ""):
            self.assertEqual(self.models.invoke(_ask("list grouping")), "answered by second-model")
        self.assertIn(self.first.label, self.models.spent())
        # held at "pause": waits as ever, never the next
        self.models.config.set("models_spent", {})
        with mock.patch.object(budget, "level", return_value="pause"), \
                mock.patch.object(self.models, "_held", return_value="held to keep the room (pause)"):
            with self.assertRaises(ModelUnavailable):
                self.models.invoke(_ask("list grouping"))
        self.assertEqual(self.models.spent(), {})

    def test_the_user_told_and_the_check_looked_at_on_its_clock(self) -> None:
        sent = []
        with mock.patch.object(self.app.notifications, "system", side_effect=lambda title, message, **k:
                               sent.append((title, message))):
            self.app._on_model_switched("model.switched", {"from": self.first.label, "to": self.second.label,
                                                           "from_provider": "claude_code", "to_provider": "codex"})
            self.app._on_model_switched_back("model.switched_back", {"to": self.first.label,
                                                                     "to_provider": "claude_code"})
        self.assertIn("reached its limit - now using", sent[0][0])
        self.assertIn("every two hours", sent[0][1])
        self.assertTrue(sent[1][0].startswith("Back to"))


class SmartProtectionSwitchTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.budget = self.app.usage_budget

    def test_on_by_default_off_only_a_real_limit_holds(self) -> None:
        self.assertTrue(self.budget.protecting)
        self.budget.seen_windows("claude_code", {"7d": {"share": 0.9, "resets": time.time() + 3 * 24 * 3600,
                                                        "status": "allowed"}})
        self.assertEqual(self.budget.level(provider="claude_code"), "pause")
        self.app.config.set("usage_protection", False)
        self.assertEqual(self.budget.level(provider="claude_code"), "normal", "off: never paused for the room")
        self.assertFalse(self.budget.status()["protecting"])
        self.budget.limit_hit("You've hit your session limit · resets 11:50pm (Europe/Lisbon)")
        self.assertEqual(self.budget.level(provider="claude_code"), "blocked", "a real limit still holds")


if __name__ == "__main__":
    unittest.main()
