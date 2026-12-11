"""THE ROOM KEPT AS MUCH AS THE TIME LEFT NEEDS, AND WHAT THE CHAT STARTED NEVER HELD BACK BY IT (the user, 2026-12-01:
70% of the week used, its reset 11 hours away, the chat's new word for a work queued for hours - "我明天就要重置了，这个不应该
是token low"; "chat 开始的会话一直是最高优先级"; "指示交给工作时，如果要排队，聊天要如实告诉你" - "3个都改"). No model is called,
no real screen or account read: the windows, the computer's room and the chat's work are stand-ins."""
from __future__ import annotations

import time
import unittest
from unittest import mock

import support  # noqa: F401
from support import ROOT, TemporaryAgent

from personalized_agent.agent.work_stage.allocator import Allocator
from personalized_agent.models import usage_budget


class TheRoomByTheTimeLeftTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("usage_keep_for_me", 30)
        self.budget = self.app.usage_budget

    def at(self, share: float, hours_left: float) -> str:
        # each its own week: what was seen before let go (a share seen holds till its window resets)
        self.app.db.execute("DELETE FROM kv WHERE key LIKE 'usage.%'")
        self.budget = usage_budget.UsageBudget(self.app.db, self.app.config)
        self.budget.seen_windows("claude_code", {"7d": {"share": share, "resets": time.time() + hours_left * 3600,
                                                        "status": "allowed"}})
        return self.budget.level(provider="claude_code")

    def test_what_is_kept_grows_smaller_as_the_week_runs_out(self) -> None:
        self.assertEqual(self.at(0.70, 11), "normal", "70% used, 11 hours left: no pause, no saving")
        self.assertEqual(self.at(0.96, 11), "pause", "never under the least kept (5%)")
        self.assertEqual(self.at(0.60, 7 * 24 - 2), "normal", "much used, but the pace not read yet - no saving by "
                                                             "the amount alone (2026-12-01)")
        self.assertEqual(self.at(0.60, 7 * 24 * 0.7), "save", "used faster than the week goes - saving")
        self.assertEqual(self.at(0.75, 7 * 24 - 3), "pause", "the week begun: 30% kept, as ever")
        self.assertEqual(usage_budget.KEEP_FLOOR, 0.05)


class WhatTheChatStartedFirstTests(unittest.TestCase):

    def plan(self, level: str, wanted, going=()):
        allocator = Allocator(resources_now=lambda: {"memory_gb": 64.0, "memory_used_percent": 20.0,
                                                     "cpu_percent": 5.0, "known": True},
                              level=lambda: level)
        with mock.patch("personalized_agent.agent.work_stage.allocator.room",
                        return_value={"more": 1, "why": "", "busy": False}):
            return allocator.plan(wanted, list(going))

    def test_begun_and_never_paused_while_the_room_is_held(self) -> None:
        said = self.plan("pause", [{"project": "th_chat", "urgent": True, "rank": 1, "chat": True},
                                   {"project": "th_bg", "urgent": True, "rank": 2, "chat": False}],
                         going=[{"project": "th_going_chat", "urgent": False, "rank": 3, "chat": True},
                                {"project": "th_going_bg", "urgent": False, "rank": 4, "chat": False}])
        self.assertEqual(said["start"], ["th_chat"], "the chat's begins")
        self.assertEqual([one["project"] for one in said["waiting"]], ["th_bg"], "the rest waits")
        self.assertEqual(said["pause"], ["th_going_bg"], "the chat's going on is never paused")

    def test_the_stage_marks_what_the_chat_started(self) -> None:
        source = (ROOT / "personalized_agent" / "agent" / "work_stage" / "stage.py").read_text(encoding="utf-8")
        self.assertIn('"chat": self._chat_owned(key) or any(str(item.get("woken_by") or "") == "chat"', source)


class SaidAsItIsTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.works = self.app.chat_work
        self.works.begin = lambda: None
        self.works._stage_takes = lambda: True

    def test_kept_but_not_begun_the_chat_told_why_and_its_panel_says_it(self) -> None:
        stage = self.app.work_stage
        side = self.app.side_conversation()
        back = __import__("datetime").datetime(2026, 12, 2, 8, 0, tzinfo=__import__("datetime").timezone.utc)
        with mock.patch.object(stage, "from_chat",
                               return_value={"waiting": "the subscription's room is at \"pause\": nothing new begins"}), \
                mock.patch.object(self.app.usage_budget, "standing", return_value={"level": "pause", "back": back}):
            said = self.works.start({"instruction": "Withdraw 0.0.12, upload 0.0.13", "title": "Harbour 0.0.13",
                                     "label": "扩展 0.0.13"}, from_chat=side)
        self.assertIn("NOT BEGUN YET", said["said"])
        self.assertIn("comes back about", said["said"])
        self.assertIn("never that it is going on now", said["said"])
        # its panel: the word queued, why
        state = stage._state()
        state.setdefault("waiting", {})[said["thing"]] = {"project": said["thing"], "items": [{"woken_by": "chat"}]}
        state["waiting_why"] = {said["thing"]: "no room on the computer"}
        stage._keep(state)
        row = self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (said["work"],))
        self.assertEqual(self.works.state(dict(row)).get("queued"), "no room on the computer")
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('sideWords("Your new word waits to be taken up: {0}")', js)


if __name__ == "__main__":
    unittest.main()


class SaveOnlyByThePaceTests(unittest.TestCase):
    """The user, 2026-12-01: 73% of the week used with hours left was said "本周用得偏快" - "去掉第 2 条 ... 可以的": SAVE
    only by the pace or the client's own warning, each said apart."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.budget = self.agent.app.usage_budget
        self.agent.app.config.set("usage_keep_for_me", 20)

    def _week(self, used, gone, status="allowed"):
        now = time.time()
        self.budget.rate_limit({"status": status, "rateLimitType": "seven_day", "unifiedWindows": {
            "seven_day": {"utilization": used, "resetsAt": int(now + (1 - gone) * 7 * 24 * 3600), "status": status}}})
        return self.budget.standing()

    def test_much_used_with_hours_left_is_not_saving(self) -> None:
        self.assertEqual(self._week(0.73, 0.955)["level"], "normal")

    def test_used_faster_than_the_time_goes_is_saving_for_its_pace(self) -> None:
        said = self._week(0.5, 0.4)
        self.assertEqual((said["level"], said.get("why")), ("save", "pace"))

    def test_the_clients_warning_said_as_such(self) -> None:
        said = self._week(0.3, 0.5, status="allowed_warning")
        self.assertEqual((said["level"], said.get("why")), ("save", "warning"))
        self.assertEqual(self.budget.status()["why"], "warning")
