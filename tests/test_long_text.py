"""A LONG TEXT, GIVEN IN PARTS (the user, 2026-11-29: "超过上限自动变成structured的输入"; "开头 + 结构"; "要告诉agent展开上限
多少，他们现在已经用了多少次"; "要改存整页全文"). Sections found by what the source knows, else by what the text shows; the
part that matters as it is, then every section with its start; a section read whole, counted; a window's whole page
kept apart from its raw event. Everything here is made up."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.common import long_text as lt

PAPER = "\n".join([
    "Tide gauges and storm surge forecasts",
    "",
    "Abstract. Cheap tide gauges cut the forecast error by a third. " * 6,
    "",
    "1 Introduction",
    "",
    "Storm surges flood the harbour every winter and the forecasts miss them. " * 12,
    "",
    "2 Method",
    "",
    "2.1 Data",
    "",
    "Three winters of gauge and radar readings from twelve stations along the bay. " * 12,
    "",
    "2.2 Model",
    "",
    "A small network trained on the gauges, checked against the satellite passes. " * 12,
    "",
    "3 Results",
    "",
    "The error fell by thirty-four percent, most of all at night when no satellite passes. " * 14,
    "",
    "THE LAST LINE: the pier closes in March.",
])


class SectionsTests(unittest.TestCase):
    def test_numbered_headings_and_their_levels_and_a_parent_over_nothing_kept(self) -> None:
        titles = [(one["title"], one["level"]) for one in lt.sections_of(PAPER)]
        self.assertIn(("1 Introduction", 1), titles)
        self.assertIn(("2 Method", 1), titles, "a heading over its subsections is kept though nothing is under it")
        self.assertIn(("2.1 Data", 2), titles)
        self.assertIn(("3 Results", 1), titles)

    def test_markdown_and_the_readers_markers(self) -> None:
        text = "# Minutes\n\n" + "Opening words. " * 40 + "\n\n## The pier\n\n" + "The pier closes. " * 40
        self.assertEqual([one["title"] for one in lt.sections_of(text)], ["Minutes", "The pier"])
        pages = "\n".join(f"--- page {n} ---\n" + f"Page {n} words. " * 60 for n in range(1, 4))
        self.assertEqual([one["title"] for one in lt.sections_of(pages)], [f"--- page {n} ---" for n in (1, 2, 3)])

    def test_a_short_line_alone_between_blank_lines(self) -> None:
        text = ("Winter berths\n\n" + "Boats moved to the inner basin in November. " * 20
                + "\n\nFerry timetable\n\n" + "The ferry runs twice a day until spring. " * 20)
        self.assertEqual([one["title"] for one in lt.sections_of(text)], ["Winter berths", "Ferry timetable"])

    def test_what_the_source_knows_comes_first(self) -> None:
        text = ("Harbour news\n" + "News of the harbour this week. " * 30 + "\nThe pier\n" + "The pier closes. " * 30)
        found = lt.sections_of(text, hints=[("Harbour news", 1), ("The pier", 2)])
        self.assertEqual([(one["title"], one["level"]) for one in found], [("Harbour news", 1), ("The pier", 2)])

    def test_no_headings_parts_ended_where_paragraphs_end(self) -> None:
        text = "\n\n".join("The board met and talked about the berths at length. " * 12 for _ in range(20))
        found = lt.sections_of(text)
        self.assertGreater(len(found), 2)
        self.assertTrue(all(one.get("untitled") for one in found))
        self.assertTrue(all(text[one["end"] - 1] == "\n" or one["end"] == len(text) for one in found))


class ShownTests(unittest.TestCase):
    def test_under_the_limit_as_it_is(self) -> None:
        self.assertEqual(lt.shown("short", 4000), {"text": "short", "parted": False})

    def test_over_it_the_opening_then_every_section_with_its_start(self) -> None:
        said = lt.shown(PAPER, 2500)
        self.assertTrue(said["parted"])
        self.assertLessEqual(len(said["text"]), 2500 + 200)
        self.assertIn("=== ITS OPENING ===", said["text"])
        self.assertIn("Tide gauges and storm surge forecasts", said["text"])
        self.assertIn("§", said["text"])
        self.assertIn("3 Results", said["text"], "a section far past the opening is still named")
        self.assertIn(f'read_section(id="{said["id"]}"', said["text"])
        self.assertIn("at most 5 sections in this call", said["text"], "the agent told the most it may read")

    def test_a_threads_end_and_what_the_screen_shows(self) -> None:
        said = lt.shown(PAPER, 2500, focus="end")
        self.assertIn("=== ITS END ===", said["text"])
        self.assertIn("THE LAST LINE", said["text"])
        said = lt.shown(PAPER, 2500, focus="visible", visible="2.2 Model\nA small network trained on the gauges.")
        self.assertIn("=== WHAT THE SCREEN SHOWS NOW ===\n2.2 Model", said["text"])

    def test_without_the_tool_said_that_the_rest_is_not_given(self) -> None:
        said = lt.shown(PAPER, 2500, readable=False)
        self.assertNotIn("read_section", said["text"])
        self.assertIn("not read in this call", said["text"])


class ReadingASectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.db = self.agent.app.db

    def test_read_whole_counted_and_stopped_at_the_most(self) -> None:
        said = lt.shown(PAPER, 2500, db=self.db, reads_most=2)
        reader = lt.SectionReader(self.db, most=2)
        sections = lt.kept(self.db, said["id"])["sections"]
        results = next(one["n"] for one in sections if one["title"] == "3 Results")
        first = reader({"id": said["id"], "section": results})
        self.assertIn("thirty-four percent", first["text"])
        self.assertEqual((first["used"], first["most"], first["left"]), (1, 2, 1))
        self.assertIn("1 of the 2 sections this call may read are read; 1 left", first["note"])
        again = reader({"id": said["id"], "section": results, "page": 1})
        self.assertEqual(again["used"], 1, "the same section again is not another read")
        reader({"id": said["id"], "section": 1})
        stopped = reader({"id": said["id"], "section": 2})
        self.assertIn("the most sections this call may read (2) are read", stopped["error"])
        self.assertEqual(stopped["left"], 0)

    def test_a_long_section_in_pages_and_an_unknown_id(self) -> None:
        text = "Heading one\n\n" + "word " * 2000 +"\n\nHeading two\n\n" + "other " * 300
        ident = lt.keep(self.db, text)
        reader = lt.SectionReader(self.db)
        page_one = reader({"id": ident, "section": 1})
        self.assertGreater(page_one["pages"], 1)
        self.assertIn("page 2 reads on", page_one["note"])
        self.assertEqual(reader({"id": ident, "section": 1, "page": 2})["used"], 1, "a page more, not a read more")
        self.assertIn("no long text", reader({"id": "lt_made_up", "section": 1})["error"])


class TheWholePageKeptTests(unittest.TestCase):
    """The user, 2026-11-29: "要改存整页全文" - the raw event keeps what was new (2026-12-02: in view, uncut); the
    whole page apart."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def _provider(self):
        from personalized_agent.listener.providers.screen import ScreenProvider

        class Config:
            def get(self_inner, key, default=None):
                return default

            def lines(self_inner, key):
                return []
        provider = ScreenProvider(Config(), SimpleNamespace(name="test", activity=None))
        sent = []
        provider._emit = sent.append
        return provider, sent

    def test_a_long_page_its_whole_kept_once_and_the_event_what_was_in_view(self) -> None:
        """2026-12-02: the listener reads what is in view (platform_layer/window_text.py), the whole document
        coming with it - the event holds what was in view, uncut; the whole page is kept apart as before."""
        provider, sent = self._provider()
        in_view = PAPER[:900]
        reading = SimpleNamespace(handle=7, application="firefox.exe", title="Tide paper - Mozilla Firefox",
                                  text=in_view, whole=PAPER * 3, how="document", milliseconds=5.0,
                                  capture_scope="")
        provider._gather(reading, reading.text)
        provider.flush_what_is_gathered()
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0].data["text"], in_view, "what was in view, not cut")
        self.assertEqual(sent[0].data["full_text"], PAPER * 3)
        stored = self.app.raw_store.add_event(sent[0])
        self.assertNotIn("full_text", stored.data)
        whole = lt.kept(self.app.db, stored.data["full"])
        self.assertEqual(whole["text"], PAPER * 3)
        self.assertEqual(whole["source"], "screen")
        row = self.app.db.query_one("SELECT data FROM raw_events WHERE id = ?", (stored.id,))
        self.assertNotIn("THE LAST LINE: the pier closes in March.\nTide gauges", row["data"], "not in the raw event")

    def test_scrolled_what_is_in_view_now_kept_with_it(self) -> None:
        """2026-12-03 ("是屏幕在显示的部分，不是从头开始"): the event's text is what was new in the sitting; what is in view
        at its last reading is kept with it, for a model given the screen to be shown first."""
        provider, sent = self._provider()
        first, then = PAPER[:600], PAPER[900:1500]
        for in_view in (first, then):
            reading = SimpleNamespace(handle=7, application="firefox.exe", title="Tide paper - Mozilla Firefox",
                                      text=in_view, whole=PAPER * 3, how="document", milliseconds=5.0,
                                      capture_scope="")
            provider._gather(reading, reading.text)
        provider.flush_what_is_gathered()
        self.assertEqual(sent[0].data["in_view"], then)
        self.assertIn(first, sent[0].data["text"])

    def test_a_short_page_keeps_nothing_apart(self) -> None:
        provider, sent = self._provider()
        reading = SimpleNamespace(handle=8, application="firefox.exe", title="Short - Mozilla Firefox",
                                  text="A short page about the ferry.", how="document", milliseconds=1.0,
                                  capture_scope="")
        provider._gather(reading, reading.text)
        provider.flush_what_is_gathered()
        self.assertNotIn("full_text", sent[0].data)

    def test_let_go_with_the_activity_it_came_with(self) -> None:
        ident = lt.keep(self.app.db, PAPER * 2, now="2026-01-01T00:00:00+00:00")
        self.app.raw_store.prune_older_than(8)
        self.assertIsNone(lt.kept(self.app.db, ident))


if __name__ == "__main__":
    unittest.main()
