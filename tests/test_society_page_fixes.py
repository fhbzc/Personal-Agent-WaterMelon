"""THE SOCIETY PAGE AND A CONTACT'S DETAILS (the user, 2026-12-01: "open your account page为什么不是用default浏览器"; "inbox
这个1怎么一直都有"; "tags怎么没有换行" - "可以"). The page's own code read; nothing opened."""
from __future__ import annotations

import unittest

import support  # noqa: F401
from support import ROOT

WEB = ROOT / "personalized_agent" / "api" / "web"


class TheSocietyPageTests(unittest.TestCase):

    def test_the_websites_page_in_the_users_own_browser(self) -> None:
        js = (WEB / "app.js").read_text(encoding="utf-8")
        at = js.index("} else if (at.dataset.societyLink) {")
        self.assertIn('api.post("/api/notifications/open_link", { url: at.dataset.societyLink })', js[at:at + 700])

    def test_the_inbox_tabs_count_follows_the_threads(self) -> None:
        js = (WEB / "app.js").read_text(encoding="utf-8")
        loader = js[js.index("async function loadSocietyThreads()"):js.index("async function loadSocietyThreads()") + 700]
        self.assertIn("societyUnreadShow(", loader)
        self.assertIn('one.kind === "message"', loader)

    def test_a_contacts_long_lines_wrap_within_the_card(self) -> None:
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn("grid-template-columns: max-content minmax(0, 1fr);", css)
        self.assertIn(".cx-facts dd { margin: 0; min-width: 0; overflow-wrap: anywhere; }", css)


if __name__ == "__main__":
    unittest.main()
