"""SEVERAL MESSAGES SENT ONE AFTER ANOTHER (agent/chat_queue.py, agent/two_speed.py; the user, 2026-12-11: "类似claude cli的
queue机制，先回上面的" - "比如我连续发4小句，前3小句是一个topic, 后面一个是1个topic, 模型自动识别应该是从3句开始（结合1-2-3的内容）进行
回复，然后弄完了再弄4"). Everything said here is made up."""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from personalized_agent.agent import chat_queue
from test_chat_live import _answer, _two_speeds, _wait

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"


class QueueTests(unittest.TestCase):
    def setUp(self) -> None:
        _two_speeds(self)
        #: Whether each message goes on with what is above it: its words -> True, False, or None (not said).
        self.goes = {}
        self.judged = []                              # what the small call was given, in order
        self.judging = {}                             # its words -> an event the small call waits for
        self.alone = {}                               # its words -> the quick voice's own answer
        self.asked_quick = []
        self.turns = []                               # what each full turn was given, in order
        self.let_go = threading.Event()               # the first full turn's answer held till then
        self.hold = {"Plan the garden"}
        self.quick = self._both
        self.slow = self._slow

    def _both(self, request):
        return (self._goes_on if request.task == "chat_goes_on" else self._quick)(request)

    def _goes_on(self, request):
        said = str(request.messages[-1]["content"])
        words = said.split("THE NEW MESSAGE:\n", 1)[1]
        self.judged.append(said)
        if words in self.judging:
            self.judging[words].wait(10)
        return _answer({True: "yes", False: "No.", None: "perhaps"}[self.goes.get(words)])

    def _quick(self, request):
        said = str(request.messages[-1]["content"])
        words = said.split("\n", 1)[0].strip()
        self.asked_quick.append(said)
        out = {"reply": self.alone.get(words, ""), "full_agent": "stop" if words in self.alone else "run"}
        return _answer(json.dumps(out))

    def _slow(self, request):
        said = str(request.messages[-1]["content"])
        self.turns.append(said)
        self.slow_began.set()
        if any(one in said for one in self.hold):
            _wait(lambda: self.let_go.is_set() or (request.cancelled is not None and request.cancelled()), 15)
        return _answer(f"Answer {len(self.turns)}.")

    def _send(self, words, **more):
        said = self.two.send(words, getattr(self, "conversation", None), **more)
        self.conversation = said["conversation_id"]
        return said

    def _began(self, count):
        self.assertTrue(_wait(lambda: len(self.turns) >= count), f"only {len(self.turns)} turns began")

    def _quiet(self):
        self.assertTrue(_wait(lambda: not self.two.working(self.conversation)
                              and not self.two._open.get(self.conversation)), "something still waits")

    def _kept(self):
        return [(one["role"], one["content"]) for one in self.app.conversations.messages(self.conversation, limit=None)]

    def _message(self, words):
        return next(one for one in self.app.conversations.messages(self.conversation, limit=None)
                    if one["content"] == words)

    def test_three_of_one_matter_answered_together_then_the_fourth(self) -> None:
        self.goes = {"with roses": True, "and a bench": True, "What is a quince?": False}
        first = self._send("Plan the garden", stop_key="k1")
        self._began(1)
        second = self._send("with roses", stop_key="k2")
        self.assertTrue(second["queued"], "the page is answered at once: the box is not held")
        self._began(2)
        self.assertEqual(self.two.state(first["turn"])["state"], "merged")
        self.assertEqual(self.two.state(first["turn"])["into"], second["turn"])
        self.assertEqual(self.two.state(second["turn"])["keys"], ["k1", "k2"])
        third = self._send("and a bench", stop_key="k3")
        self._began(3)
        fourth = self._send("What is a quince?", stop_key="k4")
        self.assertTrue(_wait(lambda: len(self.asked_quick) == 4))
        time.sleep(0.1)
        self.assertTrue(self.two.state(fourth["turn"])["queued"], "a matter of its own: it waits")
        self.assertEqual([one["text"] for one in self.two.queue(self.conversation)], ["What is a quince?"])
        self.assertTrue(self._message("What is a quince?")["metadata"]["queued"])
        self.let_go.set()
        self._quiet()
        self.assertEqual(len(self.turns), 4)
        self.assertIn("Plan the garden\n\nwith roses", self.turns[1])
        self.assertIn("Plan the garden\n\nwith roses\n\nand a bench", self.turns[2], "all three, as one")
        self.assertNotIn("quince", self.turns[2], "nothing of the other matter")
        self.assertTrue(self.turns[3].startswith("What is a quince?"))
        self.assertIn("written BEFORE that answer existed", self.turns[3])
        self.assertEqual([words for role, words in self._kept() if role == "assistant"], ["Answer 3.", "Answer 4."],
                         "two answers: what was begun again was never kept")
        self.assertEqual(self.two.state(third["turn"])["answer"], "Answer 3.")
        self.assertEqual(self.two.state(fourth["turn"])["answer"], "Answer 4.")
        kept = self._message("What is a quince?")["metadata"]
        self.assertFalse(kept["queued"])
        answers = [one for one in self.app.conversations.messages(self.conversation, limit=None)
                   if one["role"] == "assistant"]
        self.assertGreater(kept["taken_at"], answers[0]["created_at"], "drawn again, it stands after the first answer")

    def test_already_acting_what_is_added_is_answered_right_after_before_what_else_waits(self) -> None:
        def slow(request):
            if not self.turns:
                request.tool_runner("todo_add", {"text": "Buy mulch"})       # it acts: never begun again
            return self._slow(request)
        self.slow = slow
        self.goes = {"and mulch": True, "What is a quince?": False}
        self._send("Plan the garden")
        self._began(1)
        self._send("and mulch")
        self._send("What is a quince?")
        self.assertTrue(_wait(lambda: len(self.asked_quick) == 3))
        time.sleep(0.1)
        self.let_go.set()
        self._quiet()
        self.assertEqual([one.split("\n", 1)[0] for one in self.turns],
                         ["Plan the garden", "and mulch", "What is a quince?"])

    def test_begun_again_so_often_only_and_not_once_its_words_are_shown(self) -> None:
        self.goes = {f"more {n}": True for n in range(4)}
        self._send("Plan the garden")
        self._began(1)
        for n in range(chat_queue.MOST_JOINS):
            self._send(f"more {n}")
            self._began(n + 2)
        last = self._send(f"more {chat_queue.MOST_JOINS}")
        self.assertTrue(_wait(lambda: len(self.asked_quick) == chat_queue.MOST_JOINS + 2))
        time.sleep(0.1)
        self.assertTrue(self.two.state(last["turn"])["queued"], "past it, what is added waits")
        self.let_go.set()
        self._quiet()
        self.assertEqual(len(self.turns), chat_queue.MOST_JOINS + 2)

        job = chat_queue.filled({"turn": "t", "text": "x", "ids": ["m"], "origin": "user"})
        job["control"].shown = True
        self.two._turns["t"] = {"state": "running", "text": "The beds go"}
        self.assertFalse(self.two._stands_still(job), "its words are on the screen")
        self.assertFalse(job["control"].cancelled)
        self.two._turns["t"]["text"] = ""
        self.assertTrue(self.two._stands_still(job))
        self.assertTrue(job["control"].joined)

    def test_one_the_quick_voice_answers_alone_still_waits_for_what_is_above(self) -> None:
        self.goes, self.alone = {"What is a quince?": False}, {"What is a quince?": "A fruit, like a hard pear."}
        self._send("Plan the garden")
        self._began(1)
        said = self._send("What is a quince?")
        self.assertEqual(said["answer"], "")
        self.assertTrue(_wait(lambda: len(self.asked_quick) == 2))
        time.sleep(0.1)
        self.assertTrue(self.two.state(said["turn"])["queued"])
        self.let_go.set()
        self._quiet()
        self.assertEqual([words for role, words in self._kept() if role == "assistant"],
                         ["Answer 1.", "A fruit, like a hard pear."])
        state = self.two.state(said["turn"])
        self.assertEqual((state["state"], state["layer"]), ("done", "fast"))
        self.assertEqual(len(self.turns), 1, "the full agent not asked for it")

    def test_what_goes_with_one_waiting_is_answered_with_it(self) -> None:
        self.goes = {"What is a quince?": False, "and a medlar": True}
        self.alone = {"What is a quince?": "A fruit."}
        self._send("Plan the garden")
        self._began(1)
        one = self._send("What is a quince?")
        self.assertTrue(_wait(lambda: len(self.asked_quick) == 2))
        two = self._send("and a medlar")
        self.assertTrue(_wait(lambda: len(self.asked_quick) == 3))
        time.sleep(0.1)
        self.let_go.set()
        self._quiet()
        self.assertEqual(self.two.state(one["turn"])["state"], "merged")
        self.assertEqual(self.two.state(two["turn"])["answer"], "Answer 2.")
        self.assertTrue(self.turns[1].startswith("What is a quince?\n\nand a medlar"), "the quick answer alone dropped")

    def test_taken_back_one_waiting_alone_and_several_answered_together_all(self) -> None:
        self.goes = {"with roses": True, "What is a quince?": False}
        self._send("Plan the garden", stop_key="k1")
        self._began(1)
        self._send("with roses", stop_key="k2")
        self._began(2)
        self._send("What is a quince?", stop_key="k3")
        self.assertTrue(_wait(lambda: len(self.asked_quick) == 3))
        said = self.two.stop(key="k3")
        self.assertEqual((said["stopped"], said["keys"]), (True, ["k3"]))
        self.assertEqual([words for _role, words in self._kept()], ["Plan the garden", "with roses"])
        said = self.two.stop(key="k1")
        self.assertEqual((said["stopped"], said["keys"]), (True, ["k1", "k2"]), "they are one turn")
        self._quiet()
        self.assertEqual(self._kept(), [], "as if never said")
        self.assertIn("with roses", str(self.two._withdrawn), "its session heard them")
        self.assertNotIn("quince", str(self.two._withdrawn), "it never heard this one")

    def test_its_x_just_as_the_quick_voice_answered_takes_nothing_back(self) -> None:
        """Else the user's words were gone and the answer to them stood."""
        self.alone, self.hold = {"Good morning": "Morning!"}, set()
        pressed = []
        real = self.two._kept_quick

        def kept(*args):
            pressed.append(self.two.stop(key="k1"))
            return real(*args)
        with mock.patch.object(self.two, "_kept_quick", side_effect=kept):
            self.assertEqual(self._send("Good morning", stop_key="k1")["answer"], "Morning!")
        self._quiet()
        self.assertFalse(pressed[0]["stopped"])
        self.assertEqual(self._kept(), [("user", "Good morning"), ("assistant", "Morning!")])

    def test_those_still_waiting_as_the_app_closed_are_answered(self) -> None:
        side = self.app.side_conversation()
        add = self.app.conversations.add_message
        add(side, "user", "Plan the garden", metadata={"origin": "user"})
        waits = add(side, "user", "What is a quince?", metadata={"origin": "user", "queued": True})
        add(side, "assistant", "The beds go south.", metadata={})
        begun = []
        with mock.patch.object(self.two, "_begin", side_effect=lambda cid, job: begun.append(job) or
                               self.two._turns.__setitem__(job["turn"], {"state": "running"})):
            self.assertEqual(len(self.two.resume_unanswered([side])), 1)
        self.assertEqual(begun[0]["text"], "What is a quince?")
        self.assertFalse(self.app.conversations.message(waits["id"])["metadata"]["queued"])

    def test_each_judged_against_the_conversation_just_above_it(self) -> None:
        """The user: "B被判断和A是同一个conversation, 那么C的判断就是是不是接着A+B" - and B a matter of its own, C against B."""
        self.goes = {"with roses": True, "and a bench": True, "What is a quince?": False, "how is it eaten": True}
        self._send("Plan the garden")
        self._began(1)
        for words in self.goes:                       # one after another, none waited for
            self._send(words)
        self.assertTrue(_wait(lambda: len(self.judged) == 4))
        self.let_go.set()
        self._quiet()
        above = [one.split("\n\nTHE NEW MESSAGE:")[0].split("\n")[1:] for one in self.judged]
        self.assertEqual(above, [["- Plan the garden"], ["- Plan the garden", "- with roses"],
                                 ["- Plan the garden", "- with roses", "- and a bench"], ["- What is a quince?"]])
        self.assertTrue(self.turns[-1].startswith("What is a quince?\n\nhow is it eaten"))
        self.assertIn("Plan the garden\n\nwith roses\n\nand a bench", self.turns[-2])
        self.assertFalse([one for one in self.asked_quick if "goes" in one], "the quick voice told nothing of it")

    def _quick_out_first(self, words):
        """The first's quick answer ready while what was sent after it is still judged - its full agent, begun beside
        it, called off by the quick voice's "stop" before it said anything."""
        self.hold, self.alone = {"I feel low"}, {"I feel low": "I am sorry. What happened?"}
        self.judging = {words: threading.Event()}
        out = threading.Event()

        def both(request):
            if request.task != "chat_goes_on" and str(request.messages[-1]["content"]).startswith("I feel low"):
                out.wait(10)
            return self._both(request)
        self.quick = both
        self.conversation = self.app.conversations.ensure(None)
        told = {}
        first = threading.Thread(target=lambda: told.update(self._send("I feel low")))
        first.start()
        self.assertTrue(_wait(lambda: self.two._open.get(self.conversation)))
        self._send(words)
        self.assertTrue(_wait(lambda: self.judged))
        out.set()
        return told, first

    def test_its_quick_answer_waits_for_the_word_on_what_was_sent_after_it(self) -> None:
        """The user, two lines 2.4 s apart: "为什么他没有把两句合起来看呢" - the first answered alone meanwhile."""
        self.goes = {"why, do you think": True}
        told, first = self._quick_out_first("why, do you think")
        time.sleep(0.3)
        self.assertEqual([role for role, _words in self._kept()], ["user", "user"], "held")
        self.judging["why, do you think"].set()
        first.join(10)
        self.let_go.set()                               # (the two as one hold the first's words too)
        self._quiet()
        self.assertEqual(told["answer"], "")
        self.assertTrue(self.turns[-1].startswith("I feel low\n\nwhy, do you think"), "the two as one")
        self.assertEqual([words for role, words in self._kept() if role == "assistant"], [f"Answer {len(self.turns)}."],
                         "one answer, to the two (the first's turn called off unsaid)")

    def test_a_matter_of_its_own_or_no_word_in_time_it_is_answered_alone(self) -> None:
        self.goes = {"What is a quince?": False}
        told, first = self._quick_out_first("What is a quince?")
        self.judging["What is a quince?"].set()
        first.join(10)
        self._quiet()
        self.assertEqual(told["answer"], "I am sorry. What happened?")
        self.assertTrue(self.turns[-1].startswith("What is a quince?"))

    def test_held_so_long_at_most(self) -> None:
        self.goes = {"why, do you think": True}
        with mock.patch.object(type(self.two), "JUDGE_WAIT_SECONDS", 0.3):
            told, first = self._quick_out_first("why, do you think")
            first.join(5)
        self.assertEqual(told["answer"], "I am sorry. What happened?")
        self.judging["why, do you think"].set()
        self._quiet()
        self.assertTrue(self.turns[-1].startswith("why, do you think"), "answered after it")

    def test_one_that_waited_its_quick_answer_held_too(self) -> None:
        self.goes = {"What is a quince?": False, "and a medlar": True}
        self.alone = {"What is a quince?": "A fruit."}
        self.judging = {"and a medlar": threading.Event()}
        self._send("Plan the garden")
        self._began(1)
        self._send("What is a quince?")
        self._send("and a medlar")
        self.assertTrue(_wait(lambda: len(self.judged) == 2))
        self.let_go.set()
        self.assertTrue(_wait(lambda: any(role == "assistant" for role, _words in self._kept())))
        time.sleep(0.2)
        self.judging["and a medlar"].set()
        self._quiet()
        self.assertEqual([words for role, words in self._kept() if role == "assistant"], ["Answer 1.", "Answer 2."])
        self.assertTrue(self.turns[1].startswith("What is a quince?\n\nand a medlar"))

    def test_the_small_call_is_given_the_users_words_alone_and_read(self) -> None:
        said = chat_queue.goes_on_prompt([("a", "one"), ("b", "two\nlines"), ("c", "")], "x" * 400)
        self.assertIn("- one\n- two lines\n- (a file)\n\nTHE NEW MESSAGE:\nxxx", said)
        self.assertTrue(said.endswith("…"))
        self.assertEqual([chat_queue.goes_on_said(one) for one in ("yes", "Yes.", '"no"', "No.", "", "maybe", None)],
                         [True, True, False, False, None, None, None])
        self.hold = set()
        self._send("Plan the garden")
        self._quiet()
        self.assertEqual(self.judged, [], "nothing above it: not asked")
        request = self.two._goes_on_request("x")
        self.assertEqual((request.task, request.metadata, request.tools), ("chat_goes_on", {"warm": "chat_goes_on"}, []))

    def test_as_one_what_each_was_about_and_its_screen_go_with_it(self) -> None:
        """Only the last one's went before: a card asked about first was lost."""
        job = chat_queue.filled
        one = job({"turn": "t1", "text": "move it", "ids": ["a"], "notes": "[ABOUT: the fern card]", "screen": "[a map]",
                   "front": "[ABOUT: the fern card][a map]tail", "key": "k1", "began": 5.0})
        two = job({"turn": "t2", "text": "to Friday", "ids": ["b"], "screen": "[a list]", "front": "[a list]tail",
                   "key": "k2", "began": 9.0})
        both = chat_queue.as_one([one, two])
        self.assertEqual((both["turn"], both["text"], both["ids"], both["keys"], both["began"]),
                         ("t2", "move it\n\nto Friday", ["a", "b"], ["k1", "k2"], 5.0))
        self.assertIn("[ABOUT: the fern card]", both["front"])
        self.assertIn("an earlier one of these messages:[a map]", both["front"])
        self.assertTrue(both["front"].endswith("[a list]tail"))
        self.assertEqual(both["front"].count("tail"), 1)

    def test_first_sent_first_kept(self) -> None:
        places = chat_queue.Places()
        first, second = places.take(), places.take()
        order = []
        later = threading.Thread(target=lambda: (places.wait(second), order.append("second")))
        later.start()
        time.sleep(0.1)
        order.append("first")
        places.done(first)
        later.join(5)
        self.assertEqual(order, ["first", "second"])
        places.MOST_SECONDS = 0.05
        places.take()
        places.wait(places.take())                    # one never given up holds nothing for good


class LiveTests(unittest.TestCase):
    """The side panel's live session, its answer stopped for what was added: told so, and given it all again."""

    def test_it_is_told_why_it_was_stopped(self) -> None:
        from personalized_agent.agent.core import live_chat
        state = live_chat._State()
        chat = live_chat.LiveChat.__new__(live_chat.LiveChat)
        chat._lock = threading.Lock()
        chat._state, chat._keep = lambda _ident: state, lambda _ident: None
        state.pending = True
        chat.called_off("c", joined=True)
        self.assertEqual((state.stopped, state.pending), ("joined", False))
        self.assertEqual(live_chat._State.from_kept(json.loads(json.dumps(state.kept()))).stopped, "joined")
        state.stopped, state.pending = False, False
        chat.called_off("c", joined=True)
        self.assertFalse(state.stopped, "it never had the message: nothing to tell")
        self.assertIn("wrote more", live_chat.STOPPED_JOINED)


PAGE = r"""
const fs = require("fs");
const src = fs.readFileSync(process.argv[1], "utf-8");
const part = src.slice(src.indexOf("function sideChatBusy() {"), src.indexOf("async function sideSend(text) {"))
  + src.slice(src.indexOf("function sideQueueTurn(held, state) {"), src.indexOf("/* A full turn told to have moved"));
const log = [], box = { hidden: true, innerHTML: "" };
const line = (who, words) => ({ who, words, dataset: {}, isConnected: true, remove() { log.splice(log.indexOf(this), 1); } });
const sideSay = (who, words) => { const one = line(who, words); log.push(one); return one; };
const document = { addEventListener() {} }, $ = () => box, sideWords = (s) => s, escapeHtml = (s) => s, notesAt = (s) => s;
const sideAboutLabel = (one, about) => { one.about = about.title; };
const sideFilesShown = () => {}, sideShot = () => {}, sideThinking = () => {}, sideStopMark = () => {}, toast = () => {};
const sideInThread = () => false;
const sideChat = { sending: 0, turns: new Map(), queue: new Map(), byKey: new Map(), own: new Set() };
let sideLineView = "", api = { post: async () => ({ stopped: true, keys: ["k6"] }) };
eval(part + `
const shown = () => log.map((one) => one.who + ":" + one.words).join(" | ");
const out = [];
out.push(sideChatBusy());
sideQueueRead([{ key: "k4", turn: "t4", id: "m4", text: "What is a quince?", at: "a", about: { title: "Fern" } },
               { key: "k5", turn: "t5", id: "m5", text: "and a medlar", at: "b" }, { key: "k6", turn: "t6", id: "m6", text: "oh" }]);
out.push(sideChatBusy(), box.hidden, (box.innerHTML.match(/side-queue-one/g) || []).length);
const k5 = sideChat.queue.get("k5");
out.push(sideQueueTurn(k5, { state: "running", queued: true }), shown());
sideQueueTurn(k5, { state: "running", keys: ["k4", "k5"], started: 1 });
out.push(shown(), log[0].about, sideChat.turns.has("t5"), [...sideChat.queue.keys()].join());
sideQueueBack("k6").then(() => {
  out.push(sideChat.queue.size, box.hidden);
  sideTakenBack(["k4", "k5"]);
  out.push(shown());
  process.stdout.write(JSON.stringify(out));
});`);
"""


QUICK_FIRST = r"""
const fs = require("fs");
const src = fs.readFileSync(process.argv[1], "utf-8");
const cut = (from, to) => src.slice(src.indexOf(from), src.indexOf(to, src.indexOf(from)));
const part = cut("const SIDE_STEP_WORDS = {", "function sideThinking(line") + cut("function sideRepliesOf(words) {", "function sideReplyHtml(")
  + cut("async function sideTurn(turn) {", "/* STILL THINKING, SAID UNDER ITS WORDS");
const wrote = [], line = { dataset: {}, isConnected: true, querySelector: () => null, remove() {} };
const sideWords = (s) => s, sideInThread = () => false, sideToEnd = () => {}, sideStopMark = () => {}, sideRunningToEnd = () => {};
const sideWrite = (_line, words, kind = "") => wrote.push(`${kind}:${words}`), sideComing = (s) => s, SIDE_COMING_LEAST = 24;
let tail = ""; const sideThinkingTail = (one, since) => { tail = sideThinkingSaid(one, since); };
const sideAnswerInItsPlace = () => {}, sideDid = () => {}, sideNoted = () => {}, sideTook = () => {};
const sideChat = { turns: new Map([["t", line]]), queue: new Map(), own: new Set(["t"]), mine: new Map() };
let state = null; const api = { get: async () => state };
eval(part + `
(async () => {
  const out = [], started = Date.now() / 1000 - 12;
  state = { state: "running", started, quick: "Mostly as files.\\nQuick replies: More | Less", text: "" };
  await sideTurn("t"); out.push(wrote.join(), tail);
  state = { ...state, steps: [{ tool: "WebSearch", about: "bean soaking" }], text: "I will look at a few pages first." };
  await sideTurn("t"); out.push(wrote.length, tail);
  state = { ...state, steps: [...state.steps, { tool: "", about: "" }] };
  await sideTurn("t"); out.push(tail);
  state = { state: "done", answer: "The whole answer." };
  await sideTurn("t"); out.push(wrote.join());
  process.stdout.write(JSON.stringify(out));
})();`);
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PageTests(unittest.TestCase):
    def test_the_quick_words_first_and_what_is_being_done(self) -> None:
        """THE USER, 2026-12-17: what it does in place of "Thinking… 44s"; the quick voice's words till the answer."""
        done = subprocess.run(["node", "-e", QUICK_FIRST, str(WEB / "notes.js")], capture_output=True, text=True,
                              encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertEqual(json.loads(done.stdout), [
            "quick-first:Mostly as files.", "Thinking… 12s", 1, "Searching the web: bean soaking · 12s", "Thinking… 12s",
            "quick-first:Mostly as files.,:The whole answer."])

    def test_over_the_box_till_taken_up_then_in_the_chat_in_order(self) -> None:
        done = subprocess.run(["node", "-e", PAGE, str(WEB / "notes.js")], capture_output=True, text=True,
                              encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [
            False, True, False, 3, None, "",
            "you:What is a quince? | you:and a medlar | agent:Thinking…", "Fern", True, "k6", 0, True,
            "agent:Thinking…"])

    def test_the_box_is_never_held(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertNotIn("|| sideChat.sending) return;", notes)
        self.assertIn('id="side-queue"', (WEB / "notes.html").read_text(encoding="utf-8"))
        words = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        self.assertIn("Queued", words)
        self.assertIn("Take it back", words)


if __name__ == "__main__":
    unittest.main()
