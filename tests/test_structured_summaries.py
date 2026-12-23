"""Every summary the user reads in parts, each part said what it is, its points' heads in bold - with examples in the
prompts; the overview of what they turned to its own kind; a quick reply the chat agent's to carry out (the user,
2026-11-23: "这个summary要改成overview (和那个summary of work区别开)"; "能加点高亮，然后每个部分说明是什么内容"; "所有的
summary要给structured output, 你给几个example给他"; "这个所有的快速回复，都让agent处理如何做吧"). Made up."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

import support  # noqa: F401

from personalized_agent.common.structured_summary import SHAPE_RULES, read

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"


class TheShapeTests(unittest.TestCase):
    def test_read_into_parts_and_plain_lines(self) -> None:
        kept, lines = read({"title": "Tide tables", "headline": "Two charts left.",
                            "parts": [{"label": "Done", "points": [{"head": "Tide report", "text": "sent"},
                                                                   {"head": "", "text": "charts redrawn"}]},
                                      {"label": "Empty", "points": []}, "not a part"],
                            "asked": "Check the survey dates."})
        self.assertEqual(kept["headline"], "Two charts left.")
        self.assertEqual([part["label"] for part in kept["parts"]], ["Done"], "a part with no points left out")
        self.assertEqual(lines.splitlines(), ["Two charts left.", "Done:", "- Tide report: sent", "- charts redrawn",
                                              "→ Check the survey dates."])
        self.assertEqual(read({"summary": "old words"}), ({}, ""), "nothing in parts: none")

    def test_every_summary_prompt_asks_for_parts_with_examples(self) -> None:
        from personalized_agent.agent import briefing
        from personalized_agent.agent.notify_model import summaries
        for name, prompt in (("overview", briefing.SUMMARY_SYSTEM),
                             ("day summary", summaries.SYSTEM.format(which="morning (what is today)"))):
            self.assertIn(SHAPE_RULES.splitlines()[0], prompt, name)
            examples = re.findall(r"EXAMPLE [^\n]*:\n(\{.*?\})\n*(?=EXAMPLE|$)", prompt, re.S)
            self.assertEqual(len(examples), 2, name)
            for one in examples:
                said = json.loads(one)
                kept, _lines = read(said)
                self.assertTrue(kept["parts"] and all(part["label"] for part in kept["parts"]), name)
                self.assertTrue(all(point["head"] for part in kept["parts"] for point in part["points"]), name)
            self.assertTrue(any(re.search("[一-鿿]", one) for one in examples), f"{name}: a Chinese example")


class TheOverviewTests(unittest.TestCase):
    def test_its_own_kind_apart_from_the_summaries(self) -> None:
        from personalized_agent.common.notifications import CATEGORIES, category_of
        self.assertIn("Overview", CATEGORIES)
        self.assertEqual(category_of({"metadata": {"briefing": {"place": "x"}, "summary": True}}), "Overview")
        self.assertEqual(category_of({"metadata": {"summary": True}}), "Summaries")

    def test_the_card_draws_the_parts(self) -> None:
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("${row.structured ? sideStructuredHtml(row, kind) : sideContentHtml(row)}", notes)
        self.assertIn('<strong>${escapeHtml(String(one.head))}</strong>', notes)
        self.assertIn('structured: meta.structured && typeof meta.structured === "object" ? meta.structured : null,', notes)
        app = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertEqual(app.count('isinstance(meta.get("structured"), dict)'), 2, "the live card and the one told before")


class OneKindOfButtonTests(unittest.TestCase):
    def test_a_report_card_has_its_things_replies_only_and_all_are_pills(self) -> None:
        """2026-11-23: "所有button都在一个系统里"."""
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("${sideReportWhole(row) ? \"\" : sideCardQuickHtml(row, kind)}", notes)
        self.assertIn("!row.daily_report.link_only", notes, "a summary's link is not laid out again")
        # 2026-11-24: "每个消息有个title, 每个消息可以collapose (只留title和类型, 时间还是可以看到)"; "report的几个category也可以
        # collapose".
        self.assertEqual(notes.count("sideFoldHead(line, "), 3, "the live card and the one told before, and its definition")
        self.assertIn('<details class="side-report-part part-', notes)
        css = (ROOT / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("#side-quick { flex: 1 0 100%;", css)
        self.assertNotIn(".side-quick { flex: 1 0 100%;", css, "the card's buttons not stretched across it")
        self.assertIn(".side-quick, .side-report-quick, .side-report-decide { font: inherit;", css)
        self.assertIn(".side-note.folded > :not(.side-note-head) { display: none !important; }", css)
        self.assertIn(".side-note.folded .side-note-head .notes-when { display: inline !important; }", css)


class ACardsThreadTests(unittest.TestCase):
    def test_the_view_stays_and_a_things_quick_replies_answer_there(self) -> None:
        """2026-11-23: "我回复之后他为什么会自动刷新到chat最底下（应该保持view)。另外我chat之后你给我的消息自动回复按钮不能点"."""
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        # (the third, 2026-12-17: the quick voice's words shown first keep the view in a thread too)
        self.assertEqual(notes.count("if (!sideInThread(line)) sideToEnd();"), 3)
        self.assertIn('return Boolean(line && line.closest && line.closest(".side-thread, .side-report-thread"));', notes)
        self.assertIn('sideReportSay(answers, reply.dataset.reply || reply.textContent || "");', notes)
        # A BOX AT THE FOOT OF EVERY THREAD ("这里要时刻支持chat, 我可能说其它话"); nothing to add: a mark, not gone.
        self.assertIn("thread.append(mine, answer);\n  sideThreadBox(thread);", notes.replace("\r\n", "\n"))
        self.assertIn('box.className = "side-thread-box";', notes)
        self.assertIn('line.className = "side-msg agent side-thread-msg side-taken";', notes)
        # HEADED BY WHAT IT IS ABOUT ("让我一眼就能看出chat是在哪个statement下的").
        self.assertIn("sideThreadHead(thread, line);", notes)
        self.assertIn('head.className = "side-thread-head";', notes)


class TheRailAndTheDrawingTests(unittest.TestCase):
    def test_drawers_open_small_over_the_chat_and_the_instructions_have_an_icon(self) -> None:
        """2026-11-23: "instructions 没有图标，同时，你现在点开之后只需要展开一个小panel, 用更轻量级的方法展开"."""
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("    handed: '<rect", notes)
        # With the Ongoing work tab (the user, 2026-11-23: "有一个ongoing work panel (在sidebar上)").
        # And the Calendar (the user, 2026-11-24: "快速打开关闭的那种").
        self.assertIn('const SIDE_POP_DRAWERS = new Set(["handed", "actions", "ongoing", "calendar", "task"]);',
                      notes)
        # Out to the panel's left now (the user, 2026-11-24: "不要弹在sidebar里，弹在sidebar左边"); the small panel over the
        # chat still where the desktop cannot (sideOpenAside).
        self.assertIn("if (SIDE_POP_DRAWERS.has(which)) { if (await sideOpenAside()) return; }", notes)
        self.assertIn("if (sideDrawerNow) sideOpenPop(); else column.hidden = true;", notes)
        css = (ROOT / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("body.side-pop #side-visual { position: fixed;", css)
        self.assertIn("body.side-left #side-visual { position: fixed;", css)

    def test_the_instructions_tab_lists_what_was_handed_over(self) -> None:
        """2026-11-23: "现在instruction打开就一条黑框呀"."""
        from support import TemporaryAgent
        from personalized_agent.api.routes import build_routes
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        agent.app.notifications.notify("Tide report ready", "", kind="info",
                                       metadata={"delivered": {"run": "run_1", "items": [{"n": 0, "title": "tides.md"}]}})
        agent.app.notifications.notify("Something else", "", kind="info", metadata={})
        said = build_routes(agent.app)[("GET", "/api/work/handed/recent")]({})
        self.assertEqual([one["run"] for one in said["handed"]], ["run_1"])
        self.assertEqual(said["handed"][0]["items"][0]["title"], "tides.md")
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('if (which === "handed" && !$("#side-drawer-handed .side-handed")) sideHandedList();', notes)
        self.assertIn("sideOpenAside();                                 // out to the panel's left", notes)
        self.assertIn('if (sideDrawerNow === "handed") sideHandedList();', notes, "back to the list (\"没有回退\")")

    def test_a_drawers_head_stays_at_its_top(self) -> None:
        """2026-11-23: "那个叉叉和header不会随着下拉框往下"."""
        css = (ROOT / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        head = css[css.index(".side-visual-head {"):][:500]
        self.assertIn("position: sticky; top: 0;", head)


class AThreadDrawnAgainTests(unittest.TestCase):
    def test_each_word_put_back_where_it_was_said(self) -> None:
        """2026-11-23: what was said under a report thing was gone after a reload."""
        import shutil
        import subprocess
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("if (meta.thread) sideThreadRestore(line, String(meta.thread));", notes)
        if not shutil.which("node"):
            self.skipTest("no node here")
        script = (notes[notes.index("function sideQuickOrder"):notes.index("const SIDE_REPORT_CARDS")]
                  + notes[notes.index("const SIDE_THING_TYPED"):notes.index("function sideThreadPlace")]
                  + """const what = 'this thing of the report (Waiting for you): "Harbour office: the charts (draft)"';
process.stdout.write(JSON.stringify([sideQuickOrder("Remind me later", what), "About " + what + " - send it Friday",
  sideQuickOrder("Got it", "this card"), "ok"].map(sideThreadParse)));""")
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(json.loads(ran.stdout), [
            {"title": "Harbour office: the charts (draft)", "shown": "Remind me later"},
            {"title": "Harbour office: the charts (draft)", "shown": "send it Friday"},
            {"title": "", "shown": "Got it"}, {"title": "", "shown": "ok"}])


class NeverWiderThanThePanelTests(unittest.TestCase):
    def test_the_log_and_each_card_keep_their_one_column_within(self) -> None:
        """2026-11-23: "怎么只显示了一半"; "我这里发消息之后，屏幕这样了"."""
        css = (ROOT / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-chat-log { display: grid; grid-template-columns: minmax(0, 1fr);", css)
        self.assertIn("grid-template-columns: minmax(0, 1fr); }", css[css.index(".side-msg.side-note { white-space: normal;"):][:400])


class TheChatsOwnQuickRepliesTests(unittest.TestCase):
    def test_said_in_the_chat_as_rows_and_no_arrow(self) -> None:
        """2026-11-23: "chat里的quick response, 是直接在chat里的 ... 另外你这个小箭头是什么意思，不需要这个"."""
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('sideSend(reply.dataset.reply || reply.textContent || "");', notes)
        self.assertIn('const opener = "";', notes)
        css = (ROOT / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-msg.agent:not(.side-note):not(.side-thread-msg) > .side-reply-only { flex-direction: column;", css)

    def test_said_about_the_answer_it_is_under(self) -> None:
        """2026-12-17: "所有chat的快速回复，说的时候都是自动以原内容做reference (等同于chat about this (原内容), 然后跟上快速回复
        的内容"."""
        import json
        import shutil
        import subprocess
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        branch = notes[notes.index('const reply = event.target.closest && event.target.closest(".side-quick-reply");'):]
        self.assertLess(branch.index("if (about) sideChatAbout(about);"), branch.index("sideSend(reply.dataset.reply"))
        start = notes.index("function sideQuickReplyAbout(line) {")
        part = notes[start:notes.index("/* Over a message said about a card: which card. */", start)]
        script = part + """
const line = (data, said) => ({ dataset: data, _said: said, textContent: said });
process.stdout.write(JSON.stringify([
  sideQuickReplyAbout(line({ message: "m7" }, "\\n  Lentils need no soaking.\\nQuick replies: Why | Thanks")),
  sideQuickReplyAbout(line({ workLine: "w3" }, "Soup plan ready")),
  sideQuickReplyAbout(line({}, "still being written")),
]));"""
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])
        self.assertEqual(json.loads(done.stdout), [
            {"kind": "message", "message": "m7", "title": "Lentils need no soaking."},
            {"kind": "task", "id": "w3", "title": "Soup plan ready"}, None])


class ADraftedLetterInShortTests(unittest.TestCase):
    def test_what_it_answers_and_the_letter_summed_up(self) -> None:
        """2026-11-23: "你这里在report的内容应该是发送的context, 然后你写的信的summary, 我可以点开看原文这样"."""
        from support import TemporaryAgent
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        app.db.execute("INSERT INTO society_messages (id, direction, status, peer_id, peer_name, subject, text, "
                       "written_by, created_at, updated_at, thread) VALUES ('m_in', 'in', 'received', 'pa-tess', 'Tess', "
                       "'Spam', 'Why do the code mails go to spam?', '', '2026-11-20T10:00:00+00:00', "
                       "'2026-11-20T10:00:00+00:00', 'th1')")
        draft = {"id": "m_out", "text": "Dear Tess, the domain is new...", "reply_to": "m_in", "thread": "th1",
                 "created_at": "2026-11-21T10:00:00+00:00"}
        app.approvals._summed = lambda ident, text: "It explains the new domain's reputation."
        shown = app.approvals._society_shown(draft, "Tess")
        self.assertIn("Why do the code mails go to spam?", shown.splitlines()[0])
        self.assertIn("It explains the new domain's reputation.", shown.splitlines()[1])
        self.assertIn("A new message to", app.approvals._society_shown({"id": "x", "text": "hi"}, "Tess"))


class QuickRepliesTheAgentsTests(unittest.TestCase):
    def test_a_quick_reply_is_an_order_to_the_chat_agent(self) -> None:
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("function sideQuickOrder(pressed, about) {", notes)
        self.assertIn('sideReplyOnly(card, sideQuickOrder(words, "this card"), null, words);', notes)
        self.assertIn("sideReplyOnly(card, pressed ? sideQuickOrder(words, what) : `About ${what} - ${words}`, thread, words);",
                      notes)
        self.assertIn('if (button) sideReportSay(button, button.textContent.trim(), true);', notes)


if __name__ == "__main__":
    unittest.main()
