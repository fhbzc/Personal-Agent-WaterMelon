"""Every card its own chat bar: a thread about it alone, no other context (the user, 2026-11-22: "每个conversation, 都要
有一个chat bar, 是我可以在这个conversation里面不含别的context的交流"); its own quick replies as buttons. Made up."""

from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"


class CardThreadTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_a_cards_reply_is_a_thread_about_it_alone(self) -> None:
        side = self.app.side_conversation()
        self.app.conversations.add_message(side, "user", "Something else entirely, said before", metadata={})
        self.app.conversations.add_message(side, "assistant", "The harbour residency closes tomorrow.",
                                           metadata={"origin": "notification", "notification_id": "note_h"})
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)

        class Request(dict):
            def require(self, key):
                return self[key]
        sent = []
        with mock.patch.object(self.app.two_speed, "send",
                               side_effect=lambda message, conversation, *a, **k: sent.append(conversation) or {"turn": "t1"}):
            said = routes[("POST", "/api/chat/reply_only")](Request(note="note_h", message="Already sent the references"))
        thread = said["thread"]
        self.assertEqual(sent, [thread])
        first = self.app.conversations.messages(thread, limit=None)[0]
        self.assertEqual(first["content"], "The harbour residency closes tomorrow.")
        more = self.app._more_context(thread)
        self.assertIn("THREAD ABOUT ONE MESSAGE ALONE", more)
        self.assertNotIn("Something else entirely", more, "nothing of the main conversation")

    def test_its_own_quick_replies_are_buttons(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn("const { words: spoken, replies: ownReplies } = sideRepliesOf(String(row.said || \"\"));", notes)
        # none drawn since 2026-12-13 (the user: "这些的快速回复是不是都没用了") - words only said
        self.assertIn('${sideReplyHtml([])}', notes)
        # "Chat about this" (2026-11-28): no box of its own
        self.assertIn('sideChatAboutHtml({ kind: "card", note: String(row.id || "")', notes)

    def test_quick_replies_go_to_the_cards_own_conversation_not_the_main_chat(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        start = notes.index("function sideCardQuickHtml(row, kind) {")
        handler = notes[start:notes.index("/* WHAT THE AGENT FINISHED, BROUGHT HERE", start)]
        self.assertIn('sideReplyOnly(card, sideQuickOrder(words, "this card"), null, words)', handler)  # the agent's to do
        self.assertNotIn("sideSend(", handler)

    def test_its_answers_only_once_its_words_are_all_out(self) -> None:
        # 2026-11-22: "这个dynamically output, quick response 也是在最后才给出的".
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('line.classList.add("side-typing");', notes)
        self.assertIn('if (at >= queue.length) { line.classList.remove("side-typing"); return; }', notes)
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        for one in (".side-typing .side-quick-row", ".side-typing .side-reply-box", ".side-typing .side-extras"):
            self.assertIn(one, css)

    def test_a_told_card_keeps_its_quick_replies_and_says_why_last(self) -> None:
        """2026-11-23: "所有reminder, recommendation都有快速回复按钮"; "把title和内容放在前面，那个理由在下面用小字"."""
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        past = notes[notes.index("function sidePastNote(one) {"):notes.index("async function sideSend(text) {")]
        self.assertIn("answered: Boolean(meta.thread),", past, "answered only once replied to in its thread")
        self.assertNotIn("answered: true", past)
        self.assertIn('${row.structured ? sideStructuredHtml(row, kind) : sideContentHtml(row)}${row.why ? `<p class="side-note-why',
                      notes, "what it is, then why")
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-note-why { margin: 6px 0 0; color: var(--muted); font-size: 11.5px;", css)
        self.assertIn("line-height: 1.45; font-style: italic; }", css, "italic (2026-11-23: \"why用斜体写在后面\")")

    def test_each_thing_of_a_report_has_its_own_replies_and_chat(self) -> None:
        """2026-11-23: "这个每个item都要有单独的quick response和chat按钮"."""
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn("${sideReportItemAnswers(part, one)}</li>", notes)
        self.assertNotIn('data-report-chat', notes, "no Chat button: its box there at once (2026-11-23)")
        # "Chat about this" (2026-11-28): no box of its own
        self.assertNotIn('<form class="side-report-box"', notes)
        self.assertIn('sideChatAboutHtml({ kind: "report_item", section: String(part.title || "")', notes)
        self.assertIn("const what = about.what ? String(about.what) : `this thing of the report (${about.section || \"\"}): \"${about.title || \"\"}\"`;", notes)
        self.assertIn("let thread = into || line.querySelector(", notes, "its thread shown under the thing")
        if not shutil.which("node"):
            self.skipTest("no node here")
        ran = subprocess.run(["node", "--check", str(WEB / "notes.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)


if __name__ == "__main__":
    unittest.main()
