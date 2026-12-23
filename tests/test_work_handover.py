"""A CALL HANDED OVER BEFORE IT GROWS LONG (the user, 2026-10-28): past
CALL_MOST_STEPS tool steps or CALL_MOST_MINUTES minutes of the model's own,
the quick agent writes a handover note, and a fresh call goes on from it -
the brief and the note (ALONE_HANDED_OVER). Natively called tools are
counted and stopped the same way. (The builder's handovers within a round,
and a round cut off going on from its note, went with the thorough way,
2026-12-16: "thorough 可以都删掉"; the quick way's are tested here.)"""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest import mock

from test_work_runs import _TwoAgents
from test_work_versions import _RunsBase

from personalized_agent.agent.work import runner as runner_module

NOTE = {"card": "", "done": ["notes.md begun"], "next": ["finish the greeting in notes.md"],
        "files": ["notes.md - the greeting, half written"], "problems": [],
        "checks": ["read notes.md: it says hel"]}


def _turn_call(request):
    """A call of the quick agent's turns - not its questions before it starts, nor its README."""
    last = request.messages[-1]["content"]
    said = last if isinstance(last, str) else json.dumps(last)
    return ("on your own" in (request.system or "") and "WRITE THE README" not in said
            and "BEFORE YOU START THIS WORK" not in said)


class _LongWorker(_TwoAgents):
    """A quick agent that would go on calling tools: its call writes until
    it is asked for its note - a call that goes on from a note says it is
    done after `then` tools."""

    def __init__(self, then=2, **kwargs):
        super().__init__(**kwargs)
        self.then = then
        self.notes_asked = 0
        self.firsts = []

    def invoke(self, request, role=""):
        from personalized_agent.models.base import ToolCall
        if not _turn_call(request):
            return super().invoke(request, role)
        first = request.messages[0]["content"]
        first = first if isinstance(first, str) else json.dumps(first)
        last = request.messages[-1]["content"]
        said = last if isinstance(last, str) else json.dumps(last)
        self.asked.append(request)
        if len(request.messages) == 1:
            self.firsts.append(first)
        if "THIS CALL HAS GONE ON LONG ENOUGH" in said:
            self.notes_asked += 1
            self.assertNoTools(request)
            return self._reply(json.dumps({"handover": NOTE}))
        tools_so_far = sum(1 for one in request.messages if one["role"] == "assistant")
        if "GOES ON FROM AN EARLIER CALL" in first and tools_so_far >= self.then:
            return self._reply(json.dumps({"done": True, "report": "wrote notes.md"}))
        return self._reply("", [ToolCall(id=f"c{tools_so_far}", name="write_file",
                                         arguments={"path": "notes.md", "content": "hello"})])

    @staticmethod
    def assertNoTools(request):
        assert not request.tools, "the note is asked for with no tools"


def _handed(run):
    return [one for one in run["log"] if one.get("what") == "call handed over"]


class AtItsCapACallHandsOverTests(_RunsBase):

    def _capped(self, steps=3, handovers=None):
        patches = [mock.patch.object(runner_module, "CALL_MOST_STEPS", steps)]
        if handovers is not None:
            patches.append(mock.patch.object(runner_module, "ALONE_HANDOVERS_MOST", handovers))
        for one in patches:
            one.start()
            self.addCleanup(one.stop)

    def test_the_note_asked_for_and_a_fresh_call_goes_on_from_it(self) -> None:
        self._capped(steps=3)
        models = _LongWorker()
        run, folder = self._run(models)
        self.assertEqual(run["status"], "done", run["log"][-6:])
        self.assertEqual(models.notes_asked, 1)
        handed = _handed(run)
        self.assertEqual(len(handed), 1, run["log"][-10:])
        self.assertEqual(handed[0]["steps"], 3, "the cap counted its tool steps")
        self.assertEqual(handed[0]["next"], ["finish the greeting in notes.md"])
        # The fresh call: one message - the brief and the note - nothing of the call before.
        fresh = [one for one in models.firsts if "GOES ON FROM AN EARLIER CALL" in one]
        self.assertEqual(len(fresh), 1)
        self.assertIn("call 2 of this run", fresh[0])
        self.assertIn("finish the greeting in notes.md", fresh[0])
        self.assertNotIn("THIS CALL HAS GONE ON LONG ENOUGH", fresh[0])
        # Said in the live session.
        events = self.app.work.live(run["id"])["events"]
        self.assertTrue(any(one["kind"] == "handover" for one in events))

    def test_past_the_handovers_a_run_has_the_last_call_finishes(self) -> None:
        self._capped(steps=2, handovers=1)
        models = _LongWorker(then=4)
        run, _folder = self._run(models)
        self.assertEqual(run["status"], "done", run["log"][-6:])
        self.assertEqual(models.notes_asked, 1, "the second call was not capped")

    def test_uncapped_without_its_cap(self) -> None:
        run, _folder = self._run(_TwoAgents())
        self.assertEqual(run["status"], "done", run["log"][-6:])
        self.assertFalse(_handed(run))


class TheMinutesAreTheModelsOwnTests(_RunsBase):
    """THE CAP'S MINUTES ARE THE MODEL'S OWN (the user, 2026-10-29): tools
    running long do not hand a call over; the model taking long does."""

    def _cap(self, minutes):
        for name, value in (("CALL_MOST_MINUTES", minutes), ("CALL_MOST_STEPS", 1000)):
            patcher = mock.patch.object(runner_module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_tools_running_long_do_not_hand_it_over(self) -> None:
        import time as _time
        self._cap(0.02)                       # 1.2 s of the model's own
        models = _LongWorker(then=3)
        real = runner_module._run_calls

        def slow(tools, batch, **kw):
            _time.sleep(0.6)                  # code running: 1.8 s over three
            return real(tools, batch, **kw)   # with the run, its failures kept (the user, 2026-11-24)
        with mock.patch.object(runner_module, "_run_calls", slow):
            models.calls_without_note = 3
            run, _folder = self._run(_Finishes(models))
        self.assertEqual(run["status"], "done", run["log"][-6:])
        self.assertEqual(models.notes_asked, 0, "its tools' time is not the model's")

    def test_the_model_taking_long_does(self) -> None:
        import time as _time
        self._cap(0.02)
        # One handover, then the last call is let finish: each call of this model is long.
        patcher = mock.patch.object(runner_module, "ALONE_HANDOVERS_MOST", 1)
        patcher.start()
        self.addCleanup(patcher.stop)
        models = _LongWorker(then=2)
        think = models.invoke

        def slow(request, role=""):
            if _turn_call(request):
                _time.sleep(0.7)              # the model thinking
            return think(request, role)
        models.invoke = slow
        run, _folder = self._run(models)
        self.assertEqual(run["status"], "done", run["log"][-6:])
        self.assertGreaterEqual(models.notes_asked, 1)
        self.assertTrue(_handed(run), run["log"][-10:])


class _Finishes:
    """A quick agent that says it is done after a few tools, in its first call."""

    def __init__(self, inner):
        self.inner = inner

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def invoke(self, request, role=""):
        from personalized_agent.models.base import ToolCall
        if not _turn_call(request):
            return self.inner.invoke(request, role)
        last = request.messages[-1]["content"]
        said = last if isinstance(last, str) else json.dumps(last)
        if "THIS CALL HAS GONE ON LONG ENOUGH" in said:
            return self.inner.invoke(request, role)
        done = sum(1 for one in request.messages if one["role"] == "assistant")
        if done >= self.inner.calls_without_note:
            return self.inner._reply(json.dumps({"done": True, "report": "wrote notes.md"}))
        return self.inner._reply("", [ToolCall(id=f"c{done}", name="write_file",
                                               arguments={"path": "notes.md", "content": "hello"})])


class NativeToolsStopAtTheCapTests(unittest.TestCase):

    def test_a_tool_past_the_cap_asks_for_the_note(self) -> None:
        from personalized_agent.agent.work.runner import Run
        ran = []
        run = SimpleNamespace(
            stop_now=False, stopping=False, activity="",
            _hold=lambda *_: None, _going=lambda **_: True,
            owner=SimpleNamespace(save=lambda r: None),
            NATIVE_CALLS_PER_ROUND=Run.NATIVE_CALLS_PER_ROUND)
        tools = SimpleNamespace(call=lambda name, args: ran.append(name) or {"ok": True})
        specs = [SimpleNamespace(name="write_file")]
        steps = {"n": 0, "asked": False}
        cap = 2

        def capped():
            return not steps["asked"] and steps["n"] >= cap

        def hand_over():
            steps["asked"] = True
            return "THIS CALL HAS GONE ON LONG ENOUGH - the note"
        go = Run._tool_runner(run, tools, specs, "worker", True, False, rounds_left=10,
                              steps=steps, capped=capped, hand_over=hand_over)
        self.assertEqual(go("write_file", {}), {"ok": True})
        self.assertEqual(go("write_file", {}), {"ok": True})
        self.assertEqual(steps["n"], 2, "counted with the run's own loop's")
        said = go("write_file", {})
        self.assertIn("not run: THIS CALL HAS GONE ON LONG ENOUGH", said["error"])
        # And every one after it, until the call answers.
        self.assertIn("LONG ENOUGH", go("write_file", {})["error"])
        self.assertEqual(len(ran), 2)

    def test_the_note_asks_for_what_a_fresh_call_needs(self) -> None:
        from personalized_agent.agent.work.runner import HAND_OVER
        text = HAND_OVER.format(steps=40, minutes=15)
        start = text.index("{")
        note = json.loads(text[start:])["handover"]
        self.assertEqual(set(note), {"card", "done", "next", "files", "read", "problems", "checks"})



class ByWhatACallReadsTests(unittest.TestCase):
    """2026-11-22 ("单次会话的上下文设上限 ... 这个做"): one quick-way call read 13-30 million tokens - a call hands over by
    what it holds and reads again, the quick way too."""

    def test_what_a_call_holds_is_measured_by_its_text(self) -> None:
        tokens = runner_module._tokens_of
        self.assertEqual(tokens("abcd" * 100), 100)
        self.assertEqual(tokens(None), 0)
        self.assertEqual(tokens({"image": "x" * 10_000_000}), runner_module.RESULT_MOST_TOKENS, "bytes are not tokens")
        self.assertGreater(tokens([{"role": "user", "content": "y" * 4000}]), 1000)

    def test_the_caps_and_the_quick_way_capped(self) -> None:
        import inspect
        self.assertEqual(runner_module.CALL_MOST_CONTEXT_TOKENS, 250_000)
        self.assertEqual(runner_module.CALL_MOST_READ_TOKENS, 4_000_000)
        source = inspect.getsource(runner_module.Run._alone_turns)
        self.assertIn("cap=(CALL_MOST_STEPS, CALL_MOST_MINUTES)", source)
        self.assertIn("ALONE_HANDED_OVER.format(", source)
        # the call's body is `_ask_once` (2026-12-15: `_ask` wraps it, logging its searches as it ends)
        capped = inspect.getsource(runner_module.Run._ask_once)
        self.assertIn('steps.get("read", 0) >= CALL_MOST_READ_TOKENS', capped)


if __name__ == "__main__":
    unittest.main()
