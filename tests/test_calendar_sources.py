"""WHERE A CALENDAR ENTRY CAME FROM (the user, 2026-12-16: "你这种东西，source 也要记录（比如这个就可以记之前那个email的链接)"
- "可以"; the link that opens it written by the model - "A ... 可以的"): a thing's notification, and what the chat and
work add (schedule_task, calendar_add), keep the records they rest on - each its title, address and time, read by
common/record_sources.py - and the model's link to open it; the calendar shows them under "Why". Made up."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from support import TemporaryAgent

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
OPENS = "https://mail.example.org/#search/from%3Awren%40harbour.example+subject%3ATide%20tables"


class _Ask:
    def __init__(self, body):
        self.body = body

    def get(self, key, default=None):
        return self.body.get(key, default)

    def require(self, key):
        return self.body[key]

    def int_param(self, key, default):
        return int(self.body.get(key, default))


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        db = self.app.db
        db.execute("INSERT INTO raw_events (id, event_type, source, timestamp, application, data) VALUES "
                   "(?, 'browser.capture', 'browser', '2026-12-13T22:10:00+00:00', 'Firefox', ?)",
                   ("event_inbox1", json.dumps({"url": "https://mail.example.org/#inbox", "title": "Inbox - Mail"})))
        db.execute("INSERT INTO raw_events (id, event_type, source, timestamp, application, data) VALUES "
                   "(?, 'screen.capture', 'screen', '2026-12-13T22:11:00+00:00', 'Notes', ?)",
                   ("event_noaddr", json.dumps({"window_title": "Harbour notes"})))
        db.execute("INSERT INTO state_items (id, state_id, kind, text, quote, evidence, seen_at, created_at) VALUES "
                   "(?, 'state_x', 'came', ?, ?, ?, '2026-12-13T22:12:00+00:00', '2026-12-13T22:12:30+00:00')",
                   ("item_tides1", "Wren replied that later this week works for the tide table call", "Sure, later "
                    "this week", json.dumps(["event_noaddr", "event_inbox1"])))


class TheRecordsRead(_Base):
    def test_an_item_its_words_and_the_address_it_was_seen_at(self) -> None:
        from personalized_agent.common.record_sources import sources_of
        got = sources_of(self.app.db, ["item_tides1", "nothing_9", "event_noaddr", "item_tides1"])
        self.assertEqual([one["id"] for one in got], ["item_tides1", "event_noaddr"], "in order, once, none guessed")
        self.assertEqual(got[0]["url"], "https://mail.example.org/#inbox", "its first evidence with an address")
        self.assertEqual(got[0]["seen_in"], "Inbox - Mail")
        self.assertIn("Wren replied", got[0]["title"])
        self.assertEqual(got[1]["title"], "Harbour notes")
        self.assertNotIn("url", got[1], "no address: none made up")

    def test_only_a_web_address_kept_as_its_link(self) -> None:
        from personalized_agent.common.record_sources import source_link
        self.assertEqual(source_link(OPENS), OPENS)
        self.assertEqual(source_link("javascript:alert(1)"), "")
        self.assertEqual(source_link("the inbox"), "")


class KeptWithTheEntry(_Base):
    def test_a_things_notification_keeps_its_sources_and_link(self) -> None:
        thing = self.app.things.add("Set the tide table call", status="open")
        at = (datetime.now().astimezone() + timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
        got = self.app.thing_notices.apply(thing, {"add": [{
            "at_local": at, "zone": "user", "purpose": "before_due", "title": "Tide table call",
            "message": "Reply to Wren with a time.", "why": "Wren wrote that later this week works",
            "sources": ["item_tides1"], "source_link": OPENS}]})
        task = self.app.scheduler_store.get(got["added"][0]["id"])
        self.assertEqual(task.metadata["sources"][0]["id"], "item_tides1")
        self.assertEqual(task.metadata["source_link"], OPENS)

    def test_the_chats_calendar_keeps_them_and_a_bad_link_is_left_out(self) -> None:
        when = (datetime.now(timezone.utc) + timedelta(days=3)).astimezone().strftime("%Y-%m-%d %H:%M")
        made = self.app.agent.tools.call("schedule_task", {
            "title": "Tide table call", "description": "The call with Wren.", "at_local": when, "zone": "user",
            "notify": "silent", "rationale": "agreed by mail", "sources": ["item_tides1"],
            "source_link": "not an address"})
        task = self.app.scheduler_store.get(made["task_id"])
        self.assertEqual(task.metadata["sources"][0]["url"], "https://mail.example.org/#inbox")
        self.assertNotIn("source_link", task.metadata)

    def test_the_calendar_gives_them_under_why(self) -> None:
        from personalized_agent.api.routes import build_routes
        thing = self.app.things.add("Set the tide table call", status="open")
        at = (datetime.now().astimezone() + timedelta(days=2)).replace(hour=10, minute=0)
        self.app.thing_notices.apply(thing, {"add": [{
            "at_local": at.strftime("%Y-%m-%d %H:%M"), "zone": "user", "purpose": "before_due",
            "title": "Tide table call", "message": "Reply to Wren with a time.", "why": "Wren wrote",
            "sources": ["item_tides1"], "source_link": OPENS}]})
        first = at.date()
        agenda = build_routes(self.app)[("GET", "/api/calendar/agenda")](_Ask({
            "from": first.isoformat(), "to": (first + timedelta(days=1)).isoformat()}))
        [event] = [one for group in agenda["days"] for one in group["events"] if one.get("title") == "Tide table call"]
        self.assertEqual(event["source_link"], OPENS)
        self.assertEqual(event["sources"][0]["url"], "https://mail.example.org/#inbox")


class ThePageShowsThem(unittest.TestCase):
    def test_a_link_to_go_in_its_title_else_and_the_models_link_first(self) -> None:
        if not shutil.which("node"):
            self.skipTest("no node here")
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        start = notes.index("function sideCalSourcesHtml")
        part = notes[start:notes.index("function sideCalEventHtml", start)]
        sources = [{"title": "Wren replied", "url": "https://mail.example.org/#inbox", "at": "x"},
                   {"title": "Harbour notes"}]
        script = ("const escapeHtml = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')"
                  ".replace(/\"/g, '&quot;');const sideWords = (s) => s;const notesAt = (s) => 'at ' + s;\n" + part +
                  "\nprocess.stdout.write(JSON.stringify([sideCalSourcesHtml(%s, ''), sideCalSourcesHtml(%s, %s), "
                  "sideCalSourcesHtml([], ''), sideCalSourcesHtml([], %s)]));" % (
                      json.dumps(sources), json.dumps(sources), json.dumps(OPENS), json.dumps(OPENS)))
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        plain, opened, none, alone = json.loads(ran.stdout)
        self.assertIn("Source:", plain)
        self.assertIn('href="https://mail.example.org/#inbox"', plain)
        self.assertIn("<span>Harbour notes</span>", plain, "no address: its title alone")
        self.assertIn(f'href="{OPENS.replace("&", "&amp;")}"', opened, "the model's link opens the first")
        self.assertNotIn('href="https://mail.example.org/#inbox"', opened)
        self.assertEqual(none, "")
        self.assertIn("href=", alone)


if __name__ == "__main__":
    unittest.main()
