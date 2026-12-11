"""WHICH ADDRESS A BROWSER WINDOW SHOWS, BY ITS TITLE (the user, 2026-11-29: an overview of the same GitHub page came
twice - once named by its window's title alone, once by its address - "有extension的输入就用这个，没有用现在这个标题->网址").

Windows says only which window is in front and its title; the address is found here, two ways:

- THE EXTENSION'S WORD FIRST: the browser extension (0.0.11, background.js) says which tab is in front, its address
  and its title, as the user turns to it - one for each browser, kept as said (`tab_front`).
- ELSE A TABLE OF TITLES: every page the browser's history saw (the "browser.navigation" activity), its title and its
  latest address, taken in as it comes (`catch_up`) and kept - a tab left open for days is still known by its title
  when the user turns back to it (it was looked for among the last 50 visits only, till 2026-11-29: 514 visits after
  it, it had no address).

Titles are compared without the browser's own name on their end (" — Mozilla Firefox") and without the marks some
pages wrap their words in. Private windows are in no history and the extension says nothing of them.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS page_addresses (
    title_key   TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    url         TEXT NOT NULL,
    source      TEXT NOT NULL DEFAULT '',
    at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_page_addresses_at ON page_addresses(at);
"""
#: Up to when the history's visits were taken in (their time), and the extension's word for each browser.
CURSOR_KEY = "page_addresses.cursor"
FRONT_KEY = "page_addresses.front"
#: Visits taken in at one time; and how far before the last one taken each look begins again - a visit of another
#: browser read late, its time before the last one taken, is not missed (taking one in twice changes nothing).
MOST_AT_ONCE = 5000
OVERLAP_MINUTES = 30
#: A title shorter than this is too plain to be found inside another (the table's second look).
LEAST_INSIDE = 6
#: Looked through for a title inside the window's, the latest first.
MOST_LOOKED = 600

#: The browser's own name on a window title's end. What some put between (Edge's profile, "and 2 more pages") is left:
#: the page's title is then found inside the window's (`address_for`).
BROWSER_END = re.compile(
    r"\s*[-—–]\s*(?:Mozilla Firefox(?: Private Browsing)?|Google Chrome|Microsoft​? ?Edge|Brave|"
    r"Opera|Vivaldi|Safari|Chromium)\s*$", re.I)
#: Marks some pages wrap words in (left-to-right embedding and the like) - not seen, not part of the title.
MARKS = re.compile(r"[​-‏‪-‮⁦-⁩﻿]")


def ready(db: Any) -> None:
    with db.write() as conn:
        conn.executescript(SCHEMA)


def page_title(window_title: str) -> str:
    """The page's own title in a browser window's: the browser's name off its end, the hidden marks out."""
    title = MARKS.sub("", str(window_title or "")).strip()
    return BROWSER_END.sub("", title).strip() or title


def title_key(title: str) -> str:
    return re.sub(r"\s+", " ", page_title(title).casefold()).strip()[:300]


def without_fragment(url: str) -> str:
    """An address without what follows "#" - the same page scrolled to one of its parts (".../#play")."""
    return str(url or "").split("#", 1)[0]


def _keep(db: Any, title: str, url: str, source: str, at: str) -> None:
    key = title_key(title)
    if not key or not re.match(r"^https?://", str(url or ""), re.I):
        return
    db.execute("INSERT INTO page_addresses (title_key, title, url, source, at) VALUES (?, ?, ?, ?, ?) "
               "ON CONFLICT(title_key) DO UPDATE SET title = excluded.title, url = excluded.url, "
               "source = excluded.source, at = excluded.at WHERE excluded.at >= page_addresses.at",
               (key, page_title(title)[:300], str(url)[:2000], source, at))


def _kv(db: Any, key: str) -> str:
    row = db.query_one("SELECT value FROM kv WHERE key = ?", (key,))
    return str(row["value"]) if row is not None else ""


def _set(db: Any, key: str, value: str) -> None:
    db.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
               (key, value))


def catch_up(db: Any) -> int:
    """The visits the browsers' history saw since the last look, each page's latest address kept by its title."""
    ready(db)
    since = _kv(db, CURSOR_KEY)
    if since:
        try:
            since = (datetime.fromisoformat(since) - timedelta(minutes=OVERLAP_MINUTES)).isoformat()
        except ValueError:
            since = ""
    rows = db.query("SELECT timestamp, data FROM raw_events WHERE event_type = 'browser.navigation' AND timestamp > ? "
                    "ORDER BY timestamp LIMIT ?", (since, MOST_AT_ONCE))
    newest, taken = _kv(db, CURSOR_KEY), 0
    for row in rows:
        try:
            data = json.loads(row["data"] or "{}")
        except ValueError:
            continue
        _keep(db, str(data.get("title") or ""), str(data.get("url") or ""), "history", str(row["timestamp"]))
        newest = max(newest, str(row["timestamp"]))
        taken += 1
    if newest:
        _set(db, CURSOR_KEY, newest)
    return taken


def tab_front(db: Any, browser: str, url: str, title: str, now: Optional[str] = None) -> bool:
    """THE EXTENSION'S WORD: the tab in front in this browser, its address and title - kept as its browser's, and in
    the table."""
    if not (title and re.match(r"^https?://", str(url or ""), re.I)):
        return False
    ready(db)
    at = now or datetime.now(timezone.utc).isoformat()
    try:
        fronts = json.loads(_kv(db, FRONT_KEY) or "{}")
    except ValueError:
        fronts = {}
    fronts = fronts if isinstance(fronts, dict) else {}
    fronts[str(browser or "")[:40]] = {"url": str(url)[:2000], "title": str(title)[:300], "at": at}
    _set(db, FRONT_KEY, json.dumps(fronts))
    _keep(db, title, url, "extension", at)
    return True


#: A browser's program (Windows' process name, a Mac's application name): only its windows show a page.
BROWSERS = re.compile(r"\b(firefox|chrome|msedge|edge|brave|opera|vivaldi|safari|chromium|arc|librewolf|waterfox|"
                      r"zen|floorp|thorium|yandex|whale)\b", re.I)


def address_for(db: Any, window_title: str, application: str = "") -> Dict[str, str]:
    """The address a browser window of this title shows - {"url", "how"}, or {} when it is not known (or the window is
    not a browser's, when its program is given). The extension's word first; else the table: the same title, or
    failing that the latest longest title inside the window's."""
    key = title_key(window_title)
    if not key or (application and not BROWSERS.search(str(application))):
        return {}
    try:
        fronts = json.loads(_kv(db, FRONT_KEY) or "{}")
    except ValueError:
        fronts = {}
    said = [one for one in (fronts.values() if isinstance(fronts, dict) else [])
            if isinstance(one, dict) and title_key(str(one.get("title") or "")) == key and one.get("url")]
    if said:
        return {"url": str(max(said, key=lambda one: str(one.get("at") or ""))["url"]), "how": "extension"}
    catch_up(db)
    row = db.query_one("SELECT url FROM page_addresses WHERE title_key = ?", (key,))
    if row is not None:
        return {"url": str(row["url"]), "how": "title"}
    whole = re.sub(r"\s+", " ", MARKS.sub("", str(window_title or "")).casefold())
    best: Optional[Dict[str, Any]] = None
    for one in db.query("SELECT title_key, url, at FROM page_addresses ORDER BY at DESC LIMIT ?", (MOST_LOOKED,)):
        own = str(one["title_key"])
        if len(own) >= LEAST_INSIDE and own in whole and (best is None or len(own) > len(best["title_key"])):
            best = dict(one)
    return {"url": str(best["url"]), "how": "inside"} if best else {}


__all__ = ["ready", "page_title", "title_key", "without_fragment", "catch_up", "tab_front", "address_for"]
