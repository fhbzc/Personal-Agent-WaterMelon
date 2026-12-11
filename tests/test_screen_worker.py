"""THE SCREEN, CHEAPER AND IN FEWER STEPS (the user, 2026-12-02: "屏幕模式用精简调用 ... 可以的"; "屏幕模式不带完整聊天历史 ...
可以的"; "规则只写一份"; "减少步数 ... 可以的"; the extension's fill checked by the user - "30s没操作就自动continue",
"从我不动开始计时，我动一下又重置。30-20s不显示在屏幕上 只计时 20s一下在approve next step的位置有刷新的倒计时"; "要注意我正常
是不能打字的 他要问得用approve按钮暂停问我"; "不可用就退出呗 ... 不能用同一张卡").

Nothing real is moved or read: the hands, the picture, the window in front and the model are stand-ins."""
from __future__ import annotations

import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent import screen_control as sc
from personalized_agent.agent import screen_worker as sw
from personalized_agent.models.base import ModelResponse, ToolCall, ToolSpec
from test_screen_control import Hands, Picture


def _control(front=None, read_front=None):
    told, hands = [], Hands()
    control = sc.ScreenControl(SimpleNamespace(get=lambda key, default=None: default),
                               said=lambda words: told.append(words), panel=lambda on: None, hands=hands,
                               picture=lambda: Picture(), front_key=front, read_front=read_front)
    return control, told, hands


PATCHES = [mock.patch.object(sc, name, 0) for name in ("SAY_PAUSE", "AFTER_PAUSE", "AFTER_CHANGE", "CLICK_SETTLE",
                                                         "COUNT_PAUSE", "BETWEEN_PAUSE")] + [
    mock.patch("personalized_agent.common.privacy_folders.why_no_picture", lambda config=None: ""),
    mock.patch("personalized_agent.platform_layer.input_control.supported", lambda: True)]


class _Patched(unittest.TestCase):
    def setUp(self) -> None:
        for one in PATCHES:
            one.start()
            self.addCleanup(one.stop)


class FewerStepsTests(_Patched):

    def test_enter_as_the_last_of_several_only_in_the_same_window(self) -> None:
        window = {"now": "w1"}
        control, told, hands = _control(front=lambda: window["now"])
        control.start("run a command")
        done = control.act({"say": "Running it.", "steps": [{"action": "type", "text": "dir"},
                                                           {"action": "keys", "keys": ["enter"]}]})
        self.assertTrue(done["done"])
        self.assertEqual(hands.done[-2:], [("type", "dir"), ("keys", ("enter",))])
        # in the middle: never
        before = len(hands.done)
        middle = control.act({"say": "x", "steps": [{"action": "keys", "keys": ["enter"]}, {"action": "type", "text": "a"}]})
        self.assertIn("only the LAST", middle["error"])
        self.assertEqual(len(hands.done), before)
        # another window came in front meanwhile: Enter not pressed
        real_type = hands.type
        hands.type = lambda text: (real_type(text), window.update(now="w2"))[0]
        moved = control.act({"say": "Typing.", "steps": [{"action": "type", "text": "cls"},
                                                          {"action": "keys", "keys": ["enter"]}]})
        self.assertIn("Enter was NOT pressed", moved["error"])
        self.assertEqual(hands.done[-1], ("type", "cls"))

    def test_enter_last_never_where_the_window_cannot_be_seen(self) -> None:
        control, told, hands = _control(front=None)
        control.start("run a command")
        said = control.act({"say": "x", "steps": [{"action": "type", "text": "a"}, {"action": "keys", "keys": ["enter"]}]})
        self.assertIn("a step of its own", said["error"])

    @mock.patch.object(sc, "WAIT_UNTIL_LOOK", 0.01)
    def test_waited_for_by_reading_not_by_a_look(self) -> None:
        reads = {"n": 0}

        def read_front():
            reads["n"] += 1
            return {"title": "Console", "text": "Loading..." if reads["n"] < 3 else "Clients list"}
        control, told, hands = _control(front=lambda: "w", read_front=read_front)
        control.start("open the clients")
        pictured = []
        real_look = control.look
        control.look = lambda: pictured.append(1) or real_look()
        came = control.act({"say": "Opening it.", "steps": [
            {"action": "click", "x": 10, "y": 10}, {"action": "wait_until", "text": "clients list", "seconds": 5}]})
        self.assertTrue(came["done"])
        self.assertIn("there after", came["waited"])
        self.assertEqual(len(pictured), 1, "one picture, after the wait")
        gone = control.act({"say": "x", "action": "wait_until", "text": "Loading", "gone": True, "seconds": 2})
        self.assertTrue(gone["done"])
        # never came: the actions after it are not done
        before = len(hands.done)
        late = control.act({"say": "x", "steps": [{"action": "wait_until", "text": "never there", "seconds": 1},
                                                  {"action": "type", "text": "x"}]})
        self.assertFalse(late["done"])
        self.assertIn("did not come in time", late["note"])
        self.assertEqual(len(hands.done), before)
        self.assertEqual(sc.STEPS_MOST, 20)

    def test_several_elements_in_one_step(self) -> None:
        control, told, hands = _control()
        control.start("fill the table")
        done = []
        control._element_one = lambda said, say_it=True: (done.append((said["element"], say_it)),
                                                          {"done": True, "changed": f"{said['element']} changed"})[1]
        out = control.element_act({"say": "Filling the row.", "steps": [
            {"element": "e1", "action": "replace", "text": "a"}, {"element": "e2", "action": "replace", "text": "b",
                                                                   "then_keys": ["enter"]}]})
        self.assertEqual(done, [("e1", True), ("e2", False)], "said once")
        self.assertEqual(out["steps_done"], "2 of 2")
        self.assertIn("e1 changed", out["changed"])
        refused = control.element_act({"say": "x", "steps": [{"element": "e1", "then_keys": ["enter"]}, {"element": "e2"}]})
        self.assertIn("only on the last", refused["error"])


class TheUserChecksWhatWasFilledTests(_Patched):

    def _reviewing(self, control):
        ends = time.monotonic() + 5
        while control.asking is None and time.monotonic() < ends:
            time.sleep(0.01)
        return control.asking

    @mock.patch.object(sc, "REVIEW_IDLE", 1)
    def test_goes_on_by_itself_once_left_alone_each_move_counts_again(self) -> None:
        control, told, hands = _control()
        control.start("fill the form")
        moving = {"until": time.monotonic() + 0.8}

        def moves():
            while time.monotonic() < moving["until"]:
                hands.last_touch = time.monotonic()
                time.sleep(0.05)
        threading.Thread(target=moves, daemon=True).start()
        began = time.monotonic()
        said = control.review("Filled 3 boxes", ["Unsure - check it: Phone"])
        took = time.monotonic() - began
        self.assertGreaterEqual(took, 1.7, "the count begins again at each move")
        self.assertIn("went on by itself", said["reviewed"])
        self.assertTrue(control.on, "never taken back by their moves")
        self.assertFalse(hands.counting_only, "watched again as before")

    def test_continue_and_stop_and_its_count(self) -> None:
        control, told, hands = _control()
        control.start("fill the form")
        got = {}

        def press():
            asking = self._reviewing(control)
            got["asking"] = dict(asking)
            got["counting"] = hands.counting_only
            control.answer(asking["id"], choice=0)
        threading.Thread(target=press, daemon=True).start()
        said = control.review("Filled 2 boxes")
        self.assertEqual(said["reviewed"], "they pressed Continue")
        self.assertTrue(got["asking"]["review"])
        self.assertEqual((got["asking"]["idle"], got["asking"]["shown_from"]), (30, 20))
        self.assertLessEqual(got["asking"]["left"], 30)
        self.assertTrue(got["counting"], "their hands only counted while they check")

        def stop():
            control.answer(self._reviewing(control)["id"], stop=True)
        threading.Thread(target=stop, daemon=True).start()
        self.assertTrue(control.review("Filled 2 boxes")["stopped"])
        self.assertFalse(control.on)

    def test_the_hands_only_counted(self) -> None:
        from personalized_agent.platform_layer.input_control import Hands as RealHands
        hands = RealHands()
        taken = []
        hands._on_taken = lambda: taken.append(1)
        hands.counting_only = True
        self.assertFalse(hands._seen("mouse"))
        self.assertFalse(hands.taken.is_set())
        self.assertGreater(hands.last_touch, 0)


class _Registry:
    def __init__(self, outcomes):
        self.outcomes, self.called = outcomes, []
        names = [*sw.TOOLS, "assign_work", "society_send"]
        self.specs = [ToolSpec(name, f"{name} does it", {"type": "object", "properties": {}}) for name in names]

    def call(self, name, arguments):
        self.called.append((name, arguments))
        return self.outcomes.get(name, {"done": True})


class TheWorkerTests(_Patched):

    def _worker(self, responses, outcomes=None):
        control, told, hands = _control()
        control.start("fill the form")
        registry = _Registry(outcomes or {})
        manager = SimpleNamespace(invoke=mock.Mock(side_effect=responses))
        worker = sw.ScreenWorker(control, registry, lambda: manager, recent=lambda: [
            {"role": "user", "content": "Put the drafts in Gmail"}], extension=lambda: "\n[THE BROWSER EXTENSION - x]")
        return worker, control, registry, manager

    def test_lean_its_own_tools_the_rules_once_its_report(self) -> None:
        worker, control, registry, manager = self._worker([
            ModelResponse(tool_calls=[ToolCall("a", "screen_act", {"say": "Clicking.", "action": "click", "x": 1, "y": 1})]),
            ModelResponse(tool_calls=[ToolCall("b", "screen_control_stop", {"why": "done"})]),
            ModelResponse(text="Both drafts are in Gmail.")])
        registry.call = lambda name, arguments: (registry.called.append((name, arguments)),
                                                 control.stop("done") if name == "screen_control_stop" else {"done": True})[1]
        out = worker.run("Open Gmail, paste the two drafts.", "put the drafts in Gmail", {"started": True})
        self.assertEqual(out["report"], "Both drafts are in Gmail.")
        self.assertTrue(out["done"])
        request = manager.invoke.call_args_list[0].args[0]
        self.assertEqual(request.task, "screen_steps")
        self.assertEqual({spec.name for spec in request.tools}, set(sw.TOOLS))
        self.assertEqual(request.system.count(sc.RULES[:80]), 1, "the rules once")
        self.assertIn("Open Gmail, paste the two drafts.", request.messages[0]["content"])
        self.assertIn("Put the drafts in Gmail", request.messages[0]["content"], "the chat's last messages")
        self.assertEqual(out["steps_said"], ["Clicking."])
        from personalized_agent.models.providers.claude_code_provider import LEAN_WITH_ITS_TOOLS
        from personalized_agent.common.modules import module_of
        from personalized_agent.models.usage_budget import FOREGROUND
        self.assertIn("screen_steps", LEAN_WITH_ITS_TOOLS)
        self.assertEqual(module_of("screen_steps"), "manual_chat")
        self.assertIn("screen_steps", FOREGROUND)

    def test_what_the_extension_filled_checked_then_read_again(self) -> None:
        worker, control, registry, manager = self._worker([], {
            "fill_web_form": {"filled": 3, "missing": ["Fax"], "unsure": ["Phone"]},
            "read_web_form": {"fields": [{"label": "Phone", "value": "555"}]}})
        control.review = mock.Mock(return_value={"reviewed": "they pressed Continue"})
        out = worker.run_tool("fill_web_form", {"parts": [{"field": "Phone", "text": "554"}]})
        what, lines = control.review.call_args.args
        self.assertIn("3", what)
        self.assertIn("Missing: Fax", lines)
        self.assertIn("Unsure - check it: Phone", lines)
        self.assertEqual(out["form_now"]["fields"][0]["value"], "555")
        self.assertIn("keep theirs", out["form_note"])
        self.assertEqual(worker.run_tool("assign_work", {}), {"error": "assign_work is not one of the screen worker's tools"})

    def test_the_model_gone_it_stops_and_gives_the_screen_back(self) -> None:
        from personalized_agent.models.manager import ModelUnavailable
        gone = ModelUnavailable(SimpleNamespace(label="Claude"), SimpleNamespace(reason="no tokens left",
                                                                                 state=SimpleNamespace(value="x")))
        worker, control, registry, manager = self._worker([
            ModelResponse(tool_calls=[ToolCall("a", "screen_act", {"say": "Clicking.", "action": "click"})]), gone])
        out = worker.run("Do it.", "do it", {"started": True})
        self.assertFalse(control.on, "given back")
        self.assertIn("could not go on", out["trouble"])
        self.assertFalse(out["done"])
        self.assertIn("Clicking.", out["report"], "what it did, said")
        self.assertEqual(manager.invoke.call_count, 2, "never carried on")

    def test_no_brief_no_card_the_brief_kept_on_its_card(self) -> None:
        control, told, hands = _control()
        kept = {}
        control.worker = lambda brief, why, first: {"report": f"did: {brief}"}
        control.brief_of = lambda card: kept.get(card, "")
        control.keep_brief = lambda card, brief: kept.update({card: brief})
        refused = control.start_and_work({"why": "fill the form"})
        self.assertIn("brief:", refused["error"])
        self.assertFalse(control.on)
        control.approve = lambda why, card="": {"approved": True, "card": "areq_1", "for": why}
        out = control.start_and_work({"why": "fill the form", "brief": "Fill name and phone."})
        self.assertEqual(out, {"report": "did: Fill name and phone."})
        self.assertEqual(kept, {"areq_1": "Fill name and phone."})
        control.stop()
        again = control.start_and_work({"why": "fill the form", "card": "areq_1"})
        self.assertEqual(again, {"report": "did: Fill name and phone."}, "a card approved later: from its brief")


class InTheAppTests(unittest.TestCase):

    def test_the_chat_without_the_screens_steps_a_card_approved_later_done_from_its_brief(self) -> None:
        from support import TemporaryAgent
        fixture = TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        app = fixture.app
        self.assertIn("screen_act", app.agent.withheld_always)
        self.assertNotIn("screen_control_start", app.agent.withheld_always)
        self.assertIs(app.screen_control.worker.__self__, app.screen_worker)
        conversation = app._screen_conversation() or app.conversations.ensure(None)
        with mock.patch.object(app.screen_control, "start_and_work",
                               return_value={"report": "Both drafts are in Gmail.", "done": True}):
            said = app._screen_done_directly("areq_x", conversation)
        self.assertEqual(said["answer"], "Both drafts are in Gmail.")
        kept = app.conversations.messages(conversation, limit=None)[-1]
        self.assertEqual((kept["role"], kept["content"]), ("assistant", "Both drafts are in Gmail."))

    def test_a_card_approved_later_with_a_brief_is_done_without_the_chats_call(self) -> None:
        from support import TemporaryAgent
        fixture = TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        app = fixture.app
        store = app.action_requests
        card = store.request("screen", "Use your screen: put the drafts in Gmail", "put the drafts in Gmail", "x",
                             fingerprint_of="screen|conv|drafts", about={"conversation": "conv"})
        store.add_asks(card["id"], conversation="conv", chat_told_once_approved=True, brief="Open Gmail; paste both.")
        store.answer_by_click(card["id"], True)
        sent = []
        app.two_speed.send = lambda text, conversation, **more: sent.append(more) or {}
        app._screen_approved_later({"id": card["id"]})
        ends = time.monotonic() + 5
        while not sent and time.monotonic() < ends:
            time.sleep(0.02)
        self.assertTrue(callable(sent[0]["direct"]), "done from its brief")
        self.assertEqual(sent[0]["origin"], "screen_approved")
        # the turn taken by it: the full agent never asked
        app.two_speed.agent.handle_message = mock.Mock(side_effect=AssertionError("the chat's own call"))
        job = {"turn": "t1", "text": "x", "ids": [], "reply": "", "began": time.monotonic(), "control": None,
               "attachments": [], "mentions": [], "on_done": None, "front": "", "seen": None, "offer": None,
               "direct": lambda conversation: {"answer": "Done.", "message_id": "m1"}}
        app.two_speed._full_turn("conv", [job])
        self.assertEqual(app.two_speed._turns["t1"]["answer"], "Done.")


if __name__ == "__main__":
    unittest.main()
