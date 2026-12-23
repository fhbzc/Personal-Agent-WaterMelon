"""SEARCHES TOGETHER, WAITS THAT END WHEN THE SCREEN STANDS STILL (the user, 2026-12-16):
- "让它几个搜索一起发，不要一个一个来 ... 可以做"; "如果是local search 也允许一次跑好多个"; "包括你的work session，也是允许一次跑多个的":
  the chat's and the work's instructions say so, and several local reads of one round run at once - in the chat's own
  loop (agent/core/agent_core.py) and in the work's (agent/work/parallel.py) - their answers in the calls' order;
- '把固定的等待换成"画面不再变就继续"' and "长段文字 ... 把每字间隔调得更短" - "可以的" (agent/screen_control.py `_settle`,
  platform_layer/input_control.py `Hands.type`)."""

from __future__ import annotations

import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock


class TheChatsLocalReadsRunAtOnce(unittest.TestCase):
    def setUp(self) -> None:
        from support import TemporaryAgent
        fixture = TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        self.app = fixture.app

    def _round(self, names):
        from personalized_agent.models.base import ModelResponse, ToolCall
        ran, lock = [], threading.Lock()

        def execute(task_id, name, arguments):
            with lock:
                ran.append(("start", name, time.monotonic()))
            time.sleep(0.3)
            with lock:
                ran.append(("end", name, time.monotonic()))
            return {"found": name}
        asked = []

        def invoke(request, *args, **kwargs):
            if request.task != "agent_instruction":
                return ModelResponse(text="{}")
            asked.append(request)
            if len(asked) == 1:
                return ModelResponse(tool_calls=[ToolCall(f"c{n}", name, {"words": name})
                                                 for n, name in enumerate(names)])
            return ModelResponse(text="Done.")
        with mock.patch.object(self.app.agent, "_execute_tool", side_effect=execute), \
                mock.patch.object(self.app.models, "invoke", side_effect=invoke):
            self.app.agent.handle_message("find what I read about it", chat=True)
        results = asked[1].messages[-1]["content"]
        return ran, [one["tool_use_id"] for one in results]

    def _reads(self):
        reads = [spec.name for spec in self.app.agent.tools.specs if getattr(spec, "read_only", False)]
        self.assertGreaterEqual(len(reads), 2, reads)
        return reads

    def test_several_local_reads_of_a_round_run_at_once_answers_in_order(self) -> None:
        names = self._reads()[:3]
        ran, order = self._round(names)
        starts = [at for kind, _name, at in ran if kind == "start"]
        ends = [at for kind, _name, at in ran if kind == "end"]
        self.assertEqual(len(starts), len(names))
        self.assertLess(max(starts), min(ends), "each began before any ended: at once")
        self.assertEqual(order, [f"c{n}" for n in range(len(names))], "answers in the calls' order")

    def test_with_any_other_call_among_them_one_after_another(self) -> None:
        reads = self._reads()
        other = next(spec.name for spec in self.app.agent.tools.specs
                     if not getattr(spec, "read_only", False) and spec.name not in ("screen_control_start",))
        ran, order = self._round([reads[0], other, reads[1]])
        events = [kind for kind, _name, _at in ran]
        self.assertEqual(events[:4], ["start", "end", "start", "end"], ran)
        self.assertEqual(order, ["c0", "c1", "c2"])

    def test_the_instructions_say_searches_go_together(self) -> None:
        from personalized_agent.agent.core.agent_core import SYSTEM_PROMPT
        from personalized_agent.agent.work import runner
        self.assertIn("SEARCHES TOGETHER", SYSTEM_PROMPT)
        self.assertIn("all in one turn, never one after another", SYSTEM_PROMPT)
        source = runner.__file__
        with open(source, encoding="utf-8") as f:
            self.assertIn("go out together, all\nin one turn, never one after another", f.read())


class TheWorksLocalReadsRunAtOnce(unittest.TestCase):
    def test_every_look_into_the_users_record_is_read_side_by_side_eight_at_once(self) -> None:
        from personalized_agent.agent.work import parallel
        from personalized_agent.agent.work.runner import _side_by_side
        for name in ("search_context", "read_found", "around", "find_user_files", "find_people", "read_state",
                     "read_events", "person_card", "read_thing", "read_seen_page", "read_session"):
            self.assertIn(name, parallel.READ_ONLY)
        for name in ("write_file", "run_command", "society_write", "web_search", "note_asking_rule"):
            self.assertNotIn(name, parallel.READ_ONLY)
        self.assertEqual(parallel.MOST_SIDE_BY_SIDE, 8)
        calls = [SimpleNamespace(name=name) for name in
                 ["search_context", "find_people", "read_state", "write_file", "read_found", "around"]]
        self.assertEqual([[one.name for one in batch] for batch in _side_by_side(calls)],
                         [["search_context", "find_people", "read_state"], ["write_file"], ["read_found", "around"]])


def _screen(frames, panel=(0.9, 0.0, 1.0, 1.0)):
    from personalized_agent.agent import screen_control as sc
    control = sc.ScreenControl.__new__(sc.ScreenControl)
    control._own_picture, control.config, control.panel_box, control.on = False, None, (lambda: panel), True
    seen = iter(frames)
    last = [None]

    def picture():
        last[0] = next(seen, last[0])
        return last[0]
    control._area_picture = picture
    return control


def _frame(shade, panel_red=False):
    from PIL import Image, ImageDraw
    one = Image.new("RGB", (400, 200), (shade, shade, shade))
    ImageDraw.Draw(one).rectangle([370, 0, 399, 199], fill=(255 if panel_red else 0, 0, 0))
    return one


class AWaitEndsWhenTheScreenStandsStill(unittest.TestCase):
    """Fake pictures only - nothing of the real screen is read."""

    def setUp(self) -> None:
        patch = mock.patch("personalized_agent.common.privacy_folders.why_no_picture", return_value="")
        patch.start()
        self.addCleanup(patch.stop)

    def _timed(self, frames, most=0.6, with_before=True):
        control = _screen(frames)
        before = control._frame_before() if with_before else None
        began = time.monotonic()
        control._settle(most, before)
        return time.monotonic() - began

    def test_changed_at_once_then_still_goes_on_early(self) -> None:
        self.assertLess(self._timed([_frame(1)] + [_frame(2)] * 100), 0.45)

    def test_changed_a_little_later_then_still_goes_on_early(self) -> None:
        self.assertLess(self._timed([_frame(1)] * 4 + [_frame(9)] * 100), 0.55)

    def test_nothing_changed_the_whole_wait_as_before(self) -> None:
        self.assertGreaterEqual(self._timed([_frame(1)] * 100), 0.58)

    def test_never_still_the_whole_wait_never_longer(self) -> None:
        took = self._timed([_frame(1)] + [_frame(2 + n % 200) for n in range(500)])
        self.assertGreaterEqual(took, 0.58)
        self.assertLess(took, 0.9)

    def test_the_side_panel_flashing_is_no_change(self) -> None:
        self.assertGreaterEqual(self._timed([_frame(1, panel_red=bool(n % 2)) for n in range(500)]), 0.58)

    def test_a_tests_own_picture_or_private_the_plain_wait(self) -> None:
        control = _screen([_frame(1)] + [_frame(2)] * 100)
        control._own_picture = True
        with mock.patch("personalized_agent.agent.screen_control.time.sleep") as slept:
            control._settle(0.4, None)
        slept.assert_called_once_with(0.4)
        control._own_picture = False
        with mock.patch("personalized_agent.common.privacy_folders.why_no_picture", return_value="private"), \
                mock.patch("personalized_agent.agent.screen_control.time.sleep") as slept:
            self.assertIsNone(control._frame_before())
            control._settle(0.4, None)
        slept.assert_called_once_with(0.4)


class ALongTextIsTypedQuicker(unittest.TestCase):
    def test_letter_by_letter_a_long_text_in_at_most_two_seconds(self) -> None:
        from personalized_agent.platform_layer import input_control as ic
        typed = []
        hands = ic.Hands.__new__(ic.Hands)
        hands._stopped = lambda: False
        with mock.patch.object(ic, "_driver", return_value=SimpleNamespace(letter=typed.append)):
            began = time.monotonic()
            hands.type("x" * 20)
            short = time.monotonic() - began
            began = time.monotonic()
            hands.type("y" * 800)
            long = time.monotonic() - began
        self.assertEqual(len(typed), 820, "every letter, one by one")
        self.assertGreaterEqual(short, 20 * ic.TYPE_EVERY * 0.9, "a short text as before")
        self.assertLess(long, ic.TYPE_MOST_SECONDS + 0.5)
        self.assertGreater(long, ic.TYPE_MOST_SECONDS * 0.9, "still seen typing")


if __name__ == "__main__":
    unittest.main()
