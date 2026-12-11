"""STILL OPEN FROM THIS PLACE (the user, 2026-12-02: "你能不能用代码把这些东西connect起来 ... 之前这个位置还开着的都
有"): beside a window read in this review, what is still open that came from the same place - a thing not done, a wait
for a time - however long ago it was noted. The state step reads only this review's stretch; a message there that leans
on an earlier one ("I am going to reserve a large table for 6.30/7 pm", the day in a poll scrolled away) is read with
what it leans on, by code, not by a search the model would not know to make.

A PLACE is a conversation's own name: a window's title (a Slack channel, a mail's subject, a page), a WeChat chat's
name. A thing's places are where what it rests on was read: the windows of its events still kept, and the sources of
the states its items were written in - kept for good, where the events are let go after days. Matched by name, the
counts and marks of unread taken off ("! ... - 1 new item -", "(3)"), a browser's own name off the end.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set

#: A window's title shorter than this names no conversation ("Weixin", "Slack").
SHORTEST = 6
#: At most this many listed under one place, the newest first - the rest counted.
MOST_LISTED = 5
#: A state that names more sources than this was a pass over many places ("catching up on Slack, mail and WeChat"):
#: what was noted in it is not taken to have come from each of them.
FEWEST_SOURCES = 3
#: Titles that name an application, not a conversation in it - never a place.
NOT_A_PLACE = {"weixin", "wechat", "微信", "photos and videos", "slack", "new tab", "mozilla firefox",
               "google chrome", "microsoft edge", "outlook", "mail", "inbox", "file explorer", "windows terminal"}
WECHAT = re.compile(r"(?i)wechat|weixin|微信")

_UNREAD = [re.compile(p, re.I) for p in (
    r"^\s*[!*●•]\s*",                       # Slack's "! ", an editor's unsaved "*", a dot
    r"\(\s*[\d,]+\+?\s*\)",                 # "(3)", "(29,360)"
    r"\s-\s\d+\s+new\s+items?\b",           # " - 1 new item"
    r"\s[-—–]\s(?:google chrome|mozilla firefox|firefox|microsoft\S*\s*edge|chrome)\s*$",
)]


def name_of(text: Any) -> str:
    """A place's name as it is compared: unread marks and a browser's name off, spaces one, case folded."""
    said = str(text or "")
    for pattern in _UNREAD:
        said = pattern.sub(" ", said)
    return " ".join(said.split()).casefold().strip(" -—–")


def places_of_event(event: Dict[str, Any]) -> List[str]:
    """The places a window of this review is: its WeChat chat by name, else its title."""
    data = event.get("data") or {}
    chat = str(data.get("wechat_chat") or "").strip()
    if chat:
        return ["wechat:" + chat.casefold()]
    title = name_of(data.get("window_title") or data.get("title"))
    if len(title) < SHORTEST or title in NOT_A_PLACE:
        return []
    return [title]


def _is_from(place: str, sources: Iterable[str]) -> bool:
    """Whether a place is one of these sources - a window's title within one, a WeChat chat's name within one said
    of WeChat."""
    if place.startswith("wechat:"):
        chat = place[len("wechat:"):]
        return any(chat in name_of(one) and WECHAT.search(str(one)) for one in sources)
    return any(place in name_of(one) for one in sources)


def _ids(raw: Any) -> List[str]:
    try:
        said = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except ValueError:
        return []
    return [str(one) for one in said if one] if isinstance(said, list) else []


def _sources(db: Any, event_ids: List[str], state_ids: List[str]) -> Set[str]:
    """Where these were read: the windows of the events still kept - and, only when none is kept any more, the sources
    of the states it was written in that name a few (FEWEST_SOURCES)."""
    out: Set[str] = set()
    for ident in event_ids:
        row = db.query_one("SELECT application, data FROM raw_events WHERE id = ?", (ident,))
        if row is None:
            continue
        try:
            data = json.loads(row["data"] or "{}")
        except ValueError:
            continue
        for key in ("window_title", "title"):
            if data.get(key):
                out.add(str(data[key]))
        if data.get("wechat_chat"):
            out.add(f"WeChat chat: {data['wechat_chat']}")
    if out:
        return out
    for ident in state_ids:
        row = db.query_one("SELECT metadata FROM states WHERE id = ?", (ident,))
        if row is None:
            continue
        try:
            meta = json.loads(row["metadata"] or "{}")
        except ValueError:
            continue
        named = [str(one) for one in meta.get("sources") or [] if one]
        if len(named) <= FEWEST_SOURCES:
            out.update(named)
    return out


def still_open(db: Any) -> List[Dict[str, Any]]:
    """Every open thing and every wait for a time, each with where it came from."""
    out: List[Dict[str, Any]] = []
    for row in db.query("SELECT id, title, status, due, created_at, updated_at FROM things "
                        "WHERE status IN ('open', 'waiting')"):
        events: List[str] = []
        states: List[str] = []
        for item in db.query("SELECT state_id, evidence FROM state_items WHERE thing_id = ?", (row["id"],)):
            states.append(str(item["state_id"] or ""))
            for one in _ids(item["evidence"]):
                (events if one.startswith("event_") else states).append(one)
        out.append({"id": row["id"], "title": row["title"], "kind": "thing", "due": row["due"] or "",
                    "noted": row["created_at"] or "", "last": row["updated_at"] or row["created_at"] or "",
                    "sources": _sources(db, events, [one for one in states if one])})
    try:
        waits = db.query("SELECT id, title, evidence, created_at, updated_at FROM pending_confirmations "
                         "WHERE status = 'open'")
    except Exception:
        waits = []
    for row in waits:
        given = _ids(row["evidence"])
        out.append({"id": row["id"], "title": row["title"], "kind": "wait", "due": "",
                    "noted": row["created_at"] or "", "last": row["updated_at"] or row["created_at"] or "",
                    "sources": _sources(db, [one for one in given if one.startswith("event_")],
                                        [one for one in given if one.startswith("state_")])})
    return out


def _moment(value: Any) -> Optional[datetime]:
    try:
        said = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return said if said.tzinfo else said.replace(tzinfo=timezone.utc)


def attach(db: Any, events: List[Dict[str, Any]], before: Any = None) -> int:
    """Each window of this review that is a place something is still open from given `open_here` - the first entry
    of that place only, so a place is listed once. `before`: only what was noted before then (the review's end - a
    stretch read late is not shown what was noted after it). How many places were given some."""
    try:
        opened = still_open(db)
    except Exception:
        return 0
    end = _moment(before) if before else None
    if end is not None:
        opened = [one for one in opened if (_moment(one["noted"]) or end) < end]
    if not opened:
        return 0
    given: Set[str] = set()
    count = 0
    for event in events:
        for place in places_of_event(event):
            if place in given:
                continue
            here = [one for one in opened if _is_from(place, one["sources"])]
            given.add(place)
            if not here:
                continue
            here.sort(key=lambda one: str(one["last"]), reverse=True)
            event["open_here"] = {"listed": [{key: one[key] for key in ("id", "title", "kind", "due", "noted")}
                                             for one in here[:MOST_LISTED]],
                                  "more": max(0, len(here) - MOST_LISTED)}
            count += 1
            break
    return count


def lines(open_here: Optional[Dict[str, Any]], day: Any) -> List[str]:
    """The entry's lines: each open one with its id, when it was noted and its due - `day` says a time."""
    if not open_here or not open_here.get("listed"):
        return []
    out = ["    STILL OPEN FROM THIS PLACE (noted before - not this window's activity; what was read here may be "
           "about one of them):"]
    for one in open_here["listed"]:
        when = [f"noted {day(one['noted'])}" if one.get("noted") else ""]
        if one.get("due"):
            when.append(f"due {one['due']}")
        kind = "waiting for a time" if one.get("kind") == "wait" else "open"
        out.append(f"      [{one['id']}] {kind}: {one['title']} ({'; '.join(filter(None, when))})")
    if open_here.get("more"):
        out.append(f"      and {open_here['more']} more from here, older, not listed")
    return out
