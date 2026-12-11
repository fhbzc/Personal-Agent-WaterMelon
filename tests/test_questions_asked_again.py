"""ONE REQUEST, ONE QUESTION (the user, 2026-11-24: a work session asked them the same thing three times - "download the
file, then press Downloaded" - in other words each time, each its own card, all popping up at once on their return; "不需要
code backstop, 其它都可以"). The work says `same_as` itself - the code never matches words: the question asked again is
changed, not added; cards about the same request held for later go out as one; answering one closes the rest (their
cards say so, the work is told once); a run going on is shown what it still has open; a one-time look at start-up, and
the user's own "Same as the answered one - close". Everything here is made up."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent.approvals import Approvals
from personalized_agent.agent.work.tools import ASK_USER, ASK_USER_SCHEMA, WorkTools

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"

FIRST = "Open the chat with the harbour office and download tide-table.pdf, then press Downloaded."
AGAIN = "In the harbour office chat, click tide-table.pdf once so it downloads. Then press Downloaded."


class _Case(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        self.carried = []
        self.app.approvals.carriers["work_question"] = self.carried.append

    def held(self, ident):
        row = self.app.db.query_one("SELECT * FROM approvals_held WHERE id = ?", (ident,))
        return dict(row, payload=json.loads(row["payload"] or "{}")) if row else None

    def open_questions(self):
        return [dict(one) for one in self.app.db.query(
            "SELECT * FROM approvals_held WHERE kind = 'work_question' AND status = 'open'")]

    def cards(self, ident):
        return [self.app.notifications.get(row["id"]) for row in self.app.db.query(
            "SELECT id FROM notifications WHERE dedupe_key = ? ORDER BY created_at", (f"work-question:{ident}",))]

    def ask(self, run="run_tide", question=FIRST, choices=("Downloaded", "Later"), **more):
        return self.app.ask_from_work(run, question, "the review waits for the file", choices=list(choices), **more)


class SameAsChangesNotAddsTests(_Case):
    def test_the_same_request_asked_again_changes_the_one_waiting(self) -> None:
        first = self.ask()
        self.assertEqual(len(self.cards(first)), 1, "told once")
        again = self.ask(question=AGAIN, choices=("Downloaded", "He will send it another way"), same_as=first)
        self.assertEqual(again, first, "its id given back")
        [row] = self.open_questions()
        self.assertEqual(row["id"], first, "no new question held")
        held = self.held(first)
        self.assertEqual(held["title"], AGAIN)
        self.assertEqual(held["payload"]["choices"], ["Downloaded", "He will send it another way"])
        self.assertEqual(held["payload"]["earlier_words"], [FIRST])
        # ITS CARD CHANGED IN PLACE - not a new one popped.
        [card] = self.cards(first)
        self.assertEqual(card["message"], AGAIN)
        self.assertEqual([one["label"] for one in card["metadata"]["quick"]], ["Downloaded", "He will send it another way"])
        self.assertFalse(card["read"])

    def test_asked_again_after_it_was_answered_asks_nothing(self) -> None:
        first = self.ask()
        self.assertTrue(self.app.approvals.decide(f"held:{first}", True, "Downloaded")["done"])
        self.assertEqual(self.ask(question=AGAIN, same_as=first), first)
        self.assertEqual(self.open_questions(), [])
        self.assertEqual(len(self.carried), 1, "the work told once")

    def test_without_same_as_a_new_question_as_before(self) -> None:
        first = self.ask()
        second = self.ask(question="Which day should the survey start?", choices=("Monday", "Tuesday"))
        self.assertNotEqual(first, second)
        self.assertEqual(len(self.open_questions()), 2)

    def test_same_as_something_else_is_a_new_question(self) -> None:
        first = self.ask()
        other = self.ask(question=AGAIN, same_as="ap_not_a_question")
        self.assertNotEqual(other, first)


class TheToolTests(unittest.TestCase):
    """ask_user's same_as: passed on only for a question this work still has open; the open ones in its answer."""

    def tools(self, listed):
        said = []
        tools = WorkTools.__new__(WorkTools)
        tools.ask_user = lambda question, why, *more, **named: said.append((question, more, named)) or named.get(
            "same_as") or "ap_new"
        tools.asked_questions = lambda also="": [one for one in listed if one["status"] == "open" or one["id"] == also]
        return tools, said

    def test_schema_and_words(self) -> None:
        self.assertIn("same_as", ASK_USER_SCHEMA["properties"])
        self.assertIn("never ask it again", ASK_USER)

    def test_same_as_an_open_one(self) -> None:
        tools, said = self.tools([{"id": "ap_one", "question": FIRST, "at": "2026-11-24T00:47:00+00:00",
                                   "status": "open", "answer": "", "choices": []}])
        out = WorkTools.ask_user_now(tools, {"question": AGAIN, "same_as": "ap_one"})
        self.assertEqual(said[0][2], {"same_as": "ap_one"})
        self.assertEqual((out["id"], out["same_as"]), ("ap_one", "ap_one"))
        self.assertIn("nothing new was asked", out["said"])

    def test_same_as_an_answered_one_asks_nothing(self) -> None:
        tools, said = self.tools([{"id": "ap_one", "question": FIRST, "at": "2026-11-24T00:47:00+00:00",
                                   "status": "approved", "answer": "Downloaded", "choices": []}])
        out = WorkTools.ask_user_now(tools, {"question": AGAIN, "same_as": "ap_one"})
        self.assertEqual(said, [])
        self.assertEqual((out["asked"], out["answered"]), (False, "Downloaded"))

    def test_a_new_one_is_told_what_else_is_open(self) -> None:
        tools, said = self.tools([{"id": "ap_one", "question": FIRST, "at": "2026-11-24T00:47:00+00:00",
                                   "status": "open", "answer": "", "choices": []}])
        out = WorkTools.ask_user_now(tools, {"question": "Which day should the survey start?", "same_as": "ap_nope"})
        self.assertEqual(said[0][2], {}, "an unknown id is not passed on")
        self.assertEqual(out["id"], "ap_new")
        self.assertEqual([one["id"] for one in out["still_open"]], ["ap_one"])
        self.assertIn("none of your open questions", out["said"])


class OneCardWhenToldTogetherTests(_Case):
    def setUp(self) -> None:
        super().setUp()
        self.told = []
        model = self.app.notify_model
        model._begun = True
        self.busy = True
        model.not_busy = lambda: not self.busy
        model.outlet.relay = lambda builtin, title, message, **said: self.told.append(
            {"title": title, "message": message, **said}) or SimpleNamespace(id=f"note_{len(self.told)}")

    def test_cards_about_the_same_request_go_out_as_one_with_the_newest_words(self) -> None:
        model = self.app.notify_model
        for words in ("Download tide-table.pdf, please.", "Please click tide-table.pdf so it downloads."):
            model.when_not_busy("agent_work", "Your agent needs to know: Harbour survey", words, kind="info",
                                metadata={"work_question": {"held": "ap_a", "group": "ap_a"}})
        model.when_not_busy("agent_work", "Your agent asks: Harbour survey", "Which pier first?", kind="info",
                            metadata={"work_question": {"held": "ap_b", "group": "ap_b"}})
        self.busy = False
        model._quiet_look(datetime.now(timezone.utc))
        self.assertEqual([one["message"] for one in self.told],
                         ["Please click tide-table.pdf so it downloads.", "Which pier first?"])
        self.assertEqual(model.store.read("not_busy_wait.json", []), [])

    def test_asked_again_while_it_waits_changes_the_card_kept(self) -> None:
        first = self.ask()
        self.ask(question=AGAIN, choices=("Downloaded", "Not now"), same_as=first)
        kept = self.app.notify_model.store.read("not_busy_wait.json", [])
        self.assertEqual([one["message"] for one in kept], [AGAIN])
        self.assertEqual([one["label"] for one in kept[0]["said"]["metadata"]["quick"]], ["Downloaded", "Not now"])
        self.busy = False
        self.app.notify_model._quiet_look(datetime.now(timezone.utc))
        self.assertEqual([one["message"] for one in self.told], [AGAIN])

    def test_an_older_card_told_before_is_folded_under_the_newest(self) -> None:
        older = self.app.notifications.notify("Your agent needs to know: Harbour survey", FIRST, force=True,
                                              dedupe_key="work-question:ap_c",
                                              metadata={"work_question": {"held": "ap_c"}})
        newer = self.app.notifications.notify("Your agent needs to know: Harbour survey", AGAIN, force=True,
                                              dedupe_key="work-question:ap_c:again",
                                              metadata={"work_question": {"held": "ap_c", "group": "ap_c"}})
        self.app._question_told(newer, newer.metadata)
        folded = self.app.notifications.get(older.id)
        self.assertTrue(folded["read"])
        self.assertEqual(folded["metadata"]["folded_under"]["id"], newer.id)
        self.assertEqual(folded["metadata"]["quick"], [])
        self.assertFalse(self.app.notifications.get(newer.id)["read"], "the newest keeps its buttons")


class AnswerOneCloseTheRestTests(_Case):
    def two_of_one_request(self):
        first = self.ask()
        second = self.ask(question="请在港务处的聊天里点一下 tide-table.pdf 下载。", choices=("已下载", "稍后"))
        # (linked as the work would have linked them: one group)
        payload = self.held(second)["payload"]
        payload["group"] = first
        self.app.db.execute("UPDATE approvals_held SET payload = ? WHERE id = ?", (json.dumps(payload), second))
        return first, second

    def test_answering_one_closes_the_other_and_its_card(self) -> None:
        first, second = self.two_of_one_request()
        said = self.app.approvals.decide(f"held:{first}", True, "Downloaded")
        self.assertTrue(said["done"])
        other = self.held(second)
        self.assertEqual(other["status"], "approved")
        self.assertTrue(other["decided_at"])
        self.assertEqual(other["payload"]["answered_on"], {"id": first, "answer": "Downloaded", "status": "approved"})
        self.assertEqual(self.held(first)["payload"]["answer"], "Downloaded", "its answer kept")
        # THE WORK TOLD ONCE.
        self.assertEqual([one["answer"] for one in self.carried], ["Downloaded"])
        # ITS CARD SAYS SO, WITH NO BUTTONS; NO LONGER WAITING.
        [card] = self.cards(second)
        self.assertTrue(card["read"])
        self.assertEqual(card["metadata"]["answered_elsewhere"]["said"], "Answered on another card: Downloaded")
        self.assertEqual(card["metadata"]["quick"], [])
        self.assertEqual([one for one in self.app.approvals.items() if one["source"] == "held"], [])

    def test_answered_from_the_other_side_too(self) -> None:
        first, second = self.two_of_one_request()
        self.assertTrue(self.app.approvals.decide(f"held:{second}", True, "已下载")["done"])
        self.assertEqual(self.held(first)["status"], "approved")
        self.assertEqual(len(self.carried), 1)

    def test_skipped_closes_them_all_as_skipped(self) -> None:
        first, second = self.two_of_one_request()
        self.assertTrue(self.app.approvals.decide(f"held:{first}", False)["done"])
        self.assertEqual(self.held(second)["status"], "declined")
        self.assertEqual(self.held(second)["payload"]["answered_on"]["answer"], "Skipped")
        self.assertEqual(self.carried, [])

    def test_a_question_of_another_request_stays(self) -> None:
        first = self.ask()
        other = self.ask(question="Which pier first?", choices=("North", "South"))
        self.app.approvals.decide(f"held:{first}", True, "Downloaded")
        self.assertEqual(self.held(other)["status"], "open")


class ARunGoingOnIsShownWhatIsOpenTests(_Case):
    def test_its_open_questions_by_run_and_by_its_work(self) -> None:
        mine = self.ask(run="run_one")
        by_work = self.app.approvals.hold("work", "work_question", "Which pier first?",
                                          {"run": "run_earlier", "unit": "work_harbour", "question": "Which pier first?"})
        self.app.approvals.hold("work", "work_question", "Should your agent start: tidy the page?",
                                {"run": "", "unit": "work_harbour", "question": "Should your agent start?",
                                 "work_stage": {"project": "p", "todo": "t"}})
        answered = self.ask(run="run_one", question="Which day?", choices=("Monday", "Tuesday"))
        self.app.approvals.decide(f"held:{answered}", True, "Monday")
        listed = self.app.work_questions("run_one", "work_harbour")
        self.assertEqual([one["id"] for one in listed], [mine, by_work])
        self.assertEqual(listed[0]["choices"], ["Downloaded", "Later"])
        also = self.app.work_questions("run_one", "work_harbour", also=answered)
        self.assertEqual([(one["id"], one["status"], one["answer"]) for one in also if one["id"] == answered],
                         [(answered, "approved", "Monday")])

    def test_the_brief_tells_them_and_says_not_to_ask_again(self) -> None:
        from personalized_agent.agent.work import runner
        run = runner.Run.__new__(runner.Run)
        run.tools = SimpleNamespace(asked_questions=lambda also="": [
            {"id": "ap_tide", "question": FIRST, "choices": ["Downloaded", "Later"], "at": "2026-11-24T00:47:06+00:00",
             "status": "open", "answer": ""}])
        text = runner.Run._asked_open_text(run)
        from personalized_agent.common.times import shown
        self.assertIn(f"[ap_tide] asked {shown('2026-11-24T00:47:00+00:00')}:", text)   # on the user's clock
        self.assertIn("(choices: Downloaded | Later)", text)
        self.assertIn("Do NOT ask any of these again", text)
        self.assertIn("same_as", text)
        run.tools = SimpleNamespace(asked_questions=lambda also="": [])
        self.assertEqual(runner.Run._asked_open_text(run), "")
        run.tools = SimpleNamespace()
        self.assertEqual(runner.Run._asked_open_text(run), "")
        # In every brief: the first, one continued, one started again when the conversation grew too long, one handed over
        # (all of them `_alone_brief`).
        source = (ROOT / "agent" / "work" / "runner.py").read_text(encoding="utf-8")
        brief = source[source.index("    def _alone_brief(self) -> str:"):source.index("    def _asked_open_text(self)")]
        self.assertIn('asked = asked_open_text(getattr(self, "tools", None))', brief)
        self.assertIn("self._alone_brief() + \"\\n\\n\"\n                                + ALONE_RESTARTED", source)

    def test_the_run_passes_same_as_on(self) -> None:
        source = (ROOT / "agent" / "work" / "runner.py").read_text(encoding="utf-8")
        self.assertIn('**({"same_as": same_as} if same_as else {})', source)
        self.assertIn('listing = getattr(owner, "work_questions", None)', source)


class TidyAndTheUsersCloseTests(_Case):
    def asked_then_answered(self):
        """Two questions of one run about one request, not linked (as before same_as): the later one answered."""
        early = self.ask(run="run_old")
        later = self.ask(run="run_old", question=AGAIN, choices=("Downloaded", "Later", "Skip it"))
        past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(timespec="seconds")
        self.app.db.execute("UPDATE approvals_held SET at = ? WHERE id = ?", (past, early))
        self.app.approvals.decide(f"held:{later}", True, "Downloaded")
        self.carried.clear()
        return early, later

    def test_the_start_up_look_lists_and_closes_only_what_was_linked(self) -> None:
        early, later = self.asked_then_answered()
        linked = self.app.approvals.hold("work", "work_question", "Click the file once, please.",
                                         {"run": "run_old", "question": "Click the file once, please.", "group": later})
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
        self.app.db.execute("UPDATE approvals_held SET at = ? WHERE id = ?", (past, linked))
        self.app.config.set(Approvals.TIDIED_KEY, False, internal=True)
        said = self.app.approvals.tidy_asked_again(self.app.config)
        self.assertEqual(said, {"listed": [early], "closed": [linked]})
        self.assertEqual(self.held(early)["status"], "open", "never matched by its words")
        self.assertEqual(self.held(linked)["status"], "approved")
        self.assertEqual(self.carried, [], "the work is not told again")
        self.assertIsNone(self.app.approvals.tidy_asked_again(self.app.config), "once")

    def test_same_as_the_answered_one_close(self) -> None:
        early, later = self.asked_then_answered()
        [item] = [one for one in self.app.approvals.items() if one["source"] == "held"]
        self.assertEqual(item["same_as_answered"]["id"], later)
        self.assertEqual(item["same_as_answered"]["answer"], "Downloaded")
        from personalized_agent.api.routes import build_routes
        said = build_routes(self.app)[("POST", "/api/approvals/decide")](SimpleNamespace(
            require=lambda key: {"key": f"held:{early}"}[key],
            get=lambda key, default=None: {"key": f"held:{early}", "yes": False, "same_as": later}.get(key, default)))
        self.assertTrue(said["done"])
        held = self.held(early)
        self.assertEqual(held["status"], "approved")
        self.assertEqual(held["payload"]["answered_on"]["answer"], "Downloaded")
        self.assertEqual(self.carried, [], "the work was told once already")
        self.assertEqual([one for one in self.app.approvals.items() if one["source"] == "held"], [])
        [card] = self.cards(early)
        self.assertTrue(card["read"])
        self.assertEqual(card["metadata"]["answered_elsewhere"]["said"], "Answered on another card: Downloaded")

    def test_in_the_report_and_on_its_card(self) -> None:
        early, later = self.asked_then_answered()
        [row] = [one for part in self.app._waiting_sections(side=True) for one in part.get("rows") or []
                 if one.get("held_question") == early]
        self.assertEqual(row["same_as_answered"]["id"], later)
        app = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn('**({"same_as_answered": dict(one["same_as_answered"])}', app)

    def test_no_close_where_nothing_of_its_run_was_answered(self) -> None:
        early = self.ask(run="run_alone")
        [item] = [one for one in self.app.approvals.items() if one["source"] == "held"]
        self.assertNotIn("same_as_answered", item)
        self.assertFalse(self.app.approvals.decide(f"held:{early}", False, same_as="ap_nothing")["done"])
        self.assertEqual(self.held(early)["status"], "open")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ThePanelDrawsThemTests(unittest.TestCase):
    def run_js(self, call: str) -> str:
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        start = notes.index("function sideAnsweredElsewhere(row) {")
        end = notes.index("document.addEventListener", start)
        script = ("const escapeHtml = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/\"/g, '&quot;');\n"
                  + notes[start:end] + f"\nprocess.stdout.write(JSON.stringify({call}));")
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, encoding="utf-8")
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return json.loads(ran.stdout)

    def test_the_close_under_a_question(self) -> None:
        html = self.run_js('sideSameAsHtml({id: "ap_later", question: "Click the file", answer: "Downloaded"}, "ap_early")')
        self.assertIn("Same as the answered one - close", html)
        self.assertIn('data-same-as="ap_later"', html)
        self.assertIn('data-same-key="held:ap_early"', html)
        self.assertIn("Downloaded", html)
        self.assertEqual(self.run_js('sideSameAsHtml(null, "ap_early")'), "")

    def test_answered_elsewhere_said(self) -> None:
        self.assertEqual(self.run_js('sideAnsweredElsewhere({answered_elsewhere: {said: "Answered on another card: Downloaded"}})'),
                         "Answered on another card: Downloaded")
        self.assertEqual(self.run_js('sideAnsweredElsewhere({folded_under: {said: "Asked again in a newer card"}})'),
                         "Asked again in a newer card")
        self.assertEqual(self.run_js("sideAnsweredElsewhere({})"), "")

    def test_wired(self) -> None:
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("answered_elsewhere: meta.answered_elsewhere || null, folded_under: meta.folded_under || null,", notes)
        self.assertIn('line.addEventListener("card_answered"', notes)
        self.assertIn("{ answered: true, quick: [] }", notes)


if __name__ == "__main__":
    unittest.main()
