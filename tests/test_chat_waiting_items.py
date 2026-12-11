"""WHAT WAITS FOR THE USER, FROM THE CHAT - answered on their own words, else ONE CLICK IN ONGOING WORK, with its
structured explanation and its own full chat (the user, 2026-11-24: "这里你应该把这个放到ongong work里，然后变成一个one click
checker, 让我点（或者给我什么操作让我做)"; "ongoing work 要解释清楚context和前因后果，并且我这步的目的和影响（structured
explanation)"; "我在ongoing work 里, 也有一个chat我是可以问的"; "本质上这个explanation也是有full 权限的chat").
Everything here is made up: no real person, project, host or key."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent.work import waiting_items as wi

ROOT = support.ROOT / "personalized_agent"
WEB = ROOT / "api" / "web"
QUESTION = "Is the tide gauge archive copy finished on both lab hosts?"


def _function(source: str, name: str) -> str:
    start = source.index(f"function {name}(")
    depth, at = 0, source.index("{", start)
    for i in range(at, len(source)):
        depth += {"{": 1, "}": -1}.get(source[i], 0)
        if depth == 0:
            return source[start:i + 1]
    raise ValueError(name)


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        from support import TemporaryAgent
        fixture = TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        self.app = fixture.app
        self.items = self.app.ongoing_items
        self.carried = []
        self.app.approvals.carriers["work_question"] = lambda payload: self.carried.append(payload)
        self.runs = {"run_tide": {"unit_name": "Harbour tide study", "instruction": "Move the tide gauge archive to the "
                                  "lab hosts and retire the old access key",
                                  "plan": {"rounds": [{"n": 1, "objective": "copied the archive to host one"},
                                                      {"n": 2, "objective": "copied the archive to host two"}]}}}
        self.app.work.run = lambda ident: self.runs.get(ident)
        self.held = self.app.approvals.hold(
            "work", "work_question", QUESTION,
            {"run": "run_tide", "question": QUESTION, "why": "The old key is removed only once both copies are there.",
             "title": "Harbour tide study", "choices": ["Yes, both done", "Not yet"]},
            why="The old key is removed only once both copies are there.")
        self.key = f"held:{self.held}"
        self.side = self.app.side_conversation()
        # THE COUNT'S CLOCK AND ITS TIMER, the test's own.
        self.now = [1000.0]
        self.items.clock = lambda: self.now[0]
        self.scheduled = []
        self.items.later = lambda seconds, then: self.scheduled.append((seconds, then))

    def _tick(self, seconds):
        self.now[0] += seconds
        due, self.scheduled = self.scheduled, []
        for _seconds, then in due:
            then()

    def _held_lines(self, conversation=None):
        return [one for one in self.app.conversations.messages(conversation or self.side, limit=None)
                if (one.get("metadata") or {}).get("kind") == "held_answer"]

    def _turn(self, words, calls, chat=True, conversation=None):
        from personalized_agent.models.base import ModelResponse, ToolCall
        responses = [ModelResponse(tool_calls=[ToolCall(f"c{n}", wi.TOOL, args)]) for n, args in enumerate(calls)]
        responses.append(ModelResponse(text="Done."))
        with mock.patch.object(self.app.models, "invoke", side_effect=responses):
            return self.app.agent.handle_message(words, conversation or self.side, chat=chat)

    def _status(self) -> str:
        return self.app.db.query_one("SELECT status FROM approvals_held WHERE id = ?", (self.held,))["status"]


class FoundAndAnsweredOnTheirWordsTests(_Base):

    def test_found_by_its_words_and_answered_through_decide_when_they_say_the_answer(self) -> None:
        found, near = self.items.find("tide gauge archive copy")
        self.assertEqual((found or {}).get("key"), self.key, "matched by its words to its key, in code")
        self.assertEqual(near, [])
        listed = self.items.things()
        self.assertEqual(listed[0]["choices"], ["Yes, both done", "Not yet"])
        self.assertTrue(listed[0]["answer_in_words"])
        self._turn("The tide gauge question - answer it: yes, both done.",
                   [{"action": "answer", "about": "tide gauge archive", "answer": "Yes, both done"}])
        # SENT AT ONCE, AS A CLAUDE CLI SESSION TAKES WHAT IS TYPED (the user, 2026-11-30: "我感觉根本不需要这个机制呀。你就和
        # claude cli一样，直接发出去不就得了"): no line of its own, no count, no Stop.
        self.assertEqual([one.get("answer") for one in self.carried], ["Yes, both done"], "as the user's own press")
        self.assertEqual(self._status(), "approved")
        self.assertEqual(self._held_lines(), [], "no line of its own")
        self.assertEqual(self.items.listed(), [], "nothing put in Ongoing work")
        self._tick(10)
        self.assertEqual(len(self.carried), 1, "once")

    def test_sent_at_once_the_agent_told_to_say_so(self) -> None:
        said = self.items.answer({"about": "tide gauge archive", "answer": "Not yet", "_said": "tell it: not yet",
                                  "_here": self.side})
        self.assertTrue(said["answered"])
        self.assertIn("naming the work", said["said_to_you"])
        self.assertEqual([one.get("answer") for one in self.carried], ["Not yet"])
        from personalized_agent.agent.core.agent_core import SYSTEM_PROMPT
        self.assertNotIn("counts 5 seconds", SYSTEM_PROMPT)

    def test_not_their_words_not_answered_and_told_where_it_is(self) -> None:
        """No one-click item any more (the user, 2026-11-30: "ongoing 一键项 ... 整个去掉"): the chat is told where it is
        answered - a chat task's panel, else Questions for you / Approvals."""
        said = self._turn("What is still waiting on me?", [{"action": "answer", "about": "tide gauge archive",
                                                            "answer": "Yes, both done"}])
        self.assertEqual(self.carried, [], "the model's word is not the user's")
        self.assertEqual(self._status(), "open")
        result = json.dumps(said.get("tool_calls") or [], ensure_ascii=False, default=str)
        self.assertIn("where they answer it: a task asked in the chat - in its own panel", result)
        self.assertNotIn("Ongoing work", result)
        self.assertEqual(self.items.listed(), [], "nothing made")
        told = [one for one in self.app.conversations.messages(self.side, limit=None)
                if (one.get("metadata") or {}).get("kind") == "ongoing_item"]
        self.assertEqual(told, [])
        # Answered where it is - the approvals' decide - the work goes on.
        self.app.approvals.decide(self.key, True, "Not yet")
        self.assertEqual(self.carried[0]["answer"], "Not yet")

    def test_never_outside_the_users_own_chat_and_never_the_models_own_said(self) -> None:
        self._turn("The tide gauge question - answer it: yes, both done.",
                   [{"action": "answer", "about": "tide gauge archive", "answer": "Yes, both done"}], chat=False)
        self._turn("Hello", [{"action": "answer", "about": "tide gauge archive", "answer": "Yes, both done",
                              "_said": "answer it: yes, both done"}])
        self._tick(10)
        self.assertEqual(self.carried, [], "not a chat with the user / the turn's own words are the core's, never the "
                                           "model's")
        self.assertEqual(self._held_lines(), [])

    def test_the_users_words_check(self) -> None:
        thing = {"title": QUESTION, "choices": ["Yes, both done", "Not yet"]}
        self.assertTrue(wi.user_says_it("Approve it", thing, True))
        self.assertTrue(wi.user_says_it("批准吧", thing, True))
        self.assertTrue(wi.user_says_it("拒绝", thing, False))
        self.assertTrue(wi.user_says_it("Tell it: not yet", thing, True, "Not yet"))
        self.assertTrue(wi.user_says_it("好的", thing, True, "", "Shall I answer the tide gauge archive copy question?"))
        self.assertFalse(wi.user_says_it("What is still waiting on me?", thing, True, "Yes, both done"))
        self.assertFalse(wi.user_says_it("", thing, True, "Yes"))
        self.assertFalse(wi.user_says_it("approve it", thing, False), "a yes word is no no")

    def test_an_action_only_their_click_approves_is_never_answered_here(self) -> None:
        request = self.app.action_requests.request("delete", "Remove the old key from both lab hosts",
                                                   "The tide gauge archive moved", "Lets the work remove it once",
                                                   run="run_tide")
        said = self.items.answer({"about": "remove the old key", "_said": "approve it, remove the old key", "_here": ""})
        self.assertFalse(said["answered"])
        self.assertEqual(self.app.action_requests.get(request["id"])["status"], "pending", "only their click")
        self.assertNotIn("item", said, "no one-click item")
        self.assertIn("Approvals, in the Work drawer", said["said"])

    def test_none_singled_out_is_never_cannot_match_the_key(self) -> None:
        said = self.items.answer({"about": "the ferry timetable", "_said": "approve it"})
        self.assertNotIn("cannot match", json.dumps(said).lower())
        self.assertIn("never ask the user for a key", said["error"])
        self.assertEqual(said["nearest"][0]["key"], self.key)


class OneClickItemsTests(_Base):

    def test_a_steps_item_with_done_tells_the_work(self) -> None:
        said = self.items.put({"about": "tide gauge archive", "title": "Remove the old key on both hosts",
                               "does": "removes the old key from authorized_keys on both hosts - it no longer logs in",
                               "steps": [{"do": "On host one, remove its line", "command": "sed -i '/old-key/d' "
                                          "~/.ssh/authorized_keys"},
                                         {"do": "Do the same on host two"}], "_here": self.side})
        item = self.items.one(said["item"])
        self.assertEqual(item["kind"], "steps")
        self.assertEqual(item["button"], {"route": "done", "label": "Done"})
        self.assertEqual(item["steps"][0]["command"], "sed -i '/old-key/d' ~/.ssh/authorized_keys")
        self.assertEqual(self.items.done(item["id"])["done"], True)
        self.assertIn("The user did it themselves: Remove the old key on both hosts", self.carried[0]["answer"])
        self.assertIn("sed -i '/old-key/d'", self.carried[0]["answer"])
        self.assertEqual(self.items.one(item["id"])["state"], "done")
        self.assertTrue(self.items.done(item["id"])["already"], "once")

    def test_the_explanation_has_its_five_parts_from_the_records(self) -> None:
        said = self.items.put({"key": self.key, "purpose": ["The old key goes only once both copies are safe"],
                               "effect": ["The old key no longer logs in"], "background": ["Asked: retire the old key"]})
        explained = self.items.one(said["item"])["explained"]
        self.assertEqual([part["label"] for part in explained["parts"]],
                         ["Background", "Where it stands now", "What you do", "Its purpose", "Its effect"])
        text = json.dumps(explained, ensure_ascii=False)
        for fact in ("Harbour tide study", "copied the archive to host two", "Move the tide gauge archive",
                     "The old key is removed only once both copies are there.", "Yes, both done / Not yet",
                     "The old key goes only once both copies are safe", "The old key no longer logs in",
                     "the work waits; unanswered, it counts as a weak no"):
            self.assertIn(fact, text)
        self.assertEqual(explained["headline"], QUESTION)

    def test_the_ongoing_list_returns_the_item_with_its_button_and_a_work_its_explanation(self) -> None:
        from personalized_agent.api.routes import build_routes
        from personalized_agent.api.server import Request
        from personalized_agent.api.errors import ApiError
        said = self.items.put({"key": self.key})            # one left from before
        routes = build_routes(self.app)
        listed = routes[("GET", "/api/work/ongoing")]({})
        self.assertEqual(listed["items"], [], "none listed any more (2026-11-30: \"整个去掉\")")
        with self.assertRaises(ApiError):
            routes[("GET", "/api/work/ongoing/one")](Request("GET", "/", {"id": [said["item"]]}, {}, {}))
        # A work from the chat: its explanation in the same five-part shape.
        works = self.app.chat_work
        explained = works.explained({"title": "Kelp survey", "state": "waiting", "why": "your answer: which month",
                                     "asked": "Write up the kelp survey", "project": "Tide pool census", "steps": 2,
                                     "rounds": [{"what": "read the dive log"}, {"what": "drafted the summary"}]})
        self.assertEqual([part["label"] for part in explained["parts"]],
                         ["Background", "Where it stands now", "What you do", "Its purpose", "Its effect"])
        self.assertIn("your answer: which month", json.dumps(explained))

    def test_the_chats_instruction_and_the_tool_say_both_rules(self) -> None:
        from personalized_agent.agent.core.agent_core import SYSTEM_PROMPT
        self.assertIn("never ask them for its key, never say you cannot match one", SYSTEM_PROMPT)
        self.assertIn("When\ntheir message HERE asks you to approve or answer it, or says the answer", SYSTEM_PROMPT)
        self.assertNotIn("Ongoing work", SYSTEM_PROMPT)
        self.assertIn("a task asked in the chat -\nin its own panel", SYSTEM_PROMPT)
        spec = next(one for one in self.app.agent.tools.specs if one.name == wi.TOOL)
        self.assertIn("ONLY when the user's message in this turn asks you to approve or answer it", spec.description)
        self.assertNotIn("put_in_ongoing", spec.description)
        self.assertEqual(spec.input_schema["properties"]["action"]["enum"], ["list", "answer"])


class TheItemsOwnChatTests(_Base):

    def test_its_thread_keyed_to_it_through_the_main_chats_turn_with_its_context(self) -> None:
        said = self.items.put({"key": self.key, "title": "Tide gauge question"})
        sent = []
        self.app.two_speed = SimpleNamespace(on=True, send=lambda *a, **k: sent.append((a, k)) or {
            "answer": "", "turn": "t1", "conversation_id": a[1]})
        first = self.items.chat(said["item"], "What does this change?")
        again = self.items.chat(said["item"], "And if I wait?")
        self.assertEqual(first["thread"], again["thread"], "one thread for the item")
        (args, kwargs), _ = sent
        self.assertEqual(args[:2], ("What does this change?", first["thread"]))
        self.assertTrue(kwargs["visual"], "as the side panel's own chat")
        contexts = [one for one in self.app.conversations.messages(first["thread"], limit=None)
                    if (one.get("metadata") or {}).get("kind") == "ongoing_context"]
        self.assertEqual(len(contexts), 1, "put in once while it is the same")
        self.assertIn("Tide gauge question", contexts[0]["content"])
        self.assertIn(self.key, contexts[0]["content"])
        self.assertIn("Harbour tide study", contexts[0]["content"])

    def test_the_item_chat_has_the_main_chats_tools_and_its_context(self) -> None:
        from personalized_agent.models.base import ModelResponse
        said = self.items.put({"key": self.key, "title": "Tide gauge question"})
        seen = []

        def invoke(request, *a, **k):
            seen.append(request)
            return ModelResponse(text="It lets the work go on.")
        # The two speeds' full turn: the agent's own handle_message, chat=True (agent/two_speed.py _full_turn).
        self.app.two_speed = SimpleNamespace(on=False, send=lambda text, conversation, *a, **k: {
            **self.app.agent.handle_message(text, conversation, chat=True), "turn": ""})
        with mock.patch.object(self.app.models, "invoke", side_effect=invoke):
            self.items.chat(said["item"], "What does this change?")
            self.app.agent.handle_message("Hello", self.side, chat=True)
        item_tools, main_tools = ([one.name for one in request.tools] for request in (seen[0], seen[-1]))
        self.assertEqual(sorted(item_tools), sorted(main_tools), "a full chat: every tool of the main chat")
        self.assertIn("screen_control_start", item_tools)
        given = json.dumps(seen[0].messages, ensure_ascii=False, default=str)
        self.assertIn("THIS CHAT IS ABOUT ONE THING IN THE USER'S ONGOING WORK", given)
        self.assertIn("Tide gauge question", given)
        # Kept, and given back when its panel opens again.
        self.assertEqual([one["role"] for one in self.items.one(said["item"])["chat"]], ["user", "assistant"])

    def test_the_route(self) -> None:
        from personalized_agent.api.routes import build_routes
        from personalized_agent.api.server import ApiError
        said = self.items.put({"key": self.key})
        self.app.two_speed = SimpleNamespace(on=True, send=lambda *a, **k: {"answer": "Fine.", "turn": ""})
        routes = build_routes(self.app)
        ask = SimpleNamespace(require=lambda key: {"ref": said["item"]}[key],
                              get=lambda key, default=None: {"message": "Why?"}.get(key, default))
        self.assertIn("thread", routes[("POST", "/api/work/ongoing/chat")](ask))
        gone = SimpleNamespace(require=lambda key: "oc_none", get=lambda key, default=None: "Why?")
        with self.assertRaises(ApiError):
            routes[("POST", "/api/work/ongoing/chat")](gone)


@unittest.skipUnless(shutil.which("node"), "node is not here")
class TheDrawerDrawsItTests(unittest.TestCase):

    def test_a_one_click_items_button_steps_explanation_and_chat(self) -> None:
        source = (WEB / "notes.js").read_text(encoding="utf-8")
        script = ("const escapeHtml=(s)=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/\"/g,'&quot;');"
                  "const sideWords=(s)=>s;const notesAt=(s)=>'at '+s;const linkify=(s)=>s;"
                  "const SIDE_ONGOING_CLICK_STATES=" + json.dumps({"waiting": "Waiting for you", "done": "Done"}) + ";"
                  + "".join(_function(source, name) for name in (
                      "sideChatAboutHtml", "sideOngoingButtonsHtml", "sideOngoingStepsHtml", "sideOngoingExplainedHtml",
                      "sideOngoingChatHtml",
                      "sideOngoingClickHtml", "sideOngoingClickOneHtml"))
                  + "const explained={headline:'Tide gauge',parts:[{label:'Background',points:[{head:'Project',text:'Harbour'}]},"
                    "{label:'Its effect',points:[{head:'When done',text:'the old key no longer logs in'}]}]};"
                    "process.stdout.write(sideOngoingClickOneHtml({id:'oc_1',title:'Tide gauge',state:'waiting',kind:'button',"
                    "does:'lets the work go on',explained,button:{route:'approvals',key:'held:ap_1',yes:'Answer',no:'Skip it',"
                    "answer:true,choices:['Yes, both done']},chat:[{role:'user',text:'Why?'},{role:'assistant',text:'Because.'}]}));"
                    "process.stdout.write('|'+sideOngoingClickHtml({id:'oc_2',title:'Remove the key',state:'waiting',kind:'steps',"
                    "steps:[{do:'On host one',command:'sed -i /old/d keys'},{do:'On host two'}],button:{route:'done'}}));"
                    "process.stdout.write('|'+sideOngoingButtonsHtml({id:'oc_3',kind:'button',button:{route:'action',id:'areq_1'}}));")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        panel, steps, action = done.stdout.split("|")
        self.assertIn('data-ongoing-press="oc_1"', panel)
        self.assertIn('data-key="held:ap_1" data-text="Yes, both done"', panel)
        self.assertNotIn('data-answer-box="1"', panel, "in words: Chat about this (2026-11-28)")
        self.assertIn("Skip it", panel)
        self.assertIn("<h4 class=\"chat-message\">Background</h4>", panel)
        self.assertIn("<b>When done</b> the old key no longer logs in", panel)
        self.assertIn('side-chat-about', panel)
        self.assertIn('&quot;kind&quot;:&quot;ongoing&quot;,&quot;ref&quot;:&quot;oc_1&quot;', panel)
        self.assertIn(">Because.</div>", panel, "its chat kept, drawn again")
        self.assertIn('data-ongoing-open="oc_2"', steps)
        self.assertIn("<code class=\"chat-message\">sed -i /old/d keys</code>", steps)
        self.assertIn('data-copy="sed -i /old/d keys"', steps)
        self.assertIn('data-route="done"', steps)
        self.assertIn('data-route="action"', action)
        self.assertIn('data-request="areq_1"', action)

    def test_the_countdown_its_stop_and_esc(self) -> None:
        source = (WEB / "notes.js").read_text(encoding="utf-8")
        script = ("const escapeHtml=(s)=>String(s);const sideWords=(s)=>s;const stopped=[];"
                  "const sideHeldStop=(ids)=>stopped.push(...ids);"
                  "const boxes=[{dataset:{heldId:'hold_1'}}];"
                  "const document={querySelectorAll:(q)=>q.includes('data-running=\"1\"')?boxes:[]};"
                  + _function(source, "sideHeldCountdownHtml") + _function(source, "sideHeldLeft")
                  + _function(source, "sideHeldEsc")
                  + "const held={id:'hold_1',due:100,status:'pending'};"
                    "process.stdout.write(sideHeldCountdownHtml(held,sideHeldLeft(held,95000)));"
                    "process.stdout.write('|'+sideHeldLeft(held,97500)+','+sideHeldLeft(held,101000));"
                    "let prevented=0;sideHeldEsc({key:'a',preventDefault(){prevented++},stopPropagation(){}});"
                    "sideHeldEsc({key:'Escape',preventDefault(){prevented++},stopPropagation(){}});"
                    "process.stdout.write('|'+stopped.join(',')+','+prevented);")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        drawn, left, esc = done.stdout.split("|")
        self.assertIn('<span class="side-held-count" aria-live="polite">5</span>', drawn)
        self.assertIn('data-held-stop="hold_1"', drawn)
        self.assertIn(">Stop</button>", drawn)
        self.assertEqual(left, "3,0")
        self.assertEqual(esc, "hold_1,1", "Esc stops what counts, at once; another key does nothing")
        self.assertIn('api.post("/api/work/ongoing/stop", { id })', source)
        self.assertIn('document.addEventListener("keydown", sideHeldEsc, true);', source)
        self.assertIn("if (one.role === \"assistant\" && meta.held_answer) sideHeldCountdown(line, meta.held_answer);",
                      source)

    def test_the_list_and_the_press_go_where_they_should(self) -> None:
        source = (WEB / "notes.js").read_text(encoding="utf-8")
        listed = _function(source, "sideOngoingList")
        self.assertIn("one.one_click ? sideOngoingClickHtml(one) : sideOngoingItemHtml(one)", listed)
        self.assertIn('api.post("/api/approvals/decide", { key: press.dataset.key || "", yes, text })', source)
        self.assertIn('/api/action-requests/${encodeURIComponent(press.dataset.request || "")}/${yes ? "approve" : "decline"}',
                      source)
        self.assertIn('api.post("/api/work/ongoing/done", { id })', source)
        self.assertIn('api.post("/api/work/ongoing/chat", { ref: form.dataset.ongoingRef || "", message: text })', source)
        opened = _function(source, "sideOngoingOpen")
        self.assertIn("sideOngoingClickOneHtml(one)", opened)
        self.assertIn("sideOngoingChatHtml(one.id, one.chat)", opened)
        self.assertIn("sideOngoingExplainedHtml(one.explained)", opened)


if __name__ == "__main__":
    unittest.main()
