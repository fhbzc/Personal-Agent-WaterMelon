"""A work that needs the user asks one precise thing, when they are not busy; answered, the work goes on with it
(the user, 2026-11-22); an article read in WeChat's own browser kept as it is scrolled. Everything here is made up."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.heartbeat.activity import seen_pages


class AskTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_asked_held_in_the_report_told_through_the_monitor_answered_carried_on(self) -> None:
        relayed, assigned = [], []
        with mock.patch.object(self.app.work, "run", return_value={"unit_name": "Harbour briefing", "folder": "C:/w",
                                                                   "instruction": "Write the harbour briefing"}), \
                mock.patch.object(self.app.delivery, "send", side_effect=lambda *a, **k: relayed.append((a, k))), \
                mock.patch.object(self.app, "_work_apart", side_effect=lambda *a: assigned.append(a) or {}):
            # (Told through the one delivery outlet now - personalized_agent/delivery/, the user, 2026-11-22.)
            ident = self.app.ask_from_work("run_h", "In the article's top right, tap ··· > Copy Link, and send it",
                                           "the article is only in WeChat")
            self.assertEqual(relayed[0][0][0], "agent_work")
            [held] = [one for one in self.app.approvals.items() if one["source"] == "held"]
            self.assertTrue(held["answer"], "answered in words")
            self.app.approvals.decide(held["key"], True, "https://mp.weixin.qq.com/s/made-up")
        self.assertIn("https://mp.weixin.qq.com/s/made-up", assigned[0][0])
        self.assertIn("Write the harbour briefing", assigned[0][0])
        self.assertTrue(ident.startswith("ap_"))

    def test_the_work_has_the_tool_and_is_told_to_try_its_own_ways_first(self) -> None:
        from personalized_agent.agent.work import tools
        self.assertIn("weixin.sogou.com", tools.ASK_USER)
        self.assertIn('never "what should I do"', tools.ASK_USER)
        asked = []
        box = tools.WorkTools.__new__(tools.WorkTools)
        box.ask_user = lambda q, why, *choices_and_kind: asked.append((q, why))
        said = box.ask_user_now({"question": "Copy the link and send it", "why": "only in WeChat"})
        self.assertTrue(said["asked"])
        self.assertEqual(asked, [("Copy the link and send it", "only in WeChat")])


class SeenPagesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.db = self.agent.app.db

    def test_kept_as_it_is_scrolled_and_found_by_its_title(self) -> None:
        page = {"application": "WeChatAppEx.exe", "title": "灯塔守护者的一个判断"}
        self.assertTrue(seen_pages.keep(self.db, dict(page, text="第一段：灯塔要先修。\n第二段：码头其次。")))
        self.assertTrue(seen_pages.keep(self.db, dict(page, text="第二段：码头其次。\n第三段：预算够用。")))
        self.assertFalse(seen_pages.keep(self.db, {"application": "WeChat.exe", "title": "微信", "text": "chat"}))
        [found] = seen_pages.find(self.db, "灯塔守护者")
        self.assertEqual(found["text"].count("第二段"), 1)
        self.assertIn("第三段", found["text"])


if __name__ == "__main__":
    unittest.main()
