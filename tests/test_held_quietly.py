"""A call held by the subscription's room is said in one line, not as a failure; and the heartbeat's step 3 judges
without lessons (the user, 2026-11-22: "step 3 不需要做lesson retrieval, 也不需要自己的md，他就让模型自己判断就行")."""

from __future__ import annotations

import io
import logging
import unittest

import support

from personalized_agent.common.logging.setup import HeldQuietly


class HeldQuietlyTests(unittest.TestCase):
    def _logger(self):
        out = io.StringIO()
        handler = logging.StreamHandler(out)
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        handler.addFilter(HeldQuietly())
        logger = logging.getLogger("test.held_quietly")
        logger.handlers, logger.propagate = [handler], False
        logger.setLevel(logging.DEBUG)
        return logger, out

    def test_a_held_call_is_one_line_at_info(self) -> None:
        logger, out = self._logger()
        for _ in range(3):
            try:
                raise RuntimeError("claude_code/opus: held to keep the subscription's room (pause): a background call waits")
            except RuntimeError:
                logger.exception("the todo list could not be grouped")
        said = out.getvalue()
        self.assertEqual(said.count("\n"), 1, "once in ten minutes from one place")
        self.assertTrue(said.startswith("INFO the todo list could not be grouped - held to keep"))
        self.assertNotIn("Traceback", said)

    def test_a_real_failure_is_left_as_it_is(self) -> None:
        logger, out = self._logger()
        try:
            raise RuntimeError("the model is away")
        except RuntimeError:
            logger.exception("it failed")
        said = out.getvalue()
        self.assertTrue(said.startswith("ERROR it failed"))
        self.assertIn("Traceback", said)


class StepThreeWithoutLessonsTests(unittest.TestCase):
    def test_no_lessons_asked_for_or_given(self) -> None:
        from personalized_agent.heartbeat.core import heartbeat as hb
        source = (support.ROOT / "personalized_agent" / "heartbeat" / "core" / "heartbeat.py").read_text(encoding="utf-8")
        self.assertNotIn('rewrite_task="calendar_lessons_query"', source)
        prompt = hb.STEP_PROMPTS["step_notify"]
        self.assertNotIn('"lessons"', prompt["returns"])
        self.assertNotIn("lesson you are given", prompt["instruction"])


if __name__ == "__main__":
    unittest.main()
