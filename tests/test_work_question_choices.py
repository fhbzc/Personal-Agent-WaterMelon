"""A WORK'S QUESTION OFFERS ITS OWN ANSWERS (the user, 2026-11-24: "这个quick response 的按钮好像有问题" - a question's
card offered "Got it / Remind me later / Not needed", which answer nothing): ask_user's choices become the card's buttons,
each answering the held question; none given, no buttons - the box under it takes the answer."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401

from personalized_agent.agent.work.tools import ASK_USER_SCHEMA, WorkTools

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"


class TheToolPassesItsChoicesTests(unittest.TestCase):
    def ask(self, args):
        said = []
        tools = WorkTools.__new__(WorkTools)
        tools.ask_user = lambda question, why, *more: said.append((question, why, *more))
        return WorkTools.ask_user_now(tools, args), said

    def test_choices_in_the_schema(self) -> None:
        self.assertIn("choices", ASK_USER_SCHEMA["properties"])

    def test_two_to_four_choices_passed_on(self) -> None:
        _out, said = self.ask({"question": "Send the two requests yourself, or prepare them for me?",
                               "choices": ["Send them yourself", "Prepare them for me", "Forward them", "Wait", "More"]})
        self.assertEqual(said[0][2], ["Send them yourself", "Prepare them for me", "Forward them", "Wait"])

    def test_one_choice_is_no_choice(self) -> None:
        _out, said = self.ask({"question": "Which file?", "choices": ["The first"]})
        self.assertIsNone(said[0][2])
        self.assertEqual(said[0][3], "info")


class AQuestionWholeTests(unittest.TestCase):
    """The user, 2026-11-29: a question cut at 500 characters ended "... Also," everywhere - "这个也没给完内容呀" - "改"."""

    def ask(self, question):
        said = []
        tools = WorkTools.__new__(WorkTools)
        tools.ask_user = lambda question, why, *more: said.append(question)
        return WorkTools.ask_user_now(tools, {"question": question}), said

    def test_kept_whole_up_to_its_most_and_longer_sent_back_to_be_shorter(self) -> None:
        from personalized_agent.agent.work import tools as tools_module
        long = "Please check the dashboard. " * 25 + "Also, was it signed in with the same Google account?"
        _out, said = self.ask(long)
        self.assertEqual(said, [" ".join(long.split())], "whole - its last sentence too")
        out, said = self.ask("x " * (tools_module.QUESTION_MOST + 10))
        self.assertEqual(said, [], "not asked")
        self.assertIn("ask it shorter", out["error"])

    def test_laid_out_in_markdown_kept_drawn_and_said_without_its_marks_elsewhere(self) -> None:
        """The user, 2026-12-10, of four commands in one paragraph: "这个的内容能不能更structured一点，比如md格式之类"."""
        from personalized_agent.agent.work.tools import ASK_USER
        from personalized_agent.app import AgentApplication as AgentApp
        from personalized_agent.common.md_words import md_line, md_plain
        self.assertIn("LAID OUT IN MARKDOWN", ASK_USER)
        asked = ("**Run** the boat's check:  \r\n\r\n\r\n\r\n1. Copy the folder\r\n```\r\n.\\boat start **now**\r\n```\r\n"
                 "2. Then `.\\boat probe`")
        _out, said = self.ask(asked)
        kept = "**Run** the boat's check:\n\n1. Copy the folder\n```\n.\\boat start **now**\n```\n2. Then `.\\boat probe`"
        self.assertEqual(said, [kept], "its lines as written")
        plain = "Run the boat's check:\n\n1. Copy the folder\n.\\boat start **now**\n2. Then .\\boat probe"
        self.assertEqual(md_plain(kept), plain, "no marks; a command as it is")
        self.assertEqual(md_line(kept), " ".join(plain.split()))
        held, told = [], []
        fake = SimpleNamespace(
            work=SimpleNamespace(run=lambda _id: {"unit_name": "The boat"}),
            approvals=SimpleNamespace(hold=lambda *a, **k: held.append(a) or "h1"),
            notify_model=_model(lambda *a, **k: told.append(a)), config={})
        AgentApp.ask_from_work(fake, "r1", kept)
        self.assertEqual(held[0][2], " ".join(plain.split()), "its title in a line")
        self.assertEqual(held[0][3]["question"], kept, "drawn from this in the Work panel")
        self.assertEqual(told[0][2], plain, "its card: words alone, its lines kept")
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('<div class="chat-message side-handed-md">${sideMdHtml(one.what)}</div>', notes)
        if not shutil.which("node"):
            return
        cut = lambda start, end: notes[notes.index(start):notes.index(end, notes.index(start))]
        script = ("const escapeHtml = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;');"
                  "const linkify = (t) => t, sideWords = (t) => t;"
                  + cut("const SIDE_MD_ROW", "function sideContextDetails(")
                  + cut("const SIDE_QUESTION_SHOWN", "function sideWaitingHtml(")
                  + f"console.log(JSON.stringify([sideQuestionHtml({json.dumps(kept)}), "
                  f"sideQuestionHtml({json.dumps(kept + chr(10) + 'More words. ' * 40)})]));")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        short, folded = json.loads(done.stdout)
        self.assertIn("<strong>Run</strong>", short)
        self.assertIn('data-side-copy=".\\boat start **now**"', short, "a command copied with a press")
        self.assertIn('<ol start="2"><li>Then <code>.\\boat probe</code></li></ol>', short)
        self.assertIn("Run the boat's check: 1. Copy the folder", folded.split("</summary>")[0])
        self.assertIn(short.split("<ol start")[0], folded.split("</summary>")[1], "the whole, laid out, a press away")

    def test_copy_says_so_at_each_press(self) -> None:
        """The user, 2026-12-12: "这个指令的copy, 点一次之后变成√，后面再copy就不会变了"."""
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        if not shutil.which("node"):
            self.skipTest("no node here")
        start = notes.index('  const at = event.target.closest("[data-side-copy]");')
        body = notes[start:notes.index("});", start)]
        script = ("let handler; const timers = []; let copied = [];"
                  "const setTimeout = (fn) => { timers.push(fn); return timers.length; }, clearTimeout = () => {};"
                  "const navigator = {clipboard: {writeText: async (w) => { copied.push(w); }}}; const sideWords = (t) => t;"
                  "const SIDE_COPIED_MS = 1500;"
                  "const button = {textContent: 'Copy', dataset: {sideCopy: 'go2 route log'}};"
                  "const press = async function (event) {" + body + "};"
                  "(async () => { const event = {target: {closest: () => button}}; const seen = [];"
                  " await press(event); seen.push(button.textContent); timers.shift()(); seen.push(button.textContent);"
                  " await press(event); seen.push(button.textContent); timers.shift()(); seen.push(button.textContent);"
                  " console.log(JSON.stringify({seen, copied})); })();")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)
        self.assertEqual(said["seen"], ["✓", "Copy", "✓", "Copy"], "a tick at each press, its word back after")
        self.assertEqual(said["copied"], ["go2 route log"] * 2)

    def test_waiting_for_a_click_or_for_an_answer_said_apart(self) -> None:
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('{ approval: "Waiting for your approval", answer: "Waiting for your answer" }', notes)
        chat_work = (ROOT / "agent" / "work" / "chat_work.py").read_text(encoding="utf-8")
        self.assertIn("clicks = any(one[\"kind\"] in CLICK_KINDS for one in asks)", chat_work)
        self.assertIn('waiting_for="approval" if clicks else "answer"', chat_work)
        self.assertIn('"thing", "waiting_for")}', chat_work, "told to the panel")


def _model(tell, **more):
    """A notification model: a work's question handed to it (`question`, 2026-12-03) - here told at once, as its
    "now" would (agent/notify_model/service.py `_question_carried_out`)."""
    return SimpleNamespace(question=lambda builtin, title, message, said, ident, **_k: tell(builtin, title, message,
                                                                                            **said), **more)


class TheCardCarriesThemTests(unittest.TestCase):
    def test_each_choice_answers_the_held_question(self) -> None:
        from personalized_agent.app import AgentApplication as AgentApp
        told = []
        fake = SimpleNamespace(
            work=SimpleNamespace(run=lambda _id: {"unit_name": "Ask for credits"}),
            approvals=SimpleNamespace(hold=lambda *a, **k: "h1"),
            notify_model=_model(lambda *a, **k: told.append((a, k))),
            config={})
        AgentApp.ask_from_work(fake, "r1", "Send them yourself, or prepare them for me?", "deadline near",
                               choices=["Send them yourself", "Prepare them for me"])
        quick = told[0][1]["metadata"]["quick"]
        self.assertEqual([one["label"] for one in quick], ["Send them yourself", "Prepare them for me"])
        self.assertEqual(quick[0]["path"], "/api/approvals/decide")
        self.assertEqual(quick[0]["body"], {"key": "held:h1", "yes": True, "text": "Send them yourself"})

    def test_the_card_opens_what_the_to_do_names(self) -> None:
        """2026-11-24: "那agent应该有让我打开的instruction呀" - the draft the to-do names, a press away."""
        from personalized_agent.app import AgentApplication as AgentApp
        told = []
        structured = {"title": "A made-up paper", "todos": [{"id": "td-1", "text": "Review the dry run",
                                                             "where": "draft_abc123"}]}
        fake = SimpleNamespace(
            work=SimpleNamespace(run=lambda _id: {}), approvals=SimpleNamespace(hold=lambda *a, **k: "h3"),
            notify_model=_model(lambda *a, **k: told.append(k),
                                         pictures=SimpleNamespace(picture=lambda _p: {"structured": structured}),
                                         words=lambda text, *values: text.format(*values)),
            config={})
        AgentApp.ask_from_work(fake, "", "Apply the patch yourself, or will you?", "it changes a public repo",
                               about={"project": "p-1", "todo": "td-1", "text": "Review the dry run"})
        context = told[0]["metadata"]["context"]
        self.assertEqual(context["project_title"], "A made-up paper")
        self.assertEqual(context["todo"], "td-1")
        self.assertTrue(any(one["ref"] == "draft_abc123" for one in context["opens"]))

    def test_no_choices_no_buttons(self) -> None:
        from personalized_agent.app import AgentApplication as AgentApp
        told = []
        fake = SimpleNamespace(work=SimpleNamespace(run=lambda _id: {}),
                               approvals=SimpleNamespace(hold=lambda *a, **k: "h2"),
                               notify_model=_model(lambda *a, **k: told.append(k)), config={})
        AgentApp.ask_from_work(fake, "r2", "Which address should the letter go to?")
        self.assertEqual(told[0]["metadata"]["quick"], [])


class EachKindItsTitleTests(unittest.TestCase):
    """2026-11-24: "有些是问要不要开始做，有些是做好一些让你审批，这些应该有所区分" - and the stage's questions their answers."""

    def title_for(self, kind):
        from personalized_agent.app import AgentApplication as AgentApp
        told = []
        fake = SimpleNamespace(work=SimpleNamespace(run=lambda _id: {}),
                               approvals=SimpleNamespace(hold=lambda *a, **k: "h"),
                               notify_model=_model(lambda *a, **k: told.append((a, k))),
                               config={"display_language": "en"})
        AgentApp.ask_from_work(fake, "", "Q?", "", about={"text": "A made-up to-do"}, kind=kind)
        return told[0][0][1], told[0][1]["metadata"]["work_question"]["kind"]

    def test_start_review_info_and_the_rest(self) -> None:
        self.assertEqual(self.title_for("start"), ("Should your agent start: A made-up to-do", "start"))
        self.assertEqual(self.title_for("review"), ("Ready for your review: A made-up to-do", "review"))
        self.assertEqual(self.title_for("info"), ("Your agent needs to know: A made-up to-do", "info"))
        self.assertEqual(self.title_for(""), ("Your agent asks: A made-up to-do", "decide"))

    def test_the_scheduler_reads_kind_and_choices(self) -> None:
        from personalized_agent.agent.work_stage import scheduler
        self.assertIn("review", scheduler.ASK_KINDS)
        self.assertIn('"choices"', scheduler.SYSTEM)
        self.assertIn('"ask"', scheduler.SYSTEM)

    def test_the_stage_asks_with_its_kind_and_answers(self) -> None:
        from personalized_agent.agent.work_stage.stage import WorkStage
        asked = []
        stage = WorkStage.__new__(WorkStage)
        stage.ask = lambda question, why, about: asked.append(about) or "h"
        item = {"project": "p", "todo": "t", "text": "Tidy a made-up page", "why": "w", "question": ""}
        try:
            WorkStage._ask(stage, item, {"asked": {}}, __import__("datetime").datetime.now())
        except Exception:
            pass                                  # what follows the ask needs the whole stage; the ask is what is tested
        self.assertEqual(asked[0]["ask"], "start")
        self.assertEqual(asked[0]["choices"], ["Yes, do it", "No, I will do it myself", "Not needed"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ThePanelDrawsThemTests(unittest.TestCase):
    def draw(self, row: dict) -> str:
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        start = notes.index("function sideCardQuickHtml(row, kind) {")
        end = notes.index("\n}\n", start) + 3
        script = ("const escapeHtml = (s) => String(s); const SIDE_QUICK = {\"\": [\"Got it\", \"Remind me later\"]};\n"
                  + notes[start:end] + f"\nprocess.stdout.write(sideCardQuickHtml({json.dumps(row)}, ''));")
        return subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30,
                              encoding="utf-8").stdout

    def test_its_own_answers_drawn(self) -> None:
        html = self.draw({"id": "n1", "quick": [{"label": "Send them yourself", "path": "/api/approvals/decide",
                                                 "body": {"key": "held:h1", "yes": True, "text": "Send them yourself"}}]})
        self.assertIn("Send them yourself", html)
        self.assertNotIn("Got it", html)

    def test_an_empty_list_draws_nothing(self) -> None:
        self.assertEqual(self.draw({"id": "n2", "quick": []}).strip(), "")

    def test_an_old_question_card_has_no_buttons(self) -> None:
        """2026-11-24: "还是之前的quick response button呀" - told before answers came with it."""
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("quick: Array.isArray(meta.quick) ? meta.quick : meta.work_question ? [] : undefined,", notes)
        app = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn('else {"quick": []} if isinstance(meta.get("work_question"), dict) else {}),', app)

    def test_others_no_words_only_said(self) -> None:
        # the user, 2026-12-13: "这些的快速回复是不是都没用了"
        self.assertEqual(self.draw({"id": "n3"}).strip(), "")


if __name__ == "__main__":
    unittest.main()
