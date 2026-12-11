"""A RIGHT-CLICK IN A BOX OF THE AGENT'S OWN WINDOWS (the user, 2026-12-06: "message you agent怎么右键没有copy/past什么的"):
WebView2's own menu is off there, so the page's - Cut, Copy, Paste, Select all - with the clipboard's words read by
the application. The clipboard itself is never read here."""

from __future__ import annotations

import unittest
from unittest import mock

import support  # noqa: F401

WEB = support.ROOT / "personalized_agent" / "api" / "web"


class TheBoxsMenuTests(unittest.TestCase):
    def test_a_box_has_cut_copy_paste_and_select_all(self) -> None:
        menu = (WEB / "context-menu.js").read_text(encoding="utf-8")
        for label in ('{ label: "Cut"', '{ label: "Copy", off: !chosen()', '{ label: "Paste"', '{ label: "Select all"'):
            self.assertIn(label, menu)
        self.assertIn("if (box) { draw(boxItems(box), event); return; }", menu, "no longer left to a menu that is off")
        self.assertIn('document.execCommand("insertText", false, text)', menu, "pasted as typed: its undo, its input event")
        self.assertIn('fetch("/api/clipboard/text"', menu)
        for page in ("notes.html", "index.html", "chat_pop.html"):
            self.assertIn('<script src="/context-menu.js"></script>', (WEB / page).read_text(encoding="utf-8"), page)

    def test_the_clipboards_words_through_the_application(self) -> None:
        from support import TemporaryAgent
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        from personalized_agent.api.routes import build_routes
        from personalized_agent.platform_layer import clipboard
        with mock.patch.object(clipboard, "text_on_it", lambda: "words copied"):
            self.assertEqual(build_routes(agent.app)[("POST", "/api/clipboard/text")]({}), {"text": "words copied"})


if __name__ == "__main__":
    unittest.main()
