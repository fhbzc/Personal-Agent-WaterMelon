"""A SCREENSHOT AT A KEY, AS WECHAT TAKES ONE (the user, 2026-11-30: "能不能给这个程序内置一个截图快捷键，默认是ctrl + alt + A";
"打开之后是让我拖动矩形选择要截屏哪里，对全屏幕有效（参考wechat的截屏)"). No window is opened here and the clipboard is not
touched."""

from __future__ import annotations

import inspect
import unittest
from pathlib import Path

import support  # noqa: F401


class TheScreenshotKeyTests(unittest.TestCase):

    def test_its_shortcut_and_its_setting(self) -> None:
        from personalized_agent.common.config.schema import SCHEMA_BY_KEY
        from personalized_agent.platform_layer import hotkeys
        one = hotkeys.BY_KEY["screenshot"]
        self.assertEqual((one["default"], one["setting"]), ("Ctrl+Alt+A", "shortcut_screenshot"))
        self.assertEqual(SCHEMA_BY_KEY["shortcut_screenshot"].default, "Ctrl+Alt+A")
        from personalized_agent.ui.desktop import DesktopAgent
        self.assertIn('"screenshot": self._screenshot_by_shortcut', inspect.getsource(DesktopAgent._start_shortcuts))

    def test_over_every_screen_and_onto_the_clipboard(self) -> None:
        from personalized_agent.ui import snip
        self.assertEqual(snip.command(Path("shot.png"), whole=True)[-2:], ["shot.png", snip.ALL])
        self.assertNotIn(snip.ALL, snip.command(Path("cut.png")), "the small screen's cut-out: the pointer's screen")
        self.assertIn("_every_screen() if whole else _screen_under_the_pointer()", inspect.getsource(snip.snip))
        from personalized_agent.ui.desktop import DesktopAgent
        taken = inspect.getsource(DesktopAgent._screenshot_to_clipboard)
        self.assertIn("snip.command(out, whole=True)", taken)
        self.assertIn("copy_picture(out.read_bytes(), file=out)", taken)
        self.assertIn("why_no_picture(self.config)", taken, "nothing of the screen while private")
        self.assertIn('["screencapture", "-i", "-c"]', taken, "a Mac's own, onto the clipboard")
        from personalized_agent.platform_layer.clipboard import copy_picture
        self.assertFalse(copy_picture(b""))

    def test_taken_only_by_its_tick_and_shown_whole_from_one_kept_ready(self) -> None:
        """The user, 2026-11-30: "我截图之后，要弹出一个按钮，我点打勾才算"; "弹出来的那个框好像有点卡"; 2026-12-01: "为什么微信截图
        这么丝滑" - "python版的调整": the screenshot in layers."""
        from personalized_agent.ui import snip
        self.assertIn("return _screenshot_layered(out, host, layers, pressed)", inspect.getsource(snip.snip))
        source = inspect.getsource(snip._Layers)
        # THE DIMMING AT ONCE - a black window over the screen, no picture made first; the part marked a hole in it
        self.assertIn("self.mask = mask = window(MASK_ALPHA, HOLE)", source)
        self.assertIn('one.attributes("-transparentcolor", key)', source)
        self.assertIn('if self.state["frozen"]:                             # never a hole onto the live screen', source)
        self.assertIn("mask.after(1, self.freeze, press)", source, "the screen as it was slipped under it at once")
        self.assertEqual(snip.MASK_ALPHA, 0.45)
        # taken only by its tick, ✓ and ✗ a window of their own; a press or a double press keeps what was marked
        self.assertIn('state["box"] = state["chosen"] = box                 # taken only by its tick', source)
        self.assertIn('("✓", "#2f9e5b", "snip-yes")', source)
        self.assertIn('one.bind("<Return>", lambda _event: take())', source)
        self.assertIn("A NEW DRAG: the part marked before let go only now", source)
        # ITS WORDS AT THE TOP LET EVERY PRESS THROUGH (2026-12-01: pressed, they took it out of the screenshot)
        self.assertIn("_pressed_through(hint)", source)
        self.assertIn("0x20 | 0x08000000", inspect.getsource(snip._pressed_through))
        self.assertIn("mask.after(SAID_MS, self.fade, press)", source, "its words a few seconds, then faded")
        self.assertEqual((snip.SAID_MS, snip.FADE_MS), (1500, 500), "gone soon after 1.5 seconds (2026-12-01)")
        # DONE AS LET GO, never as pressed - its letting go never falls on what is under it (the user, 2026-11-30:
        # "我点叉，或者点右键，都是退出（你现在右键还会弹出右键的panel， 这个是不对的)")
        self.assertIn('one.bind("<ButtonPress-3>", lambda _event: state.update(then="close"))', source)
        self.assertIn('one.bind("<ButtonRelease-3>", lambda _event: then())', source)
        self.assertIn('pad.bind("<ButtonRelease-1>", lambda _event: then())', source)
        self.assertIn('cursor="hand2"', source, "over ✓ and ✗ a hand: buttons to press (2026-12-01)")
        self.assertEqual(snip.serve_command()[-1], snip.SERVE)

    def test_its_windows_made_once_kept_warm_and_timed_from_the_press(self) -> None:
        """The user, 2026-12-01: "我点下快捷键到弹出那个截图的黑屏之间有点卡" - "做": the four windows made once in the one
        kept ready, hidden between presses, sized to the screens at each; a rehearsal every minute while it waits; every
        step logged from the keys pressed."""
        from personalized_agent.ui import snip
        served = inspect.getsource(snip.serve)
        self.assertIn("host = tk.Tk()", served)
        self.assertIn("layers = _Layers(host)", served, "made once, before any press")
        self.assertIn("said = snip(out, whole=kind == \"all\", host=host, layers=layers, pressed=pressed_at)", served)
        self.assertIn("layers.warm()", served)
        self.assertEqual(snip.WARM_SECONDS, 60)
        layers = inspect.getsource(snip._Layers)
        self.assertIn("one.withdraw()", inspect.getsource(snip._Layers.finish), "hidden, kept for the next")
        self.assertNotIn("destroy", inspect.getsource(snip._Layers.finish))
        self.assertIn("self.picture = self.shot = self.lens_picture = None", layers, "the picture let go between presses")
        self.assertIn('self.mask.geometry(f"{size[0]}x{size[1]}+{left}+{top}")', inspect.getsource(snip._Layers.run),
                      "sized to the screens as they are now")
        self.assertIn("one = tk.Toplevel(self.host)", layers)
        self.assertIn("self.host.wait_variable(self.finished)", layers)
        for step in ('_mark("received")', '_mark("grabbed")', '_mark("shown")', '_mark("drawn")', '_mark("frozen")'):
            self.assertIn(step, layers)
        self.assertIn("if press != self.press", inspect.getsource(snip._Layers.fade), "an old press's fade left alone")
        # the small screen's cut-out as before
        small = inspect.getsource(snip.snip)
        self.assertIn("root = tk.Toplevel(host) if host is not None else tk.Tk()", small)
        from personalized_agent.ui.desktop import DesktopAgent
        self.assertIn("DesktopAgent._snip_by_ready(self, out, whole=True, pressed=pressed)",
                      inspect.getsource(DesktopAgent._screenshot_to_clipboard))
        self.assertIn("pressed = _time.time()", inspect.getsource(DesktopAgent._screenshot_by_shortcut))
        self.assertIn("{pressed:.3f}", inspect.getsource(DesktopAgent._snip_by_ready))
        self.assertIn("DesktopAgent._snip_ready(self)", inspect.getsource(DesktopAgent._start_shortcuts))

    def test_on_the_clipboard_as_a_file_too_the_newest_kept(self) -> None:
        """The user, 2026-11-30: a picture copied from WeChat's chat pastes into Claude's CLI with Ctrl+V, a screenshot
        does not - the terminal pastes a file as its path, never a bitmap alone - "改"."""
        from personalized_agent.platform_layer import clipboard
        source = inspect.getsource(clipboard._windows_picture)
        self.assertIn(r'(file + "\0\0").encode("utf-16-le")', source)
        self.assertIn("(CF_HDROP, drop)", source)
        from personalized_agent.ui.desktop import DesktopAgent
        taken = inspect.getsource(DesktopAgent._screenshot_to_clipboard)
        self.assertIn("copy_picture(out.read_bytes(), file=out)", taken)
        self.assertIn('[:-self.SCREENSHOTS_KEPT]', taken)
        self.assertEqual(DesktopAgent.SCREENSHOTS_KEPT, 20)

    def test_the_packaged_application_passes_it_on(self) -> None:
        main = (Path(__file__).resolve().parents[1] / "personalized_agent" / "__main__.py").read_text(encoding="utf-8")
        self.assertIn('return snip(args_in[1] if len(args_in) > 1 else "", whole=ALL in args_in[2:])', main)
        self.assertIn("return serve()", main)


if __name__ == "__main__":
    unittest.main()
