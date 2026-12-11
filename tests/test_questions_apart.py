"""THE QUESTIONS APART FROM THE APPROVALS (the user, 2026-11-29: "这个为什么现在是在approve里的，approve不都是什么给权限这种
东西吗" - "审批面板只放审批 ... 问题按来源放 ... 卡上的工作名改用短标题，问题正文完整显示，太长就折叠" - "可以的"): a work's
question in the Work drawer's own "Questions for you"; a chat task's in its progress panel alone, answered there."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

import support
from support import TemporaryAgent

from personalized_agent.api.routes import build_routes

NOTES = (support.ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")


class WhereEachIsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_a_chat_tasks_question_is_not_listed_for_the_drawer(self) -> None:
        waiting = [{"key": "held:a", "run": "run_task", "runs": ["run_task"], "question": "Which publisher?"},
                   {"key": "held:b", "run": "run_session", "runs": ["run_session"], "question": "Which colour?"}]
        with mock.patch.object(self.app.approvals, "waiting_works", return_value=waiting), \
                mock.patch.object(self.app.chat_work, "task_of_run",
                                  side_effect=lambda run: "cw_1" if run == "run_task" else ""):
            said = build_routes(self.app)[("GET", "/api/action-requests")](SimpleNamespace(get=lambda *a: None))
        self.assertEqual([one["key"] for one in said["waiting"]], ["held:b"], "a background work's alone")

    def test_the_drawer_the_card_and_the_task_panel(self) -> None:
        self.assertIn('sideWorkCatHtml("questions", "Questions for you"', NOTES, "its own category in the Work drawer")
        self.assertNotIn('<h4 class="side-waiting-title">', NOTES, "no more under the approvals")
        self.assertIn("questions.innerHTML = waiting.map(sideWaitingHtml).join(\"\");", NOTES)
        self.assertIn("const short = work.length > 48 ?", NOTES, "its work by a short name")
        self.assertIn("${sideQuestionHtml(one.question)}", NOTES, "its question whole, folded when long")
        self.assertIn('data-task-answer="${escapeHtml(one.key)}"', NOTES, "a chat task's answered in its panel")
        self.assertIn('api.post("/api/approvals/decide", answer.dataset.skip', NOTES)

    def test_the_panel_never_stops_looking_and_reads_a_new_card(self) -> None:
        # 2026-11-30: "你现在load card和自动消失，都需要我关闭再打开panel才行".
        self.assertIn('gone = String((err && err.message) || "") === "no such task";', NOTES, "a failed look is not 'not found'")
        self.assertIn("sideTask.timer = setTimeout(() => sideTaskLook(id), SIDE_TASK_LOOK_MS * 2);", NOTES, "looked again")
        self.assertIn("if (unread && Date.now() - (sideTask.cardsReadAt || 0) > SIDE_TASK_LOOK_MS) {", NOTES, "a new card read")

    def test_a_long_address_in_a_question_wraps_to_the_panel(self) -> None:
        # 2026-11-30: "没有根据panel的宽度控制每行的字数".
        css = (support.ROOT / "personalized_agent" / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-task-ask-list > li { display: grid; grid-template-columns: minmax(0, 1fr); gap: 6px; min-width: 0; }", css)
        self.assertIn(".side-task-ask-list > li > * { min-width: 0; overflow-wrap: anywhere; }", css)


if __name__ == "__main__":
    unittest.main()
