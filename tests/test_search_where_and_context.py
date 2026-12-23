"""THE SEARCH, AFTER ITS MISSES WERE MEASURED (the user, 2026-12-01): where a record was seen kept and matched by a word
of it ("bilibili 能匹配上 bilibili.com"); the same words seen again given once, with every time; a message given with
its conversation around it, more on asking ("所有的连续conversation ... 自动附上前X个token和后X个token, 然后允许模型
expand"); a search that found nothing with its filters tried again without them, said so; the time asked widened.
Everything here is made up."""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from personalized_agent.agent.search import tools as T
from personalized_agent.agent.search.index import SearchIndex, source_variants, where_of
from personalized_agent.agent.search.indexer import event_where_kept, state_where


def _ago(minutes: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


class WhereTests(unittest.TestCase):

    def setUp(self) -> None:
        self.index = SearchIndex(Path(tempfile.mkdtemp(prefix="pa-where-")) / "index.db")
        self.addCleanup(self.index.close)

    def test_where_is_read_from_the_application_the_address_and_a_browsers_title(self) -> None:
        said = where_of("firefox.exe", "https://www.bilibili.com/video/1",
                        ["Orchard pruning guide_哔哩哔哩_bilibili — Mozilla Firefox"])
        self.assertEqual(said, "firefox.exe bilibili.com 哔哩哔哩 bilibili")
        self.assertIn("bilibili", state_where({"sources": ["firefox.exe window 'Pear trees_哔哩哔哩_bilibili — Mozilla "
                                                           "Firefox'", "https://mail.google.com/mail/u/0"]}))
        self.assertIn("mail.google.com", state_where({"sources": ["https://mail.google.com/mail/u/0"]}))
        kept = event_where_kept({"tags": "|event:screen.text|app:firefox.exe|site:|",
                                 "text": "Pear trees_哔哩哔哩_bilibili — Mozilla Firefox home videos"})
        self.assertEqual(kept, "screen.text firefox.exe 哔哩哔哩 bilibili")
        self.assertEqual(source_variants("Windows Terminal")[:2], ["Windows Terminal", "WindowsTerminal"])
        self.assertIn("bilibili", source_variants("www.bilibili.com"))
        self.assertEqual(where_of("firefox.exe", "http://[hidden]/x"), "firefox.exe", "an address that is not one")

    def test_a_word_of_where_it_was_seen_finds_it(self) -> None:
        self.index.add([
            {"id": "s1", "kind": "state", "at": _ago(30), "source": "the screen firefox.exe bilibili.com",
             "text": "They watch a pear-pruning video.\nOn the site."},
            {"id": "e1", "kind": "event", "at": _ago(20), "source": "screen.text WindowsTerminal.exe",
             "text": "pear pruning notes"}])

        def ids(**kw):
            return [one["id"] for one in self.index.search("pear pruning", **kw)]
        self.assertEqual(ids(source=["bilibili"]), ["s1"])
        self.assertEqual(ids(source=["bilibili.com"]), ["s1"])
        self.assertEqual(ids(source=["Windows Terminal"]), ["e1"])
        self.assertEqual(sorted(ids(source=["bilibili", "terminal"])), ["e1", "s1"])

    def test_what_was_kept_before_is_given_where_once(self) -> None:
        from personalized_agent.agent.search import indexer as I
        self.index.add([{"id": "e1", "kind": "event", "at": _ago(30), "source": "screen.text firefox.exe",
                         "tags": {"event": "screen.text", "app": "firefox.exe"},
                         "text": "Pear trees_哔哩哔哩_bilibili — Mozilla Firefox home videos"}])
        self.index.set_mark(I.ONCE, "2026-11-28 utc")
        self.index.set_mark("state", "2026-11-30T00:00:00+00:00")
        keeper = I.Indexer(None, self.index)
        keeper._once()
        self.assertEqual(self.index.search("pear")[0]["source"], "screen.text firefox.exe 哔哩哔哩 bilibili")
        keeper._once()
        self.assertEqual(self.index.mark(I.ONCE), "2026-12-01 where")
        self.assertEqual(self.index.mark("state"), "", "the states read again with where they were seen")
        # KEPT FOR GOOD (2026-12-15): the states, chats, WeChat and letters read again from the first.
        keeper._once()
        self.assertEqual(self.index.mark(I.ONCE), I.ONCE_VERSION)
        for name in ("state", "chat", "wechat", "society"):
            self.assertEqual(self.index.mark(name), I.FROM_THE_FIRST, name)

    def test_a_state_is_found_by_how_the_user_felt(self) -> None:
        """HOW THE USER FELT, AS THE STATE STEP SAID (the user, 2026-12-20): searched with the state - its words and
        the user's own quoted."""
        import json
        from personalized_agent.agent.search import indexer as I

        class _Db:
            def query(self, sql, params):
                if "FROM states" not in sql:
                    return []
                return [{"id": "state_1", "title": "They are waiting for a reply.", "detail": "Rereading the email.",
                         "starts_at": _ago(20), "ends_at": _ago(5), "status": "active", "created_at": _ago(20),
                         "about": "user", "metadata": json.dumps({"emotion": {
                             "feeling": "worried", "about": "the reply", "strength": "moderate", "tone": "meant",
                             "evidence": [{"id": "event_1", "quote": "still nothing from him"}]}})},
                        {"id": "state_2", "title": "They are filing receipts.", "detail": "Expenses.",
                         "starts_at": _ago(20), "ends_at": _ago(5), "status": "active", "created_at": _ago(19),
                         "about": "user", "metadata": "{}"}]

        I.Indexer(_Db(), self.index)._states()
        found = self.index.search("worried")
        self.assertEqual([one["id"] for one in found], ["state_1"])
        self.assertEqual(self.index.search("still nothing from him")[0]["id"], "state_1")
        self.assertEqual(I._feeling_of({}), "")
        self.assertIn("Feeling: worried (moderate, meant), about the reply. In their words: still nothing from him",
                      I._feeling_of(json.loads(_Db().query("FROM states", ())[0]["metadata"])))

    def test_beside_words_the_words_index_finds_the_rows(self) -> None:
        """2026-12-01: kinds and a time beside the words took 70 seconds - the rows of those kinds read one by one."""
        from personalized_agent.agent.search.index import _Filters
        filters = _Filters("2026-11-01", "2026-12-01", ["state"], [], "any", [], "any", {}, "all", "any")
        words_first, _ = filters.sql(words_first=True)
        self.assertIn("+m.kind IN", words_first)
        self.assertIn("+m.at <= ?", words_first)
        plain, _ = filters.sql()
        self.assertNotIn("+m.", plain, "without words the indexes of meta are used")

    def test_nothing_with_the_filters_is_tried_again_without_them_and_said(self) -> None:
        self.index.add([{"id": "s1", "kind": "state", "at": _ago(30), "source": "the screen firefox.exe",
                         "text": "They read the orchard ledger.\nIn a spreadsheet."}])
        said = T.run(self.index, "search_context", {"words": "orchard ledger", "sources": ["B站"], "kinds": ["wechat"]})
        self.assertEqual([one["id"] for one in said["found"]], ["s1"])
        self.assertIn("Nothing with sources and kinds as asked", said["note"])
        self.assertIn("the screen firefox.exe", said["note"], "the sources kept nearest")
        alone = T.run(self.index, "search_context", {"words": "orchard ledger"})
        self.assertNotIn("note", alone)

    def test_the_time_asked_is_widened(self) -> None:
        since, until = T.widened("2026-11-23 00:00", "2026-11-29 23:59")
        self.assertTrue(since.startswith("2026-11-21T00:00") and until.startswith("2026-12-01T23:59"))
        since, until = T.widened("2026-11-23 13:00", "2026-11-23 15:00")
        self.assertTrue(since.startswith("2026-11-23T11:00") and until.startswith("2026-11-23T17:00"),
                        "a span shorter than two days, by itself")
        self.assertEqual(T.widened("", ""), ("", ""))
        self.index.add([{"id": "s1", "kind": "state", "at": "2026-11-21T15:00:00+00:00",
                         "text": "They prune the pear trees.\nIn the orchard."}])
        said = T.run(self.index, "search_context", {"words": "pear trees", "since": "2026-11-23 00:00",
                                                    "until": "2026-11-29 23:59"})
        self.assertEqual([one["id"] for one in said["found"]], ["s1"], "two days before the week remembered")


class SameOnceAndAroundTests(unittest.TestCase):

    def setUp(self) -> None:
        self.index = SearchIndex(Path(tempfile.mkdtemp(prefix="pa-around-")) / "index.db")
        self.addCleanup(self.index.close)

    def _chat(self, ident: str, minutes: float, sender: str, words: str, peer: str = "Wren Halloway") -> dict:
        return {"id": ident, "kind": "wechat", "at": _ago(minutes), "source": f"WeChat {peer} {sender}",
                "tags": {"sender": sender, "with": peer}, "text": words}

    def test_the_same_words_seen_again_are_one_with_every_time(self) -> None:
        self.index.add([self._chat("m1", 50, "self", "the pear yields are in the shared sheet"),
                        self._chat("m2", 40, "self", "the pear  yields are in the shared sheet"),
                        self._chat("m3", 30, "self", "the pear yields are in the shared sheet"),
                        self._chat("m4", 20, "self", "pear yields go to the co-op on Friday"),
                        self._chat("m5", 10, "self", "the pear yields are in the shared sheet", peer="Orchard group")])
        found = self.index.search("pear yields")
        self.assertEqual(len(found), 3, "the same words in the same chat once; in another chat apart")
        same = next(one for one in found if one["id"] in ("m1", "m2", "m3"))
        self.assertEqual(len(same["also_at"]), 2)
        said = T.run(self.index, "search_context", {"words": "pear yields"})
        shown = next(one for one in said["found"] if one.get("also_at"))
        self.assertTrue(all("UTC" in one or "+" in one or "-" in one for one in shown["also_at"]),
                        "the other times on the user's clock")

    def test_a_message_comes_with_its_conversation_and_more_on_asking(self) -> None:
        self.index.add([self._chat("c0", 60, "other", "x" * 200),
                        self._chat("c1", 50, "other", "did you see the attachment I sent?"),
                        self._chat("c2", 40, "self", "the attachment should be supported"),
                        self._chat("c3", 30, "self", "you can set drafts in the society"),
                        self._chat("c4", 20, "other", "so a new key then?"),
                        self._chat("o1", 35, "other", "an unrelated chat", peer="Orchard group")])
        [hit] = [one for one in self.index.search("attachment supported") if one["id"] == "c2"]
        self.assertEqual([one["text"] for one in hit["before"]], ["did you see the attachment I sent?"])
        self.assertTrue(hit.get("more_before"), "more of it before, on asking")
        self.assertEqual([one["text"] for one in hit["after"]],
                         ["you can set drafts in the society", "so a new key then?"])
        self.assertEqual(hit["after"][0]["who"], "self")
        self.assertNotIn("an unrelated chat", str(hit), "its own conversation only")
        more = T.run(self.index, "read_found", {"id": "c2", "before": 200})
        self.assertEqual(more["before"][0]["text"], "x" * 200)
        self.assertNotIn("after", more, "only what was asked")

    def test_a_long_text_is_given_around_its_match(self) -> None:
        self.index.add([{"id": "e1", "kind": "event", "at": _ago(5), "source": "screen.text Code.exe",
                         "text": "a" * 1000 + " the orchard ledger total " + "b" * 1000}])
        [one] = self.index.search("orchard ledger")
        self.assertIn("orchard ledger", one["snippet"])
        self.assertGreater(len(one["snippet"]), 250, "some 150 characters before and after")
        self.assertLess(len(one["snippet"]), 400)


if __name__ == "__main__":
    unittest.main()
