"""THE WORK DRAWER'S SEARCH BY WORD (the user, 2026-12-08: "那个work panel 也有search bar (根据keyword search)"): above
its lists, drawn once; in what is drawn, every word in a card, any case; the parts without one put away, a folded one
holding one opened while it searches and folded again after - the user's folds never kept from it."""

from __future__ import annotations

import unittest

import support  # noqa: F401
from support import ROOT

WEB = ROOT / "personalized_agent" / "api" / "web"


def _function(js: str, name: str) -> str:
    start = js.index(f"function {name}(")
    return js[start:js.index("\n}\n", start)]


class TheWorkSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.js = (WEB / "notes.js").read_text(encoding="utf-8")

    def test_above_its_lists_drawn_once_what_is_typed_kept(self) -> None:
        listing = _function(self.js, "sideOngoingList")
        self.assertIn('let lists = box.querySelector(":scope > .side-work-lists");', listing)
        self.assertIn("box.innerHTML = `${sideWorkSearchHtml()}<div class=\"side-work-lists\"></div>`;", listing)
        self.assertIn("lists.innerHTML = html;", listing, "the lists drawn again, the search left as it is")
        self.assertIn("sideWorkSearchApply();", listing)
        self.assertIn('placeholder="${escapeHtml(words)}"', _function(self.js, "sideWorkSearchHtml"))
        self.assertIn('const words = sideWords("Search by word");', _function(self.js, "sideWorkSearchHtml"))

    def test_every_word_any_case_and_the_parts_with_none_put_away(self) -> None:
        apply = _function(self.js, "sideWorkSearchApply")
        self.assertIn('input.value.toLowerCase().split(/\\s+/).filter(Boolean)', _function(self.js, "sideWorkWords"))
        self.assertIn("words.every((word) => text.includes(word))", apply)
        self.assertIn('const SIDE_WORK_CARDS = ".side-ongoing-work, .side-action, .side-approved-row";', self.js,
                      "its works, its questions and its approvals")
        self.assertIn('part.classList.toggle("side-search-miss", !holds);', apply)
        self.assertIn('if (holds && !part.open) { part.dataset.searchOpened = "1"; part.open = true; }', apply)
        self.assertIn("if (part.dataset.searchOpened) { delete part.dataset.searchOpened; part.open = false; }", apply)
        self.assertIn("none.hidden = !words.length || found > 0;", apply)
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn("#side-drawer-ongoing .side-search-miss { display: none !important; }", css)

    def test_the_folds_kept_are_the_users_alone(self) -> None:
        start = self.js.index("const cat = event.target && event.target.dataset && event.target.dataset.workCat;")
        self.assertIn("if (event.target.dataset.searchOpened || sideWorkWords().length) return;",
                      self.js[start:start + 400])

    def test_the_approvals_drawn_again_searched_too(self) -> None:
        self.assertIn("sideWorkSearchApply();", _function(self.js, "sideActionsDraw"))

    def test_its_words_in_chinese(self) -> None:
        import json
        zh = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        self.assertTrue(zh.get("Search by word"))
        self.assertTrue(zh.get("Nothing found"))


if __name__ == "__main__":
    unittest.main()
