"""Section 34.3, as amended: what a state was open on, before anything is scored.

The grouping reads what a state SAYS, which is the model's paraphrase of a
quarter of an hour. A path is not a paraphrase - it is the same string
every time or it is absent - so two states naming one file are on one
piece of work whatever either of them says about it.

Every test here is about a way that idea goes wrong. They are not
hypothetical: each one is a fault this code had, found by running it over
a real calendar rather than by reading it.
"""

import unittest

from personalized_agent.heartbeat.states import workspace as W


class WhatWasOpenTests(unittest.TestCase):
    """Reading the object of the work out of what a state recorded."""

    def test_a_path_and_a_url_are_read(self) -> None:
        got = W.read(["C:/Research/survey-weights/fetch.py"],
                     ["opened https://openreview.net/forum?id=abc123"])
        self.assertIn("c:/research/survey-weights/fetch.py", got["files"])
        self.assertIn("openreview.net/forum?id=abc123", got["urls"])

    def test_and_the_same_page_in_two_browsers_is_one_key(self) -> None:
        """The application is the vehicle. A page is the same page in
        Firefox and in Chrome, and keying on the browser would merge
        Gmail with YouTube for both being Firefox while splitting one
        paper across an editor and a terminal."""
        one = W.read(["Harbour towns at dusk - YouTube - Mozilla Firefox"],
                     ["https://www.youtube.com/watch?v=Ex4m1a0001A&t=9"])
        two = W.read(["Harbour towns at dusk - YouTube - Google Chrome"],
                     ["http://youtube.com/watch?v=Ex4m1a0001A"])
        self.assertEqual(one["urls"], two["urls"])
        self.assertNotEqual(one["apps"], two["apps"])

    def test_and_an_application_never_identifies_anything(self) -> None:
        got = W.read(["Weixin.exe window: Photos and Videos"], [])
        self.assertIn("weixin.exe", got["apps"])
        self.assertNotIn("weixin.exe", got["files"] + got["urls"] + got["documents"])

    def test_and_a_path_to_an_executable_is_a_tool(self) -> None:
        """`C:/Windows/System32/cmd.exe` was the second commonest
        workspace on a real calendar before this."""
        got = W.read([], ["ran C:/WINDOWS/system32/cmd.exe - python run.py"])
        self.assertEqual(got["files"], [])
        self.assertIn("cmd.exe", got["apps"])

    def test_and_assistant_message_is_not_a_dot_me_domain(self) -> None:
        """It was, in a hundred and one states, which made it the
        commonest workspace on the calendar."""
        got = W.read([], ["assistant.message 2026-09-20T16:46:36Z: 'hello'"])
        self.assertEqual(got["urls"], [])

    def test_and_the_s_of_https_is_not_a_drive_letter(self) -> None:
        got = W.read([], ["opened https://chatgpt.com/c/abc"])
        self.assertEqual(got["files"], [])
        self.assertIn("chatgpt.com/c/abc", got["urls"])

    def test_and_a_search_engine_is_a_way_through(self) -> None:
        """Everybody's path to everywhere. Keying work on it would put a
        morning of unrelated lookups in one task."""
        got = W.read([], ["searched https://www.google.com/search?q=fieldconf"])
        self.assertEqual(got["files"] + got["urls"] + got["documents"], [])


# (Joining states open on one thing, a shared folder's pull and rare words as an anchor - workspace.anchor, pull and
# anchor_by_words - went with the old grouping, taken out 2026-11-22: nothing calls them. Its keys, the tools seen
# and what identifies a state - keys, tools_in, identifying - went with them, 2026-11-24.)


if __name__ == "__main__":       # pragma: no cover
    unittest.main()

