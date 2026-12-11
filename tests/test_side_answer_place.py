"""THE ANSWER WHERE IT CAME (the user, 2026-12-03: "这个为什么是在我的screen operation 的那个红框之前的"): the full
agent's answer written into its thinking line goes after what came while it thought - the screen's steps - at the time
it came, as the chat is drawn again from the database; with nothing under it, it stays (side_answer_place.js)."""
import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOTES = HERE.parent / "personalized_agent" / "api" / "web" / "notes.js"


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TheAnswerWhereItCameTests(unittest.TestCase):
    def test_after_the_screens_steps_and_stays_when_alone(self) -> None:
        done = subprocess.run(["node", str(HERE / "side_answer_place.js"), str(NOTES)], capture_output=True,
                              text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines(), ["you > screen steps > thinking | true", "you > thinking | true",
                                                    "you > screen steps > thinking | true"])

    def test_called_where_the_full_answer_is_written(self) -> None:
        page = NOTES.read_text(encoding="utf-8")
        self.assertIn("    sideAnswerInItsPlace(line);\n    sideWrite(line, state.answer);", page)

    def test_still_thinking_said_at_the_end_after_the_screen_and_under_its_first_words(self) -> None:
        """The user, 2026-12-09: "你现在操控完屏幕，还在思考的时候，chat上没有显示"."""
        page = NOTES.read_text(encoding="utf-8")
        self.assertIn("      sideChat.turns.forEach((running) => sideRunningToEnd(running));", page, "the screen given back")
        self.assertIn("    sideRunningToEnd(line);\n    return;", page, "each time a running turn is told of")
        self.assertIn("      sideThinkingTail(line, state.started ? state.started * 1000 : Date.now());", page)
        css = (NOTES.parent / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-thinking-tail {", css)


if __name__ == "__main__":
    unittest.main()
