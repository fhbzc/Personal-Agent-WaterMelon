"""THE AGENT ASKS, KEEPING THE SCREEN (agent/screen_control.py ask; the user, 2026-11-29: "如果一定要停，可以给我弹出一个问题
... 我按了回车就继续"; "允许他给多个选择（类似claude的主动询问功能, 也允许我手动输入答案 ... 在有这个按钮期间，鼠标or 键盘取消的都不
生效"; "可以临时开一个panel做这个，就和claude cli一样"; "不需要时间了吧，一直放着就行"; stop "固定按键or鼠标，有一个就行").
Nothing real is moved: the hands and the picture are stand-ins."""
from __future__ import annotations

import json
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent import screen_control as sc
from test_screen_control import Hands, Picture

WEB = support.ROOT / "personalized_agent" / "api" / "web"


class _Hands(Hands):
    def __init__(self):
        super().__init__()
        self.watching = False

    def watch(self, on_taken):
        self.watching = True
        return super().watch(on_taken)

    def unwatch(self):
        self.watching = False
        super().unwatch()


def _control():
    told, shown, hands = [], [], _Hands()
    control = sc.ScreenControl(SimpleNamespace(get=lambda key, default=None: default),
                               said=lambda words: told.append(words), panel=lambda on: None, hands=hands,
                               picture=lambda: Picture(), asked=lambda question: shown.append(question))
    return control, told, shown, hands


def _answer_soon(control, after=0.2, **answer):
    said = {}

    def run():
        ends = time.monotonic() + 5
        while control.asking is None and time.monotonic() < ends:
            time.sleep(0.02)
        time.sleep(after)
        said.update(control.answer(control.asking["id"], **answer))
    threading.Thread(target=run, daemon=True).start()
    return said


QUESTION = {"question": "Make PRIVACY.md in the repository?", "why": "Publish needs a privacy policy link",
            "choices": [{"label": "Make it, public", "means": "I write it and push"},
                        {"label": "Draft first"}, {"label": "Not now"}, {"label": "Four"}, {"label": "Five"}],
            "recommended": 1}


@mock.patch.object(sc, "SAY_PAUSE", 0)
@mock.patch.object(sc, "AFTER_PAUSE", 0)
@mock.patch.object(sc, "AFTER_CHANGE", 0)
@mock.patch.object(sc, "CLICK_SETTLE", 0)
@mock.patch.object(sc, "COUNT_PAUSE", 0)
@mock.patch.object(sc, "ASK_LOOK_SECONDS", 0.02)
@mock.patch("personalized_agent.common.privacy_folders.why_no_picture", lambda config=None: "")
@mock.patch("personalized_agent.platform_layer.input_control.supported", lambda: True)
class AskedKeepingTheScreenTests(unittest.TestCase):
    def test_asked_the_hands_free_meanwhile_a_choice_and_on_again(self) -> None:
        control, told, shown, hands = _control()
        self.assertIn("error", control.ask(QUESTION), "not without the screen")
        control.start("set up the Google client")
        seen = {}

        def while_asking():
            while control.asking is None:
                time.sleep(0.01)
            seen["watching"] = hands.watching
            hands.on_taken()                                # the user types elsewhere meanwhile
            seen["still_on"] = control.on
            seen["state"] = control.state().get("asking")
            seen["agent_refused"] = control.ask(QUESTION)
            control.answer(control.asking["id"], choice=2)
        threading.Thread(target=while_asking, daemon=True).start()
        said = control.ask(QUESTION)
        self.assertEqual((seen["watching"], seen["still_on"]), (False, True), "their hands are theirs while it waits")
        self.assertEqual(seen["state"]["question"], "Make PRIVACY.md in the repository?")
        self.assertEqual(len(seen["state"]["choices"]), sc.ASK_CHOICES, "four at most")
        self.assertEqual(seen["state"]["recommended"], 1)
        self.assertIn("a question is waiting already", seen["agent_refused"]["error"])
        self.assertEqual((said["answer"], said["choice"], said["label"]), ("choice", 2, "Not now"))
        self.assertTrue(said["_pictures"], "the screen after it")
        self.assertIn("click into the window you work in", said["note"])
        self.assertTrue(hands.watching, "watched again after the answer")
        self.assertIsNone(control.asking)
        self.assertEqual((shown[0]["question"], shown[-1]), ("Make PRIVACY.md in the repository?", None))
        self.assertIn("Make PRIVACY.md in the repository?", told)
        self.assertIn("You chose: Not now", told, "the answer a step of the block")
        hands.on_taken()
        self.assertFalse(control.on, "after it, their hand takes the screen back as before")

    def test_a_moment_after_the_press_their_hand_is_let_go_of(self) -> None:
        """The user, 2026-12-04: "我点击中途问题的按钮之后1s内的移动鼠标和键盘不取消屏幕操作模式（容易误触）"."""
        control, _told, _shown, hands = _control()
        control.start("set up the Google client")
        _answer_soon(control, after=0.05, choice=0)
        control.ask(QUESTION)
        self.assertGreater(getattr(hands, "grace_until", 0.0) - time.monotonic(), 0.5, "about a second after the press")
        # A check's Continue lets go the same way.
        control2, _t, _s, hands2 = _control()
        control2.start("check the form")
        _answer_soon(control2, after=0.05, choice=0)
        control2.review("Filled the form", ["Name: Tide"])
        self.assertGreater(getattr(hands2, "grace_until", 0.0), time.monotonic(), "after Continue too")
        # The real watch: in that second a move or a key is nothing, Esc takes it back; after it, any hand does.
        from personalized_agent.platform_layer.input_control import Hands as RealHands
        taken = []
        real = RealHands()
        real._on_taken = lambda: taken.append(1)
        real.grace_until = time.monotonic() + sc.ANSWER_GRACE_SECONDS
        self.assertFalse(real._seen("mouse"))
        self.assertFalse(real._seen("key"))
        self.assertFalse(real.taken.is_set())
        self.assertTrue(real._seen("esc"))
        real.taken.clear()
        real.grace_until = 0.0
        self.assertTrue(real._seen("mouse"))
        self.assertEqual(sc.ANSWER_GRACE_SECONDS, 1.0)

    def test_a_panel_waiting_for_a_press_is_heard(self) -> None:
        """The user, 2026-12-05: "你那个screen操作过程中，需要点击按钮的时候，也有一个音效提醒" - a question and a check
        each sound "needs you" as their panel comes; switched off in Settings (task_sounds), none."""
        played = []
        with mock.patch("personalized_agent.common.sound.play_task_sound",
                        side_effect=lambda kind="done": played.append(kind) or True):
            control, _told, _shown, _hands = _control()
            control.start("publish the app")
            _answer_soon(control, choice=0)
            control.ask(QUESTION)
            _answer_soon(control, choice=0)
            control.review("Filled the form", ["Name: Tide"])
            self.assertEqual(played, ["needs_you", "needs_you"])
            quiet = sc.ScreenControl(SimpleNamespace(get=lambda key, default=None: False if key == "task_sounds" else default),
                                     said=lambda words: None, panel=lambda on: None, hands=_Hands(),
                                     picture=lambda: Picture(), asked=lambda question: None)
            quiet.start("publish the app")
            _answer_soon(quiet, choice=0)
            quiet.ask(QUESTION)
            self.assertEqual(len(played), 2, "switched off: none")

    def test_their_own_words_skip_and_stop(self) -> None:
        control, told, shown, hands = _control()
        control.start("publish the app")
        _answer_soon(control, text="Put it on the society site instead")
        said = control.ask(QUESTION)
        self.assertEqual((said["answer"], said["text"]), ("words", "Put it on the society site instead"))
        _answer_soon(control, skip=True)
        said = control.ask(QUESTION)
        self.assertEqual(said["answer"], "skip")
        self.assertIn("do not do it", said["note"])
        _answer_soon(control, stop=True)
        said = control.ask(QUESTION)
        self.assertTrue(said["stopped"])
        self.assertFalse(control.on)
        self.assertNotIn("_pictures", said)

    def test_no_time_runs_out_and_a_wrong_answer_is_refused(self) -> None:
        control, told, shown, hands = _control()
        control.start("publish the app")
        result = {}
        thread = threading.Thread(target=lambda: result.update(control.ask(QUESTION)), daemon=True)
        thread.start()
        time.sleep(0.4)
        self.assertTrue(thread.is_alive(), "still waiting - no time runs out")
        ident = control.asking["id"]
        self.assertIn("error", control.answer("ask_other", choice=0))
        self.assertIn("no such choice", control.answer(ident, choice=9)["error"])
        self.assertEqual(control.answer(ident, choice=0), {"answered": True})
        self.assertIn("answered already", control.answer(ident, choice=1).get("error", "answered already"))
        thread.join(3)
        self.assertEqual(result["choice"], 0)

    def test_given_back_another_way_while_it_waits(self) -> None:
        control, told, shown, hands = _control()
        control.start("publish the app")
        threading.Thread(target=lambda: (time.sleep(0.2), control.stop("the app closes")), daemon=True).start()
        said = control.ask(QUESTION)
        self.assertTrue(said["stopped"])

    def test_the_rules_ask_rather_than_give_back(self) -> None:
        self.assertIn("ASK WITH screen_ask, the only way", sc.RULES)
        # 2026-12-02: "要注意我正常是不能打字的 他要问得用approve按钮暂停问我"
        self.assertIn("THE USER CANNOT TYPE TO YOU WHILE YOU HAVE THEIR SCREEN", sc.RULES)
        registry = SimpleNamespace(specs=[], add=lambda spec, run: registry.specs.append(spec))
        sc.add_tools(registry, _control()[0])
        spec = next(one for one in registry.specs if one.name == "screen_ask")
        self.assertEqual(spec.input_schema["properties"]["choices"]["maxItems"], sc.ASK_CHOICES)


class TheSidePanelTests(unittest.TestCase):
    def test_answered_on_the_side_panel_alone(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        from personalized_agent.api.errors import ApiError
        from personalized_agent.api.routes import build_routes
        routes = build_routes(agent.app)
        answered = {}
        fake = SimpleNamespace(answer=lambda ident, **k: answered.update(id=ident, **k) or {"answered": True})
        with mock.patch.object(agent.app, "screen_control", fake):
            said = routes[("POST", "/api/side/control/answer")]({"id": "ask_1", "choice": 1})
            self.assertEqual(said, {"answered": True})
            self.assertEqual((answered["id"], answered["choice"], answered["stop"]), ("ask_1", 1, False))
            fake.answer = lambda ident, **k: {"error": "no such question waits"}
            with self.assertRaisesRegex(ApiError, "no such question"):
                routes[("POST", "/api/side/control/answer")]({"id": "ask_2", "stop": True})
        tools = {one.name for one in agent.app.agent.tools.specs}
        self.assertFalse(any("answer" in name and "screen" in name for name in tools), "no tool answers it")

    def test_its_panel_its_keys_and_its_words(self) -> None:
        script = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn("function sideAskDraw(asking)", script)
        self.assertIn('line.addEventListener("control_ask"', script)
        self.assertIn("/api/side/control/answer", script)
        body = script[script.index("function sideAskDraw(asking)"):]
        self.assertIn("if (event.detail === 0) return;", body, "STOP by its button alone, never a key's click")
        self.assertIn('tabindex="-1">', body)
        self.assertIn('if (event.key === "Escape")', body)
        self.assertIn("Date.now() - sideAsk.shownAt < 500", body)
        self.assertNotIn("$$(", body[:body.index("/* THE RED BAR")], "the side panel's page has no $$")
        words = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        for said in ("Your agent paused on your screen and asks", "Stop - give me the screen back", "You chose: {0}",
                     "You answered: {0}", "You skipped this step."):
            self.assertIn(said, words, said)

    def test_the_panel_and_the_red_bar_are_not_hidden_in_the_panels_own_window(self) -> None:
        """2026-11-29: asked "Push to production 要点 Confirm 吗？" and nothing to press - the side panel's own window hides
        every child of its body but those it names, and named neither the question's panel nor the red bar."""
        import re
        styles = (WEB / "styles.css").read_text(encoding="utf-8")
        rules = re.findall(r"(?:html\.notes-solo body|body\.notes-solo) > ((?::not\([^)]*\))+)", styles)
        self.assertEqual(len(rules), 2)
        for kept in rules:
            self.assertIn(":not(#side-control-ask)", kept)
            self.assertIn(":not(#side-control-bar)", kept)
        script = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('panel.id = "side-control-ask";', script)
        self.assertIn('bar.id = "side-control-bar";', script)

    def test_notifications_wait_while_the_agent_has_the_screen(self) -> None:
        """"操控屏幕这个红色的progress bar期间是不是不要弹出其它的notification"."""
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        side = app.notes_conversation()          # the notifications' own (two views, 2026-11-30)

        def cards():
            return [one["content"] for one in app.conversations.messages(side, limit=None)
                    if (one.get("metadata") or {}).get("origin") == "notification"]
        app.screen_control.on = True
        app._side_said_notification({"id": "n_1", "title": "Add a GitHub token", "message": "for Pages",
                                     "metadata": {}})
        self.assertEqual(cards(), [], "held while the agent has the screen")
        app.screen_control.on = False
        app._screen_panel(False)
        self.assertEqual(len(cards()), 1, "said once the screen is given back")
        self.assertIn("Add a GitHub token", cards()[0])
        app._screen_panel(False)
        self.assertEqual(len(cards()), 1, "once")


if __name__ == "__main__":
    unittest.main()
